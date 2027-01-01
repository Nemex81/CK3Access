# -*- coding: UTF-8 -*-
"""Comprehensive S13 test suite for CK3 1.21.2 Multiplayer accessibility (IT/EN, privacy, guards, live replays)."""

from __future__ import annotations

import json
import pathlib
import sys
import unittest

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
_ADDON_ROOT = _REPO_ROOT / "addon"
if str(_ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(_ADDON_ROOT))

from appModules.ck3_core.diagnostics_session import DiagnosticSessionManager, redact_edit_text
from appModules.ck3_core.gameplay_classifier import is_password_edit_node, node_to_widget
from appModules.ck3_core.i18n import use_language
from appModules.ck3_core.models import (
    RawContainer,
    RawNode,
    ScreenPoint,
    WidgetKind,
)
from appModules.ck3_core.multiplayer_classifier import MULTIPLAYER_SCREEN_ROOTS
from appModules.ck3_core.quicksave_flow import _FRONTEND_SCREENS
from appModules.ck3_core.row_aggregator import enrich_and_aggregate_nodes
from appModules.ck3_core.screen_classifier import classify_containers

_BASELINE_DIR = (
    pathlib.Path.home()
    / "OneDrive"
    / "progetti dei frati"
    / "accessible games"
    / "ck3 access manager"
    / "docs"
    / "report"
    / "allegati"
    / "live_snapshots"
    / "sessioni"
    / "sessione_20270101_s13_multiplayer_baseline"
)


def _rn(
    wid: int,
    name: str,
    kind: WidgetKind,
    path: str,
    label: str = "",
    *,
    cls: str = "CPdxGuiPushButton",
    interactive: bool = True,
    enabled: bool = True,
    selected: bool = False,
    is_radio: bool = False,
    x: float = 100.0,
    y: float = 100.0,
    w: float = 120.0,
    h: float = 30.0,
    edit_text: str = "",
    edit_raw_text: str = "",
    edit_is_password: bool = False,
) -> RawNode:
    return RawNode(
        widget_id=wid,
        name=name,
        class_name=cls,
        kind=kind,
        label=label,
        static_tooltip="",
        enabled=enabled,
        interactive=interactive,
        selected=selected,
        is_radio=is_radio,
        client_point=ScreenPoint(x, y),
        width=w,
        height=h,
        sort_x=x,
        sort_y=y,
        path=path,
        edit_text=edit_text,
        edit_raw_text=edit_raw_text,
        edit_is_password=edit_is_password,
    )


def _load_real_containers(filename: str, roots: set[str] | None = None) -> tuple[RawContainer, ...]:
    data = json.loads((_BASELINE_DIR / filename).read_text(encoding="utf-8"))
    out: list[RawContainer] = []
    for c in data["raw_containers"]:
        if roots is not None and c["root_name"] not in roots:
            continue
        nodes = tuple(
            RawNode(
                widget_id=n["widget_id"],
                name=n["name"],
                class_name=n["class_name"],
                kind=WidgetKind(n["kind"]),
                label=n["label"],
                static_tooltip=n.get("static_tooltip", ""),
                enabled=n["enabled"],
                interactive=n["interactive"],
                selected=n["selected"],
                is_radio=n.get("is_radio", False),
                client_point=ScreenPoint(*n["client_point"]) if n.get("client_point") else None,
                width=n["width"],
                height=n["height"],
                sort_x=n["sort_x"],
                sort_y=n["sort_y"],
                path=n["path"],
                edit_text=n.get("edit_text", ""),
                edit_is_password=n.get("edit_is_password", False),
            )
            for n in c["nodes"]
        )
        out.append(
            RawContainer(
                container_id=c["container_id"],
                root_name=c["root_name"],
                layer_name=c["layer_name"],
                nodes=nodes,
                is_native_modal=c.get("is_native_modal", False),
            )
        )
    return tuple(out)


