# -*- coding: UTF-8 -*-
"""Regression and contract tests for v1.5.0: schema v2 verifier, native controls, shortcuts, focus, and 0ms tooltips."""

from __future__ import annotations

import ast
import configparser
import json
from pathlib import Path
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
TOOLS_DIR = PROJECT_ROOT / "tools"
for _p in (ADDON_ROOT, TESTS_DIR, TOOLS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import extract_pdxgui_schema as eps  # noqa: E402
from appModules.ck3_core import ADDON_VERSION  # noqa: E402
from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawNode,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.quick_navigator import build_quick_nav_model  # noqa: E402
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline, format_widget_announcement  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import DEFAULT_SCHEMA_PATH, PdxGuiMemoryProvider  # noqa: E402
from appModules.ck3_platform.pdxgui_structures import format_sdl_key_combo  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeSpeechSink  # noqa: E402
from test_pdxgui_reader_mock import FakeMemoryBackend, _write_cpdxarray, _write_msvc_std_str  # noqa: E402


class _TrackingHoverExecutor(FakeExecutor):
    def __init__(self) -> None:
        super().__init__()
        self.hover_calls: int = 0
        self.hover_results: list[str] = []

    def hover_for_tooltip(self, widget, tooltip_reader_fn, on_result_cb, fast_mode: bool = False) -> bool:
        self.hover_calls += 1
        res = tooltip_reader_fn()
        self.hover_results.append(res)
        on_result_cb(res)
        return True


def _add_rtti_class(
    be: FakeMemoryBackend,
    base: int,
    class_name: str,
    td_rva: int,
    col_rva: int,
    vt_meta_rva: int,
) -> int:
    td_buf = bytearray(96)
    raw_rtti = f".?AV{class_name}@@\x00".encode("ascii")
    td_buf[16 : 16 + len(raw_rtti)] = raw_rtti
    be.write_at(base + td_rva, bytes(td_buf))
    col_addr = base + col_rva
    be.write_at(col_addr, struct.pack("<IIIIII", 1, 0, 0, td_rva, 0, col_rva))
    meta_addr = base + vt_meta_rva
    be.write_at(meta_addr, struct.pack("<QQ", col_addr, 0))
    return meta_addr + 8


def _build_v150_ram_rig(*, strict_tooltip: bool = True):
    schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
    base = 0x140000000
    be = FakeMemoryBackend(exe_base=base)
    be.strict_tooltip_presence = strict_tooltip

    hdr = bytearray(0x1000)
    hdr[:2] = b"MZ"
    struct.pack_into("<I", hdr, 0x3C, 0x80)
    hdr[0x80:0x84] = b"PE\x00\x00"
    struct.pack_into("<I", hdr, 0x80 + 8, int(schema["pe_metadata"]["time_date_stamp"], 16))
    struct.pack_into("<I", hdr, 0x80 + 4 + 20 + 56, int(schema["pe_metadata"]["size_of_image"], 16))
    be.write_at(base, bytes(hdr))

    vts = {name: base + int(rva, 16) for name, rva in schema["vtable_rvas"].items()}
    # Ensure dynamic fallback RTTI still works even if classes were absent
    coa_btn_vt = vts.get("CGuiGfxTypeCoatOfArmsButton") or _add_rtti_class(
        be, base, "CGuiGfxTypeCoatOfArmsButton", 0x05210000, 0x05210100, 0x05210200
    )
    coa_vt = vts.get("CGuiGfxTypeCoatOfArms") or _add_rtti_class(
        be, base, "CGuiGfxTypeCoatOfArms", 0x05211000, 0x05211100, 0x05211200
    )
    ppie_vt = vts.get("CGuiGfxTypeProgressPie") or _add_rtti_class(
        be, base, "CGuiGfxTypeProgressPie", 0x05212000, 0x05212100, 0x05212200
    )
    chk_gfx_vt = vts.get("CPdxGuiGfxTypeCheckButton") or _add_rtti_class(
        be, base, "CPdxGuiGfxTypeCheckButton", 0x05213000, 0x05213100, 0x05213200
    )
    updown_gfx_vt = vts.get("CPdxGuiGfxTypeUpDownFramedPushButton") or _add_rtti_class(
        be, base, "CPdxGuiGfxTypeUpDownFramedPushButton", 0x05214000, 0x05214100, 0x05214200
    )
    toggle_gfx_vt = vts.get("CPdxGuiGfxTypeTogglePushButton") or _add_rtti_class(
        be, base, "CPdxGuiGfxTypeTogglePushButton", 0x05215000, 0x05215100, 0x05215200
    )

    def mk_gfx(vt: int, *, gframe: int = 1, updown_down: int = 0, toggle_down: int = 0) -> int:
        g = be.alloc(0x280)
        be.write_u64(g, 0, vt)
        be.write_u32(g, 0x11C, gframe)
        be._mem[g][0x270] = updown_down
        be._mem[g][0x27C] = toggle_down
        return g

    def mk_tt_obj(main: str = "", delayed: str = "", disabled: str = "") -> int:
        obj = be.alloc(0x70)
        if main:
            _write_msvc_std_str(be, obj, 0x10, main)
        if delayed:
            _write_msvc_std_str(be, obj, 0x30, delayed)
        if disabled:
            _write_msvc_std_str(be, obj, 0x50, disabled)
        return obj

    def mk_data_handler(lazy_count: int) -> int:
        dh = be.alloc(0x60)
        be.write_u32(dh, 0x54, lazy_count)
        return dh

    def mk_w(
        cls_name: str,
        name: str,
        *,
        size: int = 0x920,
        x: float = 40.0,
        y: float = 40.0,
        w: float = 180.0,
        h: float = 36.0,
        flags_d0: int = 0x00,
        flags_d1: int = 0x00,
        gfx_ptr: int = 0,
        text: str = "",
        sc_name: str = "",
        sc_id: int = -1,
        tt_ptr: int = 0,
        tt_desc: int = 0,
        dh_ptr: int = 0,
    ) -> int:
        p = be.alloc(size)
        be.write_u64(p, 0, vts[cls_name])
        be._mem[p][0xD0] = flags_d0
        if size > 0xD1:
            be._mem[p][0xD1] = flags_d1
        if gfx_ptr:
            be.write_u64(p, 0xC8, gfx_ptr)
        if dh_ptr:
            be.write_u64(p, 0xE0, dh_ptr)
        struct.pack_into("<ffff", be._mem[p], 0x120, float(x), float(y), float(w), float(h))
        _write_msvc_std_str(be, p, 0x1B8, name)
        if tt_ptr and size >= 0x210:
            be.write_u64(p, 0x200, tt_ptr)
        if tt_desc and size >= 0x210:
            be.write_u64(p, 0x208, tt_desc)
        if sc_name and size >= 0x360:
            _write_msvc_std_str(be, p, 0x338, sc_name)
        if size >= 0x360:
            struct.pack_into("<i", be._mem[p], 0x358, sc_id)
        if text and size >= 0x480:
            _write_msvc_std_str(be, p, 0x450, text)
        return p

    def link(parent: int, children: list[int]) -> None:
        _write_cpdxarray(be, parent, 0xF0, children)
        for ch in children:
            be.write_u64(ch, 0xE8, parent)

    # ShortcutManager with 4 entries (mouse button bit31, F2, Control+S, Alt+A)
    sc_mgr = be.alloc(0x80)
    sc_entries: list[int] = []
    for keycode, mods in (
        (-1, 0),                      # 0: mouse-only (must return empty)
        (0x40000000 | 59, 0),         # 1: F2
        (ord("s"), 0x00C0),           # 2: Control più S
        (ord("a"), 0x0300),           # 3: Alt più A
    ):
        e_ptr = be.alloc(0x20)
        kbuf = be.alloc(8)
        struct.pack_into("<iI", be._mem[kbuf], 0, keycode, mods)
        be.write_u64(e_ptr, 0x00, kbuf)
        be.write_u32(e_ptr, 0x08, 1)
        be.write_u32(e_ptr, 0x0C, 1)
        sc_entries.append(e_ptr)
    arr_sc = be.alloc(len(sc_entries) * 8)
    for idx, ep in enumerate(sc_entries):
        be.write_u64(arr_sc, idx * 8, ep)
    be.write_u64(sc_mgr, 0x68, arr_sc)
    be.write_u32(sc_mgr, 0x74, len(sc_entries))

    layer_root = mk_w("CPdxGuiWidget", "_layer_")
    main_root = mk_w("CPdxGuiWidget", "_root_", x=0, y=0, w=1920, h=1080)
    struct.pack_into("<f", be._mem[main_root], 0x110, 1.0)
    tt_root = mk_w("CPdxGuiWidget", "_tooltip_root_")

    gui_mgr = be.alloc(0x400)
    be.write_u64(gui_mgr, 0xC8, layer_root)
    be.write_u64(gui_mgr, 0xD0, main_root)
    be.write_u64(gui_mgr, 0xD8, tt_root)
    be.write_u64(gui_mgr, 0x3E8, sc_mgr)
    be.write_at(base + int(schema["gui_mgr_rva"], 16), struct.pack("<Q", gui_mgr))

    return schema, be, vts, gui_mgr, main_root, mk_w, mk_gfx, mk_tt_obj, mk_data_handler, link, {
        "coa_btn_vt": coa_btn_vt,
        "coa_vt": coa_vt,
        "ppie_vt": ppie_vt,
        "chk_gfx_vt": chk_gfx_vt,
        "updown_gfx_vt": updown_gfx_vt,
        "toggle_gfx_vt": toggle_gfx_vt,
    }


class TestV150NativeEngineAndSchemaVerifier(unittest.TestCase):
    def test_schema_v2_extract_and_fail_closed_verification(self) -> None:
        schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema.get("schema_version"), 4)
        for k in ("hovered_widget", "focused_widget", "modal_stack_vec", "shortcut_mgr"):
            self.assertIn(k, schema["gui_mgr_offsets"])
        for k in ("scrollbar_val", "scrollbar_min", "scrollbar_max", "checkbutton_checked_bool", "dropdown_open_bool"):
            self.assertIn(k, schema["control_offsets"])

        ck3_dir = eps._resolve_default_ck3_dir()
        exe_path = ck3_dir / "binaries" / "ck3.exe"
        if exe_path.exists():
            pe = eps.PeImageInfo(exe_path.read_bytes())
            toks = eps.extract_clausewitz_token_map(pe)
            self.assertGreater(len(toks), 1000)
            verified = eps.verify_and_extract_offsets(pe, schema["vtable_rvas"], toks)
            self.assertEqual(verified["scrollbar_val"], 0x418)
            self.assertEqual(verified["checkbutton_checked_bool"], 0x918)

            # Fail-closed check: shifting CPdxGuiScrollBar vtable away from valid code must raise RuntimeError
            bad_vts = dict(schema["vtable_rvas"])
            bad_vts["CPdxGuiScrollBar"] = "0x100"
            with self.assertRaises(RuntimeError):
                eps.verify_and_extract_offsets(pe, bad_vts, toks)

    def test_scrollbar_0x418_coat_of_arms_progress_pie_and_native_booleans(self) -> None:
        _schema, be, _vts, _gm, main_root, mk_w, mk_gfx, _mtt, _mdh, link, extra_vts = _build_v150_ram_rig()

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        panel = mk_w("CPdxGuiWindow", "character_window", x=20, y=20, w=900, h=700)

        # 1. Valid ScrollBar at 0x418/0x41C/0x420
        sb_ok = mk_w("CPdxGuiScrollBar", "setting_value_scrollbar", y=60)
        struct.pack_into("<fff", be._mem[sb_ok], 0x418, 60.0, 0.0, 100.0)
        # 2. Legacy stale-offset ScrollBar (only 0x424/0x458 written, 0x418..0x420 all zeros -> max==min -> ignored!)
        sb_stale = mk_w("CPdxGuiScrollBar", "setting_stale_scrollbar", y=100)
        struct.pack_into("<fff", be._mem[sb_stale], 0x424, 0.0, 1.0, 100.0)
        struct.pack_into("<f", be._mem[sb_stale], 0x458, 80.0)

        # 3. CoatOfArmsButton (PushButton with [gfx] == CGuiGfxTypeCoatOfArmsButton) & static CoatOfArms
        coa_btn = mk_w("CPdxGuiPushButton", "coa_primary", y=140, gfx_ptr=mk_gfx(extra_vts["coa_btn_vt"]))
        coa_lbl = mk_w("CPdxGuiIcon", "dynasty_coa", y=180, gfx_ptr=mk_gfx(extra_vts["coa_vt"]))

        # 4. ProgressPie (ProgressBar with [gfx] == CGuiGfxTypeProgressPie)
        ppie = mk_w("CPdxGuiProgressBar", "progress", y=220, gfx_ptr=mk_gfx(extra_vts["ppie_vt"]))
        struct.pack_into("<fff", be._mem[ppie], 0x3B8, 65.0, 0.0, 100.0)

        # 5. Native booleans: CheckButton (+0x918=1 even when gframe=1), UpDown (+0x270=1), Toggle (+0x27C=1)
        chk = mk_w("CPdxGuiCheckButton", "cb_auto", y=260, gfx_ptr=mk_gfx(extra_vts["chk_gfx_vt"], gframe=1))
        be._mem[chk][0x918] = 1
        chk_tb = mk_w("CPdxGuiTextbox", "", text="Autosalvataggio")
        link(chk, [chk_tb])

        updown = mk_w("CPdxGuiPushButton", "tab_updown", y=300, gfx_ptr=mk_gfx(extra_vts["updown_gfx_vt"], gframe=1, updown_down=1))
        link(updown, [mk_w("CPdxGuiTextbox", "", text="Famiglia")])

        tgl = mk_w("CPdxGuiPushButton", "btn_toggle", y=340, gfx_ptr=mk_gfx(extra_vts["toggle_gfx_vt"], gframe=1, toggle_down=1))
        link(tgl, [mk_w("CPdxGuiTextbox", "", text="Modalità Mappa")])

        link(panel, [sb_ok, sb_stale, coa_btn, coa_lbl, ppie, chk, updown, tgl])
        link(win_layer, [panel])
        link(main_root, [win_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap = prov.read_snapshot(include_labels=True)
        finally:
            prov.close()

        scr = snap.find_screen("character_window")
        self.assertIsNotNone(scr)
        by_name = {w.name: w for w in scr.all_items}

        self.assertEqual(by_name["setting_value_scrollbar"].progress_val, 60.0)
        self.assertIsNone(by_name["setting_stale_scrollbar"].progress_val)

        self.assertEqual(by_name["coa_primary"].kind, WidgetKind.PORTRAIT)
        self.assertEqual(by_name["coa_primary"].class_name, "CGuiGfxTypeCoatOfArmsButton")
        self.assertEqual(by_name["coa_primary"].label, "Stemma Titolo o Casata")
        self.assertEqual(by_name["dynasty_coa"].kind, WidgetKind.LABEL)
        self.assertEqual(by_name["dynasty_coa"].label, "Stemma")

        self.assertIn("Avanzamento: 65%", by_name["progress"].label)
        self.assertTrue(by_name["cb_auto"].selected)
        self.assertTrue(by_name["tab_updown"].selected)
        self.assertTrue(by_name["btn_toggle"].selected)

    def test_native_dropdown_detached_popup_and_native_modal_priority(self) -> None:
        _schema, be, _vts, gui_mgr, main_root, mk_w, _mgfx, _mtt, _mdh, link, _ev = _build_v150_ram_rig()

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        custom_modal = mk_w("CPdxGuiWindow", "custom_native_modal", x=100, y=100, w=700, h=500)

        dd = mk_w("CPdxGuiDropdown", "filter_dropdown", y=80)
        be._mem[dd][0x410] = 1
        struct.pack_into("<i", be._mem[dd], 0x42C, 1)
        dd_lbl = mk_w("CPdxGuiTextbox", "", text="Ordina per Età")
        link(dd, [dd_lbl])

        # Detached popup ScrollArea NOT in dd's children list, only referenced via dd + 0x3F8
        detached_popup = mk_w("CPdxGuiScrollArea", "detached_dd_popup", y=120, w=220, h=140)
        opt1 = mk_w("CPdxGuiPushButton", "", y=10)
        opt2 = mk_w("CPdxGuiPushButton", "", y=50)
        link(opt1, [mk_w("CPdxGuiTextbox", "", text="Nome")])
        link(opt2, [mk_w("CPdxGuiTextbox", "", text="Età")])
        link(detached_popup, [opt1, opt2])
        be.write_u64(dd, 0x3F8, detached_popup)

        link(custom_modal, [dd])
        link(win_layer, [custom_modal])
        link(main_root, [win_layer])

        # Register custom_modal in gui_mgr + 0x298 modal_stack_vec
        _write_cpdxarray(be, gui_mgr, 0x298, [custom_modal])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap = prov.read_snapshot(include_labels=False)
        finally:
            prov.close()

        # Dropdown popup has prio -1 above native modal prio 0!
        self.assertGreaterEqual(len(snap.screens), 2)
        self.assertTrue(snap.screens[0].screen_key.startswith("dropdown_popup_"))
        self.assertEqual([w.label for w in snap.screens[0].all_items], ["Nome", "Età"])

        modal_scr = snap.find_screen("custom_native_modal")
        self.assertIsNotNone(modal_scr)
        self.assertTrue(modal_scr.is_modal)
        dd_node = next(w for w in modal_scr.all_items if w.kind == WidgetKind.DROPDOWN)
        self.assertTrue(dd_node.dropdown_open)
        self.assertEqual(dd_node.dropdown_selected_index, 1)
        self.assertIn("menu a tendina aperto", format_widget_announcement(dd_node))

    def test_0ms_static_tooltips_ancestor_lazy_inheritance_and_hovered_guard(self) -> None:
        _schema, be, _vts, gui_mgr, main_root, mk_w, _mgfx, mk_tt_obj, mk_data_handler, link, _ev = _build_v150_ram_rig(
            strict_tooltip=True
        )

        # Static tooltips on enabled & disabled buttons + no-tooltip button + lazy-parent button
        btn_static = mk_w(
            "CPdxGuiPushButton",
            "trait_icon_btn",
            y=50,
            flags_d1=0x40,
            tt_ptr=mk_tt_obj(main="Coraggioso: +2 Marziale"),
            dh_ptr=mk_data_handler(0),
        )
        btn_disabled_tt = mk_w(
            "CPdxGuiPushButton",
            "disabled_action",
            y=90,
            flags_d0=0x06,
            flags_d1=0x40,
            tt_ptr=mk_tt_obj(main="Dichiara guerra", disabled="Manca casus belli"),
            dh_ptr=mk_data_handler(0),
        )
        link(btn_disabled_tt, [mk_w("CPdxGuiTextbox", "", text="Dichiara guerra")])

        btn_no_tt = mk_w("CPdxGuiPushButton", "plain_btn", y=130, flags_d1=0x00)
        link(btn_no_tt, [mk_w("CPdxGuiTextbox", "", text="Semplice")])

        parent_lazy = mk_w("CPdxGuiButtonGroup", "lazy_grp", y=170, flags_d1=0x40, dh_ptr=mk_data_handler(1))
        child_under_lazy = mk_w("CPdxGuiPushButton", "trait_icon", y=180, flags_d1=0x00)
        child_leaf = mk_w("CPdxGuiTextbox", "", text="")
        link(child_under_lazy, [child_leaf])
        link(parent_lazy, [child_under_lazy])

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        panel = mk_w("CPdxGuiWindow", "jomini_settings_window", x=20, y=20, w=800, h=600)
        link(panel, [btn_static, btn_disabled_tt, btn_no_tt, parent_lazy])
        link(win_layer, [panel])
        link(main_root, [win_layer])

        # Setup live tooltip root
        tt_tb = mk_w("CPdxGuiTextbox", "tip_body", text="Tooltip live aggiornato")
        tt_root_ptr = struct.unpack_from("<Q", be._mem[gui_mgr], 0xD8)[0]
        link(tt_root_ptr, [tt_tb])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        sink = FakeSpeechSink()
        exe = _TrackingHoverExecutor()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))
        snap = ctrl.poll_once()
        self.assertIsNotNone(snap)

        # Test 0 ms static tooltip on read_tooltip and disabled activation (ZERO hover calls!)
        sink.speeches.clear()
        ctrl.dispatch_action("read_tooltip")  # on btn_static (or first item)
        scr = ctrl._select_active_screen(snap)
        by_name = {w.name: (idx, w) for idx, w in enumerate(scr.zones[0].items)}

        idx_static, w_static = by_name["trait_icon_btn"]
        self.assertEqual(w_static.tooltip, "Coraggioso: +2 Marziale")
        ctrl._set_cursor(scr.screen_key, 0, idx_static)
        sink.speeches.clear()
        ctrl.dispatch_action("read_tooltip")
        self.assertEqual(exe.hover_calls, 0)
        self.assertIn("Coraggioso: +2 Marziale", sink.speeches[-1][0])

        idx_dis, w_dis = by_name["disabled_action"]
        self.assertEqual(w_dis.tooltip, "Manca casus belli")
        ctrl._set_cursor(scr.screen_key, 0, idx_dis)
        sink.speeches.clear()
        ctrl.dispatch_action("activate")
        self.assertEqual(exe.hover_calls, 0)
        self.assertTrue(any("Motivo: Manca casus belli" in s[0] for s in sink.speeches))

        idx_none, w_none = by_name["plain_btn"]
        self.assertFalse(w_none.has_tooltip)
        ctrl._set_cursor(scr.screen_key, 0, idx_none)
        sink.speeches.clear()
        ctrl.dispatch_action("read_tooltip")
        self.assertEqual(exe.hover_calls, 0)
        self.assertIn("Nessun tooltip disponibile", sink.speeches[-1][0])

        # Ancestor lazy inheritance: child_under_lazy inherits has_tooltip=True from parent_lazy
        self.assertTrue(by_name["lazy_grp"][1].has_tooltip)

        # Hover guardrail: initial_hov == stale widget -> first 2 reads return "" until hovered enters descendant
        be.write_u64(gui_mgr, 0xF8, btn_no_tt)
        reader_fn = ctrl._make_verified_tooltip_reader(parent_lazy)
        self.assertEqual(reader_fn(), "")  # call 1: still on initial stale btn_no_tt
        self.assertEqual(reader_fn(), "")  # call 2: still on initial stale btn_no_tt
        be.write_u64(gui_mgr, 0xF8, child_leaf)
        self.assertEqual(reader_fn(), "Tooltip live aggiornato")  # call 3 / descendant match!
        prov.close()

    def test_shortcuts_editbox_focus_passthrough_and_auto_exit(self) -> None:
        self.assertEqual(format_sdl_key_combo(-1, 0), "")
        self.assertEqual(format_sdl_key_combo(0x40000000 | 59, 0), "F2")
        self.assertEqual(format_sdl_key_combo(ord("s"), 0x00C0), "Control più S")
        self.assertEqual(format_sdl_key_combo(ord("a"), 0x0300), "Alt più A")

        _schema, be, _vts, gui_mgr, main_root, mk_w, _mgfx, _mtt, _mdh, link, _ev = _build_v150_ram_rig()
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        panel = mk_w("CPdxGuiWindow", "find_title_view", x=20, y=20, w=800, h=600)

        eb = mk_w("CPdxGuiEditbox", "search_edit", y=40, text="Roma")
        be._mem[eb][0x4AF] = 1
        pw_eb = mk_w("CPdxGuiEditbox", "password_edit", y=65, text="********")
        be._mem[pw_eb][0x60B] = 1
        be._mem[pw_eb][0x5C0:0x5E0] = b"Segreto1\x00" + b"\x00" * 7 + struct.pack("<QQ", 8, 15)
        btn_f2 = mk_w("CPdxGuiPushButton", "btn_realm", y=90, sc_name="realm", sc_id=1)
        link(btn_f2, [mk_w("CPdxGuiTextbox", "", text="Il Mio Reame")])
        btn_save = mk_w("CPdxGuiPushButton", "btn_save", y=130, sc_name="quick_save", sc_id=2)
        link(btn_save, [mk_w("CPdxGuiTextbox", "", text="Salva")])

        link(panel, [eb, pw_eb, btn_f2, btn_save])
        link(win_layer, [panel])
        link(main_root, [win_layer])
        be.write_u64(gui_mgr, 0x100, eb)

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        sink = FakeSpeechSink()
        exe = FakeExecutor()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))
        snap = ctrl.poll_once()
        self.assertTrue(snap.focused_is_editbox)
        self.assertEqual(snap.focused_widget_id, eb)

        scr = ctrl._select_active_screen(snap)
        eb_node = next(w for w in scr.all_items if w.name == "search_edit")
        pw_node = next(w for w in scr.all_items if w.name == "password_edit")
        f2_node = next(w for w in scr.all_items if w.name == "btn_realm")
        self.assertIn("campo testo attivo", format_widget_announcement(eb_node))
        self.assertEqual(pw_node.edit_text, "protetto, 8 caratteri")
        self.assertNotIn("Segreto1", pw_node.edit_text)
        self.assertNotIn("Segreto1", format_widget_announcement(pw_node))
        self.assertEqual(f2_node.shortcut_hint, "F2")
        self.assertIn("tasto F2", format_widget_announcement(f2_node))
        qn = build_quick_nav_model(scr)
        self.assertTrue(any("tasto F2" in e.display_label for e in qn.entries))

        # Move NVDA cursor to search_box zone where Editbox has native focus: Home/End pass through (False), DownArrow navigates (True)
        sb_z = next(idx for idx, z in enumerate(scr.zones) if any(w.kind == WidgetKind.EDIT for w in z.items))
        ctrl._set_cursor(scr.screen_key, sb_z, 0)
        self.assertFalse(ctrl.dispatch_action("first_item"))
        self.assertFalse(ctrl.dispatch_action("last_item"))
        self.assertTrue(ctrl.dispatch_action("next_item"))

        # Simulate entering editing_mode via activate (grace window protects against stale pre-click focus)
        ctrl._set_cursor(scr.screen_key, sb_z, 0)
        ctrl.dispatch_action("activate")
        self.assertTrue(ctrl.editing_mode)
        be._mem[eb][0x4AF] = 0
        be.write_u64(gui_mgr, 0x100, btn_save)
        ctrl.poll_once()
        # Still inside 350ms grace window -> editing_mode preserved
        self.assertTrue(ctrl.editing_mode)
        # Once grace expires, stale non-editbox focus exits editing_mode automatically
        ctrl._editing_grace_until_ms = 0
        ctrl.poll_once()
        self.assertFalse(ctrl.editing_mode)

        # Closed provider must never re-attach on background tooltip/snapshot reads
        prov.close()
        self.assertEqual(prov.read_tooltip_only(), "")
        self.assertEqual(prov.read_snapshot().status, ProviderStatus.NOT_RUNNING)

    def test_hover_executor_with_non_empty_stale_tip_and_dropdown_trigger_isolation(self) -> None:
        from appModules.ck3_platform.action_executor import Win32ActionExecutor

        _schema, be, _vts, gui_mgr, main_root, mk_w, _mgfx, _mtt, _mdh, link, _ev = _build_v150_ram_rig()
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        panel = mk_w("CPdxGuiWindow", "jomini_settings_window", x=20, y=20, w=800, h=600)

        prev_btn = mk_w("CPdxGuiPushButton", "prev_btn", x=50, y=50)
        target_btn = mk_w("CPdxGuiPushButton", "target_btn", x=250, y=50)
        link(prev_btn, [mk_w("CPdxGuiTextbox", "", text="Precedente")])
        link(target_btn, [mk_w("CPdxGuiTextbox", "", text="Bersaglio")])

        # Dropdown with a direct trigger PushButton child AND a ScrollArea options child
        dd = mk_w("CPdxGuiDropdown", "lang_dd", x=50, y=140)
        be._mem[dd][0x410] = 1
        trigger_btn = mk_w("CPdxGuiPushButton", "dd_trigger", x=0, y=0)
        link(trigger_btn, [mk_w("CPdxGuiTextbox", "", text="Italiano")])
        dd_list = mk_w("CPdxGuiScrollArea", "active_listbox", x=0, y=40, w=200, h=120)
        opt_it = mk_w("CPdxGuiPushButton", "", x=0, y=0)
        opt_en = mk_w("CPdxGuiPushButton", "", x=0, y=40)
        link(opt_it, [mk_w("CPdxGuiTextbox", "", text="Italiano")])
        link(opt_en, [mk_w("CPdxGuiTextbox", "", text="Inglese")])
        link(dd_list, [opt_it, opt_en])
        link(dd, [trigger_btn, dd_list])

        link(panel, [prev_btn, target_btn, dd])
        link(win_layer, [panel])
        link(main_root, [win_layer])

        tt_tb = mk_w("CPdxGuiTextbox", "tip_body", text="Tooltip vecchio stantio")
        tt_root_ptr = struct.unpack_from("<Q", be._mem[gui_mgr], 0xD8)[0]
        link(tt_root_ptr, [tt_tb])
        be.write_u64(gui_mgr, 0xF8, prev_btn)

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        snap = prov.read_snapshot(include_labels=False)
        dd_popup = next(s for s in snap.screens if s.screen_key.startswith("dropdown_popup_"))
        self.assertEqual([w.label for w in dd_popup.all_items], ["Italiano", "Inglese"])

        # Exercise Win32ActionExecutor.hover_for_tooltip synchronously with _make_verified_tooltip_reader
        sink = FakeSpeechSink()
        exe = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=False)
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink))
        ctrl._last_snapshot = snap
        target_node = next(w for w in snap.find_screen("jomini_settings_window").all_items if w.name == "target_btn")
        results: list[str] = []
        reader_fn = ctrl._make_verified_tooltip_reader(target_node.widget_id)
        # stale_tip ("Tooltip vecchio stantio") must NOT be poisoned to ""!
        # Since _tooltip_root_ never changes from stale_tip, hover_for_tooltip must return "" (not stale_tip).
        exe.hover_for_tooltip(target_node, reader_fn, results.append, fast_mode=True)
        self.assertEqual(results, [""])
        exe.close()
        prov.close()

    def test_transparent_dropdown_and_new_subwindow_autofocus(self) -> None:
        from appModules.ck3_core.models import ScreenDialog, ScreenZone, UISnapshot, WidgetNode

        _schema, be, _vts, _gm, main_root, mk_w, _mgfx, _mtt, _mdh, link, _ev = _build_v150_ram_rig()
        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        panel = mk_w("CPdxGuiWindow", "marriage_interaction_window", x=20, y=20, w=800, h=600)
        # Transparent dropdown (flags_d0=0x20) and zero-hitbox dropdown with children must not raise UnboundLocalError
        dd_trans = mk_w("CPdxGuiDropdown", "sort_dd", y=40, flags_d0=0x20)
        dd_zero = mk_w("CPdxGuiDropdown", "zero_dd", y=80, w=0.0, h=0.0)
        link(dd_trans, [mk_w("CPdxGuiPushButton", "opt_a", y=10)])
        link(dd_zero, [mk_w("CPdxGuiPushButton", "opt_b", y=10)])
        link(panel, [dd_trans, dd_zero])
        link(win_layer, [panel])
        link(main_root, [win_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap_ram = prov.read_snapshot(include_labels=False)
        finally:
            prov.close()
        self.assertIsNotNone(snap_ram.find_screen("marriage_interaction_window"))

        # New subwindow B appearing while modal A is open gets immediate active focus, then returns to A on close
        node_a = WidgetNode(
            10,
            "btn_a",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Apri Sottofinestra",
            selected=False,
            interactive=True,
            width=100.0,
            height=30.0,
        )
        node_b = WidgetNode(
            20,
            "btn_b",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Coniuge Candidato",
            selected=False,
            interactive=True,
            width=100.0,
            height=30.0,
        )
        scr_a = ScreenDialog(1, "marriage_interaction_window", "Organizza Matrimonio", is_modal=True, zones=(ScreenZone("main", "Azioni", (node_a,)),))
        scr_b = ScreenDialog(2, "character_finder_window", "Seleziona Sposo", is_modal=False, zones=(ScreenZone("list", "Candidati", (node_b,)),))

        class _SeqProvider:
            def __init__(self) -> None:
                self.snaps = [
                    UISnapshot(status=ProviderStatus.READY, pid=1, screens=(scr_a,)),
                    UISnapshot(status=ProviderStatus.READY, pid=1, screens=(scr_a, scr_b)),
                    UISnapshot(status=ProviderStatus.READY, pid=1, screens=(scr_a,)),
                ]
                self.idx = 0

            def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
                s = self.snaps[min(self.idx, len(self.snaps) - 1)]
                self.idx += 1
                return s

            def read_tooltip_only(self) -> str:
                return ""

        sink = FakeSpeechSink()
        ctrl = AccessibilityController(_SeqProvider(), FakeExecutor(), SpeechPipeline(sink))
        ctrl.poll_once()
        self.assertEqual(ctrl._active_screen_key, "marriage_interaction_window")
        ctrl.poll_once()
        self.assertEqual(ctrl._active_screen_key, "character_finder_window")
        self.assertTrue(any("Seleziona Sposo" in sp[0] for sp in sink.speeches))
        ctrl.poll_once()
        self.assertEqual(ctrl._active_screen_key, "marriage_interaction_window")

    def test_action_executor_cooltip_park_point_and_post_hover_reset(self) -> None:
        from appModules.ck3_core.models import ScreenPoint, WidgetNode
        from appModules.ck3_platform.action_executor import MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, Win32ActionExecutor

        self.assertEqual(
            Win32ActionExecutor._compute_park_point(ScreenPoint(1584.0, 638.5), 1920, 1080),
            ScreenPoint(1248.0, 1042.0),
        )
        self.assertEqual(
            Win32ActionExecutor._compute_park_point(ScreenPoint(1248.0, 1042.0), 1920, 1080),
            ScreenPoint(864.0, 1042.0),
        )
        self.assertEqual(
            Win32ActionExecutor._compute_park_point(ScreenPoint(0.0, 0.0), 1280, 720),
            ScreenPoint(832.0, 688.0),
        )
        self.assertTrue(Win32ActionExecutor._is_cursor_on_client_edge(0, 0, 0, 0, 1280, 720))
        self.assertTrue(Win32ActionExecutor._is_cursor_on_client_edge(1279, 360, 0, 0, 1280, 720))
        self.assertTrue(Win32ActionExecutor._is_cursor_on_client_edge(640, 708, 0, 0, 1280, 720))
        self.assertFalse(Win32ActionExecutor._is_cursor_on_client_edge(832, 688, 0, 0, 1280, 720))

        exe = Win32ActionExecutor(viewport_getter=lambda: (1920, 1080), async_mode=False)
        events: list[tuple] = []
        orig_park = exe._park_cursor_locked

        def _fake_park(hwnd: int, avoid_pt: ScreenPoint | None = None) -> None:
            events.append(("park", hwnd, avoid_pt))

        def _fake_send(ax: int, ay: int, abs_flag: int, flags: int, mouse_data: int = 0) -> int:
            events.append(("send", flags))
            return 1

        exe._park_cursor_locked = _fake_park  # type: ignore[method-assign]
        exe._send_mouse = _fake_send  # type: ignore[assignment]
        w = WidgetNode(
            777,
            "add_maa",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Crea Reggimento di Uomini d'Arme",
            client_point=ScreenPoint(1584.0, 638.5),
            width=508.0,
            height=33.0,
        )
        out: list[str] = []
        tt_fn = lambda: "Tooltip nuovo"
        tt_fn.read_stale = lambda: ""  # type: ignore[attr-defined]
        exe.hover_for_tooltip(w, tt_fn, out.append, fast_mode=True)
        self.assertEqual(out, ["Tooltip nuovo"])
        self.assertEqual(exe._last_hover_widget_id, 777)
        self.assertFalse(exe._cursor_dirty_from_hover)
        self.assertTrue(any(ev[0] == "park" for ev in events))

        # Clean click when no dirty hover cursor -> no extra pre-click park
        events.clear()
        self.assertTrue(exe.click_widget(w))
        self.assertFalse(any(ev[0] == "park" for ev in events))
        self.assertTrue(any(ev == ("send", MOUSEEVENTF_LEFTDOWN) for ev in events))

        # Interrupted hover leaves _cursor_dirty_from_hover=True -> click parks first before LEFTDOWN/LEFTUP
        events.clear()
        exe._cursor_dirty_from_hover = True
        self.assertTrue(exe.click_widget(w))
        self.assertFalse(exe._cursor_dirty_from_hover)
        park_idx = next(i for i, ev in enumerate(events) if ev[0] == "park")
        down_idx = next(i for i, ev in enumerate(events) if ev == ("send", MOUSEEVENTF_LEFTDOWN))
        up_idx = next(i for i, ev in enumerate(events) if ev == ("send", MOUSEEVENTF_LEFTUP))
        self.assertLess(park_idx, down_idx)
        self.assertLess(down_idx, up_idx)
        exe._park_cursor_locked = orig_park  # type: ignore[method-assign]
        exe.close()

    def test_systemic_default_tooltip_comma_hints_precb_child_tt_and_placeholders(self) -> None:
        from appModules.ck3_core.models import ScreenDialog, ScreenPoint, ScreenZone, UISnapshot, WidgetNode
        from appModules.ck3_core.text_cleaner import (
            clean_jomini_text,
            needs_tooltip_enrichment,
            summarize_tooltip_for_item,
        )
        from appModules.ck3_platform.pdxgui_structures import extract_tooltip_metadata

        # 1. Real DefaultTooltipWidget text (lines joined by ', ' by clean_jomini_text) + parameterized @aptitude token
        raw_tt = (
            "\x15T Giudicazione di Tortoli\x15!\n"
            "\x15E; \x15TOOLTIP:GAME_CONCEPT,implicit_claim Rivendicazione Implicita\x15!\x15!\n"
            "\x15I Clicca per vedere\n"
            "Clic destro per andare alla posizione"
        )
        cleaned = clean_jomini_text(raw_tt)
        merged, concise = summarize_tooltip_for_item("Rivendicazione 1", cleaned)
        self.assertEqual(concise, "Giudicazione di Tortoli, Rivendicazione Implicita")
        self.assertEqual(merged, "Giudicazione di Tortoli, Rivendicazione Implicita")
        self.assertEqual(clean_jomini_text("@aptitude:1:inherit_color!Molto Difficile"), "Molto Difficile")

        # 2. Expanded entity placeholders vs standard buttons
        for lbl in (
            "Titolo Primario",
            "Edificio costruito",
            "Manufatto equipaggiato",
            "Epidemia vicina",
            "Punto di Adunata",
            "Guerra in elenco",
            "Stemma",
            "Rivendicazioni di Judike Bosone",
        ):
            self.assertTrue(needs_tooltip_enrichment(lbl), f"Expected True for {lbl!r}")
        for btn_lbl in ("Chiudi", "Salva", "Dichiara Guerra", "Continua"):
            self.assertFalse(needs_tooltip_enrichment(btn_lbl), f"Expected False for {btn_lbl!r}")

        # 3. Pre-callback (+0x88/+0x94) and visible descendant tooltip propagation in pdxgui_reader
        _schema, be, _vts, gui_mgr, main_root, mk_w, _mgfx, _mtt, mk_dh, link, _ev = _build_v150_ram_rig(
            strict_tooltip=True
        )
        pre_cb_buf = bytearray(0x210)
        struct.pack_into("<Q", pre_cb_buf, 0x88, 0x200000)
        struct.pack_into("<I", pre_cb_buf, 0x94, 1)
        _st, pre_has = extract_tooltip_metadata(
            bytes(pre_cb_buf),
            True,
            True,
            lambda _a, _n: None,
            lambda _b, _o: "",
            {"flags_d1": 0xD1, "tooltip_enabled_mask": 0x40, "data_handler_lazy_tt_count": 0x54},
        )
        self.assertTrue(pre_has)

        win_layer = mk_w("CPdxGuiWidget", "windows_layer", x=0, y=0, w=1920, h=1080)
        panel = mk_w("CPdxGuiWindow", "character_window", x=20, y=20, w=800, h=600)
        bg = mk_w("CPdxGuiButtonGroup", "claim", y=80, flags_d1=0x00)
        child_tt = mk_w("CPdxGuiIcon", "claim_badge", y=5, flags_d1=0x40, dh_ptr=mk_dh(1))
        link(bg, [child_tt])
        link(panel, [bg])
        link(win_layer, [panel])
        link(main_root, [win_layer])

        prov = PdxGuiMemoryProvider(backend=be, hwnd_getter=lambda: 0)
        try:
            snap_ram = prov.read_snapshot(include_labels=False)
        finally:
            prov.close()
        chr_scr = snap_ram.find_screen("character_window")
        claim_node = next(w for w in chr_scr.all_items if w.name == "claim")
        self.assertTrue(claim_node.has_tooltip)

        # 4. _can_defer_item_speech & read_tooltip remain active on placeholders even when has_tooltip=False,
        # while plain non-placeholder button with has_tooltip=False still reports no tooltip at 0ms.
        claim_n = WidgetNode(
            501,
            "claim",
            "CPdxGuiButtonGroup",
            WidgetKind.BUTTON_GROUP,
            "Rivendicazione 1",
            client_point=ScreenPoint(219.0, 648.0),
            has_tooltip=False,
        )
        plain_n = WidgetNode(
            502,
            "plain_btn",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Semplice",
            client_point=ScreenPoint(219.0, 690.0),
            has_tooltip=False,
        )
        scr = ScreenDialog(1, "character_window", "Judike Bosone", is_modal=False, zones=(ScreenZone("main", "Azioni", (claim_n, plain_n)),))
        snap_ctrl = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr,))

        class _StaticProv:
            def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
                return snap_ctrl

            def read_tooltip_only(self) -> str:
                return cleaned

        sink = FakeSpeechSink()
        exe = _TrackingHoverExecutor()
        ctrl = AccessibilityController(_StaticProv(), exe, SpeechPipeline(sink))
        ctrl.poll_once()
        # Even with has_tooltip=False, placeholder claim enters _can_defer_item_speech -> auto-hover ran!
        self.assertEqual(exe.hover_calls, 1)
        sink.speeches.clear()
        ctrl.dispatch_action("read_tooltip")
        self.assertEqual(exe.hover_calls, 2)
        ctrl.dispatch_action("next_item")
        sink.speeches.clear()
        ctrl.dispatch_action("read_tooltip")
        self.assertEqual(exe.hover_calls, 2)  # zero extra hover on plain_n!
        self.assertIn("Nessun tooltip disponibile", sink.speeches[-1][0])

    def test_v151_lobbyview_custom_ruler_buttons_center_x_at_1080p(self) -> None:
        anchor = RawNode(
            widget_id=10,
            name="",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="Crea il tuo Governante",
            interactive=True,
            client_point=ScreenPoint(1715.0, 929.5),
            width=380.0,
            height=45.0,
            path="/_layer_/lobbyview/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiPushButton",
            sort_x=1525.0,
            sort_y=907.0,
        )
        btn_left = RawNode(
            widget_id=11,
            name="",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="",
            interactive=True,
            client_point=ScreenPoint(1695.0, 976.0),
            width=40.0,
            height=40.0,
            path="/_layer_/lobbyview/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton",
            sort_x=1675.0,
            sort_y=956.0,
        )
        btn_right = RawNode(
            widget_id=12,
            name="",
            class_name="CPdxGuiPushButton",
            kind=WidgetKind.BUTTON,
            label="",
            interactive=True,
            client_point=ScreenPoint(1735.0, 976.0),
            width=40.0,
            height=40.0,
            path="/_layer_/lobbyview/CPdxGuiWidget/CPdxGuiVBoxLayout/CPdxGuiHBoxLayout/CPdxGuiPushButton",
            sort_x=1715.0,
            sort_y=956.0,
        )

        enriched_both = enrich_and_aggregate_nodes((anchor, btn_left, btn_right))
        self.assertEqual([n.label for n in enriched_both[1:]], ["Crea il tuo Avventuriero", "Crea la tua Famiglia Nobile"])

        enriched_single_right = enrich_and_aggregate_nodes((anchor, btn_right))
        self.assertEqual(enriched_single_right[1].label, "Crea la tua Famiglia Nobile")

    def test_v151_heavy_transition_timeout_and_resign_to_mainmenu(self) -> None:
        clock = [1000]
        resign_btn = WidgetNode(
            301,
            "confirm_resign",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Torna al Menù Principale",
            client_point=ScreenPoint(960.0, 620.0),
        )
        resign_scr = ScreenDialog(
            dialog_id=30,
            screen_key="ingame_resign_confirmation",
            title="Conferma Uscita",
            is_modal=True,
            zones=(ScreenZone("actions", "Azioni", (resign_btn,)),),
        )
        main_btn = WidgetNode(401, "new_game_button", "CPdxGuiPushButton", WidgetKind.BUTTON, "Nuova Partita", client_point=ScreenPoint(200.0, 500.0))
        main_scr = ScreenDialog(
            dialog_id=40,
            screen_key="mainmenu_panel_bottom",
            title="Menu Principale",
            is_modal=False,
            zones=(ScreenZone("main_actions", "Azioni Principali", (main_btn,)),),
        )
        snap_resign = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(resign_scr,))
        snap_main = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(main_scr,))

        class _MutableProv:
            def __init__(self, initial: UISnapshot) -> None:
                self.snapshot = initial

            def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
                return self.snapshot

            def read_tooltip_only(self) -> str:
                return ""

        prov = _MutableProv(snap_resign)
        sink = FakeSpeechSink()
        exe = FakeExecutor()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink, clock_ms=lambda: clock[0]), clock_ms=lambda: clock[0])
        ctrl.poll_once()
        sink.speeches.clear()

        self.assertTrue(ctrl.dispatch_action("activate"))
        clock[0] += 2500
        ctrl.poll_once()
        self.assertFalse(any("Nessuna modifica nella finestra" in msg for msg, _ in sink.speeches))

        prov.snapshot = snap_main
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertTrue(any("Menu Principale" in msg for msg, _ in sink.speeches))

    def test_v151_transient_frontend_telemetry_suppression_and_load_screen_dedup(self) -> None:
        clock = [5000]
        gp_btn = WidgetNode(501, "pause_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Pausa")
        gp_scr = ScreenDialog(50, "ingame_pausemenu", "Menu di Pausa", is_modal=False, zones=(ScreenZone("actions", "Azioni", (gp_btn,)),))
        load_scr_1 = ScreenDialog(61, "load_screen", "Caricamento in corso", is_modal=False, zones=(ScreenZone("main", "Controlli", (WidgetNode(601, "hint", "CPdxGuiTextbox", WidgetKind.LABEL, "Suggerimento 1", interactive=False),)),))
        load_scr_2 = ScreenDialog(62, "load_screen", "Caricamento in corso...", is_modal=False, zones=(ScreenZone("main", "Controlli", (WidgetNode(602, "hint", "CPdxGuiTextbox", WidgetKind.LABEL, "Suggerimento 2", interactive=False),)),))
        lobby_scr = ScreenDialog(
            70,
            "lobbyview",
            "Selezione Sovrano su Mappa",
            is_modal=False,
            zones=(
                ScreenZone(
                    "lobby_actions",
                    "Azioni Partita e Regole",
                    (
                        WidgetNode(
                            701,
                            "start",
                            "CPdxGuiPushButton",
                            WidgetKind.BUTTON,
                            "Inizia",
                            client_point=ScreenPoint(1715.0, 1045.0),
                        ),
                    ),
                ),
            ),
        )
        realm_scr = ScreenDialog(80, "my_realm_window", "Il Mio Reame", is_modal=False, zones=(ScreenZone("main", "Azioni", (WidgetNode(801, "ok", "CPdxGuiPushButton", WidgetKind.BUTTON, "Conferma"),)),))

        class _MutableProv:
            def __init__(self, initial: UISnapshot) -> None:
                self.snapshot = initial

            def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
                return self.snapshot

            def read_tooltip_only(self) -> str:
                return ""

        prov = _MutableProv(
            UISnapshot(
                status=ProviderStatus.READY,
                pid=1,
                viewport_w=1920,
                viewport_h=1080,
                screens=(gp_scr,),
                feed_messages=("Vecchio feed partita",),
                alert_count=1,
            )
        )
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, FakeExecutor(), SpeechPipeline(sink, clock_ms=lambda: clock[0]), clock_ms=lambda: clock[0])
        ctrl._live_feed_speech = True
        ctrl.poll_once()
        sink.speeches.clear()

        # Entering load_screen emits announcement once even if dialog_id/title changes, and suppresses transient chatter
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(load_scr_1,),
            feed_messages=("Feed transitorio 1",),
            alert_count=4,
            toast_text="Salvataggio automatico",
        )
        ctrl.poll_once()
        self.assertEqual([m for m, _ in sink.speeches], ["Caricamento in corso"])

        sink.speeches.clear()
        clock[0] += 300
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(load_scr_2,),
            feed_messages=("Feed transitorio 2",),
            alert_count=6,
            toast_text="Altro toast",
        )
        ctrl.poll_once()
        self.assertEqual(sink.speeches, [])

        # Reaching lobbyview clears old feed_history and stays completely free of feed/alert/toast bursts
        sink.speeches.clear()
        clock[0] += 300
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(lobby_scr,),
            feed_messages=("Feed residuo lobby",),
            alert_count=8,
            toast_text="Toast residuo",
        )
        ctrl.poll_once()
        self.assertEqual(ctrl._feed_history, [])
        self.assertFalse(any(m.startswith(("Feed:", "Nuovo avviso importante", "Notifica:")) for m, _ in sink.speeches))

        # Immediately exiting frontend to active gameplay respects transition grace window (1500 ms), then resumes
        sink.speeches.clear()
        clock[0] += 400
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(realm_scr,),
            feed_messages=("Feed dentro grace",),
            alert_count=10,
            toast_text="Toast dentro grace",
        )
        ctrl.poll_once()
        self.assertFalse(any(m.startswith(("Feed:", "Nuovo avviso importante", "Notifica:")) for m, _ in sink.speeches))

        sink.speeches.clear()
        clock[0] += 2000
        prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(realm_scr,),
            feed_messages=("Feed attivo reale",),
            alert_count=11,
            toast_text="Notifica reale",
        )
        ctrl.poll_once()
        spoken_msgs = [m for m, _ in sink.speeches]
        self.assertTrue(any("Feed: Feed attivo reale" in m for m in spoken_msgs))
        self.assertTrue(any("Nuovo avviso importante, 11 totali" in m for m in spoken_msgs))
        self.assertTrue(any("Notifica: Notifica reale" in m for m in spoken_msgs))

        # Clicking "Inizia" in lobbyview arms 12s timeout without creating a 12s blackout once gameplay starts,
        # while clicking "Inizia Banchetto" in active gameplay keeps standard 1500ms C-06 timeout and zero blackout.
        banquet_btn = WidgetNode(901, "start_feast", "CPdxGuiPushButton", WidgetKind.BUTTON, "Inizia Banchetto")
        self.assertFalse(AccessibilityController._is_heavy_transition_action("activity_window", banquet_btn))
        self.assertTrue(
            AccessibilityController._is_heavy_transition_action(
                "lobbyview",
                WidgetNode(902, "start_btn", "CPdxGuiPushButton", WidgetKind.BUTTON, "Inizia"),
            )
        )

        # Activating "Inizia" from lobbyview, transitioning quickly through load_screen into gameplay, resumes telemetry after 1500ms grace
        lobby_active_prov = _MutableProv(
            UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(lobby_scr,))
        )
        sink_l = FakeSpeechSink()
        clock_l = [1000]
        ctrl_l = AccessibilityController(
            lobby_active_prov,
            FakeExecutor(),
            SpeechPipeline(sink_l, clock_ms=lambda: clock_l[0]),
            clock_ms=lambda: clock_l[0],
        )
        ctrl_l.poll_once()
        self.assertTrue(ctrl_l.dispatch_action("activate"))  # clicks "Inizia" in lobbyview
        self.assertEqual(ctrl_l._pending.timeout_ms, 12000)
        clock_l[0] += 500
        lobby_active_prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(load_scr_1,),
            feed_messages=("Feed load",),
            alert_count=2,
        )
        ctrl_l.poll_once()
        # Only 500ms after load_screen -> inside 1500ms post-load grace window (silent toast)
        clock_l[0] += 500
        lobby_active_prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(realm_scr,),
            toast_text="Toast subito dopo caricamento",
        )
        ctrl_l.poll_once()
        self.assertFalse(any("Notifica:" in m for m, _ in sink_l.speeches))

        # Advance 1600ms more (t=3600, total 2600ms since "Inizia" click -> well below 12s, past 1500ms grace):
        # telemetry MUST be active again (no 12s blackout!)
        clock_l[0] += 1600
        sink_l.speeches.clear()
        lobby_active_prov.snapshot = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(realm_scr,),
            toast_text="Alleanza firmata",
        )
        ctrl_l.poll_once()
        self.assertTrue(any("Notifica: Alleanza firmata" in m for m, _ in sink_l.speeches))

    def test_v151_auto_focus_new_window_and_lobby_selected_ruler(self) -> None:
        class _LobbyExe(FakeExecutor):
            def lobby_select_from_find_title(self, title_widget, close_widget=None) -> bool:
                return True

        def _make_multi_zone_lobby(summary_text: str, *, include_find_title: bool) -> UISnapshot:
            ruler_lbl = (
                f"Sovrano selezionato: {summary_text}"
                if summary_text
                else "Nessun sovrano selezionato sulla mappa (15 Settembre, 1066)."
            )
            lobby_scr = ScreenDialog(
                dialog_id=10,
                screen_key="lobbyview",
                title="Selezione Sovrano su Mappa",
                is_modal=False,
                summary_text=summary_text or "15 Settembre, 1066",
                zones=(
                    ScreenZone(
                        "lobby_actions",
                        "Azioni Partita e Regole",
                        (WidgetNode(101, "start", "CPdxGuiPushButton", WidgetKind.BUTTON, "Inizia", enabled=bool(summary_text)),),
                    ),
                    ScreenZone(
                        "selected_ruler",
                        "Scheda Sovrano Selezionato",
                        (WidgetNode(102, "card", "SummaryLabel", WidgetKind.LABEL, ruler_lbl, interactive=False),),
                    ),
                    ScreenZone(
                        "tabs_and_map",
                        "Schede e Modalità Mappa",
                        (WidgetNode(103, "tab_char", "CPdxGuiButton", WidgetKind.TAB, "Personaggio"),),
                    ),
                ),
            )
            if not include_find_title:
                return UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(lobby_scr,))
            find_scr = ScreenDialog(
                dialog_id=20,
                screen_key="find_title_view",
                title="Trova Titolo",
                is_modal=True,
                zones=(
                    ScreenZone(
                        "results",
                        "Risultati Titoli (1)",
                        (
                            WidgetNode(
                                201,
                                "title_button",
                                "CPdxGuiPushButton",
                                WidgetKind.BUTTON,
                                "Contea di Monferrato",
                                client_point=ScreenPoint(1600.0, 330.0),
                            ),
                        ),
                    ),
                    ScreenZone(
                        "window_actions",
                        "Azioni Finestra",
                        (WidgetNode(202, "button_close", "CPdxGuiPushButton", WidgetKind.BUTTON, "Chiudi", client_point=ScreenPoint(1780.0, 170.0)),),
                    ),
                ),
            )
            return UISnapshot(
                status=ProviderStatus.READY,
                pid=1,
                viewport_w=1920,
                viewport_h=1080,
                screens=(find_scr, lobby_scr),
            )

        class _MutableProv:
            def __init__(self, initial: UISnapshot) -> None:
                self.snapshot = initial

            def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
                return self.snapshot

            def read_tooltip_only(self) -> str:
                return ""

        clock = [1000]
        prov = _MutableProv(_make_multi_zone_lobby("", include_find_title=False))
        exe = _LobbyExe()
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink, clock_ms=lambda: clock[0]), clock_ms=lambda: clock[0])
        ctrl.poll_once()
        # Cursor left on zone 2 (tabs_and_map) before opening find_title_view
        ctrl._set_cursor("lobbyview", 2, 0)

        # Open find_title_view and activate county (direct transition confirmation path)
        prov.snapshot = _make_multi_zone_lobby("", include_find_title=True)
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "find_title_view")
        ctrl.dispatch_action("activate")
        clock[0] += 800
        prov.snapshot = _make_multi_zone_lobby("Conte Ottone II di Monferrato, 51", include_find_title=False)
        ctrl.poll_once()
        self.assertEqual(ctrl.active_screen_key, "lobbyview")
        self.assertEqual(ctrl._cursor_by_screen.get("lobbyview"), (1, 0))

        # Same-screen confirmation path (e.g. map click or delayed update after find_title closed)
        ctrl._set_cursor("lobbyview", 2, 0)
        prov.snapshot = _make_multi_zone_lobby("", include_find_title=True)
        ctrl.poll_once()
        ctrl.dispatch_action("activate")
        clock[0] += 200
        prov.snapshot = _make_multi_zone_lobby("", include_find_title=False)
        ctrl.poll_once()  # back on lobbyview while _pending still waiting
        clock[0] += 700
        prov.snapshot = _make_multi_zone_lobby("Duca Umberto di Savoia, 34", include_find_title=False)
        ctrl.poll_once()
        self.assertEqual(ctrl._cursor_by_screen.get("lobbyview"), (1, 0))

        # Opening any new window while virtual map_radar_mode or feed_mode is active immediately closes it and focuses new window
        char_scr = ScreenDialog(
            dialog_id=30,
            screen_key="character_window",
            title="Finestra Personaggio",
            is_modal=False,
            zones=(ScreenZone("actions", "Azioni", (WidgetNode(301, "ok", "CPdxGuiPushButton", WidgetKind.BUTTON, "Conferma"),)),),
        )
        ctrl._map_radar_mode = True
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(char_scr,))
        ctrl.poll_once()
        self.assertFalse(ctrl._map_radar_mode)
        self.assertEqual(ctrl.active_screen_key, "character_window")

        dipl_scr = ScreenDialog(
            dialog_id=31,
            screen_key="diplomacy_window",
            title="Diplomazia",
            is_modal=False,
            zones=(ScreenZone("actions", "Azioni", (WidgetNode(311, "send", "CPdxGuiPushButton", WidgetKind.BUTTON, "Invia"),)),),
        )
        ctrl._feed_mode = True
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(char_scr, dipl_scr))
        ctrl.poll_once()
        self.assertFalse(ctrl._feed_mode)
        self.assertEqual(ctrl.active_screen_key, "diplomacy_window")

    def test_v150_static_invariants_bom_crlf_purity_and_deploy_checks(self) -> None:
        self.assertEqual(ADDON_VERSION, "1.9.3")
        cp = configparser.ConfigParser()
        cp.read_string("[addon]\n" + (ADDON_ROOT / "manifest.ini").read_text(encoding="utf-8"))
        self.assertEqual(cp["addon"]["version"], "1.9.3")

        reader_src = (ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_reader.py").read_text(encoding="utf-8")
        self.assertNotIn("0x6A64370", reader_src)
        self.assertNotIn('"CPdxGuiTooltipText"', reader_src)

        deploy_src = (PROJECT_ROOT / "scripts" / "deploy_nvda_addon.ps1").read_text(encoding="utf-8")
        self.assertIn("pdxgui_structures.py", deploy_src)
        self.assertNotIn('-LiteralPath (Join-Path $TargetAddonDir "*")', deploy_src)
        self.assertIn("Get-ChildItem -LiteralPath $TargetAddonDir", deploy_src)
        self.assertIn("$BackedUpCount -eq 0", deploy_src)

        # Zero BOM and CRLF across ALL addon/tools/tests .py and scripts .ps1 files + core purity
        files_to_check = (
            list((ADDON_ROOT / "appModules").rglob("*.py"))
            + list((PROJECT_ROOT / "tools").glob("*.py"))
            + list((PROJECT_ROOT / "tests").glob("*.py"))
            + list((PROJECT_ROOT / "scripts").glob("*.ps1"))
        )
        for src_file in files_to_check:
            raw = src_file.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {src_file.name}")
            self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), f"LF-only line ending found in {src_file}")
        for pyf in (ADDON_ROOT / "appModules" / "ck3_core").rglob("*.py"):
            raw = pyf.read_bytes()
            tree = ast.parse(raw.decode("utf-8"), filename=str(pyf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], {"ctypes", "wx", "api", "gui", "tones"})
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], {"ctypes", "wx", "api", "gui", "tones"})


if __name__ == "__main__":
    unittest.main()
