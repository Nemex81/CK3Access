import sys
import unittest
from pathlib import Path
from unittest.mock import Mock
from dataclasses import replace
from concurrent.futures import Future
from time import monotonic
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from appModules.ck3_core.character_realm_flow import (
    CharacterRealmIntel, RealmBorderEntry, VassalTerritoryEntry,
    enrich_character_window_realm_intel, maybe_enrich_character_snapshot, activate,
)
from appModules.ck3_core.models import ProviderStatus, ScreenDialog, ScreenZone, UISnapshot, WidgetNode, WidgetKind

class TestRealmUI(unittest.TestCase):
    def setUp(self):
        def card(i, cid):
            return WidgetNode(i, "portrait", "CPdxGuiWidget", WidgetKind.BUTTON, "Ugo", character_id=cid)
        self.dialog = ScreenDialog(100, "character_window", "Personaggio", False,
            (ScreenZone("vassals", "Vassalli", (card(1, 21), card(2, 22))),
             ScreenZone("window_actions", "Azioni")), subject_char_id=10)
        self.intel = CharacterRealmIntel(10, (RealmBorderEntry(30, "Ada", "c_a", "A", ("c_b",), ("B",)),),
            (VassalTerritoryEntry(21, "Ugo", ("c_malta",), ("Malta",)),))
    def test_identity_and_idempotence(self):
        result = enrich_character_window_realm_intel(self.dialog, self.intel)
        self.assertIn("Malta", result.zones[0].items[0].label)
        self.assertEqual(result.zones[0].items[1].label, "Ugo")
        self.assertEqual(result.zones[-1].key, "window_actions")
        self.assertEqual(result, enrich_character_window_realm_intel(result, self.intel))
        self.assertEqual(self.dialog, enrich_character_window_realm_intel(self.dialog, replace(self.intel, subject_char_id=99)))
    def test_no_automatic_scan_and_unavailable(self):
        ctrl = Mock()
        ctrl._realm_session = None
        ctrl._get_cursor.return_value = (1, 0)
        ctrl._map_atlas = None
        ctrl._world_reader = Mock()
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(self.dialog,))
        rendered = maybe_enrich_character_snapshot(ctrl, snap)
        item = next(w for w in rendered.screens[0].all_items if w.name == "synthetic_realm_load")
        self.assertTrue(activate(ctrl, rendered, rendered.screens[0], item, False))
        ctrl._world_reader.read_character_realm_intel.assert_not_called()
        self.assertIn("non disponibile", ctrl._speech.speak_interrupt.call_args.args[0])

    def test_completed_load_search_and_stale(self):
        ctrl = Mock()
        ctrl._realm_session = None
        ctrl._get_cursor.return_value = (1, 0)
        ctrl._map_atlas = Mock()
        ctrl._world_reader.realm_context.return_value = (1, 200, 300, 1)
        snap = UISnapshot(ProviderStatus.READY, pid=1, screens=(self.dialog,))
        maybe_enrich_character_snapshot(ctrl, snap)
        session = ctrl._realm_session
        session.job = Future()
        session.job.set_result(((1, 200, 300, 1), self.intel, monotonic() + 30))
        rendered = maybe_enrich_character_snapshot(ctrl, snap)
        scr = rendered.screens[0]
        border = next(w for w in scr.all_items if w.name.startswith("synthetic_border:"))
        activate(ctrl, rendered, scr, border, False)
        ctrl._executor.open_find_title.assert_called_once_with("")
        self.assertIn("digita B", ctrl._speech.speak_interrupt.call_args.args[0])
        ctrl._executor.reset_mock()
        ctrl._world_reader.realm_context.return_value = (1, 200, 301, 1)
        activate(ctrl, rendered, scr, border, False)
        ctrl._executor.open_find_title.assert_not_called()
        self.assertIn("scaduti", ctrl._speech.speak_interrupt.call_args.args[0])