class TestS13MultiplayerAccessibility(unittest.TestCase):
    def test_password_privacy_widget_and_diagnostics_raw_redaction(self) -> None:
        raw_host_pw = _rn(
            1,
            "game_password",
            WidgetKind.EDIT,
            "/windows_layer/mainmenu_mp_game_setup/tab_game_setup/game_password",
            "game password",
            cls="CPdxGuiEditbox",
            edit_text="SegretoMP99",
            edit_raw_text="SegretoMP99",
            edit_is_password=False,
        )
        self.assertTrue(is_password_edit_node(raw_host_pw))
        w = node_to_widget(raw_host_pw, "host_settings", "Password partita")
        self.assertTrue(w.edit_is_password)
        self.assertNotIn("SegretoMP99", w.edit_text)
        self.assertNotIn("SegretoMP99", w.edit_raw_text)
        self.assertEqual(len(w.edit_raw_text), len("SegretoMP99"))

        raw_sdk_pw = _rn(
            2,
            "sdk_editbox",
            WidgetKind.EDIT,
            "/confirmation/login_window/log_in/sdk_login_entry_password/sdk_editbox",
            "sdk editbox",
            cls="CPdxGuiEditbox",
            edit_text="PdxSecret123",
            edit_is_password=False,
        )
        self.assertTrue(is_password_edit_node(raw_sdk_pw))

        # Raw diagnostic capture must redact game_password even when Jomini omits password=yes
        mgr = DiagnosticSessionManager()
        c = RawContainer(container_id=0x101, root_name="mainmenu_mp_game_setup", layer_name="windows_layer", nodes=(raw_host_pw,))
        raw_out = mgr._serialize_raw_containers((c,), include_hud=True)
        raw_json = json.dumps(raw_out, ensure_ascii=False)
        self.assertNotIn("SegretoMP99", raw_json)
        self.assertIn('"edit_is_password": true', raw_json)
        # Bypass check: literal "protetto, " prefix must still be redacted!
        self.assertEqual(redact_edit_text("protetto, password_reale", True), f"[redatto, {len('protetto, password_reale')} caratteri]")
        self.assertEqual(redact_edit_text("protetto, 8 caratteri", True), "protetto, 8 caratteri")

    def test_frontend_guards_and_preload_storm_guard_preserved(self) -> None:
        for key in ("JominiServerBrowser", "JominiMultiplayerSetupWindow", "JominiJoinServerDialog", "login_window"):
            self.assertIn(key, _FRONTEND_SCREENS)
            self.assertIn(key, MULTIPLAYER_SCREEN_ROOTS)

        # Preload storm guard still suppresses ghost stack when login_window + save_game_window + load_screen coexist
        c_login = RawContainer(container_id=1, root_name="login_window", layer_name="confirmation", nodes=(_rn(11, "sdk_editbox", WidgetKind.EDIT, "/login_window/log_in/sdk_login_entry_email/sdk_editbox", "sdk editbox"),))
        c_save = RawContainer(container_id=2, root_name="save_game_window", layer_name="confirmation", nodes=(_rn(12, "save_button", WidgetKind.BUTTON, "/save_game_window/save_button", "Salva"),))
        c_load = RawContainer(container_id=3, root_name="load_screen", layer_name="frontend", nodes=(_rn(13, "load_status_text", WidgetKind.LABEL, "/load_screen/load_status_text", "Caricamento", interactive=False),))
        scrs, _, _ = classify_containers((c_login, c_save, c_load), include_labels=True)
        self.assertEqual([s.screen_key for s in scrs], ["load_screen"])

    def test_server_browser_inline_empty_and_populated_it_en(self) -> None:
        c = RawContainer(
            container_id=10,
            root_name="JominiServerBrowser",
            layer_name="windows_layer",
            nodes=(
                _rn(1, "header_text", WidgetKind.LABEL, "/JominiServerBrowser/header/header_text", "Unisciti alla Partita Multigiocatore", interactive=False, x=470, y=24),
                _rn(2, "button_checkbox", WidgetKind.TOGGLE, "/JominiServerBrowser/filters/button_checkbox", "", cls="CPdxGuiCheckButton", x=25, y=117, w=20, h=20),
                _rn(3, "", WidgetKind.LABEL, "/JominiServerBrowser/filters/lbl1", "Nessuna Password", interactive=False, x=96, y=117),
                _rn(4, "game_name_filter_editbox", WidgetKind.EDIT, "/JominiServerBrowser/filters/game_name_filter_editbox", "game name filter editbox", cls="CPdxGuiEditbox", x=612, y=119, w=380, h=25),
                _rn(5, "", WidgetKind.BUTTON_GROUP, "/JominiServerBrowser/filters/refresh", "Aggiorna", x=878, y=117, w=94, h=30),
                _rn(6, "", WidgetKind.BUTTON, "/JominiServerBrowser/sort/name", "Nome della Partita", x=151, y=178, w=260, h=33),
                _rn(7, "", WidgetKind.BUTTON, "/JominiServerBrowser/sort/pw", "", x=780, y=178, w=80, h=33),
                # Scrolled server row whose sort_y overlaps direct_connect server_id_editbox!
                _rn(8, "", WidgetKind.BUTTON, "/JominiServerBrowser/CPdxGuiScrollArea/CPdxGuiVBoxLayout/srv_1", "Game of Alpha, 2 / 32, Lobby, (2a67), Partecipa", enabled=False, x=470, y=985, w=890, h=33),
                _rn(9, "server_id_editbox", WidgetKind.EDIT, "/JominiServerBrowser/direct/server_id_editbox", "server id editbox", cls="CPdxGuiEditbox", x=387, y=980, w=535, h=25),
                _rn(10, "", WidgetKind.BUTTON, "/JominiServerBrowser/direct/paste", "", x=685, y=978, w=30, h=30),
                _rn(11, "", WidgetKind.BUTTON, "/JominiServerBrowser/direct/join", "Partecipa tramite l’ID", x=820, y=978, w=220, h=33),
            ),
        )
        scrs, _, _ = classify_containers((c,), include_labels=False)
        sb = scrs[0]
        self.assertFalse(sb.is_modal)
        zones = {z.key: z for z in sb.zones}
        self.assertEqual(len(zones["server_list"].items), 1)
        self.assertEqual(len(zones["direct_connect"].items), 3)
        self.assertIn("Ordina per password", [w.label for w in zones["server_filters"].items])
        self.assertIn("Incolla ID Server", [w.label for w in zones["direct_connect"].items])
        self.assertIn("Aggiorna elenco server", [w.label for w in zones["server_filters"].items])

        with use_language("en"):
            scrs_en, _, _ = classify_containers((c,), include_labels=False)
            sb_en = scrs_en[0]
            self.assertEqual(sb_en.title, "Multiplayer Server Browser")
            z_en = {z.key: z for z in sb_en.zones}
            self.assertEqual(z_en["server_filters"].title, "Server Filters and Sorting")
            self.assertIn("Sort by password", [w.label for w in z_en["server_filters"].items])
            self.assertIn("Paste Server ID", [w.label for w in z_en["direct_connect"].items])
            self.assertIn("Refresh server list", [w.label for w in z_en["server_filters"].items])

    def test_join_server_password_dialog_never_says_save_name(self) -> None:
        c = RawContainer(
            container_id=11,
            root_name="JominiJoinServerDialog",
            layer_name="confirmation",
            nodes=(
                _rn(1, "", WidgetKind.LABEL, "/JominiJoinServerDialog/lbl", "Inserisci la password del server", interactive=False, x=200, y=100),
                _rn(2, "password", WidgetKind.EDIT, "/JominiJoinServerDialog/password", "password", cls="CPdxGuiEditbox", x=200, y=140, w=200, h=25, edit_is_password=True),
                _rn(3, "", WidgetKind.BUTTON, "/JominiJoinServerDialog/decline", "", x=140, y=190, w=100, h=30),
                _rn(4, "", WidgetKind.BUTTON, "/JominiJoinServerDialog/submit", "", x=260, y=190, w=100, h=30),
            ),
        )
        scrs, _, _ = classify_containers((c,), include_labels=False)
        dlg = scrs[0]
        self.assertTrue(dlg.is_modal)
        self.assertEqual(dlg.zones[0].title, "Password Partita e Conferma")
        self.assertNotIn("Nome Salvataggio", dlg.zones[0].title)
        self.assertTrue(any(w.name == "mp_password_summary_card" for w in dlg.zones[0].items))
        self.assertTrue(any(w.edit_is_password for w in dlg.zones[0].items))
        self.assertEqual([w.label for w in dlg.zones[0].items if w.kind == WidgetKind.BUTTON], ["Annulla", "Conferma"])

    def test_public_lobbyview_mp_no_ironman_stepper_false_positive(self) -> None:
        nodes = (
            _rn(1, "show_players", WidgetKind.TAB, "/lobbyview/tabs/show_players", "Giocatori", x=112, y=21, w=200, h=42),
            _rn(2, "show_settings", WidgetKind.TAB, "/lobbyview/tabs/show_settings", "Impostazioni della Partita", selected=True, x=351, y=21, w=200, h=42),
            _rn(3, "", WidgetKind.LABEL, "/lobbyview/ironman_on", "Modalità Ironman attiva", interactive=False, x=520, y=545),
            _rn(4, "", WidgetKind.LABEL, "/lobbyview/ironman_off", "Modalità Ironman disattivata", interactive=False, x=520, y=565),
            _rn(5, "game_name", WidgetKind.EDIT, "/lobbyview/mp_info/box/game_name", "game name", cls="CPdxGuiEditbox", x=220, y=526, w=380, h=25),
            _rn(6, "", WidgetKind.BUTTON, "/lobbyview/mp_info/box/btns/apply1", "", x=450, y=526, w=25, h=25),
            _rn(7, "game_password", WidgetKind.EDIT, "/lobbyview/mp_info/box/game_password", "game password", cls="CPdxGuiEditbox", x=220, y=570, w=380, h=25),
            _rn(8, "", WidgetKind.BUTTON, "/lobbyview/mp_info/box/btns/apply2", "", x=450, y=570, w=25, h=25),
            _rn(9, "hotjoin_autoaccept", WidgetKind.TOGGLE, "/lobbyview/mp_info/hotjoin_autoaccept", "", cls="CPdxGuiCheckButton", x=20, y=615, w=20, h=20),
            _rn(10, "", WidgetKind.LABEL, "/lobbyview/mp_info/hotjoin_lbl", "Accettazione automatica quando ci si connette all’Organizzatore", interactive=False, x=240, y=615),
        )
        enriched = enrich_and_aggregate_nodes(nodes)
        for n in enriched:
            self.assertNotIn("valore precedente", n.label.lower())
            self.assertNotIn("valore successivo", n.label.lower())
        scrs, _, _ = classify_containers((RawContainer(container_id=20, root_name="lobbyview", layer_name="_layer_", nodes=nodes),), include_labels=False)
        mp_z = next(z for z in scrs[0].zones if z.key == "mp_lobby")
        lbls = [w.label for w in mp_z.items]
        self.assertIn("Nome partita", lbls)
        self.assertIn("Applica nome partita", lbls)
        self.assertIn("Password partita", lbls)
        self.assertIn("Applica password partita", lbls)
        pw_w = next(w for w in mp_z.items if w.name == "game_password")
        self.assertTrue(pw_w.edit_is_password)

    def test_sp_lobbyview_has_no_mp_zone(self) -> None:
        c = RawContainer(
            container_id=21,
            root_name="lobbyview",
            layer_name="_layer_",
            nodes=(
                _rn(1, "character_name", WidgetKind.LABEL, "/lobbyview/character_name", "Duca Arduino", interactive=False, x=1500, y=200),
                _rn(2, "game_rules_button", WidgetKind.BUTTON, "/lobbyview/game_rules_button", "Regole di Gioco", x=1500, y=800),
            ),
        )
        scrs, _, _ = classify_containers((c,), include_labels=False)
        self.assertNotIn("mp_lobby", [z.key for z in scrs[0].zones])

    def test_join_request_oos_end_prep_setup_popup_and_chat_it_en(self) -> None:
        c_jr = RawContainer(
            container_id=30,
            root_name="multiplayer_join_request_dialog",
            layer_name="confirmation",
            nodes=(
                _rn(1, "", WidgetKind.LABEL, "/jr/player", "Marco", interactive=False, x=120, y=100),
                _rn(2, "reject_button", WidgetKind.BUTTON, "/jr/reject_button", "Rifiuta", x=380, y=100),
                _rn(3, "accept_button", WidgetKind.BUTTON, "/jr/accept_button", "Accetta", x=520, y=100),
            ),
        )
        c_oos = RawContainer(
            container_id=31,
            root_name="multiplayer_oos_message",
            layer_name="confirmation",
            nodes=(
                _rn(1, "", WidgetKind.LABEL, "/oos/desc", "Desincronizzazione: RandomCount", interactive=False, x=200, y=120),
                _rn(2, "", WidgetKind.BUTTON, "/oos/header/close", "", x=560, y=40, w=30, h=30),
                _rn(3, "", WidgetKind.BUTTON, "/oos/resync", "Risincronizza", x=200, y=500),
                _rn(4, "", WidgetKind.BUTTON, "/oos/continue", "Continua", x=360, y=500),
            ),
        )
        c_chat = RawContainer(
            container_id=32,
            root_name="chat_window",
            layer_name="windows_layer",
            nodes=(
                _rn(1, "", WidgetKind.LABEL, "/chat/jomini_messages_scroll_area/m1", "Giulio: pronti?", interactive=False, x=100, y=200),
                _rn(2, "chat_editbox", WidgetKind.EDIT, "/chat/chat_editbox", "chat editbox", cls="CPdxGuiEditbox", x=100, y=350),
                _rn(3, "", WidgetKind.BUTTON, "/chat/send", "Invia", x=360, y=350),
            ),
        )
        c_setup = RawContainer(
            container_id=33,
            root_name="JominiMultiplayerSetupWindow",
            layer_name="confirmation",
            nodes=(
                _rn(1, "game_name", WidgetKind.EDIT, "/setup/game_name", "game name", cls="CPdxGuiEditbox", x=200, y=150),
                _rn(2, "game_password", WidgetKind.EDIT, "/setup/game_password", "game password", cls="CPdxGuiEditbox", x=200, y=190),
                _rn(3, "host_button", WidgetKind.BUTTON, "/setup/host_button", "Ospita", x=200, y=260),
                _rn(4, "cancel_button", WidgetKind.BUTTON, "/setup/cancel_button", "Annulla", x=340, y=260),
            ),
        )
        c_end = RawContainer(
            container_id=34,
            root_name="JominiMultiplayerEndPreparationConfirmation",
            layer_name="confirmation",
            nodes=(
                _rn(1, "info", WidgetKind.LABEL, "/end/info", "Iniziare la partita ora?", interactive=False, x=200, y=100),
                _rn(2, "", WidgetKind.BUTTON, "/end/cancel", "", x=150, y=180),
                _rn(3, "", WidgetKind.BUTTON, "/end/confirm", "", x=300, y=180),
            ),
        )
        scrs, _, _ = classify_containers((c_jr, c_oos, c_chat, c_setup, c_end), include_labels=False)
        by_key = {s.screen_key: s for s in scrs}
        self.assertIn("Accetta ingresso: Marco", [w.label for w in by_key["multiplayer_join_request_dialog"].zones[0].items])
        self.assertIn("Rifiuta ingresso: Marco", [w.label for w in by_key["multiplayer_join_request_dialog"].zones[0].items])
        self.assertTrue(any(w.name == "oos_details_card" for w in by_key["multiplayer_oos_message"].zones[0].items))
        self.assertTrue(any(w.name == "chat_messages_card" for z in by_key["chat_window"].zones for w in z.items))
        self.assertTrue(any(w.name == "game_password" and w.edit_is_password for z in by_key["JominiMultiplayerSetupWindow"].zones for w in z.items))
        self.assertEqual([w.label for w in by_key["JominiMultiplayerEndPreparationConfirmation"].zones[0].items if w.interactive], ["Annulla", "Conferma Avvio"])

        # Reject button with empty label must never stay as Opzione 1
        c_jr_empty = RawContainer(
            container_id=35,
            root_name="multiplayer_join_request_dialog",
            layer_name="confirmation",
            nodes=(_rn(1, "reject_button", WidgetKind.BUTTON, "/jr/reject_button", "", x=380, y=100),),
        )
        jr_empty_dlg = classify_containers((c_jr_empty,), include_labels=False)[0][0]
        self.assertEqual([w.label for w in jr_empty_dlg.zones[0].items], ["Rifiuta"])

        with use_language("en"):
            scrs_en, _, _ = classify_containers((c_jr, c_oos, c_chat, c_setup, c_end), include_labels=False)
            ek = {s.screen_key: s for s in scrs_en}
            self.assertEqual(ek["multiplayer_join_request_dialog"].title, "Game Join Request")
            self.assertIn("Accept join request: Marco", [w.label for w in ek["multiplayer_join_request_dialog"].zones[0].items])
            self.assertEqual(ek["multiplayer_oos_message"].title, "Multiplayer Out of Sync Error")
            self.assertEqual(ek["multiplayer_oos_message"].zones[0].title, "Desync Data")
            self.assertEqual(ek["chat_window"].title, "Multiplayer Chat")
            self.assertEqual([w.label for w in ek["JominiMultiplayerEndPreparationConfirmation"].zones[0].items if w.interactive], ["Cancel", "Confirm Start"])
            self.assertEqual([w.label for w in ek["JominiMultiplayerSetupWindow"].zones[1].items], ["Host Game", "Cancel"])

    def test_ingame_pausemenu_and_hud_mp_elements(self) -> None:
        c_pause = RawContainer(
            container_id=40,
            root_name="ingame_pausemenu",
            layer_name="frontend",
            nodes=(
                _rn(1, "open_lobby_button", WidgetKind.BUTTON, "/ingame_pausemenu/open_lobby_button", "", x=200, y=300),
                _rn(2, "", WidgetKind.BUTTON, "/ingame_pausemenu/copy_btn", "", x=340, y=350, w=30, h=30),
            ),
        )
        c_outliner = RawContainer(
            container_id=41,
            root_name="outliner_window",
            layer_name="windows_layer",
            nodes=(
                _rn(1, "players_header", WidgetKind.BUTTON, "/outliner_window/players_header", "", x=1700, y=200),
            ),
        )
        scrs, _, _ = classify_containers((c_pause, c_outliner), include_labels=False, hud_mode=True)
        by_key = {s.screen_key: s for s in scrs}
        p_lbls = [w.label for z in by_key["ingame_pausemenu"].zones for w in z.items]
        self.assertIn("Apri Lobby Multigiocatore", p_lbls)
        self.assertIn("Copia ID Server", p_lbls)
        o_lbls = [w.label for z in by_key["hud_panel"].zones if z.key == "outliner" for w in z.items]
        self.assertIn("Giocatori connessi", o_lbls)

    @unittest.skipUnless(_BASELINE_DIR.is_dir(), "Local baseline snapshot directory not present")
    def test_replay_real_ck3_1212_mp_baseline_snapshots(self) -> None:
        sb_all = classify_containers(_load_real_containers("02c_server_browser_all.json", {"JominiServerBrowser"}), include_labels=False)[0][0]
        sb_zones = {z.key: z for z in sb_all.zones}
        self.assertEqual(len(sb_zones["server_list"].items), 96)
        self.assertEqual(len(sb_zones["direct_connect"].items), 3)

        h1 = classify_containers(_load_real_containers("03_host_setup_tab1.json", {"mainmenu_mp_game_setup"}), include_labels=False)[0][0]
        h1_pw = next(w for z in h1.zones for w in z.items if w.name == "game_password")
        self.assertTrue(h1_pw.edit_is_password)
        self.assertFalse(any(w.name in ("coa_overlay", "coa_topframe", "coa_shadow") for z in h1.zones for w in z.items))

        lp_login = classify_containers(_load_real_containers("05_lobby_mp_players.json", {"login_window"}), include_labels=False)[0][0]
        self.assertEqual(lp_login.screen_key, "login_window")
        self.assertEqual(len(next(z for z in lp_login.zones if z.key == "window_actions").items), 1)

        lb_pl = classify_containers(_load_real_containers("05b_lobby_mp_players_settled.json", {"lobbyview"}), include_labels=False)[0][0]
        mp_pl = next(z for z in lb_pl.zones if z.key == "mp_lobby")
        self.assertIn("Copia ID Server", [w.label for w in mp_pl.items])

        lb_st = classify_containers(_load_real_containers("06_lobby_mp_settings.json", {"lobbyview"}), include_labels=False)[0][0]
        mp_st = next(z for z in lb_st.zones if z.key == "mp_lobby")
        st_lbls = [w.label for w in mp_st.items]
        self.assertIn("Applica password partita", st_lbls)
        self.assertTrue(any(l.startswith("Velocità di trasferimento dei file:") for l in st_lbls))
        self.assertTrue(next(w for w in mp_st.items if w.name == "game_password").edit_is_password)


if __name__ == "__main__":
    unittest.main()
