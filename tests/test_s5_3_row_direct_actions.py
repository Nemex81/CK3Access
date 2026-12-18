# -*- coding: UTF-8 -*-
"""Unit and controller integration tests for Step S5.3 (row/entity direct actions)."""

from __future__ import annotations

import ast
import pathlib
import sys
import types
import unittest
from unittest.mock import patch

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_ADDON_ROOT = _ROOT / "addon"
_ADDON_APPMODULES = _ADDON_ROOT / "appModules"
for _p in (str(_ADDON_ROOT), str(_ADDON_APPMODULES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ck3_core.controller import AccessibilityController  # noqa: E402
from ck3_core.help_catalog import (  # noqa: E402
    build_context_help_entries,
    build_global_help_categories,
    format_global_help_summary,
)
from ck3_core.models import (  # noqa: E402
    ProviderStatus,
    ScreenDialog,
    ScreenPoint,
    ScreenZone,
    UISnapshot,
    WidgetKind,
    WidgetNode,
)
from ck3_core.row_actions import (  # noqa: E402
    RowActionChoice,
    RowActionPlan,
    RowActionRole,
    classify_row_widget_role,
    format_row_actions_announcement,
    resolve_row_actions,
)
from ck3_core.speech_pipeline import SpeechPipeline  # noqa: E402
from ck3_core.tactical_map import TacticalWorldSnapshot  # noqa: E402


class _FakeSink:
    def __init__(self) -> None:
        self.speeches: list[tuple[str, bool]] = []
        self.tones: list[tuple[float, int, int]] = []

    def speak(self, text: str, *, interrupt: bool = True, **kwargs) -> None:
        self.speeches.append((text, interrupt))

    def silence(self) -> None:
        pass

    def braille(self, text: str) -> None:
        pass

    def tone(self, hz: float, duration_ms: int, volume: int = 20) -> None:
        self.tones.append((hz, duration_ms, volume))


class _FakeExecutor:
    def __init__(self) -> None:
        self.clicks: list[tuple[int, bool]] = []

    def click_widget(self, item: WidgetNode, *, right_click: bool = False) -> bool:
        self.clicks.append((item.widget_id, right_click))
        return True

    def open_find_title(self, query: str) -> bool:
        return True

    def __getattr__(self, name: str):
        return lambda *a, **kw: True


class _FakeProvider:
    def __init__(self, snap: UISnapshot) -> None:
        self.snap = snap

    def read_snapshot(self, **kwargs) -> UISnapshot:
        return self.snap

    def last_raw_containers(self) -> tuple:
        return ()

    def read_active_shortcuts(self) -> tuple:
        return ()

    def read_tooltip_only(self) -> str:
        return ""

    def read_tactical_world(self, **kwargs) -> TacticalWorldSnapshot:
        return TacticalWorldSnapshot(in_game=True, date_text="1066", is_paused=True, game_speed=3)


def _w(
    wid: int,
    label: str,
    *,
    name: str = "",
    class_name: str = "CPdxGuiWidget",
    kind: WidgetKind = WidgetKind.BUTTON,
    zone_key: str = "main",
    path: str = "",
    group_key: str = "",
    group_label: str = "",
    enabled: bool = True,
    interactive: bool = True,
    selected: bool = False,
    client_point: ScreenPoint | None = ScreenPoint(50.0, 50.0),
) -> WidgetNode:
    return WidgetNode(
        widget_id=wid,
        name=name or f"w_{wid}",
        class_name=class_name,
        kind=kind,
        label=label,
        client_point=client_point,
        zone_key=zone_key,
        path=path,
        group_key=group_key,
        group_label=group_label,
        enabled=enabled,
        interactive=interactive,
        selected=selected,
    )


def _nvda_stubs() -> dict[str, types.ModuleType]:
    stub_mods: dict[str, types.ModuleType] = {}
    for mn in ("api", "appModuleHandler", "gui", "wx", "logHandler", "NVDAObjects", "scriptHandler", "tones", "ui", "speech"):
        stub_mods[mn] = types.ModuleType(mn)
    stub_mods["api"].getForegroundObject = lambda: None
    stub_mods["appModuleHandler"].AppModule = object
    stub_mods["NVDAObjects"].NVDAObject = object
    stub_mods["logHandler"].log = types.SimpleNamespace(
        info=lambda *a, **k: None,
        warning=lambda *a, **k: None,
        error=lambda *a, **k: None,
    )
    stub_mods["scriptHandler"].script = lambda **kw: (lambda fn: fn)
    stub_mods["gui"].mainFrame = None
    stub_mods["tones"].beep = lambda *a, **kw: None
    stub_mods["ui"].message = lambda *a, **kw: None
    stub_mods["speech"].speakText = lambda *a, **kw: None
    stub_mods["speech"].cancelSpeech = lambda *a, **kw: None
    stub_mods["wx"].CallAfter = lambda fn, *a, **kw: fn(*a, **kw)
    stub_mods["wx"].Timer = object
    return stub_mods


class TestS53RowDirectActions(unittest.TestCase):
    def test_classify_row_widget_role_all_roles_and_prefixes(self) -> None:
        # DETAIL_BADGE
        self.assertEqual(classify_row_widget_role(_w(1, "Nota", interactive=False)), RowActionRole.DETAIL_BADGE)
        self.assertEqual(classify_row_widget_role(_w(2, "Icona", class_name="CPdxGuiIcon")), RowActionRole.DETAIL_BADGE)
        self.assertEqual(classify_row_widget_role(_w(3, "Tratto", name="trait_icon")), RowActionRole.DETAIL_BADGE)
        self.assertEqual(classify_row_widget_role(_w(4, "Rito", name="rite_button")), RowActionRole.DETAIL_BADGE)
        self.assertEqual(
            classify_row_widget_role(_w(5, "Casata", kind=WidgetKind.BUTTON_GROUP, zone_key="character_grid_details")),
            RowActionRole.DETAIL_BADGE,
        )
        # BUTTON_GROUP fuori da character_grid_details e' azionabile (PRIMARY_ACTION)
        self.assertEqual(
            classify_row_widget_role(_w(6, "Stemma Reame", kind=WidgetKind.BUTTON_GROUP, zone_key="realm")),
            RowActionRole.PRIMARY_ACTION,
        )

        # SECONDARY_ACTION (nomi reali + prefissi canonici)
        for nm in ("fire_courtier", "execute", "release", "scheme_stop", "councillor_realm", "button_dismiss", "show_members_2"):
            self.assertEqual(classify_row_widget_role(_w(10, "X", name=nm)), RowActionRole.SECONDARY_ACTION, nm)
        for pfx in (
            "Licenzia Mario",
            "Abbandona Complotto",
            "Libera prigioniero: Ugo",
            "Giustizia prigioniero: Ugo",
        ):
            self.assertEqual(classify_row_widget_role(_w(11, pfx)), RowActionRole.SECONDARY_ACTION, pfx)

        # PRIMARY_ACTION (nomi reali + path + prefissi canonici)
        for nm in ("replace_courtier", "recruit_guest", "ransom", "scheme_agents", "show_tasks"):
            self.assertEqual(classify_row_widget_role(_w(20, "X", name=nm)), RowActionRole.PRIMARY_ACTION, nm)
        self.assertEqual(
            classify_row_widget_role(_w(21, "Incarichi", path="/root/show_tasks")),
            RowActionRole.PRIMARY_ACTION,
        )
        for pfx in (
            "Seleziona candidato: Ada",
            "Recluta a corte: Ada",
            "Recluta ospite: Ada",
            "Assegna al consiglio: Ada",
            "Riassegna al consiglio: Ada",
            "Scambia seggio: Ada",
            "Sostituisci Ada",
            "Riscatta prigioniero: Ugo",
        ):
            self.assertEqual(classify_row_widget_role(_w(22, pfx)), RowActionRole.PRIMARY_ACTION, pfx)

        # TASK_OR_TOGGLE
        self.assertEqual(classify_row_widget_role(_w(30, "Forza", kind=WidgetKind.TOGGLE)), RowActionRole.TASK_OR_TOGGLE)
        self.assertEqual(
            classify_row_widget_role(_w(31, "Sviluppo", path="/council_position_tasks/t1")),
            RowActionRole.TASK_OR_TOGGLE,
        )

        # INSPECT_OR_PORTRAIT
        self.assertEqual(classify_row_widget_role(_w(40, "Ritratto", kind=WidgetKind.PORTRAIT)), RowActionRole.INSPECT_OR_PORTRAIT)
        self.assertEqual(classify_row_widget_role(_w(41, "Titolo", name="title_button")), RowActionRole.INSPECT_OR_PORTRAIT)

        # Fallback su pulsante generico interattivo
        self.assertEqual(classify_row_widget_role(_w(50, "Apri dettagli")), RowActionRole.PRIMARY_ACTION)

    def test_resolve_row_actions_case_a_groups_and_fallbacks(self) -> None:
        # Corte/Prigionieri: ransom primario, execute/release secondario, trait_icon escluso
        gk = "ent_ugo"
        p_ugo = _w(1, "Conte Ugo", kind=WidgetKind.PORTRAIT, group_key=gk, group_label="Conte Ugo")
        b_trait = _w(2, "Coraggioso", name="trait_icon", zone_key="character_grid_details", group_key=gk)
        b_casata = _w(3, "Casata", kind=WidgetKind.BUTTON_GROUP, zone_key="character_grid_details", group_key=gk)
        b_ransom = _w(4, "Riscatta prigioniero: Ugo", name="ransom", group_key=gk)
        b_exec = _w(5, "Giustizia prigioniero: Ugo", name="execute", group_key=gk)
        scr_pris = ScreenDialog(
            1,
            "court_window",
            "Corte",
            True,
            (
                ScreenZone("prisoners", "Prigionieri", (p_ugo, b_ransom, b_exec)),
                ScreenZone("character_grid_details", "Dettagli", (b_trait, b_casata)),
            ),
        )
        plan_pris = resolve_row_actions(scr_pris, p_ugo)
        self.assertEqual(plan_pris.primary.widget.widget_id, 4)
        self.assertEqual(plan_pris.secondary.widget.widget_id, 5)
        all_ids = [c.widget.widget_id for c in plan_pris.all_actions]
        self.assertNotIn(2, all_ids)
        self.assertNotIn(3, all_ids)

        # Posizioni di Corte: replace_courtier primario, fire_courtier secondario
        gk_cp = "cp_medico"
        p_med = _w(10, "Medico", kind=WidgetKind.PORTRAIT, group_key=gk_cp, group_label="Medico")
        b_rep = _w(11, "Sostituisci Medico", name="replace_courtier", group_key=gk_cp)
        b_fire = _w(12, "Licenzia Medico", name="fire_courtier", group_key=gk_cp)
        scr_cp = ScreenDialog(2, "court_window", "Corte", True, (ScreenZone("cp", "Posizioni", (p_med, b_rep, b_fire)),))
        plan_cp = resolve_row_actions(scr_cp, p_med)
        self.assertEqual(plan_cp.primary.widget.widget_id, 11)
        self.assertEqual(plan_cp.secondary.widget.widget_id, 12)

        # Consiglio cross-zona + Intrigo + preferenza enabled=True
        gk_c = "council_maresciallo"
        c_port = _w(20, "Maresciallo", kind=WidgetKind.PORTRAIT, group_key=gk_c)
        c_rep_dis = _w(21, "Sostituisci", name="replace", group_key=gk_c, enabled=False)
        c_rep_en = _w(22, "Riassegna", name="reassign_to_position", group_key=gk_c, enabled=True)
        c_realm = _w(23, "Azioni reame consigliere", name="councillor_realm", group_key=gk_c)
        c_task = _w(24, "Addestra truppe", path="/council_position_tasks/t1", group_key=gk_c)
        scr_c = ScreenDialog(
            3,
            "council_window",
            "Consiglio",
            True,
            (
                ScreenZone("councillors", "Consiglieri", (c_port, c_rep_dis, c_rep_en, c_realm)),
                ScreenZone("council_tasks", "Incarichi", (c_task,)),
            ),
        )
        plan_c = resolve_row_actions(scr_c, c_port)
        self.assertEqual(plan_c.primary.widget.widget_id, 22)
        self.assertEqual(plan_c.secondary.widget.widget_id, 23)

        # Intrigo: scheme_agents primario, scheme_stop secondario
        gk_sch = "sch_1"
        s_title = _w(25, "Complotto Assassinio", kind=WidgetKind.LABEL, interactive=False, group_key=gk_sch)
        s_agents = _w(26, "Invita Agenti", name="scheme_agents", group_key=gk_sch)
        s_stop = _w(27, "Abbandona Complotto", name="scheme_stop", group_key=gk_sch)
        scr_sch = ScreenDialog(6, "intrigue_window", "Intrigo", True, (ScreenZone("schemes", "Complotti", (s_title, s_agents, s_stop)),))
        plan_sch = resolve_row_actions(scr_sch, s_title)
        self.assertEqual(plan_sch.primary.widget.widget_id, 26)
        self.assertEqual(plan_sch.secondary.widget.widget_id, 27)

        # Ripiego secondary su secondo PRIMARY/TASK_OR_TOGGLE in assenza di SECONDARY_ACTION + dedup (widget_id, right_click)
        gk_2p = "ent_due_azioni"
        w_p1 = _w(30, "Seleziona candidato: Ada", name="select", group_key=gk_2p)
        w_t1 = _w(31, "Incarico speciale", path="/task_items/x", group_key=gk_2p)
        scr_2p = ScreenDialog(4, "council_window", "Consiglio", True, (ScreenZone("main", "Lista", (w_p1, w_t1)),))
        plan_2p = resolve_row_actions(scr_2p, w_p1)
        self.assertEqual(plan_2p.primary.widget.widget_id, 30)
        self.assertEqual(plan_2p.secondary.widget.widget_id, 31)
        self.assertEqual(len(plan_2p.all_actions), len({(c.widget.widget_id, c.right_click) for c in plan_2p.all_actions}))

        # Solo ritratto nel gruppo -> ripiego clic destro "Menu interazioni"
        gk_only_p = "ent_solo_ritratto"
        p_only = _w(40, "Duca Marco", kind=WidgetKind.PORTRAIT, group_key=gk_only_p)
        scr_only_p = ScreenDialog(5, "character_finder_window", "Trova", True, (ScreenZone("main", "Lista", (p_only,)),))
        plan_only_p = resolve_row_actions(scr_only_p, p_only)
        self.assertEqual(plan_only_p.primary.widget.widget_id, 40)
        self.assertFalse(plan_only_p.primary.right_click)
        self.assertIsNotNone(plan_only_p.secondary)
        self.assertTrue(plan_only_p.secondary.right_click)
        self.assertEqual(plan_only_p.secondary.display_label, "Menu interazioni")

    def test_resolve_row_actions_case_b_single_items_and_formatting(self) -> None:
        # message_feed_panel: action_icon in active_actions vs suggestions_button
        w_act = _w(1, "Offerta alleanza", name="action_icon", zone_key="active_actions")
        w_sug = _w(2, "Suggerimento", name="suggestions_button", zone_key="active_actions")
        scr_feed = ScreenDialog(0, "message_feed_panel", "Avvisi", False, (ScreenZone("active_actions", "Azioni", (w_act, w_sug)),))
        self.assertTrue(resolve_row_actions(scr_feed, w_act).secondary.right_click)
        self.assertIsNone(resolve_row_actions(scr_feed, w_sug).secondary)

        # tactical_war_panel: client_point presente vs tactical_prov con client_point=None
        w_tac_ok = _w(3, "Armata 1", client_point=ScreenPoint(100.0, 100.0))
        w_tac_off = _w(4, "Assedio lontano", name="tactical_prov:Roma", client_point=None)
        scr_tac = ScreenDialog(0, "tactical_war_panel", "Tattica", False, (ScreenZone("armies", "Armate", (w_tac_ok, w_tac_off)),))
        self.assertTrue(resolve_row_actions(scr_tac, w_tac_ok).secondary.right_click)
        self.assertIsNone(resolve_row_actions(scr_tac, w_tac_off).secondary)

        # map_radar_panel, action_items, PORTRAIT isolato, BUTTON_GROUP in my_realm_window, decisions_view, non-interattivo
        w_rad = _w(5, "Pin Roma")
        self.assertTrue(resolve_row_actions(ScreenDialog(0, "map_radar_panel", "Radar", False, ()), w_rad).secondary.right_click)
        w_ai = _w(6, "Guerra dichiarabile")
        self.assertTrue(resolve_row_actions(ScreenDialog(1, "action_items", "Azioni", True, ()), w_ai).secondary.right_click)
        w_iso_p = _w(7, "Sovrano", kind=WidgetKind.PORTRAIT)
        self.assertTrue(resolve_row_actions(ScreenDialog(2, "character_window", "Personaggio", True, ()), w_iso_p).secondary.right_click)
        w_bg = _w(8, "Stemma Reame", kind=WidgetKind.BUTTON_GROUP, zone_key="realm")
        self.assertEqual(resolve_row_actions(ScreenDialog(3, "my_realm_window", "Reame", True, ()), w_bg).primary.widget.widget_id, 8)
        w_dec = _w(9, "Organizza Festa")
        plan_dec = resolve_row_actions(ScreenDialog(4, "decisions_view", "Decisioni", True, ()), w_dec)
        self.assertIsNotNone(plan_dec.primary)
        self.assertIsNone(plan_dec.secondary)
        w_lbl = _w(10, "Titolo sezione", interactive=False)
        plan_lbl = resolve_row_actions(ScreenDialog(5, "decisions_view", "Decisioni", True, ()), w_lbl)
        self.assertIsNone(plan_lbl.primary)
        self.assertIsNone(plan_lbl.secondary)

        # format_row_actions_announcement
        self.assertEqual(
            format_row_actions_announcement(RowActionPlan("Ugo", None, None, ())),
            "Nessuna azione diretta disponibile per questa voce.",
        )
        c1 = RowActionChoice(RowActionRole.PRIMARY_ACTION, _w(1, "Riscatta", enabled=False), False, "Riscatta", "r")
        c2 = RowActionChoice(RowActionRole.SECONDARY_ACTION, _w(2, "Libera", enabled=True), False, "Libera", "r")
        self.assertEqual(
            format_row_actions_announcement(RowActionPlan("Ugo", c1, c2, (c1, c2))),
            "Azioni per Ugo: 1, Riscatta (non disponibile); 2, Libera.",
        )
        self.assertEqual(
            format_row_actions_announcement(RowActionPlan("", c1, None, (c1,))),
            "Azioni: 1, Riscatta (non disponibile).",
        )
        self.assertEqual(
            format_row_actions_announcement(RowActionPlan("", None, c2, (c2,))),
            "Azioni: 2, Libera.",
        )

    def test_ck3_scripts_dispatch_and_passthrough(self) -> None:
        with patch.dict(sys.modules, _nvda_stubs()):
            sys.modules.pop("appModules.ck3", None)
            import appModules.ck3 as ck3_mod  # noqa: E402

            app = ck3_mod.AppModule.__new__(ck3_mod.AppModule)
            calls: list[str] = []

            class _Ctrl:
                def dispatch_action(self, action: str, **kw) -> bool:
                    calls.append(action)
                    return action != "row_list_actions"

            app._controller = _Ctrl()

            class _G:
                def __init__(self, d: str) -> None:
                    self.displayName = d
                    self.sent = 0

                def send(self) -> None:
                    self.sent += 1

            g1, g2, g3 = _G("alt+shift+1"), _G("alt+shift+2"), _G("alt+shift+3")
            app.script_rowPrimaryAction(g1)
            app.script_rowSecondaryAction(g2)
            app.script_rowListActions(g3)
            self.assertEqual(calls, ["row_primary_action", "row_secondary_action", "row_list_actions"])
            self.assertEqual(g1.sent, 0)
            self.assertEqual(g2.sent, 0)
            self.assertEqual(g3.sent, 1)

    def test_controller_row_actions_entity_focus_c06_and_guards(self) -> None:
        now_ms = [1000]
        gk = "cp_medico"
        p_med = _w(1, "Medico", kind=WidgetKind.PORTRAIT, zone_key="cp", group_key=gk, group_label="Medico")
        b_rep = _w(2, "Sostituisci Medico", name="replace_courtier", zone_key="cp", group_key=gk)
        b_fire = _w(3, "Licenzia Medico", name="fire_courtier", zone_key="cp", group_key=gk)
        b_dis = _w(4, "Disabilitato", name="replace_courtier", zone_key="cp", group_key=gk, enabled=False)
        scr_base = ScreenDialog(
            1,
            "court_window",
            "Corte",
            True,
            (
                ScreenZone("cp", "Posizioni", (p_med, b_rep, b_fire)),
                ScreenZone("other", "Altra zona", (_w(5, "Extra", zone_key="other"),)),
            ),
        )
        sink = _FakeSink()
        exe = _FakeExecutor()
        prov = _FakeProvider(UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr_base,)))
        ctrl = AccessibilityController(prov, exe, SpeechPipeline(sink), clock_ms=lambda: now_ms[0])
        ctrl.poll_once()

        # row_list_actions (Alt+Shift+3)
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("row_list_actions"))
        self.assertEqual(sink.speeches[-1][0], "Azioni per Medico: 1, Sostituisci Medico; 2, Licenzia Medico.")
        self.assertEqual(exe.clicks, [])

        # row_primary_action su controllo fratello -> esegue widget 2 + annuncio "Eseguo: ..."
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("row_primary_action"))
        self.assertEqual(exe.clicks[-1], (2, False))
        self.assertIn("Eseguo: Sostituisci Medico", sink.speeches[-1][0])
        self.assertEqual(ctrl._pending.screen_key, "court_window")

        # Conferma C-06 ramo else: su pend_item fratello diverso dal cursore (stesso group_key)
        b_rep2 = _w(2, "Sostituisci Medico (Aggiornato)", name="replace_courtier", zone_key="cp", group_key=gk)
        prov.snap = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(
                ScreenDialog(
                    1,
                    "court_window",
                    "Corte",
                    True,
                    (
                        ScreenZone("cp", "Posizioni", (p_med, b_rep2, b_fire)),
                        ScreenZone("other", "Altra zona", (_w(5, "Extra", zone_key="other"),)),
                    ),
                ),
            ),
        )
        now_ms[0] += 100
        ctrl.poll_once()
        self.assertIn("Sostituisci Medico (Aggiornato)", sink.speeches[-1][0])

        # Dentro entity_focus: base_scr risolto + TOGGLE non emette falsi delta inter-zona
        t_ef = _w(6, "Automazione", kind=WidgetKind.TOGGLE, zone_key="cp", group_key=gk, selected=False)
        scr_ef_base = ScreenDialog(
            1,
            "court_window",
            "Corte",
            True,
            (
                ScreenZone("cp", "Posizioni", (p_med, t_ef)),
                ScreenZone("other", "Altra zona", (_w(5, "Extra", zone_key="other"),)),
            ),
        )
        prov.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr_ef_base,))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("enter_entity_focus"))
        self.assertTrue(ctrl.dispatch_action("row_primary_action"))
        self.assertEqual(ctrl._pending.screen_key, "court_window")
        t_ef2 = _w(6, "Automazione", kind=WidgetKind.TOGGLE, zone_key="cp", group_key=gk, selected=True)
        prov.snap = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(
                ScreenDialog(
                    1,
                    "court_window",
                    "Corte",
                    True,
                    (
                        ScreenZone("cp", "Posizioni", (p_med, t_ef2)),
                        ScreenZone("other", "Altra zona", (_w(5, "Extra", zone_key="other"),)),
                    ),
                ),
            ),
        )
        sink.speeches.clear()
        now_ms[0] += 100
        ctrl.poll_once()
        joined_ef = " | ".join(s for s, _ in sink.speeches)
        self.assertIn("attivato", joined_ef)
        self.assertNotIn("nessun risultato", joined_ef)
        ctrl.dispatch_action("exit_entity_focus")

        # Controllo disabilitato -> "Non disponibile" e nessun "Eseguo:"
        prov.snap = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(ScreenDialog(2, "court_window", "Corte", True, (ScreenZone("cp", "Posizioni", (b_dis,)),)),),
        )
        ctrl.poll_once()
        sink.speeches.clear()
        self.assertTrue(ctrl.dispatch_action("row_primary_action"))
        self.assertIn("Non disponibile", sink.speeches[0][0])
        self.assertFalse(any("Eseguo:" in s for s, _ in sink.speeches))

        # Nessuna azione secondaria -> play_error + messaggio esplicito
        prov.snap = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(ScreenDialog(3, "decisions_view", "Decisioni", True, (ScreenZone("d", "D", (_w(50, "Festa"),)),)),),
        )
        ctrl.poll_once()
        sink.speeches.clear()
        sink.tones.clear()
        self.assertTrue(ctrl.dispatch_action("row_secondary_action"))
        self.assertEqual(sink.speeches[-1][0], "Nessuna azione secondaria per questa voce.")
        self.assertTrue(any(abs(hz - 220.0) < 1.0 for hz, _, _ in sink.tones))

        # Nessuna azione primaria (DETAIL_BADGE non interattivo) -> play_error + messaggio esplicito
        prov.snap = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(ScreenDialog(3, "decisions_view", "Decisioni", True, (ScreenZone("d", "D", (_w(51, "Nota", interactive=False),)),)),),
        )
        ctrl.poll_once()
        sink.speeches.clear()
        sink.tones.clear()
        self.assertTrue(ctrl.dispatch_action("row_primary_action"))
        self.assertEqual(sink.speeches[-1][0], "Nessuna azione primaria per questa voce.")
        self.assertTrue(any(abs(hz - 220.0) < 1.0 for hz, _, _ in sink.tones))

        # Pannelli virtuali: tactical_war_panel, map_radar_panel, message_feed_panel + fallback base_scr is None -> scr
        tac_scr = ScreenDialog(
            0,
            "tactical_war_panel",
            "Tattica",
            False,
            (ScreenZone("armies", "Armate", (_w(60, "Armata", client_point=ScreenPoint(100.0, 100.0)),)),),
        )
        prov.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(tac_scr,))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("row_secondary_action"))
        self.assertEqual(exe.clicks[-1], (60, True))

        rad_scr = ScreenDialog(
            0,
            "map_radar_panel",
            "Radar",
            False,
            (ScreenZone("pins", "Pin", (_w(61, "Pin Roma", client_point=ScreenPoint(200.0, 200.0)),)),),
        )
        prov.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(rad_scr,))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("row_secondary_action"))
        self.assertEqual(exe.clicks[-1], (61, True))

        feed_scr = ScreenDialog(
            0,
            "message_feed_panel",
            "Avvisi",
            False,
            (ScreenZone("active_actions", "Azioni", (_w(62, "Offerta", name="action_icon", zone_key="active_actions"),)),),
        )
        prov.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(feed_scr,))
        ctrl.poll_once()
        self.assertTrue(ctrl.dispatch_action("row_secondary_action"))
        self.assertEqual(exe.clicks[-1], (62, True))

        # Guardie: help_overlay_open, focused_is_editbox, editing_mode, map_explorer, scr is None, not READY, not enabled
        prov.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr_base,))
        ctrl.poll_once()
        ctrl.dispatch_action("toggle_context_help")
        self.assertTrue(ctrl.dispatch_action("row_primary_action"))
        ctrl.dispatch_action("toggle_context_help")

        prov.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr_base,), focused_is_editbox=True)
        ctrl.poll_once()
        self.assertFalse(ctrl.dispatch_action("row_primary_action"))

        prov.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=(scr_base,))
        ctrl.poll_once()
        ctrl._editing_mode = True
        self.assertFalse(ctrl.dispatch_action("row_primary_action"))
        ctrl._editing_mode = False
        ctrl._map_explorer_active = True
        self.assertFalse(ctrl.dispatch_action("row_primary_action"))
        ctrl._map_explorer_active = False

        prov.snap = UISnapshot(status=ProviderStatus.READY, pid=1, viewport_w=1920, viewport_h=1080, screens=())
        ctrl.poll_once()
        self.assertFalse(ctrl.dispatch_action("row_primary_action"))

        # item is None (schermata attiva con zona vuota) -> False
        prov.snap = UISnapshot(
            status=ProviderStatus.READY,
            pid=1,
            viewport_w=1920,
            viewport_h=1080,
            screens=(ScreenDialog(4, "court_window", "Corte", True, (ScreenZone("empty", "Vuota", ()),)),),
        )
        ctrl.poll_once()
        self.assertFalse(ctrl.dispatch_action("row_primary_action"))

        prov.snap = UISnapshot(status=ProviderStatus.NOT_RUNNING, pid=0, viewport_w=1920, viewport_h=1080, screens=(scr_base,))
        ctrl.poll_once()
        self.assertFalse(ctrl.dispatch_action("row_primary_action"))
        ctrl._enabled = False
        self.assertFalse(ctrl.dispatch_action("row_primary_action"))

    def test_help_catalog_and_ast_utf8_crlf_invariants(self) -> None:
        cats = {c.key: c for c in build_global_help_categories()}
        nav_keys = [e.keys for e in cats["navigation"].entries]
        self.assertIn("Alt più Shift più 1 e Alt più Shift più 2", nav_keys)
        self.assertIn("Alt più Shift più 3", nav_keys)
        self.assertIn("Alt più Shift più 1, 2 e 3", format_global_help_summary())

        for kw in ("tactical_war_mode", "map_radar_mode", "feed_mode"):
            _, entries = build_context_help_entries(None, **{kw: True})
            self.assertTrue(any(e.keys == "Alt più Shift più 1, 2 e 3" for e in entries), kw)

        scr_grp = ScreenDialog(1, "court_window", "Corte", True, (ScreenZone("z", "Z", (_w(1, "A", group_key="g1"),)),))
        _, e_grp = build_context_help_entries(scr_grp)
        self.assertTrue(any(e.keys == "Alt più Shift più 1, 2 e 3" for e in e_grp))

        scr_ef = ScreenDialog(5, "court_window", "Corte", True, (ScreenZone("entity_focus", "Dettaglio", (_w(1, "A", group_key="g1"),)),))
        _, e_ef = build_context_help_entries(scr_ef)
        self.assertTrue(any(e.keys == "Alt più Shift più 1, 2 e 3" for e in e_ef))

        scr_port = ScreenDialog(2, "character_window", "P", True, (ScreenZone("z", "Z", (_w(1, "A", kind=WidgetKind.PORTRAIT),)),))
        _, e_port = build_context_help_entries(scr_port)
        self.assertTrue(any(e.keys == "Alt più Shift più 1, 2 e 3" for e in e_port))

        scr_ai = ScreenDialog(3, "action_items", "Azioni", True, (ScreenZone("z", "Z", (_w(1, "A"),)),))
        _, e_ai = build_context_help_entries(scr_ai)
        self.assertTrue(any(e.keys == "Alt più Shift più 1, 2 e 3" for e in e_ai))

        scr_plain = ScreenDialog(4, "settings_window", "Imp", True, (ScreenZone("z", "Z", (_w(1, "Opz"),)),))
        _, e_plain = build_context_help_entries(scr_plain)
        self.assertFalse(any(e.keys == "Alt più Shift più 1, 2 e 3" for e in e_plain))

        row_act_path = _ADDON_APPMODULES / "ck3_core" / "row_actions.py"
        tree = ast.parse(row_act_path.read_text(encoding="utf-8"))
        forbidden = {"logging", "ctypes", "wx", "api", "gui", "ui", "speech", "ck3_platform", "tones", "logHandler"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden)

        for p in (
            row_act_path,
            _ADDON_APPMODULES / "ck3.py",
            _ADDON_APPMODULES / "ck3_core" / "controller.py",
            _ADDON_APPMODULES / "ck3_core" / "help_catalog.py",
            pathlib.Path(__file__).resolve(),
        ):
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM trovato in {p}")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"LF isolato trovato in {p}")


if __name__ == "__main__":
    unittest.main()
