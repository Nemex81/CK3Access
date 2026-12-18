# -*- coding: UTF-8 -*-
"""Deterministic synthetic-RAM tests for PdxGuiMemoryProvider (Contracts C-03 & C-04)."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import ProviderStatus, WidgetKind  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import (  # noqa: E402
    DEFAULT_SCHEMA_PATH,
    PdxGuiMemoryProvider,
)


class FakeMemoryBackend:
    """In-memory ReadProcessMemory simulator with explicit CPdxArray/std::string/RTTI layout."""

    def __init__(self, *, pid: int = 4242, exe_base: int = 0x140000000) -> None:
        self.pid = pid
        self.exe_base = exe_base
        self.exe_path = ""
        self.attached = True
        self.closed = False
        self._mem: dict[int, bytearray] = {}
        self._next_heap = 0x22000000000

    def ensure_attached(self) -> bool:
        return self.attached

    def close(self) -> None:
        self.closed = True

    def write_at(self, addr: int, data: bytes) -> None:
        self._mem[addr] = bytearray(data)

    def alloc(self, size: int) -> int:
        addr = self._next_heap
        self._mem[addr] = bytearray(size)
        self._next_heap += (size + 0xFF) & ~0xFF
        return addr

    def write_u64(self, addr: int, off: int, val: int) -> None:
        struct.pack_into("<Q", self._mem[addr], off, val)

    def write_u32(self, addr: int, off: int, val: int) -> None:
        struct.pack_into("<I", self._mem[addr], off, val)

    def write_f32(self, addr: int, off: int, val: float) -> None:
        struct.pack_into("<f", self._mem[addr], off, val)

    def read_bytes(self, addr: int, size: int) -> bytes | None:
        for base, buf in self._mem.items():
            end = base + len(buf)
            if base <= addr and addr + size <= end:
                s = addr - base
                return bytes(buf[s : s + size])
        return None


def _write_msvc_std_str(be: FakeMemoryBackend, obj_addr: int, off: int, text: str, force_heap: bool = False) -> None:
    raw = text.encode("utf-8")
    sz = len(raw)
    if sz <= 15 and not force_heap:
        be._mem[obj_addr][off : off + sz] = raw
        be.write_u64(obj_addr, off + 16, sz)
        be.write_u64(obj_addr, off + 24, 15)
    else:
        cap = max(31, sz + 1)
        hptr = be.alloc(cap + 1)
        be._mem[hptr][:sz] = raw
        be.write_u64(obj_addr, off, hptr)
        be.write_u64(obj_addr, off + 16, sz)
        be.write_u64(obj_addr, off + 24, cap)


def _write_cpdxarray(be: FakeMemoryBackend, owner_addr: int, off: int, ptrs: list[int], extra_cap: int = 0) -> None:
    sz = len(ptrs)
    cap = max(sz + extra_cap, 1 if sz == 0 and extra_cap == 0 else sz + extra_cap)
    arr_ptr = be.alloc(max(1, cap) * 8)
    for i, ptr in enumerate(ptrs):
        be.write_u64(arr_ptr, i * 8, ptr)
    for i in range(sz, cap):
        be.write_u64(arr_ptr, i * 8, 0xDEADBEEFDEADBEEF)
    be.write_u64(owner_addr, off, arr_ptr)
    be.write_u32(owner_addr, off + 8, cap)
    be.write_u32(owner_addr, off + 12, sz)


class TestPdxGuiReaderMock(unittest.TestCase):
    def setUp(self) -> None:
        self.schema = json.loads(DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.base = 0x140000000
        self.be = FakeMemoryBackend(exe_base=self.base)

        # Synthetic PE header at base
        hdr = bytearray(0x1000)
        hdr[0:2] = b"MZ"
        e_lfanew = 0x100
        struct.pack_into("<I", hdr, 0x3C, e_lfanew)
        hdr[e_lfanew : e_lfanew + 4] = b"PE\x00\x00"
        ts = int(self.schema["pe_metadata"]["time_date_stamp"], 16)
        sz_img = int(self.schema["pe_metadata"]["size_of_image"], 16)
        struct.pack_into("<I", hdr, e_lfanew + 8, ts)
        struct.pack_into("<I", hdr, e_lfanew + 4 + 20 + 56, sz_img)
        self.be.write_at(self.base, bytes(hdr))

        vts = {k: self.base + int(v, 16) for k, v in self.schema["vtable_rvas"].items()}
        self.vts = vts

        # Dynamic MSVC RTTI block for CGuiPortraitButton (intentionally absent from pdxgui_schema.json!)
        td_rva = 0x05200000
        td_buf = bytearray(128)
        raw_rtti = b".?AVCGuiPortraitButton@@\x00"
        td_buf[16 : 16 + len(raw_rtti)] = raw_rtti
        self.be.write_at(self.base + td_rva, bytes(td_buf))

        col_addr = self.base + 0x05200100
        col_buf = struct.pack("<IIIIII", 1, 0, 0, td_rva, 0, 0x05200100)
        self.be.write_at(col_addr, col_buf)

        portrait_meta_addr = self.base + 0x05200200
        self.be.write_at(portrait_meta_addr, struct.pack("<QQ", col_addr, 0))
        self.portrait_vt = portrait_meta_addr + 8

        def make_gfx(gframe: int) -> int:
            gptr = self.be.alloc(0x140)
            self.be.write_u32(gptr, 0x11C, gframe)
            return gptr

        def make_widget(
            cls_name: str,
            name: str,
            *,
            vt_override: int = 0,
            flags: int = 0x00,
            x: float = 0.0,
            y: float = 0.0,
            w: float = 100.0,
            h: float = 40.0,
            scale: float = 1.0,
            text: str | None = None,
            force_heap_text: bool = False,
            gfx_frame: int | None = None,
            children: list[int] | None = None,
            extra_cap: int = 0,
        ) -> int:
            size = 0x490 if cls_name in ("CPdxGuiTextbox", "CPdxGuiEditbox") else 0x240
            wptr = self.be.alloc(size)
            self.be.write_u64(wptr, 0, vt_override or vts[cls_name])
            self.be._mem[wptr][0xD0] = flags
            if gfx_frame is not None:
                self.be.write_u64(wptr, 0xC8, make_gfx(gfx_frame))
            self.be.write_f32(wptr, 0x110, scale)
            self.be.write_f32(wptr, 0x120, x)
            self.be.write_f32(wptr, 0x124, y)
            self.be.write_f32(wptr, 0x128, w)
            self.be.write_f32(wptr, 0x12C, h)
            _write_msvc_std_str(self.be, wptr, 0x1B8, name)
            if text is not None:
                _write_msvc_std_str(self.be, wptr, 0x450, text, force_heap=force_heap_text)
            if children is not None or extra_cap:
                _write_cpdxarray(self.be, wptr, 0xF0, children or [], extra_cap=extra_cap)
            return wptr

        # 1) ButtonGroup wrapping PushButton + Textbox ("Achievement")
        bg_tb = make_widget("CPdxGuiTextbox", "", text="Achievement")
        bg_btn = make_widget("CPdxGuiPushButton", "", x=0, y=0, w=50, h=30)
        btn_group = make_widget("CPdxGuiButtonGroup", "", x=300, y=700, w=120, h=50, children=[bg_btn, bg_tb])

        # 2) Disabled Continue button at logical (100, 200, 200x40) -> center (400, 440) at scale 2.0
        cont_tb = make_widget("CPdxGuiTextbox", "", text="Continua")
        cont_btn = make_widget("CPdxGuiPushButton", "continue_button_disabled", flags=0x06, x=100, y=200, w=200, h=40, children=[cont_tb])

        # 3) Enabled New Game button using heap std::string (> 15 bytes)
        new_tb = make_widget("CPdxGuiTextbox", "", text="Nuova Partita (Esteso)", force_heap_text=True)
        new_btn = make_widget("CPdxGuiPushButton", "new_game_button", flags=0x00, x=100, y=260, w=200, h=40, children=[new_tb])

        # 4) Transparent (flags=0x20) decorative ButtonGroup MUST NOT be emitted as interactive
        transp_grp = make_widget("CPdxGuiButtonGroup", "realm_flag", flags=0x20, x=50, y=50, w=60, h=90)

        # 5) Zero-size shortcut relay MUST NOT be emitted as button, MUST appear in active_shortcuts
        sc_btn = make_widget("CPdxGuiPushButton", "find_title_shortcut", flags=0x00, x=0, y=0, w=0, h=0)

        # 6) Dynamic RTTI CGuiPortraitButton
        portrait_btn = make_widget("CPdxGuiWidget", "", vt_override=self.portrait_vt, flags=0x00, x=200, y=100, w=80, h=100)

        # 7) Tab bar buttons with gframe=4 (selected) vs gframe=1 (unselected)
        t1_tb = make_widget("CPdxGuiTextbox", "", text="Personaggio")
        t1_btn = make_widget("CPdxGuiPushButton", "", x=300, y=40, w=160, h=36, gfx_frame=4, children=[t1_tb])
        t2_tb = make_widget("CPdxGuiTextbox", "", text="Senza Terra")
        t2_btn = make_widget("CPdxGuiPushButton", "", x=480, y=40, w=160, h=36, gfx_frame=1, children=[t2_tb])
        tab_bar = make_widget("CPdxGuiWidget", "tab_buttons", w=400, h=40, children=[t1_btn, t2_btn])

        # 8) Scrollable grid container
        row_btn = make_widget("CPdxGuiPushButton", "", x=10, y=10, w=100, h=30, children=[make_widget("CPdxGuiTextbox", "", text="Riga Lista")])
        grid = make_widget("CPdxGuiFixedGridBox", "items_grid", w=300, h=200, children=[row_btn])

        # 9) Hidden container pruned
        decoy_btn = make_widget("CPdxGuiPushButton", "decoy_btn", children=[make_widget("CPdxGuiTextbox", "", text="Decoy Nascosto")])
        hidden_box = make_widget("CPdxGuiContainer", "hidden_panel", flags=0x08, children=[decoy_btn])

        # 10) Editbox
        search_ed = make_widget("CPdxGuiEditbox", "search_input", x=400, y=100, w=180, h=30, text="testo iniziale")

        menu_panel = make_widget(
            "CPdxGuiWidget",
            "mainmenu_panel_bottom",
            w=1920,
            h=1080,
            children=[cont_btn, new_btn, btn_group, transp_grp, sc_btn, portrait_btn, tab_bar, grid, hidden_box, search_ed],
            extra_cap=3,
        )
        frontend_layer = make_widget("CPdxGuiWidget", "frontend", children=[menu_panel], extra_cap=2)
        layer_root = make_widget("CPdxGuiWidget", "_layer_", children=[menu_panel])
        main_root = make_widget("CPdxGuiWidget", "_root_", scale=2.0, w=1920, h=1080, children=[frontend_layer], extra_cap=5)

        self.tt_tb = make_widget("CPdxGuiTextbox", "tip_body", text="\x15TOOLTIP:GAME_CONCEPT,gold #bold Nessun salvataggio#! \x16gold_icon!\x15!")
        self.tt_default = make_widget("CPdxGuiContainer", "DefaultTooltipWidget", flags=0x08, children=[self.tt_tb])
        self.tt_root = make_widget("CPdxGuiWidget", "_tooltip_root_", children=[self.tt_default])

        self.gui_mgr = self.be.alloc(0x280)
        self.be.write_u64(self.gui_mgr, 0xC8, layer_root)
        self.be.write_u64(self.gui_mgr, 0xD0, main_root)
        self.be.write_u64(self.gui_mgr, 0xD8, self.tt_root)
        _write_cpdxarray(self.be, self.gui_mgr, 0x220, [self.tt_default], extra_cap=3)

        gui_mgr_rva = int(self.schema["gui_mgr_rva"], 16)
        self.be.write_at(self.base + gui_mgr_rva, struct.pack("<Q", self.gui_mgr))

    def test_snapshot_extraction_rtti_selected_transparent_and_guards(self) -> None:
        prov = PdxGuiMemoryProvider(backend=self.be)
        snap = prov.read_snapshot(include_labels=True)

        self.assertEqual(snap.status, ProviderStatus.READY)
        self.assertEqual((snap.viewport_w, snap.viewport_h), (3840, 2160))
        scr = snap.screens[0]

        names = {it.name for it in scr.all_items}
        items = {it.label: it for it in scr.all_items}

        # Transparent (0x20) realm_flag and 0x0 find_title_shortcut must NOT be interactive items
        self.assertNotIn("realm_flag", names)
        self.assertNotIn("find_title_shortcut", names)
        self.assertIn("Trova Titolo: tasto V", scr.active_shortcuts)

        # Dynamic RTTI CGuiPortraitButton detected
        portraits = [it for it in scr.all_items if it.kind == WidgetKind.PORTRAIT]
        self.assertEqual(len(portraits), 1)
        self.assertEqual(portraits[0].class_name, "CGuiPortraitButton")

        # Tab active/selected state read from gframe=4
        self.assertEqual(items["Personaggio"].kind, WidgetKind.TAB)
        self.assertTrue(items["Personaggio"].selected)
        self.assertEqual(items["Senza Terra"].kind, WidgetKind.TAB)
        self.assertFalse(items["Senza Terra"].selected)

        # Scrollable grid propagation
        self.assertTrue(items["Riga Lista"].scrollable)

        # Core checks preserved
        self.assertFalse(items["Continua"].enabled)
        self.assertAlmostEqual(items["Continua"].client_point.x, 400.0)
        self.assertAlmostEqual(items["Continua"].client_point.y, 440.0)
        self.assertIn("Nuova Partita (Esteso)", items)
        self.assertNotIn("Decoy Nascosto", items)

        # Tooltip extraction with cleaned \x15TOOLTIP and \x16gold_icon!
        self.assertEqual(prov.read_tooltip_only(), "")
        self.be._mem[self.tt_default][0xD0] = 0x00
        self.assertEqual(prov.read_tooltip_only(), "Nessun salvataggio oro")

        prov.close()
        self.assertTrue(self.be.closed)

    def test_fail_closed_states(self) -> None:
        self.be.attached = False
        prov = PdxGuiMemoryProvider(backend=self.be)
        self.assertEqual(prov.read_snapshot().status, ProviderStatus.NOT_RUNNING)

        self.be.attached = True
        struct.pack_into("<I", self.be._mem[self.base], 0x108, 0x12345678)
        self.assertEqual(prov.read_snapshot().status, ProviderStatus.UNSUPPORTED_VERSION)

    def test_transparent_active_tab_speed3_trait_and_nested_decorator(self) -> None:
        vts = self.vts

        def make_w(
            cls_name: str,
            name: str,
            *,
            flags: int = 0x00,
            x: float = 10.0,
            y: float = 10.0,
            w: float = 100.0,
            h: float = 40.0,
            text: str | None = None,
            gfx_frame: int | None = None,
            children: list[int] | None = None,
        ) -> int:
            size = 0x490 if cls_name in ("CPdxGuiTextbox", "CPdxGuiEditbox") else 0x240
            wptr = self.be.alloc(size)
            self.be.write_u64(wptr, 0, vts[cls_name])
            self.be._mem[wptr][0xD0] = flags
            if gfx_frame is not None:
                gptr = self.be.alloc(0x140)
                self.be.write_u32(gptr, 0x11C, gfx_frame)
                self.be.write_u64(wptr, 0xC8, gptr)
            self.be.write_f32(wptr, 0x120, x)
            self.be.write_f32(wptr, 0x124, y)
            self.be.write_f32(wptr, 0x128, w)
            self.be.write_f32(wptr, 0x12C, h)
            _write_msvc_std_str(self.be, wptr, 0x1B8, name)
            if text is not None:
                _write_msvc_std_str(self.be, wptr, 0x450, text)
            if children is not None:
                _write_cpdxarray(self.be, wptr, 0xF0, children)
            return wptr

        # Active tab with flags=0x20 (alwaystransparent=yes) and gframe=4 MUST be kept & selected
        t1_icon = make_w("CPdxGuiPushButton", "tab_icon", flags=0x20, w=20, h=20)
        t1_name = make_w("CPdxGuiTextbox", "tab_name", text="Dominio")
        t1_btn = make_w("CPdxGuiPushButton", "tab_domain", flags=0x20, x=20, y=50, w=120, h=40, gfx_frame=4, children=[t1_icon, t1_name])

        # Anonymous PushButton recognized as TAB by tab_name + Laws normalized to Leggi
        t2_name = make_w("CPdxGuiTextbox", "tab_name", text="Laws")
        t2_btn = make_w("CPdxGuiPushButton", "", flags=0x00, x=150, y=50, w=120, h=40, gfx_frame=1, children=[t2_name])

        # Outer button wrapping an anonymous empty decorator child PushButton (must be suppressed)
        deco_inner = make_w("CPdxGuiPushButton", "", flags=0x00, x=5, y=5, w=30, h=30)
        dec_tb = make_w("CPdxGuiTextbox", "", text="Rinforza la Linea")
        dec_outer = make_w("CPdxGuiPushButton", "", flags=0x00, x=20, y=150, w=200, h=40, children=[deco_inner, dec_tb])

        # Close button so panel stays well-formed
        close_btn = make_w("CPdxGuiPushButton", "button_close", flags=0x00, x=400, y=20, w=30, h=30)

        realm_win = make_w("CPdxGuiWidget", "my_realm_window", w=600, h=800, children=[t1_btn, t2_btn, dec_outer, close_btn])
        win_layer = make_w("CPdxGuiWidget", "windows_layer", children=[realm_win])

        # Timeline with speed_3 transparent active + trait_icon in character_window
        speed3 = make_w("CPdxGuiPushButton", "speed_3", flags=0x20, x=900, y=900, w=30, h=30)
        timeline = make_w("CPdxGuiWidget", "timeline_widget", w=400, h=80, children=[speed3])
        top_layer = make_w("CPdxGuiWidget", "top", children=[timeline])

        trait_ic = make_w("CPdxGuiIcon", "trait_icon", flags=0x20, x=40, y=200, w=32, h=32)
        char_win = make_w("CPdxGuiWidget", "character_window", w=500, h=800, children=[trait_ic])
        mid_layer = make_w("CPdxGuiWidget", "middle", children=[char_win])

        root = make_w("CPdxGuiWidget", "_root_", w=1920, h=1080, children=[win_layer, top_layer, mid_layer])
        self.be.write_f32(root, 0x110, 1.0)
        layer_r = make_w("CPdxGuiWidget", "_layer_", children=[realm_win])
        self.be.write_u64(self.gui_mgr, 0xC8, layer_r)
        self.be.write_u64(self.gui_mgr, 0xD0, root)

        prov = PdxGuiMemoryProvider(backend=self.be)
        snap = prov.read_snapshot(include_labels=False, hud_mode=True)
        realm = snap.find_screen("my_realm_window")
        self.assertIsNotNone(realm)
        by_zone = {z.key: z for z in realm.zones}
        self.assertEqual([z.key for z in realm.zones], ["tabs", "realm_overview", "window_actions"])
        tab_labels = {it.label: it for it in by_zone["tabs"].items}
        self.assertEqual(tab_labels["Dominio"].kind, WidgetKind.TAB)
        self.assertTrue(tab_labels["Dominio"].selected)
        self.assertEqual(tab_labels["Leggi"].kind, WidgetKind.TAB)
        self.assertFalse(tab_labels["Leggi"].selected)
        # Exactly one decision item (no leaked anonymous decorator sub-button)
        content_btns = [it for it in by_zone["realm_overview"].items if it.interactive]
        self.assertEqual([it.label for it in content_btns], ["Rinforza la Linea"])

        # Timeline speed_3 inside HUD selected=True
        hud = snap.find_screen("hud_panel")
        sp3 = next(it for it in hud.all_items if it.name == "speed_3")
        self.assertTrue(sp3.selected)

        # Trait icon exposed inside character_window
        ch = snap.find_screen("character_window")
        self.assertTrue(any(it.name == "trait_icon" for it in ch.all_items))


if __name__ == "__main__":
    unittest.main()
