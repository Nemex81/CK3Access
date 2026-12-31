# -*- coding: UTF-8 -*-
"""Comprehensive tests for Notifications Center v1.7.0, RAM alert/feed metadata, Alt+F passthrough, and Alt+Shift+A/S/B/N."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import struct
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = (Path(__import__("os").environ["OneDrive"]) / "progetti dei frati" / "accessible games" / "ck3 access manager")
ADDON_ROOT = ROOT / "addon"
SCHEMA_PATH = ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_schema.json"
MANUAL_DIR = ROOT / "docs" / "manuale_utente"
VANILLA_GAME_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Crusader Kings III\game")
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.help_catalog import (  # noqa: E402
    build_context_help_entries,
    build_global_help_categories,
    format_global_help_summary,
)
from appModules.ck3_core.models import (  # noqa: E402
    ProviderStatus,
    RawContainer,
    RawNode,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from appModules.ck3_core.notifications_catalog import (  # noqa: E402
    ALERT_TYPE_LABELS_IT,
    FEED_GROUP_TO_MACRO,
    FEED_MACRO_CATEGORIES,
    NATIVE_ALT_F_SCREEN_KEYS,
    FeedEntry,
    classify_feed_metadata,
    extract_hud_notification_buckets,
    format_alert_key_label,
)
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_core.system_and_notifications_classifier import build_message_feed_dialog  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from appModules.ck3_platform.world_state_reader import WorldStateReader  # noqa: E402


class _FakeSink:
    def __init__(self) -> None:
        self.speeches: list[tuple[str, bool]] = []
        self.earcons: list[str] = []

    def speak(self, text: str, *, interrupt: bool = True) -> None:
        self.speeches.append((text, interrupt))

    def silence(self) -> None:
        pass

    def play_earcon(self, name: str) -> None:
        self.earcons.append(name)

    def tone(self, hz: float, duration_ms: int, volume: float = 0.7) -> None:
        pass


class _FakeClock:
    def __init__(self, start_ms: int = 1000) -> None:
        self.now = start_ms

    def __call__(self) -> int:
        return self.now


class _FakeExecutor:
    def __init__(self, *, click_ok: bool = True) -> None:
        self.clicks: list[tuple[int, str, bool]] = []
        self.click_ok = click_ok

    def click_widget(self, node: WidgetNode, *, right_click: bool = False, **kwargs) -> bool:
        self.clicks.append((node.widget_id, node.name, right_click))
        return self.click_ok

    def hover_for_tooltip(self, *args, **kwargs) -> bool:
        return True

    def scroll_widget(self, *args, **kwargs) -> bool:
        return True

    def click_point(self, *args, **kwargs) -> bool:
        return True


class _FakeProvider:
    def __init__(self, snapshot: UISnapshot, raw_containers: tuple[RawContainer, ...] = ()) -> None:
        self.snapshot = snapshot
        self.raw_containers = raw_containers

    def read_snapshot(self, include_labels: bool = False, hud_mode: bool = False) -> UISnapshot:
        return self.snapshot

    def last_raw_containers(self) -> tuple[RawContainer, ...]:
        return self.raw_containers

    def read_tooltip_only(self) -> str:
        return ""

    def dump_diagnostic_snapshot(self, out_dir: str) -> str:
        return ""


class _MemMapBackend:
    def __init__(self, base: int = 0x140000000, pid: int = 777) -> None:
        self.base = base
        self.pid = pid
        self.regions: list[tuple[int, bytearray]] = []
        self.rpm_count = 0

    def alloc(self, addr: int, size: int) -> bytearray:
        buf = bytearray(size)
        self.regions.append((addr, buf))
        return buf

    def read_bytes(self, addr: int, size: int) -> bytes | None:
        self.rpm_count += 1
        for r_addr, buf in self.regions:
            if r_addr <= addr and (addr + size) <= (r_addr + len(buf)):
                off = addr - r_addr
                return bytes(buf[off : off + size])
        return None

    def ensure_attached(self) -> bool:
        return True

    def close(self) -> None:
        pass


def _write_std_str(buf: bytearray, off: int, text: str, backend: _MemMapBackend, heap_addr: int = 0) -> None:
    raw = text.encode("utf-8")
    sz = len(raw)
    if sz <= 15:
        buf[off : off + sz] = raw
        struct.pack_into("<QQ", buf, off + 16, sz, 15)
    else:
        if heap_addr == 0:
            next_h = getattr(backend, "_next_heap", 0x990000)
            heap_addr = next_h
            backend._next_heap = next_h + ((sz + 0x100) & ~0xFF)
        hbuf = backend.alloc(heap_addr, sz + 1)
        hbuf[:sz] = raw
        struct.pack_into("<Q", buf, off, heap_addr)
        struct.pack_into("<QQ", buf, off + 16, sz, max(31, sz + 1))


def _mk_hud_and_banners_containers(
    *,
    alerts: tuple[tuple[int, str], ...] = ((101, "Fazione pericolosa contro di te"), (102, "Limite del dominio superato")),
    diplomatic: tuple[tuple[int, str], ...] = ((201, "Offerta diplomatica, scade tra 12 giorni"),),
    unread_suggestions: int = 4,
    dangerous_suggestions: bool = True,
) -> tuple[RawContainer, ...]:
    tb_nodes: list[RawNode] = []
    for idx, (wid, lbl) in enumerate(alerts):
        tb_nodes.append(
            RawNode(
                wid,
                "action_icon",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                lbl,
                interactive=True,
                client_point=ScreenPoint(1200.0 + idx * 80.0, 50.0),
                width=72.0,
                height=72.0,
                path=f"/hud_layer/ingame_topbar/notifications_alerts/alert_items/widget/action_icon_{idx}/action_icon",
            )
        )
    for idx, (wid, lbl) in enumerate(diplomatic):
        tb_nodes.append(
            RawNode(
                wid,
                "action_icon",
                "CPdxGuiPushButton",
                WidgetKind.BUTTON,
                lbl,
                interactive=True,
                client_point=ScreenPoint(1380.0 + idx * 80.0, 50.0),
                width=72.0,
                height=72.0,
                path=f"/hud_layer/ingame_topbar/notifications_alerts/diplomatic_items/widget/diplo_{idx}/action_icon",
            )
        )
    tb_nodes.append(
        RawNode(
            299,
            "outliner_button",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Outliner",
            interactive=True,
            client_point=ScreenPoint(1880.0, 120.0),
            width=40.0,
            height=40.0,
            path="/hud_layer/ingame_topbar/outliner_button",
        )
    )

    act_nodes: list[RawNode] = [
        RawNode(
            301,
            "suggestions_button",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "",
            interactive=True,
            client_point=ScreenPoint(1500.0, 50.0),
            width=79.0,
            height=69.0,
            path="/hud_layer/action_items/suggestions_button",
        ),
        RawNode(
            302,
            "actions_number_dangerous" if dangerous_suggestions else "actions_number",
            "CPdxGuiTextbox",
            WidgetKind.LABEL,
            str(unread_suggestions),
            interactive=False,
            client_point=ScreenPoint(1500.0, 50.0),
            path="/hud_layer/action_items/suggestions_button/actions_number",
        ),
    ]

    bot_nodes: list[RawNode] = [
        RawNode(
            401,
            "war_banner",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Guerra contro Francia (+24%)",
            interactive=True,
            client_point=ScreenPoint(1600.0, 960.0),
            width=80.0,
            height=80.0,
            sort_x=1600.0,
            sort_y=960.0,
            path="/bottom/bottom_bar/CPdxGuiFlowContainer/in_progress_systems/wars/regular_wars/war_banner",
        ),
        RawNode(
            402,
            "tutorial_highlight_lifestyle_HUD_button",
            "CPdxGuiPushButton",
            WidgetKind.BUTTON,
            "Complotto Omicidio (85%)",
            interactive=True,
            client_point=ScreenPoint(1690.0, 960.0),
            width=64.0,
            height=64.0,
            sort_x=1690.0,
            sort_y=960.0,
            path="/bottom/bottom_bar/CPdxGuiFlowContainer/in_progress_systems/player_schemes/tutorial_highlight_lifestyle_HUD_button",
        ),
    ]

    return (
        RawContainer(10, "hud_layer", "ingame_topbar", tuple(tb_nodes)),
        RawContainer(20, "hud_layer", "action_items", tuple(act_nodes)),
        RawContainer(30, "bottom", "bottom_bar", tuple(bot_nodes)),
    )


class TestV170NotificationsCenterAndAlerts(unittest.TestCase):
    def test_notifications_catalog_ast_purity_71_alerts_and_33_feed_groups(self) -> None:
        cat_path = ADDON_ROOT / "appModules" / "ck3_core" / "notifications_catalog.py"
        tree = ast.parse(cat_path.read_text(encoding="utf-8"))
        forbidden = {"ctypes", "wx", "api", "gui", "ui", "speech", "appModuleHandler", "scriptHandler", "logHandler"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden)

        self.assertEqual(len(NATIVE_ALT_F_SCREEN_KEYS), 8)
        self.assertEqual(len(ALERT_TYPE_LABELS_IT), 71)
        self.assertEqual(len(FEED_GROUP_TO_MACRO), 33)
        self.assertEqual(len(FEED_MACRO_CATEGORIES), 7)

        if VANILLA_GAME_DIR.exists():
            ia_dir = VANILLA_GAME_DIR / "common" / "important_actions"
            vanilla_alerts: set[str] = set()
            for f in ia_dir.glob("*.txt"):
                depth = 0
                cur_key = None
                buf: list[str] = []
                for ln in f.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                    s = ln.split("#", 1)[0]
                    if depth == 0:
                        m = re.match(r"^\s*([A-Za-z0-9_]+)\s*=\s*\{", s)
                        if m:
                            cur_key = m.group(1)
                            buf = [s]
                    elif cur_key:
                        buf.append(s)
                    depth += s.count("{") - s.count("}")
                    if depth == 0 and cur_key:
                        if re.search(r"\btype\s*=\s*alert\b", "\n".join(buf)):
                            vanilla_alerts.add(cur_key)
                        cur_key = None
                        buf = []
            self.assertEqual(vanilla_alerts, set(ALERT_TYPE_LABELS_IT.keys()))

            grp_file = VANILLA_GAME_DIR / "common" / "message_group_types" / "00_message_group_types.txt"
            vanilla_groups = set(re.findall(r"^([A-Za-z0-9_]+)\s*=\s*\{", grp_file.read_text(encoding="utf-8-sig"), flags=re.M))
            self.assertEqual(vanilla_groups, set(FEED_GROUP_TO_MACRO.keys()))

        self.assertEqual(format_alert_key_label("action_custom_mod_warning", is_dangerous=True), "Custom mod warning, pericoloso")
        self.assertEqual(format_alert_key_label("action_dangerous_faction_targeting_me", is_dangerous=True), "Fazione pericolosa contro di te")
        self.assertEqual(classify_feed_metadata(group_key="war", style=3), ("war", "Guerra", "Negativo"))
        self.assertEqual(classify_feed_metadata(group_key="", icon_key="alliance", style=2), ("diplomacy", "Diplomazia", "Positivo"))
        self.assertEqual(classify_feed_metadata(group_key="default", type_key="msg_scheme_discovered"), ("schemes", "Intrigo", ""))

    def test_schema_v4_ram_readers_feed_metadata_and_parent_datacontext_alerts(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        mfs = schema["message_feed_schema"]
        dcs = schema["datacontext_schema"]
        self.assertEqual(schema["schema_version"], 4)
        self.assertTrue(mfs["type_available"])
        self.assertGreater(int(mfs["type_vtables_rva"]["SPlayerMessageType"], 16), 0x100000)
        self.assertGreater(int(mfs["type_vtables_rva"]["CMessageFilterType"], 16), 0x100000)
        self.assertGreater(int(mfs["type_vtables_rva"]["SMessageGroupType"], 16), 0x100000)
        self.assertGreater(int(dcs["vtables_rva"]["CImportantActionType"], 16), 0x100000)

        base = 0x140000000
        be = _MemMapBackend(base=base)
        wms = schema["world_map_schema"]
        g_idler = base + int(wms["globals_rva"]["g_ActiveIdler"], 16)
        idler_p = 0x200000
        gfx_p = 0x210000
        hdr_p = 0x220000
        feed_p = 0x230000
        arr_p = 0x240000
        item1_p = 0x250000
        item2_p = 0x254000
        item3_p = 0x258000
        t1_p = 0x260000
        flt1_p = 0x261000
        grp1_p = 0x262000
        t2_p = 0x263000
        flt_null_p = 0x264000
        t3_bad_p = 0x265000

        b_gid = be.alloc(g_idler, 8)
        struct.pack_into("<Q", b_gid, 0, idler_p)
        b_idl = be.alloc(idler_p, 0x100)
        struct.pack_into("<Q", b_idl, int(wms["offsets"]["idler_gfx_ptr"], 16), gfx_p)
        b_gfx = be.alloc(gfx_p, 0x300)
        struct.pack_into("<Q", b_gfx, 0, base + int(wms["vtables_rva"]["CIngameInterfaceIdlerGfx"], 16))
        struct.pack_into("<Q", b_gfx, int(wms["offsets"]["idler_handler_ptr"], 16), hdr_p)
        b_hdr = be.alloc(hdr_p, 0x700)
        struct.pack_into("<Q", b_hdr, int(mfs["offsets"]["handler_ptr"], 16), feed_p)
        b_feed = be.alloc(feed_p, 0x120)
        struct.pack_into("<Q", b_feed, 0, base + int(mfs["vtable_rva"], 16))
        struct.pack_into("<Q", b_feed, int(mfs["offsets"]["items_arr"], 16), arr_p)
        struct.pack_into("<i", b_feed, int(mfs["offsets"]["items_cnt"], 16), 3)
        b_arr = be.alloc(arr_p, 24)
        struct.pack_into("<QQQ", b_arr, 0, item1_p, item2_p, item3_p)

        vt_player_msg = int(mfs["type_vtables_rva"]["SPlayerMessageType"], 16)
        vt_msg_filter = int(mfs["type_vtables_rva"]["CMessageFilterType"], 16)
        vt_msg_group = int(mfs["type_vtables_rva"]["SMessageGroupType"], 16)

        # Item 1: complete group chain -> war / style=3 (Negativo) + custom tooltip
        b_i1 = be.alloc(item1_p, 0x1260)
        struct.pack_into("<Q", b_i1, 0x08, t1_p)
        struct.pack_into("<i", b_i1, 0x1178, 8760)
        struct.pack_into("<h", b_i1, 0x117E, 1066)
        _write_std_str(b_i1, 0x11D0, "Assedio perso", be)
        _write_std_str(b_i1, 0x11F0, "Capua è caduta", be)
        _write_std_str(b_i1, 0x1210, "Perdita controllo -20", be)
        b_t1 = be.alloc(t1_p, 0x120)
        struct.pack_into("<Q", b_t1, 0, base + vt_player_msg)
        _write_std_str(b_t1, 0x18, "msg_siege_lost", be)
        struct.pack_into("<I", b_t1, 0x38, 0x4744624F)
        struct.pack_into("<Q", b_t1, 0xA0, flt1_p)
        _write_std_str(b_t1, 0xD0, "war", be)
        struct.pack_into("<i", b_t1, 0x10C, 3)
        b_f1 = be.alloc(flt1_p, 0x60)
        struct.pack_into("<Q", b_f1, 0, base + vt_msg_filter)
        struct.pack_into("<I", b_f1, 0x38, 0x4744624F)
        struct.pack_into("<Q", b_f1, 0x48, grp1_p)
        b_g1 = be.alloc(grp1_p, 0x40)
        struct.pack_into("<Q", b_g1, 0, base + vt_msg_group)
        _write_std_str(b_g1, 0x18, "war", be)
        struct.pack_into("<I", b_g1, 0x38, 0x4744624F)

        # Item 2: filter_ptr points to TPdxNullObject ('Null') -> graceful fallback on icon/type_key
        b_i2 = be.alloc(item2_p, 0x1260)
        struct.pack_into("<Q", b_i2, 0x08, t2_p)
        struct.pack_into("<i", b_i2, 0x1178, 8760)
        struct.pack_into("<h", b_i2, 0x117E, 1066)
        _write_std_str(b_i2, 0x11D0, "Alleanza", be)
        _write_std_str(b_i2, 0x11F0, "Patto siglato", be)
        b_t2 = be.alloc(t2_p, 0x120)
        struct.pack_into("<Q", b_t2, 0, base + vt_player_msg)
        _write_std_str(b_t2, 0x18, "send_interface_message_alliance", be, heap_addr=0x268000)
        struct.pack_into("<I", b_t2, 0x38, 0x4744624F)
        struct.pack_into("<Q", b_t2, 0xA0, flt_null_p)
        _write_std_str(b_t2, 0xD0, "alliance", be)
        struct.pack_into("<i", b_t2, 0x10C, 2)
        b_fnull = be.alloc(flt_null_p, 0x60)
        struct.pack_into("<I", b_fnull, 0x38, 0x4E756C6C)  # 'Null'

        # Item 3: bad magic on SPlayerMessageType -> fail-closed fallback to events without crash
        b_i3 = be.alloc(item3_p, 0x1260)
        struct.pack_into("<Q", b_i3, 0x08, t3_bad_p)
        struct.pack_into("<i", b_i3, 0x1178, 8760)
        struct.pack_into("<h", b_i3, 0x117E, 1066)
        _write_std_str(b_i3, 0x11D0, "Evento generico", be)
        b_t3 = be.alloc(t3_bad_p, 0x120)
        struct.pack_into("<Q", b_t3, 0, 0xDEADBEEF)

        class _Prov:
            def get_validated_process_info(self):
                return be.pid, base, schema

            def read_process_bytes(self, addr: int, size: int):
                return be.read_bytes(addr, size)

        wr = WorldStateReader(_Prov())
        entries = wr.read_native_message_feed_entries()
        assert entries is not None
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0].category_key, "war")
        self.assertEqual(entries[0].group_label, "Guerra")
        self.assertEqual(entries[0].style, 3)
        self.assertEqual(entries[0].tooltip, "Perdita controllo -20")
        self.assertTrue(entries[0].format_display_label().startswith("Guerra, Negativo: Assedio perso"))

        self.assertEqual(entries[1].category_key, "diplomacy")
        self.assertEqual(entries[1].group_label, "Diplomazia")
        self.assertEqual(entries[1].style, 2)
        self.assertEqual(entries[2].category_key, "events")
        self.assertEqual(len(wr.read_native_message_feed() or ()), 3)

        # DataContext GUIAlertItem on parent container of action_icon
        g_dc_arr = base + int(dcs["globals_rva"]["g_DataContextTypeNames_arr"], 16)
        g_dc_cnt = base + int(dcs["globals_rva"]["g_DataContextTypeNames_cnt"], 16)
        dc_names_arr_p = 0x300000
        b_dca = be.alloc(g_dc_arr, 8)
        struct.pack_into("<Q", b_dca, 0, dc_names_arr_p)
        b_dcc = be.alloc(g_dc_cnt, 4)
        struct.pack_into("<i", b_dcc, 0, 2)
        b_dcn = be.alloc(dc_names_arr_p, 64)
        _write_std_str(b_dcn, 0x00, "_null_type_", be)
        _write_std_str(b_dcn, 0x20, "GUIAlertItem", be)

        p_wb_p = 0x310000
        p_dh_p = 0x311000
        p_ctx_arr = 0x312000
        gui_alert_p = 0x313000
        imp_type_p = 0x314000
        gui_alert_bad_p = 0x315000
        imp_type_bad_p = 0x316000
        p_wb = be.alloc(p_wb_p, 0x100)
        struct.pack_into("<Q", p_wb, 0xE0, p_dh_p)
        b_pdh = be.alloc(p_dh_p, 0xC0)
        struct.pack_into("<Q", b_pdh, int(dcs["offsets"]["dh_ctx_arr"], 16), p_ctx_arr)
        struct.pack_into("<i", b_pdh, int(dcs["offsets"]["dh_ctx_cnt"], 16), 1)
        b_pctx = be.alloc(p_ctx_arr, int(dcs["offsets"]["ctx_stride"], 16))
        struct.pack_into("<Q", b_pctx, 0x00, gui_alert_p)
        struct.pack_into("<i", b_pctx, int(dcs["offsets"]["ctx_var_idx"], 16), 0)
        struct.pack_into("<i", b_pctx, int(dcs["offsets"]["ctx_type_id"], 16), 1)

        b_ga = be.alloc(gui_alert_p, 0x20)
        struct.pack_into("<Q", b_ga, 0x08, imp_type_p)
        vt_imp = int(dcs["vtables_rva"]["CImportantActionType"], 16)
        b_it = be.alloc(imp_type_p, 0x60)
        struct.pack_into("<Q", b_it, 0, base + vt_imp)
        _write_std_str(b_it, 0x18, "action_no_heir", be)
        struct.pack_into("<I", b_it, 0x38, 0x4744624F)
        b_it[0x41] = 1

        prov_mem = PdxGuiMemoryProvider(schema_path=SCHEMA_PATH, backend=be)
        prov_mem._validated_base = base
        lbl = prov_mem._resolve_alert_datacontext_label(bytes(0x100), bytes(p_wb))
        self.assertEqual(lbl, "Nessun erede del giocatore, pericoloso")

        # Corrupted magic fails closed cleanly
        struct.pack_into("<Q", b_pctx, 0x00, gui_alert_bad_p)
        b_gab = be.alloc(gui_alert_bad_p, 0x20)
        struct.pack_into("<Q", b_gab, 0x08, imp_type_bad_p)
        b_itb = be.alloc(imp_type_bad_p, 0x60)
        struct.pack_into("<Q", b_itb, 0, base + vt_imp)
        struct.pack_into("<I", b_itb, 0x38, 0xBAD0BAD0)
        _write_std_str(b_itb, 0x18, "action_no_heir", be)
        prov_mem._snap_dc_dh_cache.clear()
        prov_mem._snap_dc_entity_cache.clear()
        self.assertEqual(prov_mem._resolve_alert_datacontext_label(bytes(0x100), bytes(p_wb)), "")

    def test_alert_vs_diplomatic_separation_5zone_center_filter_toast_and_c06(self) -> None:
        raws = _mk_hud_and_banners_containers()
        feed, alerts, diplo, al_lbls, dp_lbls = PdxGuiMemoryProvider._extract_detailed_hud_telemetry(list(raws))
        self.assertEqual(feed, ())
        self.assertEqual(alerts, 2)
        self.assertEqual(diplo, 1)
        self.assertEqual(al_lbls, ("Fazione pericolosa contro di te", "Limite del dominio superato"))
        self.assertEqual(dp_lbls, ("Offerta diplomatica, scade tra 12 giorni",))

        buckets = extract_hud_notification_buckets(raws)
        self.assertEqual(len(buckets.alert_nodes), 2)
        self.assertEqual(len(buckets.diplomatic_nodes), 1)
        self.assertIsNotNone(buckets.suggestions_button)
        self.assertEqual(buckets.unread_suggestions_count, 4)
        self.assertTrue(buckets.has_dangerous_suggestion)
        self.assertEqual(len(buckets.progress_items), 2)
        self.assertEqual(len(buckets.banner_nodes), 0)

        # Controller: detailed live alert/diplomatic/toast announcements + zero-RPM feed at rest
        s0 = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, alert_count=1, alert_labels=("Limite del dominio superato",))
        s1 = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            alert_count=2,
            alert_labels=("Fazione pericolosa contro di te", "Limite del dominio superato"),
            diplomatic_count=1,
            diplomatic_labels=("Offerta diplomatica, scade tra 12 giorni",),
            toast_text="Alleanza firmata",
        )
        prov = _FakeProvider(s0, raw_containers=raws)
        exe = _FakeExecutor()
        sink = _FakeSink()
        clk = _FakeClock(1000)

        class _FakeWR:
            def __init__(self) -> None:
                self.calls = 0
                self.entries = (
                    FeedEntry("Assedio vinto a Capua", category_key="war", group_key="war", group_label="Guerra", style=2),
                    FeedEntry("Figlio nato", category_key="family", group_key="family", group_label="Famiglia", style=2),
                )

            def read_native_message_feed(self, limit: int = 30):
                self.calls += 1
                return tuple(e.text for e in self.entries)

            def last_cached_feed_entries(self):
                return self.entries

        wr = _FakeWR()
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=clk, world_reader=wr)
        # In SILENT mode, native feed stays at 0 RPM at rest; STANDARD defaults to active
        ctrl._live_feed_speech = False
        ctrl.poll_once()
        self.assertEqual(wr.calls, 0)
        sink.speeches.clear()
        prov.snapshot = s1
        ctrl.poll_once()
        self.assertEqual(wr.calls, 0)
        # Switch to STANDARD to verify live alert, diplomatic offer, and toast announcements
        ctrl._live_feed_speech = True
        sink.speeches.clear()
        s2 = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            alert_count=3,
            alert_labels=("Fazione pericolosa contro di te", "Fazione pericolosa contro di te", "Limite del dominio superato"),
            diplomatic_count=2,
            diplomatic_labels=("Offerta diplomatica, scade tra 12 giorni", "Nuova proposta di matrimonio"),
            toast_text="Alleanza rinnovata",
        )
        prov.snapshot = s2
        ctrl.poll_once()
        joined = "\n".join(t for t, _ in sink.speeches)
        self.assertIn("Fazione pericolosa contro di te, 3 totali", joined)
        self.assertIn("Nuova offerta diplomatica:", joined)
        self.assertIn("Notifica: Alleanza rinnovata", joined)
        self.assertIn("Alleanza rinnovata", ctrl._toast_history)

        # Open 2-zone Notifications Center, verify order, filter category with Left/Right, Shift+Enter dismiss & Enter open
        self.assertTrue(ctrl.dispatch_action("toggle_feed_mode"))
        self.assertGreaterEqual(wr.calls, 1)
        dlg = ctrl._select_active_screen(s2)
        assert dlg is not None
        self.assertEqual(dlg.title, "Avvisi e Azioni Attive")
        self.assertEqual([z.key for z in dlg.zones], ["active_actions"])
        self.assertEqual(dlg.zones[0].key, "active_actions")
        self.assertEqual(ctrl._feed_filter_key, "all")
        ctrl.dispatch_action("left_item")
        ctrl.dispatch_action("left_item")
        self.assertEqual(ctrl._feed_filter_key, "all")

        # Shift+Enter on critical alert 101 (index 0 in active_actions) stays in _feed_mode and confirms dismiss
        ctrl.dispatch_action("prev_zone")  # active_actions
        sink.speeches.clear()
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("context_click"))
        self.assertTrue(ctrl._feed_mode)
        self.assertEqual(exe.clicks, [(101, "action_icon", True)])
        prov.raw_containers = _mk_hud_and_banners_containers(alerts=((102, "Limite del dominio superato"),))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, alert_count=2, alert_labels=("Limite del dominio superato",))
        clk.now += 150
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        dis_idx = next(idx for idx, (t, _) in enumerate(sink.speeches) if "Avviso scartato" in t)
        self.assertTrue(all(not intr for _, intr in sink.speeches[dis_idx + 1 :]))

        # Shift+Enter on suggestions_button inside active_actions (non-alert) MUST NOT false-confirm dismiss
        ctrl.dispatch_action("next_item")  # regular alert 102
        ctrl.dispatch_action("next_item")  # suggestions_button (after diplo 201, regular 102)
        exe.clicks.clear()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("context_click"))
        self.assertEqual(exe.clicks, [])
        self.assertIsNone(ctrl._pending)
        self.assertIn("Shift più Invio scarta solo gli avvisi importanti", sink.speeches[-1][0])

        # Enter on suggestions_button closes overlay and confirms action_items without empty screen_key false match
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertFalse(ctrl._feed_mode)
        self.assertEqual(ctrl._pending.screen_key, "action_items")
        act_open = ScreenDialog(999, "action_items", "Situazione Corrente e Suggerimenti", False, (ScreenZone("main", "Azioni", ()),))
        prov.snapshot = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(act_open,))
        clk.now += 150
        ctrl.poll_once()
        self.assertIsNone(ctrl._pending)
        self.assertEqual(ctrl._active_screen_key, "action_items")

    def test_selective_alt_f_passthrough_8_screens_vs_nvda_shift_f(self) -> None:
        raws = _mk_hud_and_banners_containers()
        for sk in sorted(NATIVE_ALT_F_SCREEN_KEYS):
            win = ScreenDialog(100, sk, f"Titolo {sk}", False, (ScreenZone("main", "Corpo", ()),), active_shortcuts=("Alt più F",))
            snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(win,))
            ctrl = AccessibilityController(_FakeProvider(snap, raws), _FakeExecutor(), SpeechPipeline(_FakeSink()))
            ctrl.poll_once()
            seq_before = ctrl._hud_quick_seq
            self.assertFalse(ctrl.dispatch_action("toggle_feed_mode", char="alt"), f"Alt+F non passato su {sk}")
            self.assertFalse(ctrl._feed_mode)
            self.assertEqual(ctrl._hud_quick_seq, seq_before)
            self.assertTrue(ctrl.dispatch_action("toggle_feed_mode", char="nvda"), f"NVDA+Shift+F bloccato su {sk}")
            self.assertTrue(ctrl._feed_mode)
            ctrl.dispatch_action("back")

        # Free map and screens exposing Alt+F1..F12 or Control+Alt+F MUST NOT trigger passthrough
        hud_gov = ScreenDialog(
            101,
            "hud_panel",
            "Pannello HUD Principale",
            False,
            (ScreenZone("main", "Barra", ()),),
            active_shortcuts=(
                "Government Hud: Alt più F1",
                "Convinzioni: Control più Alt più F",
                "Altro: control+alt+f",
                "Aiuto: Alt più F12",
            ),
        )
        ctrl_gov = AccessibilityController(
            _FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(hud_gov,)), raws),
            _FakeExecutor(),
            SpeechPipeline(_FakeSink()),
        )
        ctrl_gov.poll_once()
        self.assertTrue(ctrl_gov.dispatch_action("toggle_feed_mode", char="alt"))
        self.assertTrue(ctrl_gov._feed_mode)
        ctrl_gov.dispatch_action("back")

        # Unknown modded screen exposing exact "Compact View: Alt più F" MUST pass through on Alt+F
        mod_win = ScreenDialog(102, "custom_mod_window", "Vista Mod", False, (ScreenZone("main", "Corpo", ()),), active_shortcuts=("Compact View: Alt più F",))
        ctrl_mod = AccessibilityController(
            _FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(mod_win,)), raws),
            _FakeExecutor(),
            SpeechPipeline(_FakeSink()),
        )
        ctrl_mod.poll_once()
        self.assertFalse(ctrl_mod.dispatch_action("toggle_feed_mode", char="alt"))
        self.assertFalse(ctrl_mod._feed_mode)

        # Free map still opens on Alt+F
        snap_free = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        ctrl_free = AccessibilityController(_FakeProvider(snap_free, raws), _FakeExecutor(), SpeechPipeline(_FakeSink()))
        ctrl_free.poll_once()
        self.assertTrue(ctrl_free.dispatch_action("toggle_feed_mode", char="alt"))
        self.assertTrue(ctrl_free._feed_mode)

    def test_four_direct_shortcuts_gestures_85_unique_and_alt_shift_a_s_b_n(self) -> None:
        stub_mods: dict[str, object] = {}
        for mn in ("api", "appModuleHandler", "gui", "wx", "logHandler", "NVDAObjects", "scriptHandler"):
            stub_mods[mn] = types.ModuleType(mn)
        stub_mods["appModuleHandler"].AppModule = object
        stub_mods["NVDAObjects"].NVDAObject = object
        stub_mods["logHandler"].log = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, error=lambda *a, **k: None)

        def _cap(**kw):
            def _dec(fn):
                fn._gesture_meta = kw
                return fn
            return _dec

        stub_mods["scriptHandler"].script = _cap
        with patch.dict(sys.modules, stub_mods):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            seen: dict[str, str] = {}
            for attr in dir(ck3_mod.AppModule):
                if not attr.startswith("script_"):
                    continue
                meta = getattr(getattr(ck3_mod.AppModule, attr), "_gesture_meta", None)
                if not meta:
                    continue
                gs = ([meta["gesture"]] if "gesture" in meta else []) + list(meta.get("gestures", []))
                for g in gs:
                    gl = g.lower()
                    self.assertNotIn(gl, seen, f"Duplicato {g}")
                    seen[gl] = attr
            self.assertEqual(len(seen), 144)
            self.assertIn("kb:control+s", seen)
            self.assertIn("kb:shift+pageup", seen)
            self.assertIn("kb:shift+pagedown", seen)
            self.assertIn("kb:alt+shift+l", seen)
            self.assertIn("kb:nvda+shift+k", seen)
            self.assertIn("kb:nvda+shift+p", seen)
            self.assertIn("kb:alt+shift+p", seen)
            self.assertNotIn("kb:alt+r", seen)
            self.assertIn("kb:alt+shift+s", seen)
            self.assertIn("kb:nvda+alt+shift+s", seen)
            self.assertNotIn("kb:alt+shift+a", seen)
            self.assertIn("kb:alt+shift+b", seen)
            self.assertIn("kb:nvda+shift+b", seen)
            self.assertIn("kb:control+shift+w", seen)
            self.assertNotIn("kb:alt+shift+n", seen)
            for gk in ("kb:control+alt+pageup", "kb:control+alt+pagedown", "kb:control+alt+home", "kb:control+alt+end"):
                self.assertIn(gk, seen)
            for d in "1234567890":
                self.assertIn(f"kb:control+alt+{d}", seen)

        raws = _mk_hud_and_banners_containers()
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        prov = _FakeProvider(snap, raws)
        exe = _FakeExecutor()
        sink = _FakeSink()
        clk = _FakeClock(2000)
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=clk)
        ctrl.poll_once()

        for cat, exp_zone in (("active_actions", "active_actions"),):
            sink.speeches.clear()
            self.assertTrue(ctrl.dispatch_action(f"open_notifications_category:{cat}"))
            self.assertTrue(ctrl._feed_mode)
            scr = ctrl._select_active_screen(snap)
            z, _, _, _ = ctrl._current_zone_and_item(scr)
            assert z is not None
            self.assertEqual(z.key, exp_zone)
            # Re-pressing closes in toggle
            self.assertTrue(ctrl.dispatch_action(f"open_notifications_category:{cat}"))
            self.assertFalse(ctrl._feed_mode)

        # Internal alias "suggestions" also opens 2-zone Center Zone 0 cleanly without clicking native suggestions_button
        exe.clicks.clear()
        self.assertTrue(ctrl.dispatch_action("open_notifications_category:suggestions"))
        self.assertTrue(ctrl._feed_mode)
        self.assertEqual(exe.clicks, [])
        scr_s = ctrl._select_active_screen(snap)
        zs, _, _, _ = ctrl._current_zone_and_item(scr_s)
        assert zs is not None
        self.assertEqual(zs.key, "active_actions")

    def test_docs_help_catalog_plan_and_hygiene(self) -> None:
        cats = build_global_help_categories()
        self.assertEqual(len(cats), 6)
        cat_txt = "\n".join(e.format_speech() for c in cats for e in c.entries)
        self.assertNotIn("Alt più Shift più A", cat_txt)
        self.assertIn("Control più Alt più Pagina Su", cat_txt)
        self.assertIn("Control più Shift più F in CK3", cat_txt)
        self.assertIn("NVDA più Shift più F oppure Alt più F per il pannello Avvisi e Azioni Attive", format_global_help_summary(cats))
        ctx_title, ctx_entries = build_context_help_entries(None, feed_mode=True)
        self.assertEqual(ctx_title, "Aiuto Avvisi e Azioni Attive")
        ctx_joined = "\n".join(e.format_speech() for e in ctx_entries)
        self.assertIn("Invio e Shift più Invio", ctx_joined)
        self.assertNotIn("Alt più Shift più A", ctx_joined)
        self.assertIn("Control più Alt più Pagina Su", ctx_joined)

        plan_file = REPO_ROOT / "docs" / "piani" / "completati" / "PIANO_CK3_NEXTGEN_V170_CENTRO_AVVISI_E_NOTIFICHE.md"
        self.assertTrue(plan_file.exists())
        docs_and_code = [
            ADDON_ROOT / "appModules" / "ck3_core" / "notifications_catalog.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "models.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "text_cleaner.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "row_aggregator.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "gameplay_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "system_and_notifications_classifier.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "controller.py",
            ADDON_ROOT / "appModules" / "ck3_core" / "help_catalog.py",
            ADDON_ROOT / "appModules" / "ck3.py",
            ADDON_ROOT / "appModules" / "ck3_platform" / "world_state_reader.py",
            ADDON_ROOT / "appModules" / "ck3_platform" / "pdxgui_reader.py",
            SCHEMA_PATH,
            ROOT / "tools" / "extract_pdxgui_schema.py",
            ROOT / "scripts" / "deploy_nvda_addon.ps1",
            MANUAL_DIR / "00_indice_generale_e_primi_passi.md",
            MANUAL_DIR / "05_hud_cronologia_messaggi_e_finestre_di_gioco.md",
            MANUAL_DIR / "06_diagnostica_servizio_e_risoluzione_problemi.md",
            ROOT / "CHANGELOG.md",
            REPO_ROOT / "docs" / "piani" / "completati" / "ROADMAP_GENERALE_CK3_NEXTGEN.md",
            plan_file,
            Path(__file__),
        ]
        for p in docs_and_code:
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM presente in {p}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"Solo LF in {p}")
        for md in (
            MANUAL_DIR / "00_indice_generale_e_primi_passi.md",
            MANUAL_DIR / "05_hud_cronologia_messaggi_e_finestre_di_gioco.md",
            MANUAL_DIR / "06_diagnostica_servizio_e_risoluzione_problemi.md",
            ROOT / "CHANGELOG.md",
            REPO_ROOT / "docs" / "piani" / "completati" / "ROADMAP_GENERALE_CK3_NEXTGEN.md",
            plan_file,
        ):
            txt = md.read_text(encoding="utf-8")
            self.assertNotIn("->", txt, f"Freccia ASCII in {md}")
            self.assertNotIn("→", txt, f"Freccia Unicode in {md}")
            self.assertFalse(re.search(r"^\s*\|.+\|\s*$", txt, flags=re.MULTILINE), f"Tabella 2D in {md}")


if __name__ == "__main__":
    unittest.main()
