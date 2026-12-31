# -*- coding: UTF-8 -*-
"""Read-only out-of-process CPdxGuiWidget memory reader for CK3 (Contract C-03)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from dataclasses import replace
from datetime import datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import platform
import re
import socket
import struct
import threading
import time
from typing import Any, Callable

from ..ck3_core.diagnostics_session import redact_summary_text
from ..ck3_core.models import (
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenPoint,
    ScrollAreaState,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from ..ck3_core.screen_classifier import classify_containers, extract_toast_text
from ..ck3_core.text_cleaner import clean_jomini_text, resolve_fallback_label
from .pdxgui_coa_reader import PdxGuiCoaReaderMixin
from .pdxgui_datacontext_reader import (
    DEFAULT_GDO_LOC_PATH,
    PdxGuiDataContextMixin,
    _GDO_LOCALIZATION_IT,
)
from .pdxgui_structures import (
    extract_tooltip_metadata,
    extract_widget_datacontext,
    extract_widget_shortcut,
    read_shortcut_table,
)
from .win32_memory_backend import (
    INVALID_HANDLE_VALUE,
    LIST_MODULES_ALL,
    PROCESS_QUERY_INFORMATION,
    PROCESS_VM_READ,
    TH32CS_SNAPPROCESS,
    Win32MemoryBackend,
    _U32,
    find_ck3_hwnd,
    find_ck3_pid,
)

__all__ = (
    "DEFAULT_GDO_LOC_PATH",
    "DEFAULT_SCHEMA_PATH",
    "INVALID_HANDLE_VALUE",
    "LIST_MODULES_ALL",
    "PROCESS_QUERY_INFORMATION",
    "PROCESS_VM_READ",
    "PdxGuiMemoryProvider",
    "TH32CS_SNAPPROCESS",
    "Win32MemoryBackend",
    "_GDO_LOCALIZATION_IT",
    "_RE_TRADE_VALUE_ONLY",
    "_U32",
    "find_ck3_hwnd",
    "find_ck3_pid",
)

DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parent / "pdxgui_schema.json"

_LOG = logging.getLogger(__name__)

_PURE_LAYOUT_CLASSES: frozenset[str] = frozenset(
    {
        "CPdxGuiWidget",
        "CPdxGuiContainer",
        "CPdxGuiHBoxLayout",
        "CPdxGuiVBoxLayout",
        "CPdxGuiFlowLayout",
        "CPdxGuiFixedGridBox",
        "CPdxGuiDynamicGridBox",
        "CPdxGuiScrollArea",
    }
)


def _finite_float(val: float, fallback: float = 0.0) -> float:
    """Return float(val) when finite, otherwise fallback (guards 3D/camera NaN or Inf)."""
    return float(val) if math.isfinite(val) else fallback


_TRANSPARENT_ACTIVE_NAMES: frozenset[str] = frozenset(
    {
        "speed_1",
        "speed_2",
        "speed_3",
        "speed_4",
        "speed_5",
        "building_button",
        "track_icon",
        "current_building",
        "next_building",
        "camp_purpose_button",
        "trade_submode_button",
        "potential_production_submode_button",
        "male",
        "female",
        "random",
        "heterosexual",
        "homosexual_female",
        "homosexual_male",
        "bisexual_female",
        "bisexual_male",
        "asexual",
        "tab_throne_tutorial_uses_this",
        "tab_artifact_tutorial_uses_this",
        "tab_grandeur_tutorial_uses_this",
        "tab_visuals",
    }
)
_TRANSPARENT_ACTIVE_PATH_FRAGS: tuple[str, ...] = (
    "/scheme_countermeasure_icons/",
    "/regular_law_items/",
    "/crown_laws/",
    "/realm_laws/",
    "/mandala emperor laws/",
    "/law_choices/",
    "/focus_area/",
    "/activity_planner/",
    "/activity_intent_selection/",
    "/house_aspiration",
    "/collection_option_box/",
    "/army_automation_options",
    "/build_queue",
    "/modify_vassal_contract_interaction_window/",
    "/trade_route_planner_window/",
    "/vbox_same_category_goods/",
    "/window_trade_good/",
    "/potential_building_icons/",
    "/potential_district_icons/",
    "/hbox_building_level_track_standard/",
    "/buildings_grid/",
)
_RE_NUMERIC_ONLY = re.compile(r"^[+-]?\d+(?:[.,]\d+)?%?$")
_RE_TRADE_VALUE_ONLY = re.compile(r"^(?:oro\s+)?[+-]?\d+(?:[.,]\d+)?%?$", re.IGNORECASE)
_HUD_HOVER_RESOURCE_NAMES: frozenset[str] = frozenset(
    {"gold", "provisions", "barter_goods", "prestige", "influence", "herd"}
)
_HOLDING_DC_WIDGET_NAMES: frozenset[str] = frozenset(
    {
        "district_button",
        "non_operational_district_button",
        "building_button",
        "current_building",
        "next_building",
        "resource_district",
        "trade_post_district",
        "duchy_capital_district",
        "special_building",
        "great_building",
        "entrepot_district",
    }
)
_HOLDING_DC_PARENT_NAMES: frozenset[str] = frozenset(
    {"district_button", "non_operational_district_button", "building_button"}
)
_COA_DC_PARENT_PATH_FRAGS: tuple[str, ...] = (
    "/patterns_scrollbox/",
    "/emblem_layouts_scrollbox/",
    "/emblem_textures_scrollbox/",
    "/emblem_instances/",
    "/emblem_instances_scrollbox/",
)


class PdxGuiMemoryProvider(PdxGuiCoaReaderMixin, PdxGuiDataContextMixin):
    """IGameUIProvider reading CPdxGuiWidget live trees from ck3.exe (Contract C-03 & C-04)."""

    def __init__(
        self,
        *,
        schema_path: Path | None = None,
        backend: Any | None = None,
        hwnd_getter: Callable[[], int] | None = None,
        pid: int = 0,
    ) -> None:
        self._lock = threading.RLock()
        self._schema_path = schema_path or DEFAULT_SCHEMA_PATH
        self._schema = json.loads(self._schema_path.read_text(encoding="utf-8"))
        self._backend = backend if backend is not None else Win32MemoryBackend(pid=pid)
        self._hwnd_getter = hwnd_getter

        self._last_status: ProviderStatus = ProviderStatus.NOT_RUNNING
        self._last_hwnd: int = 0
        self._last_viewport: tuple[int, int] = (0, 0)
        self._last_snapshot: UISnapshot | None = None
        self._last_raw_containers: tuple[RawContainer, ...] = ()
        self._last_raw_containers_seq: int = 0
        self._last_raw_containers_ts_ms: int = 0

        self._validated_pid: int = 0
        self._validated_base: int = 0
        self._vtable_map: dict[int, str] = {}
        self._gui_mgr_ptr: int = 0
        self._closed: bool = False
        self._shortcut_cache_key: tuple[int, int, int, int] | None = None
        self._shortcut_cache_table: dict[int, str] = {}
        self._shortcut_entry_cache: dict[int, str] = {}
        self._widget_size_cache: dict[int, int] = {}
        self._dc_type_names: tuple[str, ...] = ()
        self._snap_dc_pools: dict[int, tuple[int, int]] = {}
        self._snap_dc_dh_cache: dict[int, list[tuple[str, int, int]]] = {}
        self._snap_dc_char_id_cache: dict[int, int | None] = {}
        self._char_age_cache: dict[tuple[int, int], int | None] = {}
        self._char_age_cache_day: int = -1
        self._snap_dc_entity_cache: dict[tuple[str, int, int], str] = {}
        self._gdo_key_cache: dict[tuple[int, int], str] = {}
        self._snap_cache_active: bool = False
        self._snap_widget_cache: dict[int, tuple[bytes | None, str]] = {}
        self._snap_children_cache: dict[tuple[int, int], tuple[int, ...]] = {}
        self._snap_str_cache: dict[tuple[int, int], str] = {}
        self._snap_gfx_cls_cache: dict[int, str] = {}
        self._snap_gfx_buf_cache: dict[int, tuple[bytes | None, str]] = {}
        self._snap_dh_lazy_tt_cache: dict[int, int] = {}
        self._snap_subtree_tt_cache: dict[int, bool] = {}
        self._snap_subtree_coa_cache: dict[int, bool] = {}
        self._snap_dh_buf_cache: dict[int, bytes] = {}
        self._snap_tt_cache: dict[tuple[int, bool], str] = {}
        self._snap_coa_desc_cache: dict[int, str] = {}
        self._snap_coa_mgr_table: tuple[int, int] | None = None
        self._map_pins_enabled: bool = True
        self._last_perf_stats: dict[str, float | int] = {}
        self._host_meta_cache: dict[str, str] | None = None

        wo = self._schema["widget_offsets"]
        co = self._schema.get("control_offsets", {})
        so = self._schema.get("scrollarea_offsets", {})
        self._off_gfx = int(wo.get("gfx_ptr", "0xc8"), 16)
        self._off_flags = int(wo.get("flags_d0", "0xd0"), 16)
        self._off_flags_d1 = int(wo.get("flags_d1", "0xd1"), 16)
        self._mask_hidden = int(wo.get("hidden_mask", "0x08"), 16)
        self._mask_disabled = int(wo.get("disabled_mask", "0x06"), 16)
        self._mask_transparent = int(wo.get("transparent_mask") or co.get("widget_transparent_mask") or "0x20", 16)
        self._mask_tooltip_enabled = int(wo.get("tooltip_enabled_mask", "0x40"), 16)
        self._off_pre_cb_ptr = int(wo.get("widget_pre_cb_ptr") or co.get("widget_pre_cb_ptr") or "0x88", 16)
        self._off_pre_cb_cnt = int(wo.get("widget_pre_cb_cnt") or co.get("widget_pre_cb_cnt") or "0x94", 16)
        self._off_data_handler = int(wo.get("data_handler_ptr", "0xe0"), 16)
        self._off_parent = int(wo.get("parent_ptr", "0xe8"), 16)
        self._off_children_ptr = int(wo.get("children_ptr", "0xf0"), 16)
        self._off_children_cap = int(wo.get("children_cap", "0xf8"), 16)
        self._off_children_cnt = int(wo.get("children_count", "0xfc"), 16)
        self._off_root_scale = int(wo.get("root_scale", "0x110"), 16)
        self._off_local_x = int(wo.get("local_x", "0x120"), 16)
        self._off_local_y = int(wo.get("local_y", "0x124"), 16)
        self._off_logical_w = int(wo.get("logical_w", "0x128"), 16)
        self._off_logical_h = int(wo.get("logical_h", "0x12c"), 16)
        self._off_fallback_w = int(wo.get("fallback_w", "0x180"), 16)
        self._off_fallback_h = int(wo.get("fallback_h", "0x184"), 16)
        self._off_name = int(wo.get("widget_name_stdstr", "0x1b8"), 16)
        self._off_tooltip_info = int(wo.get("tooltip_text_ptr") or wo.get("tooltip_info_ptr") or "0x200", 16)
        self._off_tooltip_desc = int(wo.get("tooltip_widget_desc_ptr") or wo.get("tooltip_desc_ptr") or "0x208", 16)
        self._off_shortcut_name = int(wo.get("shortcut_name_stdstr", "0x338"), 16)
        self._off_shortcut_id = int(wo.get("shortcut_id_i32") or wo.get("shortcut_id") or "0x358", 16)
        self._off_text = int(wo.get("textbox_text_stdstr", "0x450"), 16)

        go = self._schema["gui_mgr_offsets"]
        self._off_layer_root = int(go.get("layer_root", "0xc8"), 16)
        self._off_main_root = int(go.get("main_root", "0xd0"), 16)
        self._off_tooltip_root = int(go.get("tooltip_root", "0xd8"), 16)
        self._off_tools_layer = int(go.get("tools_layer", "0xe0"), 16)
        self._off_hovered_widget = int(go.get("hovered_widget") or go.get("hovered_widget_id") or "0xf8", 16)
        self._off_focused_widget = int(go.get("focused_widget") or go.get("focused_widget_id") or "0x100", 16)
        self._off_default_tt_vec = int(go.get("default_tooltip_vec", "0x220"), 16)
        self._off_modal_stack_vec = int(go.get("modal_stack_vec") or go.get("modal_stack") or "0x298", 16)
        self._off_shortcut_mgr = int(go.get("shortcut_mgr") or go.get("shortcut_manager") or "0x3e8", 16)

        self._off_shortcut_entries = int(
            co.get("shortcut_mgr_entries_ptr") or co.get("shortcut_entries") or go.get("shortcut_entries") or "0x68", 16
        )
        self._off_shortcut_count = int(
            co.get("shortcut_mgr_entries_count") or co.get("shortcut_count") or go.get("shortcut_count") or "0x74", 16
        )
        self._off_data_handler_lazy_tt = int(
            co.get("data_handler_lazy_tt_count") or wo.get("data_handler_lazy_tt_count") or "0x54", 16
        )
        self._off_progressbar_val = int(co.get("progressbar_val", "0x3b8"), 16)
        self._off_dropdown_scrollarea = int(co.get("dropdown_scrollarea_ptr") or co.get("dropdown_scrollarea") or "0x3f8", 16)
        self._off_dropdown_active_item = int(co.get("dropdown_active_item_ptr") or "0x408", 16)
        self._off_dropdown_open = int(co.get("dropdown_open_bool") or co.get("dropdown_open") or "0x410", 16)
        self._off_scrollbar_val = int(co.get("scrollbar_val", "0x418"), 16)
        self._off_scrollbar_wheelstep = int(co.get("scrollbar_wheelstep", "0x42c"), 16)
        self._off_scrollbar_dec_btn = int(co.get("scrollbar_dec_button_ptr") or "0x438", 16)
        self._off_scrollbar_inc_btn = int(co.get("scrollbar_inc_button_ptr") or "0x440", 16)
        self._off_scrollbar_slider = int(co.get("scrollbar_slider_ptr") or "0x448", 16)
        self._off_dropdown_selected_index = int(co.get("dropdown_selected_index", "0x42c"), 16)
        self._off_editbox_caret = int(co.get("editbox_caret_pos", "0x440"), 16)
        self._off_editbox_sel_start = int(co.get("editbox_sel_start", "0x448"), 16)
        self._off_editbox_sel_len = int(co.get("editbox_sel_len", "0x44c"), 16)
        self._off_editbox_focused = int(co.get("editbox_focused_bool") or co.get("editbox_focused") or "0x4af", 16)
        self._off_editbox_onescape_cnt = int(co.get("editbox_onescape_cb_cnt", "0x56c"), 16)
        self._off_editbox_real_text = int(co.get("editbox_real_text_stdstr", "0x5c0"), 16)
        self._off_editbox_password = int(co.get("editbox_password_bool", "0x60b"), 16)
        self._off_sa_scrollwidget = int(so.get("scrollwidget_ptr", "0x3e8"), 16)
        self._off_sa_viewportwidget = int(so.get("viewportwidget_ptr", "0x3f0"), 16)
        self._off_sa_sb_vert = int(so.get("scrollbar_vertical_ptr", "0x3f8"), 16)
        self._off_sa_sb_horiz = int(so.get("scrollbar_horizontal_ptr", "0x400"), 16)
        self._off_checkbutton_checked = int(co.get("checkbutton_checked_bool") or co.get("checkbutton_checked") or "0x918", 16)
        self._off_gfx_frame = int(co.get("button_gframe") or co.get("gfx_frame") or "0x11c", 16)
        self._off_updown_down = int(co.get("updown_gfx_down_bool") or co.get("updown_down") or "0x270", 16)
        self._off_toggle_down = int(co.get("toggle_gfx_down_bool") or co.get("toggle_down") or "0x27c", 16)

        self._tooltip_offsets: dict[str, int] = {
            "flags_d1": self._off_flags_d1,
            "tooltip_enabled_mask": self._mask_tooltip_enabled,
            "tooltip_info_ptr": self._off_tooltip_info,
            "tooltip_desc_ptr": self._off_tooltip_desc,
            "data_handler_ptr": self._off_data_handler,
            "data_handler_lazy_tt_count": self._off_data_handler_lazy_tt,
            "tooltip_obj_main_stdstr": int(co.get("tooltip_obj_main_stdstr", "0x10"), 16),
            "tooltip_obj_delayed_stdstr": int(co.get("tooltip_obj_delayed_stdstr", "0x30"), 16),
            "tooltip_obj_disabled_stdstr": int(co.get("tooltip_obj_disabled_stdstr", "0x50"), 16),
            "widget_pre_cb_ptr": self._off_pre_cb_ptr,
            "widget_pre_cb_cnt": self._off_pre_cb_cnt,
        }

        dcs = self._schema.get("datacontext_schema") or {}
        dcs_globals = dcs.get("globals_rva") or {}
        dcs_vt = dcs.get("vtables_rva") or {}
        dcs_off = dcs.get("offsets") or {}
        dcs_al = dcs.get("alert_offsets") or {}
        self._dc_available = bool(dcs.get("available") and dcs_globals.get("g_DataContextTypeNames_arr"))
        self._dc_imp_action_vt_rva = int(dcs_vt.get("CImportantActionType", "0x0"), 16) if dcs_vt.get("CImportantActionType") else 0
        self._dc_alert_type_ptr_off = int(dcs_al.get("gui_alert_type_ptr", "0x08"), 16)
        self._dc_gdo_key_off = int(dcs_al.get("gdo_key_stdstr", "0x18"), 16)
        self._dc_gdo_mag_off = int(dcs_al.get("gdo_magic", "0x38"), 16)
        self._dc_gdo_mag_val = int(dcs_al.get("gdo_magic_val", "0x4744624f"), 16)
        self._dc_imp_dangerous_off = int(dcs_al.get("imp_action_is_dangerous", "0x41"), 16)
        dcs_gdo_vt = dcs.get("gdo_vtables_rva") or {}
        dcs_pools = dcs.get("entity_pools_rva") or {}
        dcs_ent = dcs.get("entity_offsets") or {}
        self._dc_trade_good_vt_rva = int(dcs_gdo_vt.get("STradeGoodType", "0x0"), 16) if dcs_gdo_vt.get("STradeGoodType") else 0
        self._dc_trade_cat_vt_rva = int(dcs_gdo_vt.get("STradeGoodCategoryType", "0x0"), 16) if dcs_gdo_vt.get("STradeGoodCategoryType") else 0
        self._dc_bldg_type_vt_rva = int(dcs_gdo_vt.get("CBuildingType", "0x0"), 16) if dcs_gdo_vt.get("CBuildingType") else 0
        self._dc_dist_type_vt_rva = int(dcs_gdo_vt.get("CDistrictType", "0x0"), 16) if dcs_gdo_vt.get("CDistrictType") else 0
        self._dc_bldg_vt_rva = int(dcs_gdo_vt.get("CBuilding", "0x0"), 16) if dcs_gdo_vt.get("CBuilding") else 0
        self._dc_dist_vt_rva = int(dcs_gdo_vt.get("CDistrict", "0x0"), 16) if dcs_gdo_vt.get("CDistrict") else 0
        self._dc_bldg_pool_rva = int(dcs_pools.get("g_BuildingPool", "0x0"), 16) if dcs_pools.get("g_BuildingPool") else 0
        self._dc_dist_pool_rva = int(dcs_pools.get("g_DistrictPool", "0x0"), 16) if dcs_pools.get("g_DistrictPool") else 0
        self._dc_bldg_id_off = int(dcs_ent.get("building_id_off", "0x08"), 16)
        self._dc_bldg_mag_off = int(dcs_ent.get("building_magic_off", "0x0c"), 16)
        self._dc_bldg_mag_val = int(dcs_ent.get("building_magic_val", "0x426c646e"), 16)
        self._dc_bldg_type_ptr_off = int(dcs_ent.get("building_type_ptr", "0x4c0"), 16)
        self._dc_dist_id_off = int(dcs_ent.get("district_id_off", "0x08"), 16)
        self._dc_dist_mag_off = int(dcs_ent.get("district_magic_off", "0x0c"), 16)
        self._dc_dist_mag_val = int(dcs_ent.get("district_magic_val", "0x44737472"), 16)
        self._dc_dist_type_ptr_off = int(dcs_ent.get("district_type_ptr", "0x28"), 16)
        self._dc_gui_bldg_ptr_off = int(dcs_ent.get("gui_building_item_building_ptr", "0x10"), 16)
        self._dc_gui_dist_ptr_off = int(dcs_ent.get("gui_district_item_district_ptr", "0x08"), 16)
        self._dc_gui_pot_bldg_ptr_off = int(dcs_ent.get("gui_potential_item_building_ptr", "0x08"), 16)
        self._dc_gui_pot_dist_type_off = int(dcs_ent.get("gui_potential_district_type_ptr", "0x3b8"), 16)
        self._dc_gui_track_sel_off = int(dcs_ent.get("gui_track_item_selected_ptr", "0x480"), 16)
        self._dc_gui_track_cur_off = int(dcs_ent.get("gui_track_item_current_ptr", "0x470"), 16)
        self._dc_gui_track_next_off = int(dcs_ent.get("gui_track_item_next_ptr", "0x478"), 16)
        self._dc_tm_good_type_off = int(dcs_ent.get("trade_market_good_type_ptr", "0x08"), 16)
        self._dc_tm_share_good_off = int(dcs_ent.get("trade_market_share_good_ptr", "0x00"), 16)
        self._dc_prod_good_off = int(dcs_ent.get("gui_production_item_good_ptr", "0x00"), 16)
        self._dc_tm_rneed_good_off = int(dcs_ent.get("trade_market_realm_need_good_ptr", "0x10"), 16)
        self._dc_tm_rneed_cat_off = int(dcs_ent.get("trade_market_realm_need_cat_ptr", "0x18"), 16)
        self._dc_tm_uneed_good_off = int(dcs_ent.get("trade_market_unmet_need_good_ptr", "0x38"), 16)
        self._dc_tm_uneed_cat_off = int(dcs_ent.get("trade_market_unmet_need_cat_ptr", "0x40"), 16)
        self._dc_coa_layout_vt_rva = (
            int(dcs_gdo_vt.get("CCoatOfArmsDesignerEmblemLayout", "0x0"), 16)
            if dcs_gdo_vt.get("CCoatOfArmsDesignerEmblemLayout")
            else 0
        )
        self._dc_coa_pattern_name_off = int(dcs_ent.get("coa_pattern_name_off", "0x08"), 16)
        self._dc_coa_emblem_tex_name_off = int(dcs_ent.get("coa_emblem_tex_name_off", "0x08"), 16)
        self._dc_coa_layout_gdo_ptr_off = int(dcs_ent.get("coa_layout_gdo_ptr_off", "0x08"), 16)
        self._dc_coa_palette_entry_ptr_off = int(dcs_ent.get("coa_palette_entry_ptr_off", "0x00"), 16)
        self._dc_coa_palette_name_off = int(dcs_ent.get("coa_palette_name_off", "0x08"), 16)
        self._dc_coa_instance_idx_off = int(dcs_ent.get("coa_instance_idx_off", "0x08"), 16)
        self._dc_arr_rva = int(dcs_globals.get("g_DataContextTypeNames_arr", "0x0"), 16) if self._dc_available else 0
        self._dc_cnt_rva = int(dcs_globals.get("g_DataContextTypeNames_cnt", "0x0"), 16) if self._dc_available else 0
        self._dc_stride = int(dcs_off.get("type_name_stride", "0x20"), 16)
        self._dc_offsets: dict[str, int] = {
            "data_handler_ptr": self._off_data_handler,
            "dh_ctx_arr": int(dcs_off.get("dh_ctx_arr", "0xa8"), 16),
            "dh_ctx_cnt": int(dcs_off.get("dh_ctx_cnt", "0xb4"), 16),
            "ctx_stride": int(dcs_off.get("ctx_stride", "0x50"), 16),
            "ctx_raw_ptr": int(dcs_off.get("ctx_raw_ptr", "0x00"), 16),
            "ctx_func_impl_ptr": int(dcs_off.get("ctx_func_impl_ptr", "0x38"), 16),
            "ctx_func_handle_off": int(dcs_off.get("ctx_func_handle_off", "0x18"), 16),
            "ctx_var_idx": int(dcs_off.get("ctx_var_idx", "0x40"), 16),
            "ctx_type_id": int(dcs_off.get("ctx_type_id", "0x48"), 16),
        }
        wms = self._schema.get("world_map_schema") or {}
        wms_g = wms.get("globals_rva") or {}
        wms_vt = wms.get("vtables_rva") or {}
        wms_o = wms.get("offsets") or {}
        self._dc_char_pool_rva = int(wms_g.get("g_CharPool", "0x0"), 16) if wms_g.get("g_CharPool") else 0
        self._dc_army_pool_rva = int(wms_g.get("g_ArmyPool", "0x0"), 16) if wms_g.get("g_ArmyPool") else 0
        self._dc_army_vt_rva = int(wms_vt.get("CArmy", "0x0"), 16) if wms_vt.get("CArmy") else 0
        self._dc_pool_tbl_off = int(wms_o.get("pool_table_ptr", "0x20"), 16)
        self._dc_pool_cap_off = int(wms_o.get("pool_cap", "0x2c"), 16)
        self._dc_char_id_off = int(wms_o.get("char_id_off", "0x18"), 16)
        self._dc_char_mag_off = int(wms_o.get("char_magic_off", "0x1c"), 16)
        self._dc_char_mag_val = int(wms_o.get("char_magic_val", "0x43686172"), 16)
        self._dc_char_fn_off = int(wms_o.get("char_first_name_stdstr", "0x20"), 16)
        self._dc_prov_tmpl_off = int(wms_o.get("prov_template_ptr", "0x08"), 16)
        self._dc_prov_key_off = int(wms_o.get("prov_template_key_stdstr", "0x28"), 16)
        self._dc_prov_mag_off = int(wms_o.get("prov_magic_off", "0xb24"), 16)
        self._dc_prov_mag_val = int(wms_o.get("prov_magic_val", "0x50726f76"), 16)
        self._dc_army_id_off = int(wms_o.get("army_id_off", "0x10"), 16)
        self._dc_army_name_off = int(wms_o.get("army_custom_name_stdstr", "0x198"), 16)
        self._dc_army_ord_off = int(wms_o.get("army_ordinal", "0x1b8"), 16)
        self._coa_gamestate_rva = int(wms_g.get("g_GameState", "0x0"), 16) if wms_g.get("g_GameState") else 0
        self._coa_world_ptr_off = int(wms_o.get("gamestate_world_ptr", "0xa0"), 16)
        self._coa_mgr_off = int(wms_o.get("world_coa_mgr_off", "0x46e30"), 16)

    def read_process_bytes(self, addr: int, size: int) -> bytes | None:
        """Thread-safe raw memory read sharing PdxGuiMemoryProvider lock."""
        with self._lock:
            if self._closed:
                return None
            if not self._backend.ensure_attached():
                self._reset_bind_state_locked()
                return None
            return self._backend.read_bytes(addr, size)

    def get_validated_process_info(self) -> tuple[int, int, dict[str, Any]]:
        """Thread-safe (pid, validated_exe_base, schema) for shared world-state reading."""
        with self._lock:
            if self._closed:
                return 0, 0, self._schema
            if not self._backend.ensure_attached():
                self._reset_bind_state_locked()
                return 0, 0, self._schema
            status, _ = self._validate_and_bind()
            if status != ProviderStatus.READY:
                return 0, 0, self._schema
            return int(self._backend.pid), int(self._validated_base), self._schema

    def read_hovered_widget_id(self) -> int:
        """Thread-safe fast read of gui_mgr hovered widget pointer."""
        with self._lock:
            if self._closed or self._gui_mgr_ptr <= 0 or not self._validated_base:
                return 0
            raw = self._backend.read_bytes(self._gui_mgr_ptr + self._off_hovered_widget, 8)
            if not raw or len(raw) < 8:
                return 0
            ptr = struct.unpack("<Q", raw)[0]
            return ptr if 0x10000 <= ptr <= 0x7FFFFFFFFFFF else 0

    def is_widget_or_descendant(self, candidate_ptr: int, target_ptr: int, max_depth: int = 8) -> bool:
        """Return True if candidate_ptr equals target_ptr or descends from it via parent_ptr."""
        if candidate_ptr <= 0 or target_ptr <= 0:
            return False
        if candidate_ptr == target_ptr:
            return True
        with self._lock:
            if self._closed:
                return False
            cur = candidate_ptr
            seen: set[int] = set()
            for _ in range(max_depth):
                if cur < 0x10000 or cur > 0x7FFFFFFFFFFF or cur in seen:
                    return False
                seen.add(cur)
                raw = self._backend.read_bytes(cur + self._off_parent, 8)
                if not raw or len(raw) < 8:
                    return False
                parent = struct.unpack("<Q", raw)[0]
                if parent == target_ptr:
                    return True
                cur = parent
            return False

    def get_last_perf_stats(self) -> dict[str, float | int]:
        """Return timing and syscall breakdown from the most recent snapshot read."""
        with self._lock:
            return dict(self._last_perf_stats)

    def last_status(self) -> ProviderStatus:
        return self._last_status

    def last_hwnd(self) -> int:
        return self._last_hwnd

    def last_viewport(self) -> tuple[int, int]:
        return self._last_viewport

    def last_raw_containers(self) -> tuple[RawContainer, ...]:
        with self._lock:
            return self._last_raw_containers

    @staticmethod
    def _collect_host_metadata() -> dict[str, str]:
        """Collect static host machine metadata once for multi-PC diagnostics."""
        machine_name = ""
        try:
            machine_name = (socket.gethostname() or "").strip()
        except Exception:
            machine_name = ""
        if not machine_name:
            try:
                machine_name = (os.environ.get("COMPUTERNAME") or "").strip()
            except Exception:
                machine_name = ""

        os_version = ""
        try:
            os_version = (platform.platform() or "").strip()
        except Exception:
            os_version = ""

        cpu_arch = ""
        try:
            cpu_arch = (platform.machine() or "").strip()
        except Exception:
            cpu_arch = ""

        nvda_version = ""
        try:
            import versionInfo  # type: ignore[import-not-found]

            nvda_version = str(getattr(versionInfo, "version", "") or "").strip()
        except Exception:
            nvda_version = ""

        return {
            "machine_name": machine_name,
            "os_version": os_version,
            "cpu_arch": cpu_arch,
            "nvda_version": nvda_version,
        }

    @staticmethod
    def _extract_drive_letter(raw_path: str) -> str:
        """Return validated drive letter (e.g. 'C:') without exposing user paths or UNC shares."""
        cleaned = str(raw_path or "").strip()
        if not cleaned:
            return ""
        if cleaned.startswith("\\\\?\\"):
            cleaned = cleaned[4:]
        if cleaned.upper().startswith("UNC\\"):
            return ""
        drive, _ = os.path.splitdrive(cleaned)
        if drive and re.fullmatch(r"[A-Za-z]:", drive):
            return drive.upper()
        return ""

    def get_diagnostic_metadata(self) -> dict[str, Any]:
        """Return build, schema, host machine, and raw-container freshness metadata for diagnostics."""
        with self._lock:
            if self._host_meta_cache is None:
                self._host_meta_cache = self._collect_host_metadata()
            now_ms = int(time.monotonic() * 1000)
            age_ms = (
                max(0, now_ms - self._last_raw_containers_ts_ms)
                if self._last_raw_containers_ts_ms > 0
                else None
            )
            exe_path = str(getattr(self._backend, "exe_path", "") or "")
            meta: dict[str, Any] = {
                "game_version": str(self._schema.get("game_version") or ""),
                "schema_version": self._schema.get("schema_version"),
                "titus_rev": str(self._schema.get("titus_rev") or ""),
                "raw_containers_seq": self._last_raw_containers_seq,
                "raw_containers_age_ms": age_ms,
                "pid": int(getattr(self._backend, "pid", 0) or 0),
                "hwnd": self._last_hwnd,
                "viewport": [self._last_viewport[0], self._last_viewport[1]],
                "ck3_install_drive": self._extract_drive_letter(exe_path),
            }
            meta.update(self._host_meta_cache)
            return meta

    def _clear_snap_caches(self) -> None:
        self._snap_cache_active = False
        self._snap_dc_pools.clear()
        self._snap_dc_dh_cache.clear()
        self._snap_dc_char_id_cache.clear()
        self._char_age_cache.clear()
        self._char_age_cache_day = -1
        self._snap_dc_entity_cache.clear()
        self._snap_widget_cache.clear()
        self._snap_children_cache.clear()
        self._snap_str_cache.clear()
        self._snap_gfx_cls_cache.clear()
        self._snap_gfx_buf_cache.clear()
        self._snap_dh_lazy_tt_cache.clear()
        self._snap_subtree_tt_cache.clear()
        self._snap_subtree_coa_cache.clear()
        self._snap_dh_buf_cache.clear()
        self._snap_tt_cache.clear()
        self._snap_coa_desc_cache.clear()
        self._snap_coa_mgr_table = None

    def set_map_pins_enabled(self, enabled: bool) -> None:
        """Enable or suppress _collect_middle_layer_pins during default read_snapshot calls."""
        with self._lock:
            self._map_pins_enabled = bool(enabled)

    def _reset_bind_state_locked(self) -> None:
        self._validated_pid = 0
        self._validated_base = 0
        self._vtable_map.clear()
        self._gui_mgr_ptr = 0
        self._shortcut_cache_key = None
        self._shortcut_cache_table.clear()
        self._shortcut_entry_cache.clear()
        self._widget_size_cache.clear()
        self._dc_type_names = ()
        self._snap_dc_pools.clear()
        self._snap_dc_dh_cache.clear()
        self._snap_dc_char_id_cache.clear()
        self._char_age_cache.clear()
        self._char_age_cache_day = -1
        self._snap_dc_entity_cache.clear()
        self._gdo_key_cache.clear()
        self._clear_snap_caches()

    def _close_locked(self) -> None:
        self._closed = True
        self._reset_bind_state_locked()
        self._last_perf_stats.clear()
        self._backend.close()

    def close(self) -> None:
        lock = getattr(self, "_lock", None)
        if lock is not None:
            with lock:
                self._close_locked()
        else:
            self._close_locked()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def _read_u64(self, addr: int) -> int:
        raw = self._backend.read_bytes(addr, 8)
        return struct.unpack("<Q", raw)[0] if raw else 0

    def _read_std_str(self, buf: bytes, off: int) -> str | None:
        if not buf or off + 32 > len(buf):
            return None
        sz, cap = struct.unpack_from("<QQ", buf, off + 16)
        if cap < 15 or sz > cap or sz > 8192 or cap > 65536:
            return None
        if sz == 0:
            return ""
        if cap == 15:
            raw = buf[off : off + sz]
        else:
            ptr = struct.unpack_from("<Q", buf, off)[0]
            ck = (ptr, sz)
            if self._snap_cache_active and ck in self._snap_str_cache:
                return self._snap_str_cache[ck]
            raw = self._backend.read_bytes(ptr, sz)
            if raw is None:
                return None
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError:
            decoded = raw.decode("utf-8", errors="replace")
        if cap > 15 and self._snap_cache_active and len(self._snap_str_cache) < 16384:
            self._snap_str_cache[ck] = decoded
        return decoded

    def _read_local_rect(self, wb: bytes) -> tuple[float, float, float, float]:
        """Read (dx, dy, lw, lh) with fallback dimensions, clamping any NaN/Inf to 0.0."""
        if len(wb) < self._off_local_x + 16:
            return (0.0, 0.0, 0.0, 0.0)
        raw_dx, raw_dy, raw_lw, raw_lh = struct.unpack_from("<ffff", wb, self._off_local_x)
        dx = _finite_float(raw_dx, 0.0)
        dy = _finite_float(raw_dy, 0.0)
        lw = _finite_float(raw_lw, 0.0)
        lh = _finite_float(raw_lh, 0.0)
        if lw <= 0.0 or lh <= 0.0:
            if len(wb) >= self._off_fallback_w + 8:
                raw_fw, raw_fh = struct.unpack_from("<ff", wb, self._off_fallback_w)
                fw = _finite_float(raw_fw, 0.0)
                fh = _finite_float(raw_fh, 0.0)
                if lw <= 0.0 and fw > 0.0:
                    lw = fw
                if lh <= 0.0 and fh > 0.0:
                    lh = fh
        return (dx, dy, lw, lh)

    def _validate_and_bind(self) -> tuple[ProviderStatus, str]:
        pid = int(getattr(self._backend, "pid", 0) or 0)
        base = self._backend.exe_base
        if (
            self._validated_pid == pid
            and self._validated_base == base
            and self._gui_mgr_ptr > 0
            and self._vtable_map
        ):
            return ProviderStatus.READY, ""
        self._reset_bind_state_locked()

        # Read PE header from live process memory (first 4096 bytes)
        hdr = self._backend.read_bytes(base, 0x1000)
        if not hdr or hdr[:2] != b"MZ":
            return ProviderStatus.READ_ERROR, "Intestazione MZ non leggibile"
        e_lfanew = struct.unpack_from("<I", hdr, 0x3C)[0]
        if e_lfanew + 0x80 > len(hdr) or hdr[e_lfanew : e_lfanew + 4] != b"PE\x00\x00":
            return ProviderStatus.READ_ERROR, "Intestazione PE non valida"

        time_date_stamp = struct.unpack_from("<I", hdr, e_lfanew + 8)[0]
        size_of_image = struct.unpack_from("<I", hdr, e_lfanew + 4 + 20 + 56)[0]

        pe_meta = self._schema["pe_metadata"]
        exp_ts = int(pe_meta["time_date_stamp"], 16)
        exp_sz = int(pe_meta["size_of_image"], 16)
        if time_date_stamp != exp_ts or size_of_image != exp_sz:
            return (
                ProviderStatus.UNSUPPORTED_VERSION,
                f"Versione CK3 cambiata (TS={hex(time_date_stamp)} atteso {hex(exp_ts)}). Esegui extract_pdxgui_schema.py.",
            )

        exe_path = getattr(self._backend, "exe_path", "")
        if exe_path:
            titus_rev_file = Path(exe_path).resolve().parent.parent / "titus_rev.txt"
            if titus_rev_file.exists():
                rev = titus_rev_file.read_text(encoding="utf-8", errors="replace").strip()
                exp_rev = self._schema.get("titus_rev", "")
                if exp_rev and rev != exp_rev:
                    return (
                        ProviderStatus.UNSUPPORTED_VERSION,
                        f"Revisione titus_rev {rev} diversa da schema {exp_rev}.",
                    )

        vtable_map: dict[int, str] = {}
        for cname, rva_hex in self._schema["vtable_rvas"].items():
            vtable_map[base + int(rva_hex, 16)] = cname

        # Resolve and verify gui_mgr singleton via primary RVA; avoid heavy .data scans during bootstrap
        gui_mgr = 0
        primary_rva = self._schema.get("gui_mgr_rva")
        if primary_rva:
            ptr = self._read_u64(base + int(primary_rva, 16))
            if self._is_valid_gui_mgr(ptr, vtable_map):
                gui_mgr = ptr
            else:
                return (
                    ProviderStatus.INITIALIZING,
                    "Interfaccia CK3 in inizializzazione (g_GuiMgr non ancora pronto).",
                )

        if not gui_mgr:
            gui_mgr = self._scan_data_for_gui_mgr(base, pe_meta, vtable_map)

        if not gui_mgr:
            return ProviderStatus.UNSUPPORTED_VERSION, "Singleton CPdxGui non individuato in memoria."

        self._validated_pid = pid
        self._validated_base = base
        self._vtable_map = vtable_map
        self._gui_mgr_ptr = gui_mgr
        return ProviderStatus.READY, ""

    def _is_valid_gui_mgr(self, ptr: int, vtable_map: dict[int, str]) -> bool:
        if ptr < 0x10000 or ptr > 0x7FFFFFFFFFFF:
            return False
        mgr_buf = self._backend.read_bytes(ptr, 0x100)
        if not mgr_buf:
            return False
        layer_ptr = struct.unpack_from("<Q", mgr_buf, self._off_layer_root)[0]
        root_ptr = struct.unpack_from("<Q", mgr_buf, self._off_main_root)[0]
        tt_ptr = struct.unpack_from("<Q", mgr_buf, self._off_tooltip_root)[0]
        for wp, expected_name in ((layer_ptr, "_layer_"), (root_ptr, "_root_"), (tt_ptr, "_tooltip_root_")):
            wb = self._backend.read_bytes(wp, 0x200)
            if not wb:
                return False
            vt = struct.unpack_from("<Q", wb, 0)[0]
            if vt not in vtable_map:
                return False
            if self._read_std_str(wb, self._off_name) != expected_name:
                return False
        return True

    def _scan_data_for_gui_mgr(self, base: int, pe_meta: dict[str, Any], vtable_map: dict[int, str]) -> int:
        data_rva = int(pe_meta.get("data_section_rva", "0x0"), 16)
        data_sz = int(pe_meta.get("data_section_vsize", "0x0"), 16)
        if not data_rva or not data_sz or data_sz > 32 * 1024 * 1024:
            return 0
        raw = self._backend.read_bytes(base + data_rva, data_sz)
        if not raw:
            return 0
        seen: set[int] = set()
        for off in range(0, len(raw) - 8, 8):
            ptr = struct.unpack_from("<Q", raw, off)[0]
            if 0x10000 <= ptr <= 0x7FFFFFFFFFFF and (ptr & 0x7) == 0 and ptr not in seen:
                seen.add(ptr)
                if self._is_valid_gui_mgr(ptr, vtable_map):
                    return ptr
        return 0

    def _get_children(self, wb: bytes) -> list[int]:
        cptr = struct.unpack_from("<Q", wb, self._off_children_ptr)[0]
        csz = struct.unpack_from("<I", wb, self._off_children_cnt)[0]
        ccap = struct.unpack_from("<I", wb, self._off_children_cap)[0]
        if csz == 0 or csz > ccap or ccap > 16384 or cptr < 0x10000:
            return []
        if csz > 8192:
            _LOG.warning("CPdxGuiWidget children count %d clamped/dropped above 8192 limit", csz)
            return []
        ck = (cptr, csz)
        if self._snap_cache_active and ck in self._snap_children_cache:
            return list(self._snap_children_cache[ck])
        arr = self._backend.read_bytes(cptr, csz * 8)
        if not arr:
            return []
        children = tuple(struct.unpack_from("<Q", arr, i * 8)[0] for i in range(csz))
        if self._snap_cache_active and len(self._snap_children_cache) < 16384:
            self._snap_children_cache[ck] = children
        return list(children)

    def _resolve_rtti_class(self, vt: int) -> str:
        cached = self._vtable_map.get(vt)
        if cached is not None:
            return cached
        base = self._validated_base
        if not base or vt < base or vt > base + 0x08000000:
            self._vtable_map[vt] = ""
            return ""
        col_raw = self._backend.read_bytes(vt - 8, 8)
        if not col_raw:
            self._vtable_map[vt] = ""
            return ""
        col_ptr = struct.unpack("<Q", col_raw)[0]
        if col_ptr < 0x10000 or col_ptr > 0x7FFFFFFFFFFF:
            self._vtable_map[vt] = ""
            return ""
        col_hdr = self._backend.read_bytes(col_ptr, 24)
        if not col_hdr or struct.unpack_from("<I", col_hdr, 0)[0] != 1:
            self._vtable_map[vt] = ""
            return ""
        td_rva = struct.unpack_from("<I", col_hdr, 12)[0]
        td_raw = self._backend.read_bytes(base + td_rva + 16, 96) or self._backend.read_bytes(base + td_rva + 16, 48)
        if not td_raw or not td_raw.startswith(b".?AV"):
            self._vtable_map[vt] = ""
            return ""
        end = td_raw.find(b"@@\x00")
        cname = td_raw[4:end].decode("ascii", errors="ignore") if end > 4 else ""
        self._vtable_map[vt] = cname
        return cname

    _WIDGET_READ_SIZES: dict[str, int] = {
        "CPdxGuiCheckButton": 0x920,
        "CPdxGuiPushButton": 0x900,
        "CPdxGuiButtonBase": 0x900,
        "CGuiPortraitButton": 0x900,
        "CPdxGuiButtonGroup": 0x900,
        "CPdxGuiEditbox": 0x610,
        "CPdxGuiDropdown": 0x4D0,
        "CPdxGuiTextbox": 0x480,
        "CPdxGuiTextWidget": 0x480,
        "CPdxGuiScrollBar": 0x480,
        "CPdxGuiScrollArea": 0x410,
        "CPdxGuiProgressBar": 0x480,
    }

    def _read_widget(self, wptr: int, max_size: int = 0x200) -> tuple[bytes | None, str]:
        if wptr < 0x10000 or wptr > 0x7FFFFFFFFFFF:
            return None, ""
        if self._snap_cache_active and max_size <= 0x200 and wptr in self._snap_widget_cache:
            return self._snap_widget_cache[wptr]
        cached_sz = self._widget_size_cache.get(wptr, 0)
        wb: bytes | None = None
        if cached_sz > max_size:
            wb = self._backend.read_bytes(wptr, cached_sz)
            if not wb:
                self._widget_size_cache.pop(wptr, None)
        if not wb:
            wb = self._backend.read_bytes(wptr, max_size)
        if not wb:
            return None, ""
        vt = struct.unpack_from("<Q", wb, 0)[0]
        cls = self._resolve_rtti_class(vt)
        if not cls:
            return None, ""
        if len(wb) > self._off_flags and (wb[self._off_flags] & self._mask_hidden) != 0:
            res_hidden = (wb, cls)
            if self._snap_cache_active and max_size <= 0x200 and len(self._snap_widget_cache) < 16384:
                self._snap_widget_cache[wptr] = res_hidden
            return res_hidden
        target_size = self._WIDGET_READ_SIZES.get(cls, 0)
        if target_size == 0 and cls.startswith("CPdxGui") and max_size < 0x360:
            target_size = 0x360
        if target_size > len(wb):
            attempts = [target_size]
            if target_size > 0x480:
                attempts.append(0x480)
            if target_size > 0x360:
                attempts.append(0x360)
            for sz in attempts:
                if sz <= len(wb):
                    break
                wb_ext = self._backend.read_bytes(wptr, sz)
                if wb_ext:
                    wb = wb_ext
                    break
        if len(wb) > max_size:
            if len(self._widget_size_cache) >= 8192:
                self._widget_size_cache.clear()
            self._widget_size_cache[wptr] = len(wb)
        res = (wb, cls)
        if self._snap_cache_active and max_size <= 0x200 and len(self._snap_widget_cache) < 16384:
            self._snap_widget_cache[wptr] = res
        return res

    def _collect_textbox_labels(
        self,
        wptr: int,
        absorbed_ptrs: set[int],
        *,
        stop_at_nested_buttons: bool,
        depth: int = 0,
        visited: set[int] | None = None,
        tab_marker_out: list[bool] | None = None,
        in_skills_grid: bool = False,
        skills_out: list[str] | None = None,
    ) -> list[str]:
        if depth > 14:
            return []
        if visited is None:
            visited = set()
        if wptr in visited:
            return []
        visited.add(wptr)

        wb, cls = self._read_widget(wptr)
        if not wb:
            return []
        if (wb[self._off_flags] & self._mask_hidden) != 0:
            return []

        ch_name = self._read_std_str(wb, self._off_name) or ""
        if tab_marker_out is not None and ch_name in ("tab_name", "tab_icon", "tab_icon_texture"):
            tab_marker_out.append(True)
        now_skills = in_skills_grid or ch_name == "skills_grid"

        nested_bypass = ((wb[self._off_flags] & self._mask_transparent) != 0) or ch_name in (
            "tab_icon",
            "tab_icon_texture",
            "tab_icon_frame_texture",
            "can_be_created",
            "not_possible",
        )
        if stop_at_nested_buttons and depth > 0 and not nested_bypass and (
            "Button" in cls or cls in ("CPdxGuiEditbox", "CPdxGuiDropdown")
        ):
            return []

        texts: list[str] = []
        if cls in ("CPdxGuiTextbox", "CPdxGuiTextWidget"):
            raw_t = self._read_std_str(wb, self._off_text) or ""
            cleaned = clean_jomini_text(raw_t)
            absorbed_ptrs.add(wptr)
            if cleaned:
                if now_skills and skills_out is not None:
                    skills_out.append(cleaned)
                else:
                    texts.append(cleaned)

        for ch in self._get_children(wb):
            texts.extend(
                self._collect_textbox_labels(
                    ch,
                    absorbed_ptrs,
                    stop_at_nested_buttons=stop_at_nested_buttons,
                    depth=depth + 1,
                    visited=visited,
                    tab_marker_out=tab_marker_out,
                    in_skills_grid=now_skills,
                    skills_out=skills_out,
                )
            )
        return texts

    def _read_gfx_info(self, wb: bytes) -> tuple[bytes | None, str]:
        """Read graphics sub-object at [widget + 0xC8] and resolve its RTTI class."""
        if len(wb) < self._off_gfx + 8:
            return None, ""
        gfx_ptr = struct.unpack_from("<Q", wb, self._off_gfx)[0]
        if gfx_ptr < 0x10000 or gfx_ptr > 0x7FFFFFFFFFFF:
            return None, ""
        if self._snap_cache_active and gfx_ptr in self._snap_gfx_buf_cache:
            return self._snap_gfx_buf_cache[gfx_ptr]
        gb = self._backend.read_bytes(gfx_ptr, 0x280) or self._backend.read_bytes(gfx_ptr, 0x124)
        if not gb or len(gb) < 8:
            if self._snap_cache_active and len(self._snap_gfx_buf_cache) < 8192:
                self._snap_gfx_buf_cache[gfx_ptr] = (None, "")
            return None, ""
        vt = struct.unpack_from("<Q", gb, 0)[0]
        cls = self._resolve_rtti_class(vt)
        res = (gb, cls)
        if self._snap_cache_active and len(self._snap_gfx_buf_cache) < 8192:
            self._snap_gfx_buf_cache[gfx_ptr] = res
            if len(self._snap_gfx_cls_cache) < 8192:
                self._snap_gfx_cls_cache[gfx_ptr] = cls
        return res

    def _read_gfx_class(self, wb: bytes) -> str:
        """Fast 8-byte RTTI class read at [widget + 0xC8] when full buffer fields are unused."""
        if len(wb) < self._off_gfx + 8:
            return ""
        gfx_ptr = struct.unpack_from("<Q", wb, self._off_gfx)[0]
        if gfx_ptr < 0x10000 or gfx_ptr > 0x7FFFFFFFFFFF:
            return ""
        if self._snap_cache_active:
            if gfx_ptr in self._snap_gfx_cls_cache:
                return self._snap_gfx_cls_cache[gfx_ptr]
            if gfx_ptr in self._snap_gfx_buf_cache:
                return self._snap_gfx_buf_cache[gfx_ptr][1]
        raw = self._backend.read_bytes(gfx_ptr, 8)
        cls = self._resolve_rtti_class(struct.unpack("<Q", raw)[0]) if raw and len(raw) >= 8 else ""
        if self._snap_cache_active and len(self._snap_gfx_cls_cache) < 8192:
            self._snap_gfx_cls_cache[gfx_ptr] = cls
        return cls

    def _read_button_selected(
        self,
        wb: bytes,
        cur_path: str,
        *,
        name: str = "",
        cls: str = "",
        is_transparent: bool = False,
        has_active_halo: bool = False,
        in_button: bool = False,
        gfx_cls: str = "",
        gb: bytes | None = None,
    ) -> bool:
        if has_active_halo:
            return True
        low_p = cur_path.lower()
        if is_transparent and not in_button:
            if (
                name in _TRANSPARENT_ACTIVE_NAMES
                or (
                    name != "collapse_future_buildings"
                    and "/collapse_future_buildings/" not in low_p
                    and any(frag in low_p for frag in _TRANSPARENT_ACTIVE_PATH_FRAGS)
                )
                or ("/market_balances_tutorial_uses_this/" in low_p and "/cpdxguiflowcontainer/" not in low_p)
                or "/vbox_same_category_goods/" in low_p
                or "/window_trade_good/" in low_p
                or (
                    "/character_interaction_menu_window/" in low_p
                    and "/interaction_widget/" not in low_p
                    and "/interaction_widget[" not in low_p
                    and not name
                )
            ):
                return True
        if cls == "CPdxGuiCheckButton" and len(wb) >= self._off_checkbutton_checked + 1 and wb[self._off_checkbutton_checked] != 0:
            return True
        if gb is None and not gfx_cls:
            gb, gfx_cls = self._read_gfx_info(wb)
        if gfx_cls == "CPdxGuiGfxTypeUpDownFramedPushButton" and gb is not None and len(gb) >= self._off_updown_down + 1:
            return bool(gb[self._off_updown_down] != 0)
        if gfx_cls == "CPdxGuiGfxTypeTogglePushButton" and gb is not None and len(gb) >= self._off_toggle_down + 1:
            return bool(gb[self._off_toggle_down] != 0)
        if not gb or len(gb) < self._off_gfx_frame + 4:
            return False
        gframe = struct.unpack_from("<I", gb, self._off_gfx_frame)[0]
        if gframe == 4 or (cls == "CPdxGuiCheckButton" and gframe == 2):
            return True
        if cls == "CPdxGuiPushButton" and name.lower() == "button_checkbox" and gframe == 2 and not (in_button and is_transparent):
            return True
        if gframe == 2 and (
            "map_mode_" in low_p or "/activity_planner/" in low_p or "/decision_view_widget" in low_p
            or ("/character_interaction_menu_window/" in low_p and "/interaction_widget/" not in low_p and "/interaction_widget[" not in low_p)
        ):
            return True
        return False

    def _inspect_button_group_checkbox(self, wptr: int, depth: int = 0, visited: set[int] | None = None) -> tuple[bool, bool, bool]:
        """Detect button_checkbox or button_radio child inside button_checkbox_label / button_radio_label."""
        if depth > 5:
            return (False, False, False)
        visited = set() if visited is None else visited
        if wptr in visited:
            return (False, False, False)
        visited.add(wptr)
        wb, cls = self._read_widget(wptr)
        if not wb or len(wb) <= self._off_flags:
            return (False, False, False)
        flags_b = wb[self._off_flags]
        if (flags_b & self._mask_hidden) != 0:
            return (False, False, False)
        if depth > 0:
            if cls == "CPdxGuiCheckButton":
                return (True, self._read_button_selected(wb, "", cls=cls), False)
            if cls == "CPdxGuiPushButton":
                cname = (self._read_std_str(wb, self._off_name) or "").strip()
                ch_trans = bool(flags_b & self._mask_transparent)
                if cname.lower() == "button_checkbox" and not ch_trans:
                    return (True, self._read_button_selected(wb, "", name=cname, cls=cls, is_transparent=False, in_button=True), True)
        for ch in self._get_children(wb):
            has_cb, checked, is_rad = self._inspect_button_group_checkbox(ch, depth + 1, visited)
            if has_cb:
                return (True, checked, is_rad)
        return (False, False, False)

    def _has_selected_child_sex_button(self, wptr: int, depth: int = 0, in_sex_ctx: bool = False) -> bool:
        """Detect down state on transparent male/female sex wrapper and button_male/button_female children."""
        if depth > 2:
            return False
        wb, _ = self._read_widget(wptr)
        if not wb:
            return False
        for ch in self._get_children(wb):
            cwb, ccls = self._read_widget(ch)
            if not cwb or (cwb[self._off_flags] & self._mask_hidden) != 0:
                continue
            cname = (self._read_std_str(cwb, self._off_name) or "").lower()
            child_sex_ctx = in_sex_ctx or cname in ("male", "female", "button_male", "button_female")
            if child_sex_ctx and ccls in ("CPdxGuiPushButton", "CPdxGuiButtonBase"):
                gb, gcls = self._read_gfx_info(cwb)
                if self._read_button_selected(cwb, "", name=cname, cls=ccls, gfx_cls=gcls, gb=gb):
                    return True
            if self._has_selected_child_sex_button(ch, depth + 1, child_sex_ctx):
                return True
        return False

    def _has_visible_active_halo(self, children: list[int], cur_path: str) -> bool:
        low_p = cur_path.lower()
        if not (2 <= len(children) <= 4):
            return False
        if "/council_position_tasks/" not in low_p and "/task_items/" not in low_p:
            return False
        ch0_wb, ch0_cls = self._read_widget(children[0])
        if not ch0_wb or ch0_cls != "CPdxGuiIcon":
            return False
        if (ch0_wb[self._off_flags] & self._mask_hidden) != 0:
            return False
        ch0_name = self._read_std_str(ch0_wb, self._off_name) or ""
        if ch0_name:
            return False
        _, _, ch0_lw, _ = self._read_local_rect(ch0_wb)
        return ch0_lw >= 44.0

    def _subtree_has_tooltip(self, wptr: int, max_depth: int = 4) -> bool:
        """Check whether any visible descendant owns a native tooltip source."""
        cache_active = bool(getattr(self, "_snap_cache_active", False))
        tt_cache = getattr(self, "_snap_subtree_tt_cache", None) if cache_active else None
        if tt_cache is not None and wptr in tt_cache:
            return tt_cache[wptr]
        stack: list[tuple[int, int]] = [(wptr, 0)]
        visited: set[int] = set()
        while stack:
            cur, depth = stack.pop()
            if cur in visited or cur < 0x10000 or cur > 0x7FFFFFFFFFFF:
                continue
            visited.add(cur)
            wb, _cls = self._read_widget(cur)
            if not wb:
                continue
            if depth > 0:
                if (wb[self._off_flags] & self._mask_hidden) != 0:
                    continue
                _tip, child_has_tt = extract_tooltip_metadata(
                    wb,
                    True,
                    True,
                    self._backend.read_bytes,
                    self._read_std_str,
                    self._tooltip_offsets,
                    need_text=False,
                    dh_lazy_cache=self._snap_dh_lazy_tt_cache if cache_active else None,
                    dh_buf_cache=self._snap_dh_buf_cache if cache_active else None,
                )
                if child_has_tt:
                    if tt_cache is not None and len(tt_cache) < 4096:
                        tt_cache[wptr] = True
                    return True
            if depth < max_depth:
                for ch in self._get_children(wb):
                    if ch not in visited:
                        stack.append((ch, depth + 1))
        if tt_cache is not None and len(tt_cache) < 4096:
            tt_cache[wptr] = False
        return False

    def _collect_event_option_badges(self, wptr: int, button_name: str, low_p: str) -> str:
        """Summarize visible event option badge icons inside event_option_button without emitting child nodes."""
        is_opt_btn = (
            button_name == "event_option_button"
            or "/option_grid/" in low_p
            or "/scheme_event_options/" in low_p
        )
        if not is_opt_btn:
            return ""
        badge_map = {
            "special_option": "Opzione speciale",
            "dangerous_option": "Opzione rischiosa",
            "timeout_icon": "Scelta a tempo",
            "trait_icon": "Disponibile per tratto",
            "skill_icon": "Disponibile per abilità",
            "dread_icon": "Disponibile per terrore",
            "activity_intent_icon": "Disponibile per intento attività",
            "prestige_icon": "Disponibile per prestigio",
            "piety_icon": "Disponibile per pietà",
            "faith_icon": "Disponibile per fede",
            "gain": "Guadagno",
            "loss": "Perdita",
            "death": "Rischio morte",
            "scheme": "Effetto complotto",
            "scheme_success_icon": "Effetto successo complotto",
            "scheme_phase_duration_icon": "Effetto durata complotto",
        }
        direct_ok = {"special_option", "dangerous_option", "timeout_icon"}
        badges: list[str] = []
        seen_badges: set[str] = set()
        queue: list[tuple[int, int, str]] = [(wptr, 0, "")]
        visited: set[int] = set()
        visible_processed = 0
        while queue and visible_processed < 64 and len(visited) < 512:
            cur, d, ctx = queue.pop(0)
            if cur in visited or cur < 0x10000 or cur > 0x7FFFFFFFFFFF:
                continue
            visited.add(cur)
            wb, _cls = self._read_widget(cur)
            if not wb:
                continue
            if d > 0 and (wb[self._off_flags] & self._mask_hidden) != 0:
                continue
            visible_processed += 1
            cname = (self._read_std_str(wb, self._off_name) or "").strip()
            next_ctx = ctx
            if cname == "effects_grid":
                next_ctx = "effects"
            elif cname == "reason_icons":
                next_ctx = "reasons"
            if d > 0 and cname:
                lbl = ""
                if cname in badge_map:
                    if button_name == "event_option_button" or cname in direct_ok or d >= 2 or ctx != "":
                        lbl = "Effetto tratto" if (cname == "trait_icon" and ctx == "effects") else badge_map[cname]
                elif cname.startswith("purpose_") and cname.endswith("_icon"):
                    if button_name == "event_option_button" or d >= 2 or ctx != "":
                        lbl = "Disponibile per scopo accampamento"
                if lbl and lbl not in seen_badges:
                    seen_badges.add(lbl)
                    badges.append(lbl)
            if d < 5:
                for ch in self._get_children(wb):
                    if ch not in visited:
                        queue.append((ch, d + 1, next_ctx))
        return ", ".join(badges)

    @staticmethod
    def _make_scroll_anchor(
        cl: float, ct: float, cr: float, cb: float, vp_w: float, vp_h: float
    ) -> ScreenPoint:
        if not (math.isfinite(cl) and math.isfinite(ct) and math.isfinite(cr) and math.isfinite(cb)):
            return ScreenPoint(0.0, 0.0)
        if vp_w > 0.0 and vp_h > 0.0:
            vx0 = max(cl, 0.0)
            vy0 = max(ct, 0.0)
            vx1 = min(cr, vp_w)
            vy1 = min(cb, vp_h)
            if vx1 > vx0 and vy1 > vy0:
                return ScreenPoint((vx0 + vx1) * 0.5, (vy0 + vy1) * 0.5)
        return ScreenPoint((cl + cr) * 0.5, (ct + cb) * 0.5)

    def _build_scroll_area_state(
        self,
        cl: float,
        ct: float,
        cr: float,
        cb: float,
        metrics: tuple[bool, float, float, float, float, bool, float, float, float, float],
        parent_sa: ScrollAreaState | None,
        vp_w: float,
        vp_h: float,
    ) -> ScrollAreaState:
        if parent_sa is not None:
            cl = max(cl, parent_sa.clip_left)
            ct = max(ct, parent_sa.clip_top)
            cr = min(cr, parent_sa.clip_right)
            cb = min(cb, parent_sa.clip_bottom)
        has_v, vv, vmin, vmax, vwheel, has_h, hv, hmin, hmax, hwheel = metrics
        anchor = self._make_scroll_anchor(cl, ct, cr, cb, vp_w, vp_h)
        return ScrollAreaState(
            clip_left=cl,
            clip_top=ct,
            clip_right=cr,
            clip_bottom=cb,
            anchor_point=anchor,
            v_value=vv,
            v_min=vmin,
            v_max=vmax,
            v_wheelstep=vwheel,
            has_v_scroll=has_v,
            h_value=hv,
            h_min=hmin,
            h_max=hmax,
            h_wheelstep=hwheel,
            has_h_scroll=has_h,
        )

    def _read_scrollbar_metrics(self, sb_ptr: int) -> tuple[bool, float, float, float, float]:
        """Read (visible_active, value, min, max, wheelstep) from a CPdxGuiScrollBar pointer."""
        if not (0x10000 <= sb_ptr <= 0x7FFFFFFFFFFF):
            return (False, 0.0, 0.0, 0.0, 0.0)
        sb_wb, _ = self._read_widget(sb_ptr)
        if sb_wb and len(sb_wb) > self._off_flags and (sb_wb[self._off_flags] & self._mask_hidden) != 0:
            return (False, 0.0, 0.0, 0.0, 0.0)
        if not sb_wb or len(sb_wb) < self._off_scrollbar_val + 24:
            sb_wb = self._backend.read_bytes(sb_ptr, self._off_scrollbar_val + 24)
        if not sb_wb or len(sb_wb) < self._off_scrollbar_val + 24:
            return (False, 0.0, 0.0, 0.0, 0.0)
        if (sb_wb[self._off_flags] & self._mask_hidden) != 0:
            return (False, 0.0, 0.0, 0.0, 0.0)
        cval, cmin, cmax, _step, _pstep, cwheel = struct.unpack_from("<ffffff", sb_wb, self._off_scrollbar_val)
        if not (
            math.isfinite(cval)
            and math.isfinite(cmin)
            and math.isfinite(cmax)
            and math.isfinite(cwheel)
            and cmax > cmin
            and (cmax - cmin) < 1e7
            and (cmin - 2.0) <= cval <= (cmax + 2.0)
        ):
            return (False, 0.0, 0.0, 0.0, 0.0)
        return (True, float(cval), float(cmin), float(cmax), float(cwheel))

    @staticmethod
    def _unique_character_id(candidates: list[int] | None) -> int:
        if not candidates or len(set(candidates)) != 1:
            return 0
        return candidates[0] if 0 < candidates[0] < 0xFFFFFFFF else 0

    def _widget_character_id(self, wb: bytes) -> int | None:
        """None means no Character binding. Zero marks an invalid or conflicting binding."""
        if not self._dc_available or len(wb) < self._off_data_handler + 8:
            return None
        dh = struct.unpack_from("<Q", wb, self._off_data_handler)[0]
        if not 0x10000 <= dh <= 0x7FFFFFFFFFFF:
            return None
        if self._snap_cache_active and dh in self._snap_dc_char_id_cache:
            return self._snap_dc_char_id_cache[dh]
        types = self._ensure_dc_type_names()
        if not types:
            return None
        bindings = extract_widget_datacontext(
            wb, self._backend.read_bytes, types, self._dc_offsets,
            dh_buf_cache=self._snap_dh_buf_cache if self._snap_cache_active else None,
            include_invalid=True,
        )
        candidates = []
        result: int | None = None
        for type_name, raw_ptr, handle in bindings:
            if type_name != "Character":
                continue
            if not self._dc_char_mag_val:
                result = 0
                break
            if raw_ptr:
                if not 0x10000 <= raw_ptr <= 0x7FFFFFFFFFFF - self._dc_char_id_off - 4:
                    result = 0
                    break
                data = self._backend.read_bytes(raw_ptr + self._dc_char_id_off, 4)
                if not data or len(data) != 4:
                    result = 0
                    break
                raw_id = struct.unpack("<I", data)[0]
                if handle and handle != raw_id:
                    result = 0
                    break
                handle = raw_id
            if not 0 < handle < 0xFFFFFFFF:
                result = 0
                break
            obj = self._resolve_dc_pool_obj(
                self._dc_char_pool_rva, handle, self._dc_char_id_off,
                self._dc_char_mag_off, self._dc_char_mag_val,
            )
            if not obj or (raw_ptr and raw_ptr != obj):
                result = 0
                break
            candidates.append(handle)
        if result is None and candidates:
            result = self._unique_character_id(candidates)
        if self._snap_cache_active and len(self._snap_dc_char_id_cache) < 4096:
            self._snap_dc_char_id_cache[dh] = result
        return result

    def _walk_container_nodes(
        self,
        wptr: int,
        scale: float,
        acc_x: float,
        acc_y: float,
        path: str,
        out_nodes: list[RawNode],
        out_shortcuts: list[str],
        absorbed_ptrs: set[int],
        visited: set[int],
        *,
        suppress_buttons: bool = False,
        in_scroll: bool = False,
        in_button: bool = False,
        has_active_halo: bool = False,
        in_open_dropdown: bool = False,
        attached_anchors: dict[str, tuple[float, float]] | None = None,
        ancestor_has_tooltip: bool = False,
        shortcut_table: dict[int, str] | None = None,
        focused_ptr: int = 0,
        editbox_focus_out: list[bool] | None = None,
        scroll_area: ScrollAreaState | None = None,
        pending_vp_ptr: int = 0,
        pending_sa_metrics: tuple[bool, float, float, float, float, bool, float, float, float, float] | None = None,
        vp_w: float = 0.0,
        vp_h: float = 0.0,
        subject_char_out: list[int] | None = None,
        inherited_char_id: int = 0,
        fallback_subject_ids: list[int] | None = None,
        window_rect_out: list[tuple[float, float, float, float]] | None = None,
        depth: int = 0,
        sibling_index: int | None = None,
        index_named_sibling: bool = False,
        force_selected: bool = False,
        parent_wb: bytes | None = None,
    ) -> None:
        if depth > 24 or wptr in visited:
            return
        visited.add(wptr)

        wb, cls = self._read_widget(wptr)
        if not wb:
            return
        flags_b = wb[self._off_flags]
        if (flags_b & self._mask_hidden) != 0:
            return

        name = self._read_std_str(wb, self._off_name) or ""
        dx, dy, lw, lh = self._read_local_rect(wb)
        nx = _finite_float(acc_x + dx, 0.0)
        ny = _finite_float(acc_y + dy, 0.0)
        px_w = _finite_float(lw * scale, 0.0)
        px_h = _finite_float(lh * scale, 0.0)
        cx = _finite_float((nx + lw * 0.5) * scale, 0.0)
        cy = _finite_float((ny + lh * 0.5) * scale, 0.0)
        center = ScreenPoint(cx, cy)
        enabled = (flags_b & self._mask_disabled) == 0
        is_transparent = (flags_b & self._mask_transparent) != 0
        has_hitbox = lw > 1.0 and lh > 1.0
        seg = name or cls
        if sibling_index is not None and (not name or index_named_sibling):
            cur_path = f"{path}/{seg}[{sibling_index}]"
        else:
            cur_path = f"{path}/{seg}"
        character_id = 0
        effective_char_id = inherited_char_id
        if subject_char_out is not None:
            main = "tutorial_highlight_main_character_button"
            own_id = self._widget_character_id(wb)
            if depth == 0:
                if own_id is not None:
                    subject_char_out.append(own_id)
                    effective_char_id = own_id
            else:
                if own_id is not None:
                    effective_char_id = own_id
                if fallback_subject_ids is not None and name == main and own_id is not None:
                    fallback_subject_ids.append(own_id)
            if cls == "CGuiPortraitButton":
                character_id = effective_char_id if effective_char_id > 0 else 0
        now_in_scroll = in_scroll or cls in (
            "CPdxGuiScrollArea",
            "CPdxGuiFixedGridBox",
            "CPdxGuiDynamicGridBox",
        )

        if (
            window_rect_out is not None
            and not is_transparent
            and depth <= 4
            and lw >= 120.0
            and lh >= 80.0
        ):
            cand_rect = (nx * scale, ny * scale, (nx + lw) * scale, (ny + lh) * scale)
            if not window_rect_out:
                window_rect_out.append(cand_rect)
            else:
                cur_l, cur_t, cur_r, cur_b = window_rect_out[0]
                if (px_w * px_h) > max(0.0, cur_r - cur_l) * max(0.0, cur_b - cur_t):
                    window_rect_out[0] = cand_rect

        active_sa = scroll_area
        if pending_vp_ptr and wptr == pending_vp_ptr and pending_sa_metrics is not None and has_hitbox:
            active_sa = self._build_scroll_area_state(
                nx * scale,
                ny * scale,
                (nx + lw) * scale,
                (ny + lh) * scale,
                pending_sa_metrics,
                scroll_area,
                vp_w,
                vp_h,
            )

        def _emit(node: RawNode) -> None:
            if active_sa is not None and node.scroll_area is None:
                out_nodes.append(replace(node, scroll_area=active_sa))
            else:
                out_nodes.append(node)

        if name.endswith("_shortcut") and not has_hitbox:
            out_shortcuts.append(name)
            return

        strict_tt = isinstance(self._backend, Win32MemoryBackend) or bool(
            getattr(self._backend, "strict_tooltip_presence", False)
        )
        is_county_stat_card = (
            cls == "CPdxGuiWidget"
            and "/holding_view/" in cur_path.lower()
            and "/county_stats/" in cur_path.lower()
        )
        need_tt_text = (cls not in _PURE_LAYOUT_CLASSES) or (cls == "CPdxGuiWidget" and not in_button and has_hitbox)
        if wptr in absorbed_ptrs and (ancestor_has_tooltip or not self._get_children(wb)) and not is_county_stat_card:
            static_tip, own_has_tt = "", False
        else:
            static_tip, own_has_tt = extract_tooltip_metadata(
                wb,
                enabled,
                strict_tt,
                self._backend.read_bytes,
                self._read_std_str,
                self._tooltip_offsets,
                need_text=need_tt_text,
                dh_lazy_cache=self._snap_dh_lazy_tt_cache if self._snap_cache_active else None,
                dh_buf_cache=self._snap_dh_buf_cache if self._snap_cache_active else None,
                tt_cache=self._snap_tt_cache if self._snap_cache_active else None,
            )
        eff_has_tt = own_has_tt or ancestor_has_tooltip

        sc_table = shortcut_table if shortcut_table is not None else {}
        raw_sc_name, sc_hint = extract_widget_shortcut(
            wb,
            self._read_std_str,
            sc_table,
            name_off=self._off_shortcut_name,
            id_off=self._off_shortcut_id,
        )
        if raw_sc_name and not in_button:
            sc_readable = resolve_fallback_label(raw_sc_name) or raw_sc_name.replace("_", " ").strip()
            if sc_hint and sc_readable:
                out_shortcuts.append(f"{sc_readable}: {sc_hint}")
            elif sc_hint:
                out_shortcuts.append(sc_hint)
            else:
                out_shortcuts.append(raw_sc_name)

        child_suppress_buttons = suppress_buttons
        child_in_button = in_button
        child_open_dropdown = in_open_dropdown
        extra_dropdown_popup = 0
        dd_list_ptrs: set[int] = set()
        dd_open: bool | None = None
        dd_sel: int | None = None

        gb: bytes | None = None
        gfx_cls = ""
        effective_cls = cls
        low_p_btn = cur_path.lower()
        ignored_subbutton = (
            name in ("tab_icon", "tab_icon_texture", "tab_icon_frame_texture", "not_possible", "can_be_created")
            or (in_button and name == "rite_icon")
            or (in_button and "/appearance_customizer_view/" in low_p_btn and name in ("male", "female"))
            or "/vertical_scrollbar/" in low_p_btn
            or "/horizontal_scrollbar/" in low_p_btn
            or "/setting_value_scrollbar/" in low_p_btn
        )
        if (
            cls in ("CPdxGuiPushButton", "CPdxGuiButtonBase")
            and not suppress_buttons
            and not is_transparent
            and has_hitbox
            and not ignored_subbutton
        ):
            gb, gfx_cls = self._read_gfx_info(wb)
            if gfx_cls == "CGuiGfxTypeCoatOfArmsButton":
                effective_cls = "CGuiGfxTypeCoatOfArmsButton"

        if effective_cls in ("CGuiPortraitButton", "CGuiGfxTypeCoatOfArmsButton") and not suppress_buttons:
            if not is_transparent and has_hitbox:
                lbls = self._collect_textbox_labels(wptr, absorbed_ptrs, stop_at_nested_buttons=True)
                label = ", ".join(dict.fromkeys(lbls))
                if not label:
                    label = self._resolve_datacontext_label(wb)
                portrait_pt = center
                if effective_cls == "CGuiPortraitButton" and (nx < 0.0 or ny < 0.0) and (nx + lw) > 0.0 and (ny + lh) > 0.0:
                    vis_x0 = max(0.0, nx)
                    vis_y0 = max(0.0, ny)
                    portrait_pt = ScreenPoint(
                        _finite_float(((vis_x0 + (nx + lw)) * 0.5) * scale, cx),
                        _finite_float(((vis_y0 + (ny + lh)) * 0.5) * scale, cy),
                    )
                coa_btn_tip = static_tip
                coa_btn_tt = eff_has_tt or self._subtree_has_tooltip(wptr)
                if effective_cls == "CGuiGfxTypeCoatOfArmsButton":
                    coa_desc = self._resolve_coa_heraldic_description(wb)
                    if coa_desc:
                        coa_btn_tip = f"{coa_btn_tip}. {coa_desc}" if (coa_btn_tip and coa_desc not in coa_btn_tip) else (coa_btn_tip or coa_desc)
                        coa_btn_tt = True
                _emit(
                    RawNode(
                        widget_id=wptr,
                        name=name,
                        class_name=effective_cls,
                        kind=WidgetKind.PORTRAIT,
                        character_id=character_id,
                        label=label,
                        enabled=enabled,
                        interactive=True,
                        client_point=portrait_pt,
                        width=px_w,
                        height=px_h,
                        path=cur_path,
                        scrollable=now_in_scroll,
                        sort_y=ny * scale,
                        sort_x=nx * scale,
                        shortcut_hint=sc_hint,
                        static_tooltip=coa_btn_tip,
                        has_tooltip=coa_btn_tt,
                    )
                )
                child_suppress_buttons = True
                child_in_button = True
        elif cls == "CPdxGuiButtonGroup" and not suppress_buttons:
            is_bookmark_char = (
                name == "bookmark_character_selection_button"
                or ("/map_characters/" in cur_path.lower() and (not name or "bookmark" in name.lower()))
            )
            if has_hitbox and (not is_transparent or is_bookmark_char):
                has_cb, cb_checked, cb_is_radio = self._inspect_button_group_checkbox(wptr)
                local_absorbed_bg: set[int] = set()
                lbls = self._collect_textbox_labels(wptr, local_absorbed_bg, stop_at_nested_buttons=False)
                label = ", ".join(dict.fromkeys(lbls))
                is_nested_empty_group = in_button and not label and not name and not has_cb
                if not is_nested_empty_group and (not is_transparent or (is_bookmark_char and bool(label))):
                    absorbed_ptrs.update(local_absorbed_bg)
                    bg_kind = WidgetKind.TOGGLE if has_cb else WidgetKind.BUTTON_GROUP
                    bg_selected = cb_checked if has_cb else bool(is_transparent and is_bookmark_char)
                    bg_tip = static_tip
                    bg_has_tt = eff_has_tt or self._subtree_has_tooltip(wptr)
                    low_bg_p = cur_path.lower()
                    low_bg_n = name.lower()
                    is_coa_bg = (not has_cb and not is_bookmark_char) and (
                        "coa_" in low_bg_p
                        or "coa_" in low_bg_n
                        or "shield" in low_bg_n
                        or "realm_shield" in low_bg_p
                        or "/char_view_house_area/" in low_bg_p
                        or "/char_view_titles/" in low_bg_p
                        or self._subtree_has_coa_gfx(wptr)
                    )
                    if is_coa_bg:
                        coa_desc = self._resolve_coa_heraldic_description(wb)
                        if coa_desc:
                            bg_tip = f"{bg_tip}. {coa_desc}" if (bg_tip and coa_desc not in bg_tip) else (bg_tip or coa_desc)
                            bg_has_tt = True
                    _emit(
                        RawNode(
                            widget_id=wptr,
                            name=name or ("bookmark_character_selection_button" if is_bookmark_char else ""),
                            class_name=cls,
                            kind=bg_kind,
                            label=label,
                            enabled=enabled,
                            selected=bg_selected,
                            interactive=True,
                            client_point=center,
                            width=px_w,
                            height=px_h,
                            path=cur_path,
                            scrollable=now_in_scroll,
                            sort_y=ny * scale,
                            sort_x=nx * scale,
                            shortcut_hint=sc_hint,
                            static_tooltip=bg_tip,
                            has_tooltip=bg_has_tt,
                            is_radio=(has_cb and cb_is_radio),
                        )
                    )
                    child_suppress_buttons = True
                    child_in_button = True
        elif cls in ("CPdxGuiPushButton", "CPdxGuiButtonBase", "CPdxGuiCheckButton") and not suppress_buttons:
            low_p = low_p_btn
            low_n = name.lower()
            if has_hitbox and not ignored_subbutton:
                selected = force_selected or self._read_button_selected(
                    wb,
                    cur_path,
                    name=name,
                    cls=cls,
                    is_transparent=is_transparent,
                    has_active_halo=has_active_halo,
                    in_button=in_button,
                    gfx_cls=gfx_cls,
                    gb=gb,
                )
                exp_is_radio = False
                if cls == "CPdxGuiPushButton" and not selected:
                    if is_transparent and not in_button and "/appearance_customizer_view/" in low_p:
                        selected = self._has_selected_child_sex_button(wptr)
                    elif any(tok in low_p for tok in ("/faith_selection/", "/culture_selection/", "culture_group", "religion_item")):
                        has_exp_cb, exp_checked, exp_is_radio = self._inspect_button_group_checkbox(wptr)
                        if has_exp_cb and exp_checked:
                            selected = True
                local_absorbed: set[int] = set()
                tab_markers: list[bool] = []
                is_char_card_btn = "/characters_grid/" in low_p and not name and lw >= 220.0
                card_skills: list[str] = []
                lbls = self._collect_textbox_labels(
                    wptr,
                    local_absorbed,
                    stop_at_nested_buttons=True,
                    tab_marker_out=tab_markers,
                    skills_out=card_skills if is_char_card_btn else None,
                )
                dedup_lbls = list(dict.fromkeys(lbls))
                if is_char_card_btn and dedup_lbls:
                    if len(dedup_lbls) >= 2 and dedup_lbls[1].isdigit() and 0 <= int(dedup_lbls[1]) <= 130:
                        dedup_lbls[1] = f"Età {dedup_lbls[1]}"
                    if card_skills:
                        if len(card_skills) == 5:
                            sk_txt = "Abilità: " + ", ".join(
                                f"{sn} {sv}"
                                for sn, sv in zip(
                                    ("Diplomazia", "Marziale", "Amministrazione", "Intrigo", "Erudizione"),
                                    card_skills,
                                )
                            )
                        else:
                            sk_txt = "Abilità: " + ", ".join(card_skills)
                        ins_pos = min(2, len(dedup_lbls))
                        dedup_lbls.insert(ins_pos, sk_txt)
                label = ", ".join(dedup_lbls)
                is_domicile_bookmark = (
                    "/domicile_window/" in low_p
                    and not name
                    and (
                        raw_sc_name in ("tab_1", "tab_2", "tab_3")
                        or ("/cpdxguiflowcontainer/" in low_p and 84.0 <= lw <= 96.0 and 48.0 <= lh <= 58.0)
                    )
                )
                is_tab = (
                    bool(tab_markers)
                    or is_domicile_bookmark
                    or "/tab_buttons/" in low_p
                    or "/tabs/" in low_p
                    or "/decision_tabs/" in low_p
                    or "/factions_panel_tab_buttons/" in low_p
                    or low_n.startswith("tab_")
                    or low_n.endswith("_tab")
                    or "_tab_button" in low_n
                    or low_n == "select_page"
                    or low_n in ("family_button", "relations_button", "court_button", "vassals_button", "subordinates_button")
                )
                if name == "action_icon":
                    if "/diplomatic_items/" in low_p:
                        if label.isdigit():
                            label = f"Offerta diplomatica, scade tra {label} giorni"
                        elif not label:
                            label = "Offerta diplomatica"
                    else:
                        alert_lbl = self._resolve_alert_datacontext_label(wb, parent_wb)
                        if alert_lbl:
                            label = alert_lbl
                if is_tab and is_transparent and not selected and ("/trade_window/" in low_p or "/trade_market_window/" in low_p):
                    selected = True
                is_trade_ctx = any(
                    frag in low_p
                    for frag in (
                        "/trade_market_window/",
                        "/trade_window/",
                        "/trade_route_planner_window/",
                        "/window_trade_good/",
                        "/trade_market_interaction_window/",
                        "/barter_window/",
                    )
                )
                is_potential_candidate_btn = (
                    not name
                    and "/collapse_future_buildings/" not in low_p
                    and ("/potential_building_icons/" in low_p or "/potential_district_icons/" in low_p)
                )
                is_holding_dc_target = (
                    ("/holding_view/" in low_p or "/build_queue_window/" in low_p)
                    and (name in _HOLDING_DC_WIDGET_NAMES or is_potential_candidate_btn)
                )
                is_trade_val_lbl = bool(is_trade_ctx and label and _RE_TRADE_VALUE_ONLY.match(label.strip()))
                if (
                    is_holding_dc_target
                    and (not is_transparent or selected or is_tab or in_open_dropdown)
                ):
                    dc_lbl = self._resolve_datacontext_label(wb, prioritize_holding=True)
                    if not dc_lbl and parent_wb is not None and (
                        name in _HOLDING_DC_PARENT_NAMES or is_potential_candidate_btn
                    ):
                        dc_lbl = self._resolve_datacontext_label(parent_wb, prioritize_holding=True)
                    if dc_lbl:
                        cur_clean = label.strip()
                        if not cur_clean or cur_clean.lower() == "distretto":
                            label = dc_lbl
                        elif dc_lbl.lower() not in cur_clean.lower():
                            label = f"{dc_lbl}, {cur_clean}"
                elif (
                    is_domicile_bookmark
                    and not label
                    and raw_sc_name in ("tab_1", "tab_2", "tab_3")
                ):
                    tip_low = (static_tip or "").lower()
                    if any(k in tip_low for k in ("discepol", "disciple", "anzian")):
                        label = "Discepoli"
                    elif "panoram" in tip_low or "overview" in tip_low:
                        label = "Panoramica"
                    elif any(k in tip_low for k in ("patron", "contact", "contatt", "mecenat")):
                        label = "Patroni"
                    elif "seguac" in tip_low or "follower" in tip_low:
                        label = "Seguaci"
                    else:
                        label = {
                            "tab_1": "Panoramica",
                            "tab_2": "Patroni",
                            "tab_3": "Seguaci",
                        }[raw_sc_name]
                elif (
                    not label
                    and not in_button
                    and raw_sc_name
                    and (not is_transparent or selected or is_tab or in_open_dropdown)
                    and not resolve_fallback_label(name)
                    and resolve_fallback_label(raw_sc_name)
                ):
                    label = resolve_fallback_label(raw_sc_name)
                elif (
                    (not label or is_trade_val_lbl)
                    and not in_button
                    and (not is_transparent or selected or is_tab or in_open_dropdown)
                    and (not resolve_fallback_label(name) or name in ("trade_good_button", "trade_category_button"))
                ):
                    dc_lbl = self._resolve_datacontext_label(wb, cur_path=low_p)
                    if (
                        not dc_lbl
                        and parent_wb is not None
                        and (
                            "/council_position_tasks/" in low_p
                            or "/potential_council_position_tasks/" in low_p
                            or "/scheme_countermeasure_icons/" in low_p
                            or any(frag in low_p for frag in _COA_DC_PARENT_PATH_FRAGS)
                        )
                    ):
                        dc_lbl = self._resolve_datacontext_label(parent_wb, cur_path=low_p)
                    if dc_lbl:
                        cur = label.strip()
                        if is_trade_val_lbl:
                            if cur.lower().startswith("oro "):
                                label = f"{dc_lbl}, profitto {cur}"
                            else:
                                label = f"{dc_lbl}, saldo {cur}"
                        else:
                            label = dc_lbl
                is_decorator_child = in_button and not label and not name
                if not is_decorator_child and (
                    not is_transparent
                    or selected
                    or (is_tab and (bool(label) or bool(resolve_fallback_label(name))))
                    or (in_open_dropdown and bool(label))
                ):
                    absorbed_ptrs.update(local_absorbed)
                    if label == "Laws":
                        label = "Leggi"
                    if is_tab:
                        kind = WidgetKind.TAB
                    elif cls == "CPdxGuiCheckButton" or "checkbox" in low_n or "ironman" in low_p:
                        kind = WidgetKind.TOGGLE
                    else:
                        kind = WidgetKind.BUTTON
                    if not enabled and kind not in (WidgetKind.TAB, WidgetKind.TOGGLE):
                        selected = False
                    btn_pt = center
                    if "/characters_grid/" in low_p and not name and lw >= 220.0 and lh >= 70.0:
                        btn_pt = ScreenPoint((nx + min(42.0, lw * 0.15)) * scale, (ny + min(18.0, lh * 0.22)) * scale)
                    opt_badges = self._collect_event_option_badges(wptr, name, low_p)
                    eff_static_tip = static_tip
                    if opt_badges:
                        if eff_static_tip:
                            if opt_badges.lower() not in eff_static_tip.lower():
                                eff_static_tip = f"{opt_badges}; {eff_static_tip}"
                        else:
                            eff_static_tip = opt_badges
                    _emit(
                        RawNode(
                            widget_id=wptr,
                            name=name,
                            class_name=cls,
                            kind=kind,
                            label=label,
                            enabled=enabled,
                            selected=selected,
                            interactive=True,
                            client_point=btn_pt,
                            width=px_w,
                            height=px_h,
                            path=cur_path,
                            scrollable=now_in_scroll,
                            sort_y=ny * scale,
                            sort_x=nx * scale,
                            is_dropdown_option=in_open_dropdown,
                            shortcut_hint=sc_hint,
                            static_tooltip=eff_static_tip,
                            has_tooltip=eff_has_tt or self._subtree_has_tooltip(wptr),
                            is_radio=((cls == "CPdxGuiPushButton" and low_n == "button_checkbox") or exp_is_radio),
                        )
                    )
            child_in_button = True
        elif cls == "CPdxGuiIcon" and has_hitbox:
            low_p = cur_path.lower()
            is_ach_ironman_ctx = any(
                frag in low_p
                for frag in ("/game_rules", "/frontend_bookmarks", "/lobbyview", "/ingame_pausemenu", "/mainmenu_panel_bottom")
            )
            icon_emit_name = ""
            icon_emit_lbl = ""
            if is_ach_ironman_ctx:
                def _has_visible_subicon() -> bool:
                    for ch_ptr in self._get_children(wb):
                        cwb, _ = self._read_widget(ch_ptr)
                        if cwb and (cwb[self._off_flags] & self._mask_hidden) == 0:
                            return True
                    return False

                in_rule_card = "/game_rules" in low_p and "/cpdxguifixedgridbox" in low_p and "/game_rules_preset/" not in low_p
                if name in (
                    "achievements_disabled_icon",
                    "achievements_enabled_icon",
                    "ironman_save_icon",
                    "ironman_disabled_icon",
                ):
                    icon_emit_name = name
                    if name == "achievements_disabled_icon":
                        icon_emit_lbl = "Blocca obiettivi" if in_rule_card else "Obiettivi disattivati"
                    elif name == "achievements_enabled_icon":
                        icon_emit_lbl = "Obiettivi disponibili"
                    elif name == "ironman_save_icon":
                        icon_emit_lbl = "Modalità Ironman attiva"
                    else:
                        icon_emit_lbl = "Modalità Ironman disattivata"
                elif name == "ironman_icon":
                    has_cross = _has_visible_subicon()
                    icon_emit_name = "ironman_disabled_icon" if has_cross else "ironman_save_icon"
                    icon_emit_lbl = "Modalità Ironman disattivata" if has_cross else "Modalità Ironman attiva"
                elif (
                    not name
                    and "/cpdxguiicon/" not in low_p
                    and lw >= 16.0
                    and lh >= 16.0
                    and ("/achievements/" in low_p or "/game_rules_preset/" in low_p or in_rule_card)
                ):
                    if _has_visible_subicon() or "blocca" in (static_tip or "").lower():
                        icon_emit_name = "achievements_disabled_icon"
                        icon_emit_lbl = "Blocca obiettivi" if in_rule_card else "Obiettivi disattivati"
                    elif "/achievements/" in low_p or "/game_rules_preset/" in low_p:
                        icon_emit_name = "achievements_enabled_icon"
                        icon_emit_lbl = "Obiettivi disponibili"

            if name == "powerful_vassal" and ("/council_window/" in low_p or "/court_window/" in low_p):
                icon_emit_name, icon_emit_lbl = "powerful_vassal", "vassallo potente"
            elif name == "church_approval_icon" and "/council_window/" in low_p:
                gb_ic, gcls_ic = self._read_gfx_info(wb)
                fr_off = 0xA8 if gcls_ic == "CPdxGuiGfxTypeImageSprite" else self._off_gfx_frame
                gframe = struct.unpack_from("<I", gb_ic, fr_off)[0] if gb_ic and len(gb_ic) >= fr_off + 4 else 0
                tip_l = (static_tip or "").lower()
                if gframe == 1:
                    icon_emit_lbl = "approva i templi"
                elif gframe == 2:
                    icon_emit_lbl = "non approva i templi"
                elif "approv" in tip_l or "endors" in tip_l:
                    icon_emit_lbl = "non approva i templi" if any(k in tip_l for k in ("non ", "not ", "does not", "disapprov")) else "approva i templi"
                if icon_emit_lbl:
                    icon_emit_name = "church_approval_icon"
            elif not icon_emit_lbl and not name and "/character_window/" in low_p:
                icon_emit_name, icon_emit_lbl = self._resolve_char_status_icon_label(wb, low_p)

            if icon_emit_lbl:
                _emit(
                    RawNode(
                        widget_id=wptr,
                        name=icon_emit_name,
                        class_name=cls,
                        kind=WidgetKind.LABEL,
                        label=icon_emit_lbl,
                        enabled=True,
                        interactive=False,
                        client_point=center,
                        width=px_w,
                        height=px_h,
                        path=cur_path,
                        scrollable=now_in_scroll,
                        sort_y=ny * scale,
                        sort_x=nx * scale,
                        shortcut_hint=sc_hint,
                        static_tooltip=static_tip,
                        has_tooltip=eff_has_tt,
                    )
                )
            elif ("/interaction_widget/" in low_p or "/interaction_widget[" in low_p) and name in ("dont_accept", "warning_icon"):
                _emit(
                    RawNode(
                        widget_id=wptr,
                        name=name,
                        class_name=cls,
                        kind=WidgetKind.LABEL,
                        label="probabile rifiuto" if name == "dont_accept" else "avviso",
                        enabled=True,
                        interactive=False,
                        client_point=center,
                        width=px_w,
                        height=px_h,
                        path=cur_path,
                        scrollable=now_in_scroll,
                        sort_y=ny * scale,
                        sort_x=nx * scale,
                        shortcut_hint=sc_hint,
                        static_tooltip=static_tip,
                        has_tooltip=eff_has_tt,
                    )
                )
            else:
                icon_spec: tuple[str, bool] | None = None
                if not in_button and name == "trait_icon":
                    icon_spec = ("trait_icon", enabled)
                elif (
                    not in_button
                    and not name
                    and ("/sins/" in low_p or "/virtues/" in low_p)
                    and 30.0 <= lw <= 60.0
                    and 30.0 <= lh <= 60.0
                ):
                    icon_spec = ("faith_sin_trait" if "/sins/" in low_p else "faith_virtue_trait", enabled)
                elif (
                    not in_button
                    and is_transparent
                    and not name
                    and "/council_position_tasks/" in low_p
                    and 30.0 <= lw <= 44.0
                    and 30.0 <= lh <= 44.0
                ):
                    icon_spec = ("locked_council_task", False)
                elif not in_button and name in ("doctrine_group_icon", "scheme_modifier_icon"):
                    icon_spec = (name, enabled)
                elif (
                    not in_button
                    and 16.0 <= lw <= 36.0
                    and 16.0 <= lh <= 36.0
                    and any(k in low_p for k in ("timed_modifiers", "county_modifiers", "holding_modifiers", "/modifiers/"))
                    and name not in ("background", "frame", "shadow")
                ):
                    icon_spec = ("modifier_icon", enabled)
                elif (
                    not in_button
                    and "/faith_window/" in low_p
                    and ("tenet" in low_p or name == "doctrine_group_bg")
                    and lw >= 40.0
                ):
                    icon_spec = ("tenet_icon", enabled)
                elif not in_button and "/culture_window/" in low_p and "tradition" in low_p and lw >= 60.0 and lh >= 40.0 and name == "background":
                    icon_spec = ("tradition_icon", enabled)
                elif not in_button and "/dynasty_legacy_window/" in low_p and "legacy" in low_p and lw >= 36.0 and lh >= 36.0 and name in ("", "icon"):
                    icon_spec = ("legacy_icon", enabled)
                if icon_spec is not None:
                    icon_name, icon_enabled = icon_spec
                    icon_lbl = ""
                    if icon_name in ("locked_council_task", "trait_icon") and parent_wb is not None:
                        icon_lbl = self._resolve_datacontext_label(parent_wb, cur_path=low_p)
                    _emit(
                        RawNode(
                            widget_id=wptr,
                            name=icon_name,
                            class_name=cls,
                            kind=WidgetKind.BUTTON,
                            label=icon_lbl,
                            enabled=icon_enabled,
                            interactive=True,
                            client_point=center,
                            width=px_w,
                            height=px_h,
                            path=cur_path,
                            scrollable=now_in_scroll,
                            sort_y=ny * scale,
                            sort_x=nx * scale,
                            shortcut_hint=sc_hint,
                            static_tooltip=static_tip,
                            has_tooltip=eff_has_tt,
                        )
                    )
                elif not in_button:
                    gfx_cls = self._read_gfx_class(wb)
                    if gfx_cls == "CGuiGfxTypeCoatOfArms":
                        coa_desc = self._resolve_coa_heraldic_description(wb)
                        coa_tip = f"{static_tip}. {coa_desc}" if (static_tip and coa_desc and coa_desc not in static_tip) else (coa_desc or static_tip)
                        _emit(
                            RawNode(
                                widget_id=wptr,
                                name=name,
                                class_name=cls,
                                kind=WidgetKind.LABEL,
                                label=resolve_fallback_label(name) or "Stemma",
                                enabled=True,
                                interactive=False,
                                client_point=center,
                                width=px_w,
                                height=px_h,
                                path=cur_path,
                                scrollable=now_in_scroll,
                                sort_y=ny * scale,
                                sort_x=nx * scale,
                                shortcut_hint=sc_hint,
                                static_tooltip=coa_tip,
                                has_tooltip=eff_has_tt or bool(coa_desc),
                            )
                        )
        elif cls == "CPdxGuiWidget" and not in_button and has_hitbox:
            low_p = cur_path.lower()
            if "/character_lifestyle_window/" in low_p and "perk" in low_p and name.startswith("widget_mastery_perk_unlocked"):
                lbls = self._collect_textbox_labels(wptr, absorbed_ptrs, stop_at_nested_buttons=True)
                lbl = ", ".join(dict.fromkeys(lbls)) or ""
                _emit(
                    RawNode(
                        widget_id=wptr,
                        name="perk_unlocked",
                        class_name=cls,
                        kind=WidgetKind.BUTTON,
                        label=f"{lbl} (sbloccato)" if lbl else "",
                        enabled=enabled,
                        selected=True,
                        interactive=True,
                        client_point=center,
                        width=px_w,
                        height=px_h,
                        path=cur_path,
                        scrollable=now_in_scroll,
                        sort_y=ny * scale,
                        sort_x=nx * scale,
                        shortcut_hint=sc_hint,
                        static_tooltip=static_tip,
                        has_tooltip=eff_has_tt,
                    )
                )
            elif name in ("ethos", "heritage", "language", "martial_custom") and "/cultural_pillars_block/" in low_p:
                lbls = self._collect_textbox_labels(wptr, absorbed_ptrs, stop_at_nested_buttons=True)
                lbl = ", ".join(dict.fromkeys(lbls)) or ""
                _emit(
                    RawNode(
                        widget_id=wptr,
                        name="pillar_icon",
                        class_name=cls,
                        kind=WidgetKind.BUTTON,
                        label=lbl,
                        enabled=enabled,
                        interactive=True,
                        client_point=center,
                        width=px_w,
                        height=px_h,
                        path=cur_path,
                        scrollable=now_in_scroll,
                        sort_y=ny * scale,
                        sort_x=nx * scale,
                        shortcut_hint=sc_hint,
                        static_tooltip=static_tip,
                        has_tooltip=eff_has_tt,
                    )
                )
            elif (
                name in _HUD_HOVER_RESOURCE_NAMES
                and ("/tutorial_highlight_resources_bar/" in low_p or "/ingame_topbar/" in low_p)
            ):
                hover_pt = ScreenPoint(
                    _finite_float((nx + lw * 0.5) * scale, cx),
                    _finite_float((ny + min(lh * 0.5, 22.0)) * scale, cy),
                )
                _emit(
                    RawNode(
                        widget_id=wptr,
                        name=name,
                        class_name=cls,
                        kind=WidgetKind.BUTTON,
                        label=resolve_fallback_label(name) or name.replace("_", " ").title(),
                        enabled=enabled,
                        interactive=True,
                        client_point=hover_pt,
                        width=px_w,
                        height=px_h,
                        path=cur_path,
                        scrollable=now_in_scroll,
                        sort_y=ny * scale,
                        sort_x=nx * scale,
                        shortcut_hint=sc_hint,
                        static_tooltip=static_tip,
                        has_tooltip=True,
                    )
                )
            elif (
                "/holding_view/" in low_p
                and "/county_stats/" in low_p
                and own_has_tt
                and lw >= 30.0
                and lh >= 30.0
            ):
                # Read child values using a disposable set so child CPdxGuiTextbox remain intact for _extract_county_stats
                stat_lbls = self._collect_textbox_labels(wptr, set(), stop_at_nested_buttons=True)
                stat_txt = ", ".join(dict.fromkeys(stat_lbls))
                if stat_txt:
                    _emit(
                        RawNode(
                            widget_id=wptr,
                            name="county_stat_card",
                            class_name=cls,
                            kind=WidgetKind.BUTTON,
                            label=stat_txt,
                            enabled=enabled,
                            interactive=True,
                            client_point=center,
                            width=px_w,
                            height=px_h,
                            path=cur_path,
                            scrollable=now_in_scroll,
                            sort_y=ny * scale,
                            sort_x=nx * scale,
                            shortcut_hint=sc_hint,
                            static_tooltip=static_tip,
                            has_tooltip=True,
                        )
                    )
            else:
                gfx_cls = self._read_gfx_class(wb)
                if gfx_cls == "CGuiGfxTypeCoatOfArms":
                    coa_desc = self._resolve_coa_heraldic_description(wb)
                    coa_tip = f"{static_tip}. {coa_desc}" if (static_tip and coa_desc and coa_desc not in static_tip) else (coa_desc or static_tip)
                    _emit(
                        RawNode(
                            widget_id=wptr,
                            name=name,
                            class_name=cls,
                            kind=WidgetKind.LABEL,
                            label=resolve_fallback_label(name) or "Stemma",
                            enabled=True,
                            interactive=False,
                            client_point=center,
                            width=px_w,
                            height=px_h,
                            path=cur_path,
                            scrollable=now_in_scroll,
                            sort_y=ny * scale,
                            sort_x=nx * scale,
                            shortcut_hint=sc_hint,
                            static_tooltip=coa_tip,
                            has_tooltip=eff_has_tt or bool(coa_desc),
                        )
                    )
        elif cls == "CPdxGuiEditbox":
            is_password = (
                len(wb) >= self._off_editbox_password + 1
                and wb[self._off_editbox_password] != 0
            )
            if is_password:
                disp_ed = self._read_std_str(wb, self._off_text) or ""
                real_len = (
                    struct.unpack_from("<Q", wb, self._off_editbox_real_text + 16)[0]
                    if len(wb) >= self._off_editbox_real_text + 24
                    else 0
                )
                pw_len = len(disp_ed) or (int(real_len) if 0 < real_len <= 512 else 0)
                if pw_len == 1:
                    ed_clean = "protetto, 1 carattere"
                elif pw_len > 1:
                    ed_clean = f"protetto, {pw_len} caratteri"
                else:
                    ed_clean = "protetto, vuoto"
                ed_raw = "*" * pw_len
            else:
                raw_ed = self._read_std_str(wb, self._off_text) or ""
                ed_raw = raw_ed
                ed_clean = clean_jomini_text(raw_ed)
            ed_caret = (
                struct.unpack_from("<I", wb, self._off_editbox_caret)[0]
                if len(wb) >= self._off_editbox_caret + 4
                else 0
            )
            ed_sel_start = (
                struct.unpack_from("<I", wb, self._off_editbox_sel_start)[0]
                if len(wb) >= self._off_editbox_sel_start + 4
                else 0
            )
            ed_sel_len = (
                struct.unpack_from("<i", wb, self._off_editbox_sel_len)[0]
                if len(wb) >= self._off_editbox_sel_len + 4
                else 0
            )
            ed_has_escape_cb = (
                struct.unpack_from("<i", wb, self._off_editbox_onescape_cnt)[0] > 0
                if len(wb) >= self._off_editbox_onescape_cnt + 4
                else False
            )
            ed_lbl = resolve_fallback_label(name) or name.replace("_", " ").strip() or "Casella di testo"
            eb_focused = (focused_ptr != 0 and wptr == focused_ptr) or (
                len(wb) >= self._off_editbox_focused + 1 and wb[self._off_editbox_focused] != 0
            )
            if eb_focused and editbox_focus_out is not None:
                editbox_focus_out.append(True)
            _emit(
                RawNode(
                    widget_id=wptr,
                    name=name,
                    class_name=cls,
                    kind=WidgetKind.EDIT,
                    label=ed_lbl,
                    enabled=enabled,
                    interactive=not is_transparent,
                    client_point=center,
                    width=px_w,
                    height=px_h,
                    edit_text=ed_clean,
                    path=cur_path,
                    scrollable=now_in_scroll,
                    sort_y=ny * scale,
                    sort_x=nx * scale,
                    shortcut_hint=sc_hint,
                    static_tooltip=static_tip,
                    has_tooltip=eff_has_tt,
                    has_native_focus=eb_focused,
                    edit_raw_text=ed_raw,
                    edit_caret_pos=int(ed_caret),
                    edit_sel_start=int(ed_sel_start),
                    edit_sel_len=int(ed_sel_len),
                    edit_has_escape_cb=ed_has_escape_cb,
                    edit_is_password=bool(is_password),
                )
            )
        elif cls == "CPdxGuiDropdown" and not is_transparent and has_hitbox:
            dd_open: bool | None = None
            dd_sel: int | None = None
            popup_ptr = 0
            active_item_ptr = 0
            native_open = False
            if len(wb) >= self._off_dropdown_selected_index + 4:
                native_open = wb[self._off_dropdown_open] != 0
                raw_sel = struct.unpack_from("<i", wb, self._off_dropdown_selected_index)[0]
                if 0 <= raw_sel < 4096:
                    dd_sel = raw_sel
                raw_popup = struct.unpack_from("<Q", wb, self._off_dropdown_scrollarea)[0]
                if 0x10000 <= raw_popup <= 0x7FFFFFFFFFFF:
                    popup_ptr = raw_popup
                if len(wb) >= self._off_dropdown_active_item + 8:
                    raw_active = struct.unpack_from("<Q", wb, self._off_dropdown_active_item)[0]
                    if 0x10000 <= raw_active <= 0x7FFFFFFFFFFF:
                        active_item_ptr = raw_active

            dd_children = self._get_children(wb)
            dd_active_cands: list[int] = []
            for dd_ch in dd_children:
                dwb, dcls = self._read_widget(dd_ch)
                if not dwb or (dwb[self._off_flags] & self._mask_hidden) != 0:
                    continue
                if dd_ch == active_item_ptr or dcls == "CPdxGuiContainer":
                    dd_active_cands.append(dd_ch)
                    continue
                if dcls in (
                    "CPdxGuiScrollArea",
                    "CPdxGuiVBoxLayout",
                    "CPdxGuiGridBox",
                    "CPdxGuiFixedGridBox",
                    "CPdxGuiDynamicGridBox",
                ):
                    dd_list_ptrs.add(dd_ch)
            child_scroll_open = bool(dd_list_ptrs)
            if child_scroll_open:
                dd_open = True
            elif len(wb) >= self._off_dropdown_selected_index + 4 and (
                native_open or popup_ptr != 0 or isinstance(self._backend, Win32MemoryBackend)
            ):
                dd_open = native_open

            lbls = self._collect_textbox_labels(wptr, absorbed_ptrs, stop_at_nested_buttons=True)
            if not lbls:
                if active_item_ptr and active_item_ptr not in dd_active_cands:
                    awb, _ = self._read_widget(active_item_ptr)
                    if awb and (awb[self._off_flags] & self._mask_hidden) == 0:
                        dd_active_cands.insert(0, active_item_ptr)
                for cand_ptr in dd_active_cands:
                    lbls.extend(self._collect_textbox_labels(cand_ptr, absorbed_ptrs, stop_at_nested_buttons=False))
                    if lbls:
                        break
            label = ", ".join(dict.fromkeys(lbls)) or resolve_fallback_label(name) or name.replace("_", " ").strip()

            if dd_open:
                if popup_ptr:
                    dd_list_ptrs.add(popup_ptr)
                extra_dropdown_popup = popup_ptr

            child_suppress_buttons = True

            _emit(
                RawNode(
                    widget_id=wptr,
                    name=name,
                    class_name=cls,
                    kind=WidgetKind.DROPDOWN,
                    label=label,
                    enabled=enabled,
                    interactive=True,
                    client_point=center,
                    width=px_w,
                    height=px_h,
                    path=cur_path,
                    scrollable=now_in_scroll,
                    sort_y=ny * scale,
                    sort_x=nx * scale,
                    shortcut_hint=sc_hint,
                    static_tooltip=static_tip,
                    has_tooltip=eff_has_tt,
                    dropdown_open=dd_open,
                    dropdown_selected_index=dd_sel,
                )
            )
        elif cls == "CPdxGuiScrollBar" and not is_transparent and has_hitbox:
            low_p = cur_path.lower()
            is_scroll_bar = (
                name in ("vertical_scrollbar", "horizontal_scrollbar")
                or "/vertical_scrollbar/" in low_p
                or "/horizontal_scrollbar/" in low_p
            )
            if not is_scroll_bar:
                sval: float | None = None
                smin = 0.0
                smax = 0.0
                sstep = 0.0
                spstep = 0.0
                if len(wb) >= self._off_scrollbar_val + 20:
                    cval, cmin, cmax, cstep, cpstep = struct.unpack_from("<fffff", wb, self._off_scrollbar_val)
                    if math.isfinite(cstep) and 0.0 < cstep < 1e7:
                        sstep = cstep
                    if math.isfinite(cpstep) and 0.0 < cpstep < 1e7:
                        spstep = cpstep
                elif len(wb) >= self._off_scrollbar_val + 12:
                    cval, cmin, cmax = struct.unpack_from("<fff", wb, self._off_scrollbar_val)
                else:
                    cval, cmin, cmax = 0.0, 0.0, 0.0
                if (
                    math.isfinite(cmin)
                    and math.isfinite(cmax)
                    and cmax > cmin
                    and math.isfinite(cval)
                    and (cmin - 1.0) <= cval <= (cmax + 1.0)
                ):
                    sval, smin, smax = cval, cmin, cmax

                def _read_sb_subpoint(off: int) -> ScreenPoint | None:
                    if len(wb) < off + 8:
                        return None
                    sub_ptr = struct.unpack_from("<Q", wb, off)[0]
                    if sub_ptr < 0x10000 or sub_ptr > 0x7FFFFFFFFFFF:
                        return None
                    swb, _ = self._read_widget(sub_ptr)
                    if not swb or (swb[self._off_flags] & self._mask_hidden) != 0:
                        return None
                    sdx, sdy, slw, slh = struct.unpack_from("<ffff", swb, self._off_local_x)
                    sdx = _finite_float(sdx, 0.0)
                    sdy = _finite_float(sdy, 0.0)
                    slw = _finite_float(slw, 0.0)
                    slh = _finite_float(slh, 0.0)
                    if slw <= 1.0 or slh <= 1.0:
                        sfw, sfh = struct.unpack_from("<ff", swb, self._off_fallback_w)
                        sfw = _finite_float(sfw, 0.0)
                        sfh = _finite_float(sfh, 0.0)
                        if slw <= 1.0 and sfw > 0.0:
                            slw = sfw
                        if slh <= 1.0 and sfh > 0.0:
                            slh = sfh
                    if slw <= 1.0 or slh <= 1.0:
                        return None
                    return ScreenPoint(
                        _finite_float((nx + sdx + slw * 0.5) * scale, 0.0),
                        _finite_float((ny + sdy + slh * 0.5) * scale, 0.0),
                    )

                dec_pt = _read_sb_subpoint(self._off_scrollbar_dec_btn)
                inc_pt = _read_sb_subpoint(self._off_scrollbar_inc_btn)
                child_suppress_buttons = True
                slider_lbl = resolve_fallback_label(name) or name.replace("_", " ").strip() or "Cursore"
                _emit(
                    RawNode(
                        widget_id=wptr,
                        name=name,
                        class_name=cls,
                        kind=WidgetKind.SLIDER,
                        label=slider_lbl,
                        enabled=enabled,
                        interactive=True,
                        client_point=center,
                        width=px_w,
                        height=px_h,
                        path=cur_path,
                        scrollable=now_in_scroll,
                        sort_y=ny * scale,
                        sort_x=nx * scale,
                        progress_val=sval,
                        progress_min=smin,
                        progress_max=smax,
                        progress_step=sstep,
                        progress_page_step=spstep,
                        prev_point=dec_pt,
                        next_point=inc_pt,
                        shortcut_hint=sc_hint,
                        static_tooltip=static_tip,
                        has_tooltip=eff_has_tt,
                    )
                )
        elif cls == "CPdxGuiProgressBar" and has_hitbox:
            if len(wb) >= self._off_progressbar_val + 12:
                pval, pmin, pmax = struct.unpack_from("<fff", wb, self._off_progressbar_val)
                if math.isfinite(pval) and math.isfinite(pmin) and math.isfinite(pmax) and pmax > pmin and -1e7 < pval < 1e7:
                    pct = max(0, min(100, int(round((pval - pmin) * 100.0 / (pmax - pmin)))))
                    if name == "soldiers_max":
                        pb_lbl = f"Soldati {int(round(pval))}/{int(round(pmax))}"
                    elif name == "levies_max":
                        pb_lbl = f"Leve {int(round(pval))}/{int(round(pmax))}"
                    elif name in ("points_bar", "points_bar_over_limit"):
                        fb_pb = resolve_fallback_label(name) or "Punti"
                        if int(round(pmax)) == 100 and int(round(pmin)) == 0:
                            pb_lbl = f"{fb_pb}: {pct}%"
                        else:
                            pb_lbl = f"{fb_pb}: {int(round(pval))}/{int(round(pmax))}"
                    else:
                        fb_pb = resolve_fallback_label(name)
                        if fb_pb and name not in ("progress", "progress_bar"):
                            pb_lbl = f"{fb_pb}: {pct}%"
                        elif name and name not in ("progress", "progress_bar", "background") and "tutorial_uses_this" not in name:
                            pb_lbl = f"{name.replace('_', ' ')}: {pct}%"
                        else:
                            gfx_cls = self._read_gfx_class(wb)
                            prefix = "Avanzamento" if gfx_cls == "CGuiGfxTypeProgressPie" else "Progresso"
                            pb_lbl = f"{prefix}: {pct}%"
                    _emit(
                        RawNode(
                            widget_id=wptr,
                            name=name or "progress_bar",
                            class_name=cls,
                            kind=WidgetKind.LABEL,
                            label=pb_lbl,
                            enabled=True,
                            interactive=False,
                            client_point=center,
                            width=px_w,
                            height=px_h,
                            path=cur_path,
                            scrollable=now_in_scroll,
                            sort_y=ny * scale,
                            sort_x=nx * scale,
                            progress_val=pval,
                            progress_min=pmin,
                            progress_max=pmax,
                            shortcut_hint=sc_hint,
                            static_tooltip=static_tip,
                            has_tooltip=eff_has_tt,
                        )
                    )
        elif cls in ("CPdxGuiTextbox", "CPdxGuiTextWidget"):
            if wptr not in absorbed_ptrs:
                raw_t = self._read_std_str(wb, self._off_text) or ""
                cleaned = clean_jomini_text(raw_t)
                if cleaned:
                    is_realm_control = name == "tutorial_highlight_control" and "/my_realm_window/" in cur_path.lower() and has_hitbox
                    _emit(
                        RawNode(
                            widget_id=wptr,
                            name=name,
                            class_name=cls,
                            kind=WidgetKind.BUTTON if is_realm_control else WidgetKind.LABEL,
                            label=cleaned,
                            enabled=enabled,
                            interactive=is_realm_control,
                            client_point=center,
                            width=px_w,
                            height=px_h,
                            path=cur_path,
                            scrollable=now_in_scroll,
                            sort_y=ny * scale,
                            sort_x=nx * scale,
                            shortcut_hint=sc_hint,
                            static_tooltip=static_tip,
                            has_tooltip=eff_has_tt or is_realm_control,
                        )
                    )

        children = self._get_children(wb)
        child_sa = active_sa
        child_pending_vp_ptr = 0
        child_pending_metrics: tuple[bool, float, float, float, float, bool, float, float, float, float] | None = None
        if cls == "CPdxGuiScrollArea":
            vp_ptr = (
                struct.unpack_from("<Q", wb, self._off_sa_viewportwidget)[0]
                if len(wb) >= self._off_sa_viewportwidget + 8
                else 0
            )
            sb_v_ptr = (
                struct.unpack_from("<Q", wb, self._off_sa_sb_vert)[0]
                if len(wb) >= self._off_sa_sb_vert + 8
                else 0
            )
            sb_h_ptr = (
                struct.unpack_from("<Q", wb, self._off_sa_sb_horiz)[0]
                if len(wb) >= self._off_sa_sb_horiz + 8
                else 0
            )
            sa_metrics = (*self._read_scrollbar_metrics(sb_v_ptr), *self._read_scrollbar_metrics(sb_h_ptr))
            if 0x10000 <= vp_ptr <= 0x7FFFFFFFFFFF and vp_ptr in children:
                child_pending_vp_ptr = vp_ptr
                child_pending_metrics = sa_metrics
            elif has_hitbox:
                child_sa = self._build_scroll_area_state(
                    nx * scale,
                    ny * scale,
                    (nx + lw) * scale,
                    (ny + lh) * scale,
                    sa_metrics,
                    active_sa,
                    vp_w,
                    vp_h,
                )
        if (
            attached_anchors is not None
            and "action_items" not in attached_anchors
            and cls == "CPdxGuiHBoxLayout"
            and "/ingame_topbar/" in cur_path.lower()
            and len(children) >= 1
        ):
            sib_meta: list[tuple[str, str, float, float, float, float]] = []
            top_bar_idx = -1
            for ch_ptr in children:
                ch_wb, ch_cls = self._read_widget(ch_ptr)
                if not ch_wb or (ch_wb[self._off_flags] & self._mask_hidden) != 0:
                    continue
                ch_name = self._read_std_str(ch_wb, self._off_name) or ""
                cdx, cdy, clw, clh = self._read_local_rect(ch_wb)
                if ch_name == "top_bar":
                    top_bar_idx = len(sib_meta)
                sib_meta.append((ch_name, ch_cls, cdx, cdy, clw, clh))
            if top_bar_idx >= 0:
                placer = next(
                    (
                        item
                        for item in reversed(sib_meta[:top_bar_idx])
                        if item[1] == "CPdxGuiWidget" and not item[0] and 74.0 <= item[4] <= 86.0 and 74.0 <= item[5] <= 86.0
                    ),
                    None,
                )
                if placer is not None:
                    attached_anchors["action_items"] = (nx + placer[2], max(0.0, ny + placer[3]))
                else:
                    tb = sib_meta[top_bar_idx]
                    attached_anchors["action_items"] = (max(0.0, nx + tb[2] - 95.0), max(0.0, ny + tb[3]))

        child_active_halo = (
            self._has_visible_active_halo(children, cur_path)
            if (not child_in_button and cls != "CPdxGuiIcon")
            else False
        )
        low_cur = cur_path.lower()
        is_council_layout = (
            cls in ("CPdxGuiVBoxLayout", "CPdxGuiHBoxLayout")
            and "/council_window/" in low_cur
            and depth <= 14
        )
        is_intrigue_scheme_list = cls == "CPdxGuiVBoxLayout" and name in (
            "my_own_hostile_schemes", "my_own_personal_schemes", "my_own_contract_schemes",
            "my_own_political_schemes", "my_own_trade_schemes", "known_schemes_grid",
        )
        use_grid_sibling_idx = (
            cls in ("CPdxGuiFixedGridBox", "CPdxGuiDynamicGridBox")
            or is_council_layout
            or is_intrigue_scheme_list
        )
        dup_grid_child_indices: set[int] = set()
        if use_grid_sibling_idx and len(children) >= 2:
            child_names_tmp: list[str] = []
            name_counts: dict[str, int] = {}
            for ch_ptr_tmp in children:
                cwb_tmp, _ = self._read_widget(ch_ptr_tmp)
                cname_tmp = (
                    self._read_std_str(cwb_tmp, self._off_name) or ""
                    if cwb_tmp and (cwb_tmp[self._off_flags] & self._mask_hidden) == 0
                    else ""
                )
                child_names_tmp.append(cname_tmp)
                if cname_tmp:
                    name_counts[cname_tmp] = name_counts.get(cname_tmp, 0) + 1
            for tmp_i, cname_tmp in enumerate(child_names_tmp):
                if cname_tmp and name_counts.get(cname_tmp, 0) >= 2:
                    dup_grid_child_indices.add(tmp_i)
        seg_active_child_idx = -1
        if cls == "CPdxGuiContainer" and ("/segmented_control/" in low_cur or "/segmented_control[" in low_cur) and len(children) == 2:
            wb0, cls0 = self._read_widget(children[0])
            wb1, cls1 = self._read_widget(children[1])
            if (
                wb0
                and wb1
                and (wb0[self._off_flags] & self._mask_hidden) != 0
                and (wb1[self._off_flags] & self._mask_hidden) == 0
                and "Button" in cls0
                and "Button" in cls1
            ):
                seg_active_child_idx = 1

        dd_list_start_idx = len(out_nodes) if (cls == "CPdxGuiDropdown" and dd_list_ptrs) else -1
        for ch_idx, ch in enumerate(children):
            is_dd_list_ch = ch in dd_list_ptrs if cls == "CPdxGuiDropdown" else False
            if is_dd_list_ch and dd_list_start_idx == -1:
                dd_list_start_idx = len(out_nodes)
            self._walk_container_nodes(
                ch,
                scale,
                nx,
                ny,
                cur_path,
                out_nodes,
                out_shortcuts,
                absorbed_ptrs,
                visited,
                suppress_buttons=False if is_dd_list_ch else child_suppress_buttons,
                in_scroll=now_in_scroll,
                in_button=child_in_button,
                has_active_halo=child_active_halo,
                in_open_dropdown=True if is_dd_list_ch else child_open_dropdown,
                attached_anchors=attached_anchors,
                ancestor_has_tooltip=eff_has_tt,
                shortcut_table=sc_table,
                focused_ptr=focused_ptr,
                editbox_focus_out=editbox_focus_out,
                scroll_area=None if is_dd_list_ch else child_sa,
                pending_vp_ptr=child_pending_vp_ptr,
                pending_sa_metrics=child_pending_metrics,
                vp_w=vp_w,
                vp_h=vp_h,
                subject_char_out=subject_char_out,
                inherited_char_id=effective_char_id,
                fallback_subject_ids=fallback_subject_ids,
                window_rect_out=window_rect_out,
                depth=depth + 1,
                sibling_index=ch_idx if use_grid_sibling_idx else None,
                index_named_sibling=(ch_idx in dup_grid_child_indices or is_intrigue_scheme_list),
                force_selected=(ch_idx == seg_active_child_idx),
                parent_wb=(
                    wb
                    if (cls == "CPdxGuiContainer" and name not in ("normal_trait", "virtue_trait", "sin_trait"))
                    else (parent_wb or wb)
                ) if (
                    "/council_position_tasks/" in low_cur
                    or "/potential_council_position_tasks/" in low_cur
                    or "/scheme_countermeasure_icons/" in low_cur
                    or "trait" in low_cur
                ) else wb,
            )
        if (
            extra_dropdown_popup
            and 0x10000 <= extra_dropdown_popup <= 0x7FFFFFFFFFFF
            and extra_dropdown_popup not in visited
            and extra_dropdown_popup not in children
        ):
            if dd_list_start_idx == -1:
                dd_list_start_idx = len(out_nodes)
            self._walk_container_nodes(
                extra_dropdown_popup,
                scale,
                nx,
                ny,
                cur_path,
                out_nodes,
                out_shortcuts,
                absorbed_ptrs,
                visited,
                suppress_buttons=False,
                in_scroll=now_in_scroll,
                in_button=child_in_button,
                has_active_halo=False,
                in_open_dropdown=True,
                attached_anchors=attached_anchors,
                ancestor_has_tooltip=eff_has_tt,
                shortcut_table=sc_table,
                focused_ptr=focused_ptr,
                editbox_focus_out=editbox_focus_out,
                scroll_area=None,
                pending_vp_ptr=0,
                pending_sa_metrics=None,
                vp_w=vp_w,
                vp_h=vp_h,
                subject_char_out=subject_char_out,
                inherited_char_id=effective_char_id,
                fallback_subject_ids=fallback_subject_ids,
                window_rect_out=None,
                depth=depth + 1,
                parent_wb=wb,
            )
        if cls == "CPdxGuiDropdown" and dd_open and dd_sel is not None and dd_list_start_idx >= 0:
            opt_indices = [
                k
                for k in range(dd_list_start_idx, len(out_nodes))
                if out_nodes[k].is_dropdown_option and out_nodes[k].interactive and out_nodes[k].label.strip()
            ]
            if 0 <= dd_sel < len(opt_indices):
                target_k = opt_indices[dd_sel]
                out_nodes[target_k] = replace(out_nodes[target_k], selected=True)

    def _read_gui_mgr_buf(self) -> bytes | None:
        return self._backend.read_bytes(self._gui_mgr_ptr, 0x400) or self._backend.read_bytes(self._gui_mgr_ptr, 0x260)

    def _extract_gui_mgr_context(self, mgr_buf: bytes) -> tuple[int, int, set[int], dict[int, str]]:
        """Extract hovered/focused widget pointers, native modal stack ancestors, and shortcut table."""
        hovered_id = 0
        if len(mgr_buf) >= self._off_hovered_widget + 8:
            hw = struct.unpack_from("<Q", mgr_buf, self._off_hovered_widget)[0]
            if 0x10000 <= hw <= 0x7FFFFFFFFFFF:
                hovered_id = hw

        focused_id = 0
        if len(mgr_buf) >= self._off_focused_widget + 8:
            fw = struct.unpack_from("<Q", mgr_buf, self._off_focused_widget)[0]
            if 0x10000 <= fw <= 0x7FFFFFFFFFFF:
                focused_id = fw

        modal_ptrs: set[int] = set()
        if len(mgr_buf) >= self._off_modal_stack_vec + 16:
            m_ptr = struct.unpack_from("<Q", mgr_buf, self._off_modal_stack_vec)[0]
            m_cap = struct.unpack_from("<I", mgr_buf, self._off_modal_stack_vec + 8)[0]
            m_cnt = struct.unpack_from("<I", mgr_buf, self._off_modal_stack_vec + 12)[0]
            if 0x10000 <= m_ptr <= 0x7FFFFFFFFFFF and 0 < m_cnt <= 256 and (m_cap == 0 or (m_cnt <= m_cap <= 1024)):
                n_mod = min(m_cnt, 16)
                arr = self._backend.read_bytes(m_ptr, n_mod * 8)
                if arr and len(arr) >= n_mod * 8:
                    for i in range(n_mod):
                        cur = struct.unpack_from("<Q", arr, i * 8)[0]
                        for _ in range(20):
                            if cur < 0x10000 or cur > 0x7FFFFFFFFFFF or cur in modal_ptrs:
                                break
                            modal_ptrs.add(cur)
                            p_raw = self._backend.read_bytes(cur + self._off_parent, 8)
                            if not p_raw or len(p_raw) < 8:
                                break
                            cur = struct.unpack("<Q", p_raw)[0]

        shortcut_table: dict[int, str] = {}
        if len(mgr_buf) >= self._off_shortcut_mgr + 8:
            sc_mgr_ptr = struct.unpack_from("<Q", mgr_buf, self._off_shortcut_mgr)[0]
            if 0x10000 <= sc_mgr_ptr <= 0x7FFFFFFFFFFF and self._off_shortcut_count >= self._off_shortcut_entries:
                hdr_sz = (self._off_shortcut_count - self._off_shortcut_entries) + 4
                hdr_buf = self._backend.read_bytes(sc_mgr_ptr + self._off_shortcut_entries, hdr_sz)
                if hdr_buf and len(hdr_buf) >= hdr_sz:
                    arr_ptr = struct.unpack_from("<Q", hdr_buf, 0)[0]
                    sc_cnt = struct.unpack_from("<I", hdr_buf, self._off_shortcut_count - self._off_shortcut_entries)[0]
                    cache_key = (int(self._validated_base), sc_mgr_ptr, arr_ptr, sc_cnt)
                    if cache_key == self._shortcut_cache_key and self._shortcut_cache_table:
                        shortcut_table = self._shortcut_cache_table
                    else:
                        shortcut_table = read_shortcut_table(
                            self._backend.read_bytes,
                            sc_mgr_ptr,
                            entries_off=self._off_shortcut_entries,
                            count_off=self._off_shortcut_count,
                            entry_cache=self._shortcut_entry_cache,
                        )
                        if shortcut_table:
                            self._shortcut_cache_key = cache_key
                            self._shortcut_cache_table = shortcut_table
                else:
                    shortcut_table = read_shortcut_table(
                        self._backend.read_bytes,
                        sc_mgr_ptr,
                        entries_off=self._off_shortcut_entries,
                        count_off=self._off_shortcut_count,
                        entry_cache=self._shortcut_entry_cache,
                    )

        return hovered_id, focused_id, modal_ptrs, shortcut_table

    def read_tooltip_only(self) -> str:
        """Read current live tooltip text from _tooltip_root_ and DefaultTooltipWidget."""
        with self._lock:
            return self._read_tooltip_only_locked()

    def _read_tooltip_only_locked(self) -> str:
        if self._closed:
            return ""
        if not self._backend.ensure_attached():
            self._reset_bind_state_locked()
            return ""
        status, _ = self._validate_and_bind()
        if status != ProviderStatus.READY:
            return ""

        mgr_buf = self._backend.read_bytes(self._gui_mgr_ptr, 0x260)
        if not mgr_buf:
            return ""

        roots: list[int] = []
        tt_root = struct.unpack_from("<Q", mgr_buf, self._off_tooltip_root)[0]
        if tt_root:
            roots.append(tt_root)

        vec_ptr = struct.unpack_from("<Q", mgr_buf, self._off_default_tt_vec)[0]
        vec_cap, vec_sz = struct.unpack_from("<II", mgr_buf, self._off_default_tt_vec + 8)
        if vec_ptr and 0 < vec_sz <= 16 and vec_sz <= vec_cap <= 64:
            arr = self._backend.read_bytes(vec_ptr, vec_sz * 8)
            if arr:
                for i in range(vec_sz):
                    roots.append(struct.unpack_from("<Q", arr, i * 8)[0])

        texts: list[str] = []
        absorbed: set[int] = set()
        for rptr in roots:
            texts.extend(self._collect_textbox_labels(rptr, absorbed, stop_at_nested_buttons=False))

        deduped: list[str] = []
        seen: set[str] = set()
        for t in texts:
            if t and t not in seen:
                seen.add(t)
                deduped.append(t)
        return ". ".join(deduped)

    def read_snapshot(
        self,
        include_labels: bool = False,
        hud_mode: bool = False,
        include_map_pins: bool | None = None,
    ) -> UISnapshot:
        """Read and classify the live CK3 GUI tree into an immutable UISnapshot."""
        with self._lock:
            return self._read_snapshot_locked(
                include_labels=include_labels,
                hud_mode=hud_mode,
                include_map_pins=include_map_pins,
            )

    def _read_snapshot_locked(
        self,
        include_labels: bool = False,
        hud_mode: bool = False,
        include_map_pins: bool | None = None,
    ) -> UISnapshot:
        self._snap_dc_pools.clear()
        self._snap_dc_dh_cache.clear()
        self._snap_dc_char_id_cache.clear()
        self._char_age_cache.clear()
        self._char_age_cache_day = -1
        self._snap_dc_entity_cache.clear()
        self._clear_snap_caches()
        self._snap_cache_active = True
        try:
            return self._read_snapshot_locked_inner(
                include_labels=include_labels,
                hud_mode=hud_mode,
                include_map_pins=include_map_pins,
            )
        finally:
            self._clear_snap_caches()

    def _read_snapshot_locked_inner(
        self,
        include_labels: bool = False,
        hud_mode: bool = False,
        include_map_pins: bool | None = None,
    ) -> UISnapshot:
        t_start = time.perf_counter()
        rpm_before = int(getattr(self._backend, "rpm_count", 0))
        if self._closed:
            return UISnapshot(status=ProviderStatus.NOT_RUNNING, error_detail="Lettore chiuso")
        if not self._backend.ensure_attached():
            self._reset_bind_state_locked()
            self._last_status = ProviderStatus.NOT_RUNNING
            self._last_hwnd = 0
            self._last_raw_containers = ()
            snap = UISnapshot(status=ProviderStatus.NOT_RUNNING, error_detail="ck3.exe non in esecuzione")
            self._last_snapshot = snap
            return snap

        t_bind0 = time.perf_counter()
        status, err = self._validate_and_bind()
        t_bind_ms = (time.perf_counter() - t_bind0) * 1000.0
        if status != ProviderStatus.READY:
            self._last_status = status
            self._last_raw_containers = ()
            snap = UISnapshot(
                status=status,
                pid=self._backend.pid,
                error_detail=err,
            )
            self._last_snapshot = snap
            self._last_perf_stats = {
                "t_attach_bind_ms": round(t_bind_ms, 2),
                "t_shortcuts_ms": 0.0,
                "t_tree_walk_ms": 0.0,
                "t_classify_ms": 0.0,
                "t_total_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
                "rpm_calls": int(getattr(self._backend, "rpm_count", 0)) - rpm_before,
            }
            return snap

        mgr_buf = self._read_gui_mgr_buf()
        if not mgr_buf:
            self._reset_bind_state_locked()
            self._last_status = ProviderStatus.READ_ERROR
            self._last_raw_containers = ()
            snap = UISnapshot(status=ProviderStatus.READ_ERROR, pid=self._backend.pid, error_detail="Errore lettura gui_mgr")
            self._last_snapshot = snap
            return snap

        t_sc0 = time.perf_counter()
        hovered_widget_id, focused_widget_id, modal_ptrs, shortcut_table = self._extract_gui_mgr_context(mgr_buf)
        t_sc_ms = (time.perf_counter() - t_sc0) * 1000.0

        t_walk0 = time.perf_counter()

        root_ptr = struct.unpack_from("<Q", mgr_buf, self._off_main_root)[0]
        root_wb, _ = self._read_widget(root_ptr)
        if not root_wb:
            self._last_status = ProviderStatus.READ_ERROR
            self._last_raw_containers = ()
            snap = UISnapshot(status=ProviderStatus.READ_ERROR, pid=self._backend.pid, error_detail="Errore lettura _root_")
            self._last_snapshot = snap
            return snap

        scale = struct.unpack_from("<f", root_wb, self._off_root_scale)[0]
        if not math.isfinite(scale) or not (0.2 <= scale <= 8.0):
            scale = 1.0
        _, _, root_lw, root_lh = self._read_local_rect(root_wb)
        vp_w = int(round(root_lw * scale)) if math.isfinite(root_lw) and root_lw > 10 else 0
        vp_h = int(round(root_lh * scale)) if math.isfinite(root_lh) and root_lh > 10 else 0

        hwnd = 0
        if self._hwnd_getter is not None:
            try:
                hwnd = int(self._hwnd_getter() or 0)
            except Exception:
                hwnd = 0
        if not hwnd:
            hwnd = find_ck3_hwnd(self._backend.pid)
        if hwnd and _U32.IsWindow(wt.HWND(hwnd)):
            cr = wt.RECT()
            if _U32.GetClientRect(wt.HWND(hwnd), ctypes.byref(cr)) and cr.right > 0 and cr.bottom > 0:
                vp_w = int(cr.right)
                vp_h = int(cr.bottom)

        containers: list[RawContainer] = []
        visited: set[int] = set()
        absorbed: set[int] = set()
        attached_anchors: dict[str, tuple[float, float]] = {}
        editbox_focus_out: list[bool] = []

        collect_pins = bool(self._map_pins_enabled or include_labels) if include_map_pins is None else bool(include_map_pins)
        map_pins: tuple[WidgetNode, ...] = ()
        for layer_ptr in self._get_children(root_wb):
            lwb, _ = self._read_widget(layer_ptr)
            if not lwb or (lwb[self._off_flags] & self._mask_hidden) != 0:
                continue
            lname = self._read_std_str(lwb, self._off_name) or ""
            ldx, ldy, _, _ = struct.unpack_from("<ffff", lwb, self._off_local_x)
            ldx = _finite_float(ldx, 0.0)
            ldy = _finite_float(ldy, 0.0)
            for child_ptr in self._get_children(lwb):
                cwb, _ = self._read_widget(child_ptr)
                if not cwb or (cwb[self._off_flags] & self._mask_hidden) != 0:
                    continue
                cname = self._read_std_str(cwb, self._off_name) or ""
                if lname == "_layer_" and cname == "layer_hbox":
                    if collect_pins:
                        map_pins = self._collect_middle_layer_pins(child_ptr, scale, ldx, ldy, vp_w, vp_h)
                    continue
                nodes: list[RawNode] = []
                shortcuts: list[str] = []
                track_cids = cname in ("character_window", "council_window", "court_window")
                subject_ids = [] if track_cids else None
                fallback_subject_ids = [] if cname == "character_window" else None
                win_rect_list: list[tuple[float, float, float, float]] = []
                self._walk_container_nodes(
                    child_ptr,
                    scale,
                    ldx,
                    ldy,
                    f"/{lname}",
                    nodes,
                    shortcuts,
                    absorbed,
                    visited,
                    suppress_buttons=False,
                    in_scroll=False,
                    attached_anchors=attached_anchors,
                    ancestor_has_tooltip=False,
                    shortcut_table=shortcut_table,
                    focused_ptr=focused_widget_id,
                    editbox_focus_out=editbox_focus_out,
                    vp_w=float(vp_w),
                    vp_h=float(vp_h),
                    subject_char_out=subject_ids,
                    fallback_subject_ids=fallback_subject_ids,
                    window_rect_out=win_rect_list,
                    depth=0,
                )
                if cname in ("council_window", "court_window", "character_window") and any(
                    nd.kind == WidgetKind.PORTRAIT and nd.character_id > 0 for nd in nodes
                ):
                    game_ymd = self._read_current_game_date_ymd()
                    if game_ymd is not None:
                        nodes = [
                            replace(nd, character_age=self._read_character_age(nd.character_id, game_ymd))
                            if nd.kind == WidgetKind.PORTRAIT and nd.character_id > 0 else nd
                            for nd in nodes
                        ]
                if nodes or shortcuts:
                    containers.append(
                        RawContainer(
                            container_id=child_ptr,
                            layer_name=lname,
                            root_name=cname,
                            nodes=tuple(nodes),
                            active_shortcuts=tuple(dict.fromkeys(shortcuts)),
                            is_native_modal=(child_ptr in modal_ptrs),
                            subject_char_id=self._unique_character_id(subject_ids or fallback_subject_ids) if cname == "character_window" else 0,
                            window_rect=win_rect_list[0] if win_rect_list else None,
                        )
                    )

        containers = self._apply_attached_anchor_offsets(
            containers, attached_anchors, scale, float(vp_w), float(vp_h)
        )
        t_walk_ms = (time.perf_counter() - t_walk0) * 1000.0
        # Persist raw containers and window geometry BEFORE classify_containers so partial
        # diagnostics still capture the live failing screen if classification raises.
        self._last_hwnd = hwnd
        self._last_viewport = (vp_w, vp_h)
        self._last_raw_containers = tuple(containers)
        self._last_raw_containers_seq += 1
        self._last_raw_containers_ts_ms = int(time.monotonic() * 1000)
        t_cls0 = time.perf_counter()
        screens, version_banner, hud_summary = classify_containers(
            containers,
            include_labels=include_labels,
            hud_mode=hud_mode,
        )
        t_cls_ms = (time.perf_counter() - t_cls0) * 1000.0
        self._last_perf_stats = {
            "t_attach_bind_ms": round(t_bind_ms, 2),
            "t_shortcuts_ms": round(t_sc_ms, 2),
            "t_tree_walk_ms": round(t_walk_ms, 2),
            "t_classify_ms": round(t_cls_ms, 2),
            "t_total_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
            "rpm_calls": int(getattr(self._backend, "rpm_count", 0)) - rpm_before,
        }
        toast_text = extract_toast_text(containers)
        (
            feed_messages,
            alert_count,
            diplomatic_count,
            alert_labels,
            diplomatic_labels,
        ) = self._extract_detailed_hud_telemetry(containers)
        banner = version_banner or hud_summary
        self._last_status = ProviderStatus.READY
        snap = UISnapshot(
            status=ProviderStatus.READY,
            pid=self._backend.pid,
            viewport_w=vp_w,
            viewport_h=vp_h,
            scale=scale,
            screens=screens,
            version_banner=banner,
            hwnd=hwnd,
            toast_text=toast_text,
            map_pins=map_pins,
            feed_messages=feed_messages,
            alert_count=alert_count,
            focused_widget_id=focused_widget_id,
            hovered_widget_id=hovered_widget_id,
            focused_is_editbox=bool(editbox_focus_out),
            diplomatic_count=diplomatic_count,
            alert_labels=alert_labels,
            diplomatic_labels=diplomatic_labels,
        )
        self._last_snapshot = snap
        return snap

    @staticmethod
    def _apply_attached_anchor_offsets(
        containers: list[RawContainer],
        attached_anchors: dict[str, tuple[float, float]],
        scale: float,
        vp_w: float = 0.0,
        vp_h: float = 0.0,
    ) -> list[RawContainer]:
        """Translate containers with attachto anchors (e.g. action_items verso suggestions_placer)."""
        anchor = attached_anchors.get("action_items")
        if anchor is None:
            return containers
        ax_px = anchor[0] * scale
        ay_px = anchor[1] * scale
        if not (math.isfinite(ax_px) and math.isfinite(ay_px)) or ax_px < 400.0:
            return containers

        out: list[RawContainer] = []
        for c in containers:
            if c.root_name != "action_items":
                out.append(c)
                continue
            needs_shift = any(
                n.client_point is not None and n.client_point.x < 0.0 for n in c.nodes
            ) or any(
                n.name == "suggestions_button" and n.client_point is not None and n.client_point.x < 300.0 * scale
                for n in c.nodes
            )
            if not needs_shift:
                out.append(c)
                continue
            shifted_nodes = []
            for n in c.nodes:
                new_sa = n.scroll_area
                if new_sa is not None:
                    ncl = new_sa.clip_left + ax_px
                    nct = new_sa.clip_top + ay_px
                    ncr = new_sa.clip_right + ax_px
                    ncb = new_sa.clip_bottom + ay_px
                    new_anchor = PdxGuiMemoryProvider._make_scroll_anchor(ncl, nct, ncr, ncb, vp_w, vp_h)
                    new_sa = replace(
                        new_sa,
                        clip_left=ncl,
                        clip_top=nct,
                        clip_right=ncr,
                        clip_bottom=ncb,
                        anchor_point=new_anchor,
                    )
                shifted_nodes.append(
                    replace(
                        n,
                        client_point=ScreenPoint(n.client_point.x + ax_px, n.client_point.y + ay_px)
                        if n.client_point is not None
                        else None,
                        sort_x=n.sort_x + ax_px,
                        sort_y=n.sort_y + ay_px,
                        scroll_area=new_sa,
                    )
                )
            new_rect = (
                (
                    c.window_rect[0] + ax_px,
                    c.window_rect[1] + ay_px,
                    c.window_rect[2] + ax_px,
                    c.window_rect[3] + ay_px,
                )
                if c.window_rect is not None
                else None
            )
            out.append(replace(c, nodes=tuple(shifted_nodes), window_rect=new_rect))
        return out

    @staticmethod
    def _classify_map_pin_kind(name: str, path: str) -> str:
        low = f"{name} {path}".lower()
        tokens = set(low.replace("/", "_").replace(" ", "_").split("_"))
        if any(k in low for k in ("combat", "battle")):
            return "Battaglia"
        if "siege" in low:
            return "Assedio"
        if any(k in low for k in ("unit_widget", "army")):
            return "Armata"
        if "rally_point" in low:
            return "Punto di Raduno"
        if "raidable" in low or "raid" in low:
            return "Razzia"
        if "trade_post" in low:
            return "Avamposto Commerciale"
        if "trade" in low or "market" in low:
            return "Mercato"
        if "silk_road" in low:
            return "Via della Seta"
        if "situation" in low:
            return "Situazione"
        if "activity" in low:
            return "Attività"
        if "travel" in low:
            return "Viaggio"
        if "epidemic" in low or "plague" in low:
            return "Epidemia"
        if "legend" in low:
            return "Leggenda"
        if "domicile" in low or "estate" in low or "adventurer_camp" in low or "camp" in tokens:
            return "Domicilio"
        if "great_project" in low or "radiance_value" in low:
            return "Grande Progetto"
        if "holy_site" in low:
            return "Luogo Sacro"
        if "holy_order" in low:
            return "Ordine Sacro"
        if "clerical_region" in low:
            return "Regione Clericale"
        if "religious_head" in low or "faith_rite_capitals" in low:
            return "Capo Religioso"
        if "task_contract" in low or "contract" in low:
            return "Contratto"
        if "special_building" in low:
            return "Edificio Speciale"
        if "unique_district" in low or "great_district" in low:
            return "Distretto Unico"
        if "top_produced_good" in low:
            return "Bene Prodotto"
        if "barterable_holding" in low:
            return "Baratto"
        if "migration_widget" in low:
            return "Migrazione"
        if "landless_rulers" in low or "flat_landless" in low:
            return "Avventuriero"
        if "confederation_icon" in low:
            return "Confederazione"
        if "admin_province" in low:
            return "Provincia Amministrativa"
        if "council_task" in low:
            return "Incarico del Consiglio"
        if "ford_widget" in low or "strait_widget" in low:
            return "Guado o Stretto"
        if "struggle" in low:
            return "Conflitto"
        if "holding_capital" in low or "realm_capital" in low or "title_capital" in low:
            return "Capitale"
        if "title_troop" in low or "men_at_arms_origin" in low:
            return "Truppe Titolari"
        if "embark" in low or "fleet" in low:
            return "Imbarco Flotta"
        return "Provincia"

    def _collect_middle_layer_pins(
        self,
        layer_hbox_ptr: int,
        scale: float,
        base_x: float,
        base_y: float,
        vp_w: int,
        vp_h: int,
    ) -> tuple[WidgetNode, ...]:
        """Collect distinct visible map pins under /_layer_/layer_hbox/layer_window/middle_layer."""
        hb_wb, _ = self._read_widget(layer_hbox_ptr)
        if not hb_wb:
            return ()
        hdx, hdy, _, _ = struct.unpack_from("<ffff", hb_wb, self._off_local_x)
        ax = base_x + _finite_float(hdx, 0.0)
        ay = base_y + _finite_float(hdy, 0.0)
        pins: list[WidgetNode] = []
        absorbed: set[int] = set()
        for win_ptr in self._get_children(hb_wb):
            wwb, _ = self._read_widget(win_ptr)
            if not wwb or (wwb[self._off_flags] & self._mask_hidden) != 0:
                continue
            wdx, wdy, _, _ = struct.unpack_from("<ffff", wwb, self._off_local_x)
            wx0 = ax + _finite_float(wdx, 0.0)
            wy0 = ay + _finite_float(wdy, 0.0)
            for ml_ptr in self._get_children(wwb):
                mwb, _ = self._read_widget(ml_ptr)
                if not mwb or (mwb[self._off_flags] & self._mask_hidden) != 0:
                    continue
                mname = self._read_std_str(mwb, self._off_name) or ""
                if mname not in ("middle_layer", "top_layer", "bottom_layer"):
                    continue
                mdx, mdy, _, _ = struct.unpack_from("<ffff", mwb, self._off_local_x)
                mx0 = wx0 + _finite_float(mdx, 0.0)
                my0 = wy0 + _finite_float(mdy, 0.0)
                for pin_idx, pin_ptr in enumerate(self._get_children(mwb), 1):
                    pwb, pcls = self._read_widget(pin_ptr)
                    if not pwb or (pwb[self._off_flags] & self._mask_hidden) != 0:
                        continue
                    pname = self._read_std_str(pwb, self._off_name) or ""
                    pdx, pdy, plw, plh = struct.unpack_from("<ffff", pwb, self._off_local_x)
                    pdx = _finite_float(pdx, 0.0)
                    pdy = _finite_float(pdy, 0.0)
                    plw = _finite_float(plw, 0.0)
                    plh = _finite_float(plh, 0.0)
                    if plw <= 0.0 or plh <= 0.0:
                        fw, fh = struct.unpack_from("<ff", pwb, self._off_fallback_w)
                        fw = _finite_float(fw, 0.0)
                        fh = _finite_float(fh, 0.0)
                        plw = plw if plw > 0.0 else max(fw, 32.0)
                        plh = plh if plh > 0.0 else max(fh, 32.0)
                    px = (mx0 + pdx + plw * 0.5) * scale
                    py = (my0 + pdy + plh * 0.5) * scale
                    if not (math.isfinite(px) and math.isfinite(py)):
                        continue
                    if vp_w > 0 and not (0.0 <= px < float(vp_w)):
                        continue
                    if vp_h > 0 and not (0.0 <= py < float(vp_h)):
                        continue
                    texts = self._collect_textbox_labels(pin_ptr, absorbed, stop_at_nested_buttons=False)
                    uniq_txt = list(dict.fromkeys(clean_jomini_text(t) for t in texts if t and t.strip()))
                    kind_lbl = self._classify_map_pin_kind(pname, mname)
                    if not uniq_txt and kind_lbl == "Provincia":
                        continue
                    title_txt = ", ".join(t for t in uniq_txt[:3] if t)
                    lbl = f"{kind_lbl}: {title_txt}" if title_txt else f"{kind_lbl} su mappa {pin_idx}"
                    pins.append(
                        WidgetNode(
                            widget_id=pin_ptr,
                            name=pname or kind_lbl.lower(),
                            class_name=pcls,
                            kind=WidgetKind.BUTTON,
                            label=lbl,
                            enabled=True,
                            visible=True,
                            interactive=True,
                            client_point=ScreenPoint(px, py),
                            width=plw * scale,
                            height=plh * scale,
                            zone_key="map_radar",
                            path=f"/_layer_/layer_hbox/layer_window/{mname}/{pname or pcls}",
                            sort_y=py,
                            sort_x=px,
                        )
                    )
        pins.sort(key=lambda w: (0 if not w.label.startswith("Provincia:") else 1, round(w.sort_y / 32.0), w.sort_x))
        return tuple(pins[:80])

    _FEED_NOISE_PATHS: tuple[str, ...] = (
        "/portrait_",
        "/portrait_head",
        "opinion",
        "button_dismiss",
        "coa_",
        "realm_shield",
    )
    _FEED_NUMERIC_RE = re.compile(r"[+\-]?\d+(?:[.,]\d+)?%?")

    @classmethod
    def _extract_detailed_hud_telemetry(
        cls,
        containers: list[RawContainer],
    ) -> tuple[tuple[str, ...], int, int, tuple[str, ...], tuple[str, ...]]:
        feed: list[str] = []
        alerts = 0
        diplomatic = 0
        alert_labels: list[str] = []
        diplo_labels: list[str] = []
        for c in containers:
            if c.root_name == "message_feed_widget":
                cards: list[dict[str, str]] = []
                card_index_by_base: dict[str, int] = {}
                loose_labels: list[str] = []
                for n in c.nodes:
                    if n.kind != WidgetKind.LABEL:
                        continue
                    p_low = n.path.lower()
                    if any(tok in p_low for tok in cls._FEED_NOISE_PATHS):
                        continue
                    txt = clean_jomini_text(n.label)
                    if not txt or cls._FEED_NUMERIC_RE.fullmatch(txt) or not any(ch.isalnum() for ch in txt):
                        continue
                    if n.name in ("title", "date", "text"):
                        base = n.path
                        for marker in ("/header", "/message_feed_text_area"):
                            idx = p_low.find(marker)
                            if idx != -1:
                                base = n.path[:idx]
                                break
                        else:
                            if "/" in n.path:
                                base = n.path.rsplit("/", 1)[0]
                        cidx = card_index_by_base.get(base)
                        if cidx is None or n.name in cards[cidx]:
                            cidx = len(cards)
                            cards.append({})
                            card_index_by_base[base] = cidx
                        cards[cidx][n.name] = txt
                    else:
                        loose_labels.append(txt)

                for card in cards:
                    title = card.get("title", "")
                    body = card.get("text", "")
                    date = card.get("date", "")
                    if title and body:
                        msg = body if body.lower().startswith(title.lower()) else f"{title}: {body}"
                    else:
                        msg = title or body
                    if not msg:
                        continue
                    if date and date not in msg:
                        msg = f"{msg} ({date})"
                    if msg not in feed:
                        feed.append(msg)

                for txt in loose_labels:
                    if txt not in feed:
                        feed.append(txt)
            elif c.root_name == "ingame_topbar":
                for n in c.nodes:
                    if n.name == "action_icon" and n.interactive:
                        low_p = (n.path or "").lower()
                        lbl = clean_jomini_text(n.label)
                        if "/diplomatic_items/" in low_p:
                            diplomatic += 1
                            if lbl and lbl != "Offerta diplomatica":
                                diplo_labels.append(lbl)
                        else:
                            alerts += 1
                            if lbl and lbl != "Avviso importante":
                                alert_labels.append(lbl)
        return tuple(feed), alerts, diplomatic, tuple(alert_labels), tuple(diplo_labels)

    @classmethod
    def _extract_live_hud_telemetry(cls, containers: list[RawContainer]) -> tuple[tuple[str, ...], int]:
        feed, alerts, _diplo, _al_lbls, _dp_lbls = cls._extract_detailed_hud_telemetry(containers)
        return feed, alerts

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        """Persist current snapshot as UTF-8 JSON for offline tests and diagnostics."""
        with self._lock:
            return self._dump_diagnostic_snapshot_locked(out_dir)

    def _dump_diagnostic_snapshot_locked(self, out_dir: str) -> str:
        snap = self.read_snapshot(include_labels=True)
        dest_dir = Path(out_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        out_path = dest_dir / f"ck3_snapshot_{ts}.json"
        payload = {
            "status": snap.status.value,
            "pid": snap.pid,
            "viewport": [snap.viewport_w, snap.viewport_h],
            "scale": snap.scale,
            "version_banner": snap.version_banner,
            "error_detail": snap.error_detail,
            "screens": [
                {
                    "dialog_id": hex(s.dialog_id),
                    "screen_key": s.screen_key,
                    "title": s.title,
                    "is_modal": s.is_modal,
                    "summary_text": redact_summary_text(s),
                    "active_shortcuts": list(s.active_shortcuts),
                    "narrative_texts": list(s.narrative_texts),
                    "zones": [
                        {
                            "key": z.key,
                            "title": z.title,
                            "scrollable": z.scrollable,
                            "items": [
                                {
                                    "widget_id": hex(it.widget_id),
                                    "name": it.name,
                                    "class_name": it.class_name,
                                    "kind": it.kind.value,
                                    "label": it.label,
                                    "enabled": it.enabled,
                                    "selected": it.selected,
                                    "point": [round(it.client_point.x, 1), round(it.client_point.y, 1)]
                                    if it.client_point
                                    else None,
                                    "size": [round(it.width, 1), round(it.height, 1)],
                                    "path": it.path,
                                }
                                for it in z.items
                            ],
                        }
                        for z in s.zones
                    ],
                }
                for s in snap.screens
            ],
        }
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return str(out_path)
