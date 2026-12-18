# -*- coding: UTF-8 -*-
"""Unit tests for Jomini markup, binary tooltip/icon sequences, and Italian fallbacks."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.text_cleaner import (  # noqa: E402
    clean_jomini_text,
    resolve_fallback_label,
)


class TestTextCleaner(unittest.TestCase):
    def test_clean_checksum_control_sequences(self) -> None:
        raw = "\x15V; 876e\x15! \x15X (Modificato)\x15!"
        self.assertEqual(clean_jomini_text(raw), "876e (Modificato)")

    def test_clean_binary_tooltip_and_x16_icons_from_lobbyview(self) -> None:
        s1 = "\x15E; \x15TOOLTIP:GAME_CONCEPT,liege Signore\x15!\x15!"
        self.assertEqual(clean_jomini_text(s1), "Signore")

        s2 = (
            "\x15E; \x15TOOLTIP:GAME_CONCEPT,feudal_i \x16government_type_feudal!\x15!\x15! "
            "\x15E; \x15TOOLTIP:GAME_CONCEPT,realm Regno\x15!\x15! "
            "\x15TOOLTIP:GOVERNMENT_TYPE,feudal_government \x15L; Feudale\x15!\x15!"
        )
        self.assertEqual(clean_jomini_text(s2), "Regno Feudale")

        s3 = "\x16warning_icon! \x15X Nessun \x15E; \x15TOOLTIP:GAME_CONCEPT,player_heir Erede\x15!\x15!\x15!"
        self.assertEqual(clean_jomini_text(s3), "avviso Nessun Erede")

        s4 = "\x15high Conte\x15! \x15high Gundakar\x15! di Innsbruck, \x15low 28\x15!"
        self.assertEqual(clean_jomini_text(s4), "Conte Gundakar di Innsbruck, 28")

        # Deduplicate adjacent identical word from icon + text
        self.assertEqual(clean_jomini_text("\x16gold_icon! Oro 150"), "Oro 150")

    def test_clean_hash_tags_and_icons(self) -> None:
        raw = "Costo: #bold 150#! @gold_icon! e 50 @prestige_icon!\n#weak Non puoi iniziare ora#!"
        cleaned = clean_jomini_text(raw)
        self.assertEqual(cleaned, "Costo: 150 oro e 50 prestigio, Non puoi iniziare ora")

    def test_clean_unknown_icon_and_empty_inputs(self) -> None:
        self.assertEqual(clean_jomini_text("Testo @custom_mystery_icon! fine"), "Testo fine")
        self.assertEqual(clean_jomini_text(None), "")
        self.assertEqual(clean_jomini_text("   \r\n  "), "")

    def test_resolve_fallback_labels(self) -> None:
        self.assertEqual(resolve_fallback_label("new_game_button"), "Nuova Partita")
        self.assertEqual(resolve_fallback_label("continue_button_disabled"), "Continua")
        self.assertEqual(resolve_fallback_label("pick_any_character_button"), "Scegli qualsiasi sovrano")
        self.assertEqual(resolve_fallback_label("unknown_widget_xyz"), "")


if __name__ == "__main__":
    unittest.main()
