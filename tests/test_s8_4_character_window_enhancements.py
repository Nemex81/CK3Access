# -*- coding: UTF-8 -*-
"""Test unitari per S8.4 — Finestra Personaggio: doppia opinione, tratti italiani, salute/sessualità, età ritratti secondari."""

from __future__ import annotations

from pathlib import Path
import struct
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.controller import AccessibilityController  # noqa: E402
from appModules.ck3_core.models import ProviderStatus, RawContainer, RawNode, ScreenPoint, UISnapshot, WidgetKind  # noqa: E402
from appModules.ck3_core.screen_classifier import classify_containers  # noqa: E402
from appModules.ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402
from test_controller_and_c06 import FakeExecutor, FakeProvider, FakeSpeechSink  # noqa: E402


class _FakeMem:
    def __init__(self, mem: dict[int, bytes]) -> None:
        self._mem = mem
        self.strict_tooltip_presence = False

    def read_bytes(self, addr: int, size: int) -> bytes | None:
        for base, buf in self._mem.items():
            if base <= addr < base + len(buf):
                off = addr - base
                return buf[off : off + size]
        return None


class TestS84CharacterWindowEnhancements(unittest.TestCase):
    def test_no_duplicate_opinion_health_sexuality_traits_card_and_secondary_ages(self) -> None:
        base = "/windows_layer/character_window/main_content"
        main_char = f"{base}/main_characters/tutorial_highlight_main_character_button"
        traits_root = f"{base}/character_info/name_and_traits/3_personality_traits/personality_traits"
        nodes = (
            RawNode(1, "character_name", "CPdxGuiTextbox", WidgetKind.LABEL, "Contessa Eufèmia", interactive=False, path=f"{base}/character_name"),
            RawNode(2, "character_age", "CPdxGuiTextbox", WidgetKind.LABEL, "25", interactive=False, path=f"{base}/character_age"),
            RawNode(3, "character_health_icon", "CPdxGuiIcon", WidgetKind.LABEL, "Salute ottima", interactive=False, path=f"{base}/name_health_and_relationship/health"),
            RawNode(4, "character_sexuality_icon", "CPdxGuiIcon", WidgetKind.LABEL, "Eterosessuale", interactive=False, path=f"{base}/name_health_and_relationship/character_relation_and_ai/sex"),
            RawNode(5, "character_relation_to_you", "CPdxGuiTextbox", WidgetKind.LABEL, "Moglie e Contessa", interactive=False, path=f"{base}/character_relation_to_you"),
            RawNode(6, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{main_char}/CGuiPortraitButton", character_age=25),
            RawNode(7, "tutorial_highlight_character_view_opinion", "CPdxGuiTextbox", WidgetKind.LABEL, "0", interactive=False, has_tooltip=True, client_point=ScreenPoint(260, 590), path=f"{main_char}/tutorial_highlight_portrait_opinion/tutorial_highlight_character_view_opinion"),
            # Real trait names + overlapping virtue layer
            RawNode(10, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "Socievole", client_point=ScreenPoint(10, 10), sort_x=10, sort_y=10, path=f"{traits_root}/c0/normal_trait/trait_icon"),
            RawNode(11, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "Fiducioso", client_point=ScreenPoint(50, 10), sort_x=50, sort_y=10, path=f"{traits_root}/c1/virtue_trait/trait_icon"),
            RawNode(12, "trait_icon", "CPdxGuiIcon", WidgetKind.BUTTON, "Fiducioso", client_point=ScreenPoint(50, 10), sort_x=50, sort_y=10, path=f"{traits_root}/c1/virtue_trait/trait_icon"),
            # key_ties portraits under /main_characters/ must NOT inherit subject name
            RawNode(18, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{base}/main_characters/religious_superior/religious_superior_portrait/CGuiPortraitButton", character_age=61),
            RawNode(19, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "", path=f"{base}/main_characters/liege_etc_area/liege_portrait/CGuiPortraitButton", character_age=29),
            # Secondary portraits with character_age
            RawNode(20, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Ritratto: Coniuge", path=f"{base}/family/spouse/CGuiPortraitButton", character_age=29),
            RawNode(21, "", "CGuiPortraitButton", WidgetKind.PORTRAIT, "Ritratto: Familiare, +90", path=f"{base}/family/children/CGuiPortraitButton", character_age=3),
        )
        screen = classify_containers((RawContainer(500, "windows_layer", "character_window", nodes, subject_char_id=43619),), include_labels=False)[0][0]
        stats = next(z for z in screen.zones if z.key == "stats_and_traits").items
        labels = [w.label for w in stats]

        id_card = next(w.label for w in stats if w.name == "char_identity_card")
        self.assertIn("Età 25", id_card)
        self.assertIn("Salute ottima", id_card)
        self.assertIn("Eterosessuale", id_card)
        self.assertIn("Sua opinione verso di te: 0", id_card)

        # Opinion value must appear only once (in char_identity_card), not on the portrait sub-label
        self.assertEqual(sum(1 for l in labels if "sua opinione verso di te" in l.lower()), 1)
        self.assertIn("Dettaglio opinione, premi Invio o Diviso", labels)

        # Pressing Enter on the opinion label must trigger hover_for_tooltip instead of "non attivabile"
        snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(screen,))
        exe = FakeExecutor()
        hovered = []
        def _fake_hover(widget, reader_fn, cb, fast_mode=False):
            hovered.append(widget.name)
            cb("Opinione: +0 (Nessun modificatore)")
            return True
        exe.hover_for_tooltip = _fake_hover
        sink = FakeSpeechSink()
        ctrl = AccessibilityController(FakeProvider(snap), exe, SpeechPipeline(sink=sink))
        ctrl.poll_once()
        op_idx = next(i for i, w in enumerate(stats) if w.name == "tutorial_highlight_character_view_opinion")
        for _ in range(op_idx):
            ctrl.dispatch_action("next_item")
        self.assertTrue(ctrl.dispatch_action("activate"))
        self.assertEqual(hovered, ["tutorial_highlight_character_view_opinion"])
        self.assertTrue(any("Opinione: +0" in t for t, _ in sink.speeches))

        # key_ties portraits use semantic role labels + age
        kt_labels = [w.label for w in next(z for z in screen.zones if z.key == "key_ties").items]
        self.assertIn("Ritratto: Superiore Religioso, 61 anni", kt_labels)
        self.assertIn("Ritratto: Signore, 29 anni", kt_labels)

        # Traits card and deduplicated individual trait buttons with virtue suffix
        traits_card = next(w.label for w in stats if w.name == "char_traits_card")
        self.assertEqual(traits_card, "Tratti: Socievole, Fiducioso (virtù)")
        trait_btns = [w.label for w in stats if w.name == "trait_icon"]
        self.assertEqual(trait_btns, ["Socievole", "Fiducioso (virtù)"])

        # Secondary portraits include age
        rel_items = next(z for z in screen.zones if z.key == "relations_and_court").items
        rel_labels = [w.label for w in rel_items]
        self.assertTrue(any("Coniuge, 29 anni" in l for l in rel_labels))
        self.assertTrue(any("Familiare, 3 anni" in l for l in rel_labels))

    def test_char_status_icons_and_trait_gdo_resolution(self) -> None:
        r = PdxGuiMemoryProvider(pid=0)
        r._dc_available = True
        r._dc_gdo_key_off = 0x10
        r._dc_gdo_mag_off = 0x08
        r._dc_gdo_mag_val = 0x4F624447
        r._dc_type_names = ("_null_type_", "Trait")
        r._ensure_dc_type_names = lambda: r._dc_type_names
        r._off_data_handler = 0
        r._dc_offsets = {
            "data_handler_ptr": 0,
            "dh_ctx_arr": 0,
            "dh_ctx_cnt": 8,
            "ctx_stride": 0x50,
            "ctx_raw_ptr": 0x00,
            "ctx_func_impl_ptr": 0x38,
            "ctx_func_handle_off": 0x18,
            "ctx_var_idx": 0x40,
            "ctx_type_id": 0x48,
        }

        # Health (60x60) frame 3 -> Salute scarsa; Sexuality (40x40) frame 2 -> Omosessuale
        gb_h = bytearray(0xC0)
        struct.pack_into("<III", gb_h, 0xA0, 60, 60, 3)
        r._read_gfx_info = lambda wb: (bytes(gb_h), "CPdxGuiGfxTypeImageSprite")
        self.assertEqual(
            r._resolve_char_status_icon_label(b"\x00" * 16, "/windows_layer/character_window/main_content/name_health_and_relationship/icon"),
            ("character_health_icon", "Salute scarsa"),
        )
        gb_s = bytearray(0xC0)
        struct.pack_into("<III", gb_s, 0xA0, 40, 40, 2)
        r._read_gfx_info = lambda wb: (bytes(gb_s), "CPdxGuiGfxTypeImageSprite")
        self.assertEqual(
            r._resolve_char_status_icon_label(b"\x00" * 16, "/windows_layer/character_window/main_content/name_health_and_relationship/character_relation_and_ai/icon"),
            ("character_sexuality_icon", "Omosessuale"),
        )

        # Trait GDO resolution -> Italian name in gdo_localization_it.json
        dh_ptr, ctx_ptr, trait_ptr = 0x500000, 0x510000, 0x520000
        gdo = bytearray(0x40)
        struct.pack_into("<I", gdo, 0x08, r._dc_gdo_mag_val)
        ctx = bytearray(0x50)
        struct.pack_into("<Q", ctx, 0x00, trait_ptr)
        struct.pack_into("<b", ctx, 0x40, 0)
        struct.pack_into("<i", ctx, 0x48, 1)
        r._backend = _FakeMem({dh_ptr: struct.pack("<Qi", ctx_ptr, 1), ctx_ptr: bytes(ctx), trait_ptr: bytes(gdo)})
        r._read_std_str = lambda buf, off: "gregarious" if off == 0x10 else ""
        self.assertEqual(r._resolve_datacontext_label(struct.pack("<Q", dh_ptr)), "Socievole")


if __name__ == "__main__":
    unittest.main()
