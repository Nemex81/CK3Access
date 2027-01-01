# -*- coding: UTF-8 -*-
"""Jomini text cleaning utilities and Italian fallback labels for icon-only CK3 widgets."""

from __future__ import annotations

import re

# Icon tokens commonly embedded in Jomini localized strings
ICON_MAP: dict[str, str] = {
    "gold_icon": "oro",
    "prestige_icon": "prestigio",
    "piety_icon": "pietà",
    "renown_icon": "fama",
    "dread_icon": "terrore",
    "stress_icon": "stress",
    "legitimacy_icon": "legittimità",
    "provisions_icon": "provviste",
    "barter_goods_icon": "merci di scambio",
    "treasury_icon": "tesoreria",
    "influence_icon": "influenza",
    "herd_icon": "mandria",
    "warning_icon": "avviso",
    "alert_icon": "allerta",
    "opinion_icon": "opinione",
    "martial_icon": "marziale",
    "diplomacy_icon": "diplomazia",
    "stewardship_icon": "amministrazione",
    "intrigue_icon": "intrigo",
    "learning_icon": "erudizione",
    "prowess_icon": "abilità marziale",
    "time_icon": "tempo",
    "soldier_icon": "soldati",
    "military_strength_icon": "forza militare",
    "domain_icon": "dominio",
    "development_icon": "sviluppo",
    "control_icon": "controllo",
    "supply_icon": "rifornimenti",
    "scheme_icon": "complotto",
    "hook_icon": "gancio",
    "stress_loss_icon": "meno stress",
    "health_icon": "salute",
    "advantage_icon": "vantaggio",
    "crown_icon": "corona",
    "tyranny_icon": "tirannia",
    "alliance_icon": "alleanza",
    "truce_icon": "tregua",
    "casualties_icon": "perdite",
    "fort_level_icon": "livello fortezza",
    "raid_icon": "razzia",
    "travel_safety_icon": "sicurezza viaggio",
    "travel_speed_icon": "velocità viaggio",
}

# Controls that have no text child in Jomini GUI or are pure icon buttons
WIDGET_NAME_FALLBACKS: dict[str, str] = {
    "continue_button": "Continua",
    "continue_button_disabled": "Continua",
    "new_game_button": "Nuova Partita",
    "load_game_button": "Carica Partita",
    "load_game_button_disabled": "Carica Partita",
    "host_button": "Ospita una Partita",
    "join_button": "Unisciti alla Partita",
    "exit_game_button": "Torna al Desktop",
    "achievements": "Achievement",
    "settings": "Impostazioni",
    "account": "Account",
    "back_button": "Indietro",
    "button_back": "Indietro",
    "button_close": "Chiudi",
    "close_button": "Chiudi",
    "close_window": "Chiudi",
    "start_button": "Avvia Partita",
    "game_rules_button": "Regole di Gioco",
    "pick_any_character_button": "Scegli qualsiasi sovrano",
    "play_tutorial": "Gioca Tutorial",
    "confirm_button": "Conferma",
    "accept_button": "Accetta",
    "reject_button": "Rifiuta",
    "cancel_button": "Annulla",
    "delete_button": "Elimina",
    "load_button": "Carica",
    "delete_all": "Elimina tutto",
    "toggle_pause_button": "Pausa o Riprendi",
    "copy_build_version": "Copia versione gioco e checksum",
    "ironman_yes": "Attiva Ironman",
    "ironman_no": "Disattiva Ironman",
    "button_checkbox": "Casella di spunta",
    # Multiplayer & Lobby controls
    "show_players": "Giocatori",
    "show_settings": "Impostazioni della Partita",
    "hotjoin_autoaccept": "Accetta automaticamente Hotjoin",
    "game_name": "Nome partita",
    "game_password": "Password partita",
    "game_name_filter_editbox": "Filtra per nome partita",
    "server_id_editbox": "ID Server",
    "chat_editbox": "Scrivi messaggio chat",
    "button_kick_player": "Espelli giocatore",
    "button_clear": "Deseleziona",
    "open_lobby_button": "Apri Lobby Multigiocatore",
    "open_lobby_button_login": "Accedi per aprire la Lobby",
    "lobby_button": "Vai alla Lobby",
    "bookmark_character_selection_button": "Seleziona personaggio",
    "bookmarks_button": "Segnalibro",
    # HUD & Timeline
    "play_pause_button_tutorial_uses_this": "Pausa o Riprendi",
    "speed_1": "Velocità 1",
    "speed_2": "Velocità 2",
    "speed_3": "Velocità 3",
    "speed_4": "Velocità 4",
    "speed_5": "Velocità 5",
    "button_hud_extra_buttons": "Altri pulsanti HUD",
    "pause_menu_button": "Menu di Pausa",
    "encyclopedia_button_extended_menu": "Enciclopedia (F10)",
    "ledger_window": "Libro Mastro",
    "outliner_button": "Mostra o nascondi Outliner",
    "build_queue_button_tutorial_uses_this": "Coda Costruzioni",
    "button_dismiss": "Ignora suggerimento",
    "reset_dismissed": "Ripristina suggerimenti ignorati",
    "ruler_objective_button": "Obiettivo del Sovrano",
    "suggestions_button": "Suggerimenti e Situazione Corrente",
    "action_icon": "Avviso importante",
    "faith_button": "Fede",
    "player_culture_button_tutorial_uses_this": "Cultura",
    "house_button": "Casata e Dinastia",
    "legitimacy_button": "Legittimità",
    "lifestyle_button": "Stile di Vita",
    "open_inventory_tutorial_uses_this": "Inventario Manufatti",
    "open_inventory": "Inventario Manufatti",
    "merit_button_tutorial_uses_this": "Merito",
    "open_diarchy_tutorial_uses_this": "Diarchia",
    "activity_button": "Attività in corso",
    "activity_travel_button": "Viaggio in corso",
    # Character window & shared controls
    "button_pin": "Fissa o rimuovi personaggio",
    "button_me": "Vai al tuo personaggio",
    "button_go_to": "Centra visuale sulla mappa",
    "button_next": "Successivo",
    "open_barbershop": "Barbiere",
    "open_memories": "Ricordi",
    "open_focus_button": "Focus ed Educazione",
    "open_kill_list": "Elenco Uccisioni",
    "open_royal_court": "Corte Reale",
    "realm_shield": "Titolo Primario",
    "open_future_diarchy_tutorial_uses_this": "Condivisione del Potere e Diarchia",
    # Military, Council, Court, Intrigue, Factions & Holding
    "tutorial_highlight_raise_troops_button": "Raduna tutti gli Eserciti",
    "tutorial_highlight_raise_troops": "Raduna tutti gli Eserciti",
    "raise_all_men_at_arms": "Raduna tutti gli Uomini d'Arme",
    "rally_point_button": "Punto di Adunata",
    "add_rally_point": "Aggiungi Punto di Adunata",
    "replace": "Sostituisci Consigliere",
    "leave": "Lascia Consiglio",
    "show_tasks": "Mostra Incarichi",
    "potential_task": "Incarico Consiglio",
    "fire_courtier": "Licenzia da Posizione di Corte",
    "replace_courtier": "Sostituisci Posizione di Corte",
    "automate_position": "Automazione Posizione di Corte",
    "reset_input": "Azzera ricerca",
    "select_page": "Categoria enciclopedia",
    "ransom": "Riscatta prigioniero",
    "release": "Libera prigioniero",
    "execute": "Giustizia prigioniero",
    "lock_from_mass_actions": "Blocca da azioni di massa",
    "show_all_secrets": "Mostra tutti i segreti",
    "show_members_2": "Mostra o nascondi membri fazione",
    "show_members_against_liege_2": "Mostra o nascondi membri fazione",
    "show_members_tageting_factions_2": "Mostra o nascondi membri fazione",
    "open_siege_button": "Apri Assedio",
    "open_raid_button": "Apri Razzia",
    "bestow_civic_liberties_interaction": "Concedi libertà civiche",
    "revoke_civic_liberties_interaction": "Revoca libertà civiche",
    "move_domcicle_button": "Sposta Domicilio",
    "move_domicile_button": "Sposta Domicilio",
    "situation_banner_item": "Situazione locale",
    "abandon_lands_button": "Abbandona terre",
    "set_realm_capital_button": "Imposta Capitale del Reame",
    "set_county_capital_button": "Imposta Capoluogo di Contea",
    "toggle_find_vassal": "Concedi a un nobile",
    "button_revoke_lease": "Revoca concessione",
    "toggle_generate_claim": "Fabbrica pretesa",
    "special_building_no_others": "Slot Edificio Speciale",
    "district_button": "Distretto",
    "non_operational_district_button": "Distretto non operativo",
    "resource_district": "Distretto Risorse",
    "trade_post_district": "Stazione Commerciale",
    "duchy_capital_district": "Distretto Capitale Ducale",
    "special_building": "Edificio Speciale",
    "great_building": "Grande Opera",
    "entrepot_district": "Emporio Commerciale",
    "replace_district": "Cambia tipo di distretto",
    "replace_building": "Cambia edificio",
    "current_building": "Livello edificio attuale",
    "next_building": "Livello edificio successivo",
    "filters": "Filtri",
    "filter_button": "Filtri",
    "sort_order": "Inverti ordine elenco",
    "skill_diplomacy": "Ordina per Diplomazia",
    "skill_martial": "Ordina per Marziale",
    "skill_stewardship": "Ordina per Amministrazione",
    "skill_intrigue": "Ordina per Intrigo",
    "skill_learning": "Ordina per Erudizione",
    "skill_prowess": "Ordina per Maestria",
    "rite_button": "Fede e rito",
    "title_view_rite_button_tutorial_uses_this": "Fede e rito",
    "customize_portrait": "Barbiere",
    "button_rename": "Rinomina personaggio",
    "button_go_to_my_location": "Centra visuale sul personaggio",
    "marry_off_button": "Trova Coniuge",
    "clear_marry_off_character": "Cambia o azzera coniuge",
    "view_claimants": "Pretendenti",
    "title history": "Storia del Titolo",
    # Fase 1: Salva, Carica, Impostazioni, Regole di Gioco
    "save_button": "Salva Partita",
    "load_ingame_button": "Carica Partita",
    "save_checkbox": "Salva prima di uscire",
    "cloud_save": "Salvataggio su Cloud",
    "cloud_save_area": "Salvataggio su Cloud",
    "apply_button": "Applica",
    "reset_settings_button": "Ripristina Impostazioni",
    "apply_settings_button": "Applica Impostazioni",
    "setting_value_scrollbar": "Cursore impostazione",
    "toggle_auto_pause": "Pausa automatica",
    "preset_name_edit": "Nome preset regole",
    # Fase 3: Negoziazione e Conferma Interazioni
    "send_offer_button": "Invia Proposta",
    "send_button": "Invia",
    "tutorial_highlight_declare_war_send_button": "Dichiara Guerra",
    "tutorial_highlight_send_proposal_button": "Invia Proposta di Matrimonio",
    "reset_button": "Ripristina",
    "tutorial_highlight_modify_contract_hook_button": "Usa Gancio sul Contratto",
    # Fase 4: Guerra Tattica, Armate, Assedi, Battaglie
    "merge_button": "Unisci Armate",
    "select_this_only": "Seleziona solo questa armata",
    "unit_custom_split_button": "Dividi Armata Personalizzata",
    "split_in_half_button": "Dividi Armata a Metà",
    "split_off_button": "Separa Truppe Speciali",
    "split_for_siege_button": "Separa Armata d'Assedio",
    "toggle_looting": "Attiva o disattiva Saccheggio",
    "toggle_raiding": "Attiva o disattiva Razzia",
    "toggle_bartering": "Attiva o disattiva Baratto",
    "white_peace_button": "Proponi Pace Bianca",
    "request_white_peace_interaction": "Richiedi Pace Bianca",
    "assault_attacker": "Assalta Fortezza",
    # Fasi 5-8: Strategia, Corte, Florin 1.21 e DLC
    "button_hold_court_tutorial_uses_this": "Tieni Corte",
    "deselect_slot": "Deseleziona slot",
    "cast_vote_button": "Esprimi Voto",
    "enforce_curfew_decree": "Imponi Coprifuoco",
    "reset_tree_button": "Ripristina Albero",
    "catalyst_history_toggle": "Cronologia Catalizzatori",
    "christian_church_phases_toggle": "Fasi Chiesa Cristiana",
    "christian_church_history_toggle": "Cronologia Chiesa Cristiana",
    "update_appearance_checkbox": "Aggiorna Aspetto",
    "toggle_show_accessories": "Mostra Accessori",
    "toll_level_button": "Livello Dazi",
    # Audit Universale .gui CK3 1.21 (v1.2.0)
    "button_unpin": "Rimuovi dalle segnalazioni",
    "button_goto": "Centra visuale sulla mappa",
    "back": "Indietro",
    "show": "Mostra o espandi filtri",
    "cross": "Pulisci filtri",
    "delete_preset_button": "Elimina preset",
    "reset": "Ripristina",
    "random": "Casuale",
    "close_assignment_window": "Chiudi assegnazione",
    "close_plan_window": "Chiudi pianificazione",
    "increase_skill": "Aumenta abilità",
    "decrease_skill": "Riduci abilità",
    "invite_knights_decision": "Invita Campioni",
    "button_expand_other_war_effects": "Espandi altri effetti di guerra",
    "reset_casus_belli_item": "Deseleziona Casus Belli",
    "epidemics_hud": "Epidemie",
    "sponsor_inspiration": "Sponsorizza Ispirazione",
    "sponsor_inspiration_tutorial_uses_this": "Sponsorizza Ispirazione",
    "show_lost_titles": "Mostra titoli persi",
    "clear_markets": "Svuota mercati selezionati",
    "banishment_permission_decree": "Decreto Permesso Esilio",
    "debt_forgiveness_decree": "Decreto Condono Debiti",
    "execution_permission_decree": "Decreto Permesso Esecuzione",
    "finance_war_decree": "Decreto Finanziamento Guerra",
    "fund_alms_decree": "Decreto Elemosine",
    "gdp_petition_for_state_protection_decree": "Decreto Petizione Protezione Statale",
    "gdp_request_noble_magistracy_decree": "Decreto Magistratura Nobile",
    "gdp_request_relief_from_bankruptcy_decree": "Decreto Aiuto Bancarotta",
    "gdp_sponsor_craft_guild_decree": "Decreto Gilde Artigiane",
    "proscription_permission_decree": "Decreto Proscrizione",
    "quarantine_ship_decree": "Decreto Quarantena Navale",
    "tax_relief": "Sgravio Fiscale",
    "war_permission_decree": "Decreto Permesso Guerra",
    "admin_panel_character_item_influence_career": "Promuovi Carriera",
    "admin_panel_character_item_promote_scheme": "Promuovi Complotto",
    "male": "Uomo",
    "female": "Donna",
    "heterosexual": "Eterosessuale",
    "homosexual_male": "Omosessuale (Uomo)",
    "homosexual_female": "Omosessuale (Donna)",
    "bisexual_male": "Bisessuale (Uomo)",
    "bisexual_female": "Bisessuale (Donna)",
    "asexual": "Asessuale",
    "increase_amount": "Aumenta valore",
    "decrease_amount": "Riduci valore",
    "increase_day": "Giorno successivo",
    "decrease_day": "Giorno precedente",
    "increase_month": "Mese successivo",
    "decrease_month": "Mese precedente",
    "increase_year": "Anno successivo",
    "decrease_year": "Anno precedente",
    "rotate_left": "Ruota a sinistra",
    "rotate_right": "Ruota a destra",
    "change_intent": "Cambia Intento",
    "contest_info_contents_tabs_overview": "Panoramica Gara",
    "contest_info_contents_tabs_log": "Registro Gara",
    "contest_selection_bottom_cancel_planning": "Annulla pianificazione gara",
    "contest_selection_bottom_cancel_selection": "Annulla selezione gara",
    "contest_selection_header_cancel": "Chiudi selezione gara",
    "building_icon_can_constructed": "Edificio costruibile",
    "building_icon_is_constructed": "Edificio costruito",
    "building_icon_unavailable": "Edificio non disponibile",
    "scan_button": "Scansiona partite LAN",
    # ProgressBar nominali CK3 1.21
    "answer_chance": "Probabilità accettazione",
    "building_progressbar": "Progresso costruzione edificio",
    "construct_progressbar": "Progresso costruzione",
    "constructing_holding_progress": "Progresso costruzione possedimento",
    "durability": "Durabilità manufatto",
    "durability_high": "Durabilità manufatto",
    "durability_low": "Durabilità manufatto bassa",
    "gathering_progress": "Progresso adunata",
    "great_project_progressbar": "Progresso grande progetto",
    "impact_full": "Impatto calamità massimo",
    "impact_progress": "Progresso impatto calamità",
    "infection_rate_progressbar": "Tasso di infezione epidemia",
    "kurultai_votes": "Voti Kurultai",
    "ledger_construct_progressbar": "Progresso costruzione",
    "left_ratio": "Rapporto forze attaccante",
    "right_ratio": "Rapporto forze difensore",
    "levies_max": "Leve",
    "patrician_rating_bar_tutorial_uses_this": "Valutazione patrizia",
    "points_bar": "Punti personalizzazione",
    "points_bar_over_limit": "Punti oltre il limite",
    "power_progressbar": "Potere fazione",
    "progress_bar": "Progresso",
    "progress_bar_attacker": "Progresso attaccante",
    "progress_bar_blocked": "Progresso bloccato",
    "progress_bar_defender": "Progresso difensore",
    "progressbar_court_amenities": "Livello comfort di corte",
    "recovery_full": "Recupero calamità completo",
    "recovery_progress": "Progresso recupero calamità",
    "soldiers_max": "Soldati",
    "strength_bar": "Forza militare",
    # Slider nominali
    "scrollbar_age": "Età del sovrano",
    "scrollbar_weight": "Peso corporeo",
    "scrollbar_morph_gene": "Parametro aspetto",
    "music_player_volume_slider_scrollbar": "Volume musica",
    "music_player_density_slider_scrollbar": "Frequenza musica",
    # Editbox nominali
    "name_field": "Nome",
    "motto_field": "Motto della casata",
    "setting_string_eb": "Valore impostazione",
    # Dropdown nominali
    "assigned_vassals_sort_options": "Ordina vassalli assegnati",
    "court_sort_options": "Ordina cortigiani",
    "eligible_courtiers_sort_options": "Ordina candidati di corte",
    "eligible_tax_collectors_sort_options": "Ordina esattori idonei",
    "emblem_texture_categories": "Categoria emblema",
    "government_filters_dropdown": "Filtra per governo",
    "herd_owners_sort_options": "Ordina proprietari mandrie",
    "load_options_dropdown": "Opzioni caricamento",
    "merit_pools_sort_options": "Ordina graduatorie merito",
    "patron_beneficiary_sort_options": "Ordina beneficiari",
    "prominent_house_member_sort_options": "Ordina membri casata",
    "setting_enum_dropdown": "Selettore opzione",
    "sort_artifacts": "Ordina manufatti",
    "sort_claims": "Ordina rivendicazioni",
    "sort_dropdown": "Criterio di ordinamento",
    "sort_knights": "Ordina campioni",
    "sort_options": "Ordina elenco",
    "sort_soldiers": "Ordina soldati",
    "sort_trade_market_merchants": "Ordina mercanti",
    "subordinate_sort_options": "Ordina subordinati",
    "unassigned_vassals_sort_options": "Ordina vassalli non assegnati",
    "vassal_sort_options": "Ordina vassalli",
    "vassal_stance_filters_dropdown": "Filtra per posizione vassalli",
    # Guerra, Armate e Militare
    "attach_to_unit_button": "Aggancia a esercito alleato",
    "attach_to_unit_window_button": "Apri aggancio esercito",
    "detach_from_unit_button": "Sgancia dall'esercito",
    "disband_button": "Congeda armata",
    "halt_button": "Ferma tutte le armate",
    "reorganize_button": "Riorganizza armata",
    "stop_gathering_button": "Ferma adunata",
    "change_commander": "Cambia comandante",
    "unit_icon": "Seleziona armata",
    "regiment_item": "Dettaglio reggimento",
    "move_rally_point": "Sposta punto di raduno",
    "remove_rally_point": "Rimuovi punto di raduno",
    "rally_point_icon": "Punto di raduno",
    "victory_button": "Imponi richieste",
    "defeat_button": "Offri resa",
    "change_beneficiary": "Cambia beneficiario",
    "clear_hostage_character": "Rimuovi ostaggio",
    "tutorial_highlight_cb_button": "Seleziona Casus Belli",
    "can_upgrade_horde": "Potenzia orda",
    "hire_button_non_interaction_admin": "Richiama truppe titolo",
    "hire_peer_admin_vassal": "Richiedi truppe a governatore",
    "reassign_button": "Riassegna truppe",
    "return_button": "Restituisci truppe",
    "request_admin_troops_from_emperor": "Richiedi truppe all'Imperatore",
    "take_back_button": "Riprendi truppe",
    # Stile di Vita, Fede, Cultura, Dinastia, Titoli e Fazioni
    "diplomacy_button": "Focus Diplomazia",
    "martial_button": "Focus Marziale",
    "stewardship_button": "Focus Amministrazione",
    "intrigue_button": "Focus Intrigo",
    "learning_button": "Focus Erudizione",
    "education_button": "Focus Educazione",
    "create_head_of_faith": "Crea Capo della Fede",
    "remove_button": "Rimuovi elemento",
    "reroll_names": "Suggerisci altri nomi",
    "generate_description": "Genera descrizione",
    "make_primary_title": "Rendi titolo principale",
    "destroy_title": "Distruggi titolo",
    "usurp_title": "Usurpa titolo",
    "open_laws": "Aggiungi legge al titolo",
    "remove_law": "Rimuovi legge dal titolo",
    "show_election_window": "Mostra elezione titolo",
    "buy_claim_interaction": "Acquista rivendicazione",
    "influence_clerical_candidacy_interaction": "Influenza candidatura clericale",
    "demand_church_succession_interaction": "Richiedi successione ecclesiastica",
    "demand_church_succession_religious_head_interaction": "Richiedi successione al Capo della Fede",
    "ecclesiastical_bestow_title_interaction": "Concedi titolo ecclesiastico",
    "expand_ecclesiastical_title_interaction": "Espandi titolo ecclesiastico",
    "show_hide": "Mostra o nascondi rami",
    "show_hide_parent": "Mostra o nascondi antenati",
    "show_hide_parent_player": "Mostra o nascondi linea sovrano",
    "county_faction_member": "Contea membro della fazione",
    "in_faction": "In fazione",
    # Corte Reale, Manufatti, Attività e Viaggi
    "button_petition_liege": "Presenta petizione al Signore",
    "close_court_view": "Chiudi Corte Reale",
    "court_event_icon": "Evento di corte",
    "artifact_icon": "Dettagli manufatto",
    "equipped_artifact_button": "Manufatto equipaggiato",
    "details": "Dettagli manufatto",
    "reforge": "Riforgia o ripara manufatto",
    "destroy": "Distruggi manufatto",
    "duel": "Sfida a duello per manufatto",
    "declare_war": "Dichiara guerra per manufatto",
    "steal": "Ruba manufatto",
    "unequip_button": "Rimuovi manufatto",
    "sanctify_artifact_interaction": "Consacra manufatto",
    "sanctify_artifact_hof_interaction": "Consacra manufatto dal Capo Fede",
    "change_destination": "Cambia destinazione",
    "empty_slot": "Slot vuoto",
    "empty_slot_button": "Slot manufatto vuoto",
    "activity_phase": "Fase attività",
    "select_contest": "Seleziona gara torneo",
    "remove_contest": "Rimuovi gara torneo",
    "phase_non_ceremony": "Fase torneo",
    "activity_tenet_item_empty": "Slot tradizione attività vuoto",
    "activity_tenet_item_filled": "Tradizione attività selezionata",
    # Florin 1.21: Commercio, Rotte, Repubblica, Chiesa e Cardinali
    "automate_distribution_routes": "Automatizza rotte di distribuzione",
    "clear_goods": "Svuota merci caricate",
    "trader_plus_icon": "Aggiungi mercante",
    "trader_task": "Incarico mercante",
    "trader_empty_silhouette_glow": "Slot mercante disponibile",
    "no_trade_post_district": "Avamposto commerciale non costruibile",
    "trade_submode_button": "Modalità commercio bene",
    "potential_production_submode_button": "Modalità produzione potenziale",
    "trade_category_button": "Categoria merci",
    "trade_good_button": "Merce commerciale",
    "trade_market_heading_tutorial_uses_this": "Mercati commerciali",
    "gdp_sponsor_merchant_company_decision": "Sponsorizza compagnia mercantile",
    "grant_merchant_charter_interaction": "Concedi patente mercantile",
    "revoke_merchant_charter_interaction": "Revoca patente mercantile",
    "invite_merchants_decision": "Invita mercanti",
    "request_merchant_charter_interaction": "Richiedi patente mercantile",
    "request_trade_monopoly_for_character_interaction": "Richiedi monopolio commerciale",
    "christian_church_college_of_cardinals_button": "Apri Collegio Cardinalizio",
    "your_participant_group": "Tuo schieramento",
    "give_cardinal_order_interaction": "Ordine al cardinale",
    "increase_papabile_score_interaction": "Aumenta punteggio papabile",
    "influence_papal_vote_interaction": "Influenza voto papale",
    "request_clerical_elector_title_interaction": "Richiedi titolo elettore clericale",
    "request_court_chaplain_cardinalate_interaction": "Richiedi cardinalato per cappellano",
    # DLC, Sistema, Ledger, HUD, Creatore Sovrani e Multigiocatore
    "abort_button": "Annulla costruzione",
    "demolish_button": "Demolisci edificio",
    "building_slot_empty": "Slot edificio domicilio vuoto",
    "internal_slot_empty": "Slot interno domicilio vuoto",
    "internal_slot_locked": "Slot interno bloccato",
    "internal_slot_taken": "Slot interno occupato",
    "internal_slot_under_construction": "Slot interno in costruzione",
    "cabinet_of_curiosities_button": "Gabinetto delle curiosità",
    "build_new_icon": "Costruisci nuovo edificio",
    "cancel_district_item": "Annulla costruzione distretto",
    "building_button": "Edificio",
    "construct_building_tutorial_uses_this": "Slot vuoto: costruisci nuovo edificio",
    "collapse_future_buildings": "Mostra o nascondi edifici futuri",
    "tutorial_highlight_control": "Controllo contea",
    "holding_type_selection_view": "Scegli tipo possedimento",
    "construct_holding": "Costruisci nuovo possedimento",
    "cancel_construct_holding": "Interrompi costruzione possedimento",
    "open_detail_button": "Apri dettagli",
    "refresh_detail_button": "Aggiorna dettagli",
    "support_candidacy": "Sostieni candidatura",
    "support_clerical": "Sostieni candidato clericale",
    "increase_theocratic_heir_candidacy": "Aumenta candidatura erede teocratico",
    "influence_head_of_faith_candidacy_interaction": "Influenza candidatura Capo Fede",
    "influence_meritorious_career_interaction": "Promuovi carriera meritoria",
    "view_available_diarchs_tutorial_uses_this": "Scegli diarca o reggente",
    "mandate_item": "Mandato diarchia",
    "mandate_icon": "Mandato diarchia",
    "view_epidemic_tutorial_uses_this": "Mostra epidemia su mappa",
    "button_migrate": "Avvia migrazione",
    "button_situation_steppe": "Apri situazione Grande Steppa",
    "migration_mapmode_ra_uses_this": "Modalità mappa migrazione",
    "eras_and_movements_toggle": "Elenco fasi ciclo dinastico",
    "elevate_confederation_decision": "Eleva confederazione",
    "found_the_hanseatic_league_decision": "Fonda Lega Anseatica",
    "gdp_set_league_focus_decision": "Imposta focus lega",
    "leave_confederation_decision": "Lascia confederazione",
    "invite_claimants_decision": "Invita pretendenti",
    "invite_from_nomad_capital": "Invita dalla capitale nomade",
    "recruit_position_decision": "Recluta per incarico di corte",
    "search_for_tax_collector_decision": "Cerca esattori delle tasse",
    "story_decision_entry": "Decisione narrativa",
    "patron_request_interaction": "Richiesta al patrono",
    "put_on_notice_interaction": "Metti in guardia vassallo",
    "subject_modify_tributary_contract_interaction": "Modifica contratto tributario",
    "suzerain_modify_tributary_contract_interaction": "Modifica contratto sovrano",
    "add_trait_button": "Aggiungi tratto",
    "dice_icon": "Casuale",
    "remove_icon": "Rimuovi elemento",
    "swap_icon": "Scambia",
    "rite_icon": "Rito religioso",
    "setting_bool_cb": "Attiva o disattiva opzione",
    "button_minimize": "Minimizza finestra",
    "button_favorite": "Aggiungi o rimuovi preferito",
    "change": "Cambia elemento",
    "change_left_character": "Cambia personaggio sinistro",
    "change_right_character": "Cambia personaggio destro",
    "tutorial_highlight_change_left_character": "Cambia personaggio sinistro",
    "revert": "Ripristina",
    "revert_left_character": "Ripristina personaggio sinistro",
    "revert_right_character": "Ripristina personaggio destro",
    "revert_to_default": "Ripristina predefinito",
    "edit_appearance": "Modifica aspetto",
    "undo_edit": "Annulla modifica",
    "redo_edit": "Ripeti modifica",
    "toggle_detail_edit": "Attiva modifica dettagli",
    "back_to_detail_edit": "Torna a modifica dettagli",
    "back_to_realms": "Torna alla mappa reami",
    "color1_button": "Colore primario",
    "color2_button": "Colore secondario",
    "color3_button": "Colore terziario",
    "color4_button": "Colore quaternario",
    "color5_button": "Colore quinario",
    "scrollbar_position_axis_x": "Posizione orizzontale emblema",
    "scrollbar_position_axis_y": "Posizione verticale emblema",
    "scrollbar_scale_axis_x": "Scala orizzontale emblema",
    "scrollbar_scale_axis_y": "Scala verticale emblema",
    "scrollbar_scale_combined": "Scala uniforme emblema",
    "scrollbar_rotation": "Rotazione emblema",
    "toggle_flip_emblem_x_axis": "Capovolgi emblema orizzontalmente",
    "toggle_flip_emblem_y_axis": "Capovolgi emblema verticalmente",
    "toggle_match_scale": "Mantieni proporzioni scala",
    "rd_rotate_left": "Ruota a sinistra",
    "rd_rotate_right": "Ruota a destra",
    "rd_rotate_up": "Ruota in alto",
    "rd_rotate_down": "Ruota in basso",
    "save_name": "Nome salvataggio sovrano",
    "title_finish_button": "Fine",
    "generate_spouse_button": "Genera coniuge",
    "definite_form": "Usa forma determinativa",
    "default_coa": "Stemma del titolo",
    "pattern_button": "Motivo sfondo",
    "expand_colorpicker": "Espandi selettore colore",
    "button_custom_mode": "Personalizza stemma da zero",
    "button_adjusted_mode": "Adatta stemma esistente",
    "randomize": "Stemma casuale",
    "copy": "Copia stemma negli appunti",
    "paste": "Incolla stemma dagli appunti",
    "reset_to_original": "Ripristina stemma originale",
    "reset_to_historical": "Ripristina stemma storico",
    "save_to_disk": "Salva immagine stemma su disco",
    "decrease_speed": "Riduci velocità",
    "increase_speed": "Aumenta velocità",
    "traveling": "In viaggio",
    "away_from_capital": "Lontano dalla capitale",
    "hud_camp_button": "Domicilio",
    "house_power_hud_button": "Potere e aspirazioni casata",
    "confederation_button": "Confederazione",
    "tehocratic_lowborn_button": "Sovrano teocratico o umile",
    "transfer_gold_to_treasury_button_tutorial_uses_this": "Trasferisci oro in Tesoreria",
    "enforce_victory_icon": "Imponi vittoria in guerra",
    "epidemic_icon": "Epidemia vicina",
    "epidemic_icon_global_notify": "Avviso epidemia",
    "holy_war_icon_prep": "Grande Guerra Santa in preparazione",
    "holy_war_icon_started": "Grande Guerra Santa attiva",
    "defensive_ghw": "Guerra Santa difensiva",
    "player_faith_ghw": "Guerra Santa della tua fede",
    "voting_session_item": "Sessione di Votazione",
    "struggle_banner_tutorial_uses_this": "Conflitto Storico",
    "dynastic_cycle_highlight": "Ciclo Dinastico",
    "situation_group_banner_item": "Movimento Ciclo Dinastico",
    "legacy_button": "Discendenza",
    "toggle_music_player_button": "Lettore Musicale",
    "build_queue_window": "Coda di costruzione",
    "encyclopedia_shortcut": "Enciclopedia: tasto F10",
    "find_character_shortcut": "Trova Personaggio: tasto C",
    "find_title_shortcut": "Trova Titolo: tasto V",
    "ledger_shortcut": "Libro Mastro",
    "legends_shortcut": "Leggende: tasto L",
    "plagues_shortcut": "Epidemie: tasto P",
    "singleplayer": "Giocatore singolo",
    "public": "Partita pubblica",
    "invite": "Solo su invito",
    "track_checkbox": "Abilita o disabilita brano",
    "category_checkbox": "Abilita o disabilita categoria musicale",
    "is_shown": "Mostra situazione",
    "is_hidden": "Nascondi situazione",
    # Intestazioni ordinamento Libro Mastro
    "control": "Ordina per controllo",
    "controlled_holy_sites": "Ordina per luoghi sacri controllati",
    "counties": "Ordina per numero contee",
    "counties_change": "Ordina per variazione contee",
    "followers": "Ordina per seguaci",
    "holdings": "Ordina per possedimenti",
    "holy_wars": "Ordina per guerre sante",
    "number_of_claimants": "Ordina per numero pretendenti",
    "number_of_faiths": "Ordina per numero fedi",
    "number_of_rites": "Ordina per numero riti",
    "popular_opinion": "Ordina per opinione popolare",
    "prosperity": "Ordina per prosperità",
    "rulers": "Ordina per sovrani",
    "sinners": "Ordina per peccatori",
    "special_buildings": "Ordina per edifici speciali",
    "total_casualties": "Ordina per perdite totali",
    "total_levies": "Ordina per leve totali",
    "total_loot": "Ordina per bottino totale",
    "total_tax": "Ordina per tasse totali",
    "traditions": "Ordina per tradizioni",
    "virtuous": "Ordina per virtuosi",
    "drop": "Apri o chiudi voce",
    # Ulteriori pulsanti emersi dallo sweep completo 441 file .gui 1.21
    "blackmail_button": "Ricatta",
    "expose_button": "Smaschera segreto",
    "color_button": "Colore",
    "culture_item": "Seleziona cultura",
    "culture_name": "Nome cultura",
    "current_court_type": "Tipo di corte attuale",
    "potential_court_type": "Tipo di corte disponibile",
    "debug_icon": "Apri script evento (debug)",
    "event_option_button": "Scelta evento",
    "expanded_armies_button": "Espandi elenco armate",
    "local_unit_item": "Armata nella stessa provincia",
    "faith_name": "Nome fede",
    "fuzzy_item_button": "Elemento aspetto",
    "game_rules": "Regole di Gioco",
    "grant_to_local_culture_noble": "Concedi a nobile della cultura locale",
    "grant_to_same_culture_noble": "Concedi a nobile della tua cultura",
    "law_item": "Legge titolo",
    "name_plate": "Scheda personaggio",
    "open_competitors_button": "Classifica Concorrenti",
    "create_profit_route": "Crea Rotta di Profitto",
    "photo_preset": "Preimpostazione posa o foto",
    "raise_barter_button": "Raduna per baratto",
    "raise_button": "Raduna tutte le armate qui",
    "raise_maa_button": "Raduna Uomini d'Arme qui",
    "raise_raid_button": "Raduna razziatori qui",
    "see_participants": "Mostra partecipanti",
    "select": "Seleziona elemento",
    "tab_artifact_tutorial_uses_this": "Manufatti di Corte",
    "tab_grandeur_tutorial_uses_this": "Grandiosità di Corte",
    "tab_throne_tutorial_uses_this": "Sala del Trono",
    "tab_visuals": "Aspetto della Corte",
    "title_list_item": "Titolo in elenco",
    "track_toggle_play_pause_button": "Riproduci o metti in pausa brano",
    "war_list_item": "Guerra in elenco",
    "no_name_needed": "Nome personaggio",
    "enter_text": "Inserisci testo",
    "open_settings_tab": "Impostazioni Messaggi",
    "open_message_log_tab": "Registro Messaggi",
    # Lotto 5: Royal Court, Domicile, Florin 1.21, Administration & Situazioni
    "court_amenity_fashion": "Comodità corte: Moda",
    "court_amenity_lodgings": "Comodità corte: Alloggi",
    "court_amenity_dining": "Comodità corte: Cibo",
    "court_amenity_servants": "Comodità corte: Servitù",
    "building_slot": "Slot edificio",
    "building_banner": "Edificio",
    "building_banner_asia": "Edificio",
    "building_banner_merchant": "Edificio commerciale",
    "building_banner_asia_merchant": "Edificio commerciale",
    "internal_slot_in_queue": "Costruzione in coda",
    "construct_button": "Costruisci",
    "upgrade_button": "Potenzia edificio",
    "success_tab": "Esiti di successo",
    "failure_tab": "Esiti di fallimento",
    "open_family_tab": "Famiglia",
    "open_families_tab": "Famiglie",
    "open_themes_tab": "Temi e Regioni",
    "admin_panel_character_item_child_exam": "Esami infantili",
    "admin_panel_character_item_exams": "Esami di amministrazione",
    "admin_panel_character_item_merit_rank": "Grado di merito",
    "mass_directives": "Direttive di massa ai vassalli",
    # Commercio, rotte, mercati e interazioni mercantili
    "button_remove_trade_route": "Rimuovi rotta commerciale",
    "commission_trade_route_interaction": "Commissiona rotta commerciale",
    # S11: risorse HUD/Corte Reale e barre magnificenza corte
    "gold": "Dettaglio Oro",
    "prestige": "Dettaglio Prestigio",
    "provisions": "Dettaglio Provviste",
    "barter_goods": "Dettaglio Merci da Baratto",
    "influence": "Dettaglio Influenza",
    "herd": "Dettaglio Mandria",
    "current_value_bar_below_baseline": "Magnificenza corte attuale",
    "current_value_bar_meeting_baseline": "Magnificenza corte attuale",
    "below_base_level": "Valore base magnificenza",
    "above_base_level": "Valore base magnificenza",
    "new_base_level": "Nuovo valore base magnificenza",
}

# Purely decorative/internal widget names that add clutter if read as standalone buttons
DECORATIVE_WIDGET_NAMES: frozenset[str] = frozenset(
    {
        "coa_shadow",
        "coa_overlay",
        "coa_topframe",
        "house_frame",
        "scrollbar_slider",
        "scrollbar_dec_button",
        "scrollbar_inc_button",
        "tutorial_prompt_overlay_bg",
        "dlc_list_overlay_bg",
        "tab_icon",
        "tab_icon_texture",
        "tab_icon_frame_texture",
        "tab_glow",
        "not_possible",
        "can_be_created",
        "icon_banner",
    }
)

_RE_ICON = re.compile(r"[\x16@]([A-Za-z0-9_]+)(?::[A-Za-z0-9_:,.\-]+)?!")
_RE_TOOLTIP_PREFIX = re.compile(r"\x15TOOLTIP:[^\s]+\s*")
_RE_CONCEPT_RESIDUAL = re.compile(r"(?:^|(?<=[\s'\u2019])):[A-Z][A-Z0-9_]+(?:,[A-Za-z0-9_\-]+)+[ \t]*")
_RE_CTRL_SEQ = re.compile(
    r"\x15(?:!|(?:color:\{[^{}\r\n]*\}|indent_newline:0|[A-Z]:[A-Z0-9_]+(?:,[A-Za-z0-9_\-]+)+|[A-Za-z0-9_]+(?:,[A-Za-z0-9_]+)*);?[ \t]?)"
)
_RE_RGBA_RESIDUAL = re.compile(r":\{\s*\d+(?:\.\d+)?(?:\s*,\s*\d+(?:\.\d+)?){2,3}\s*\}[ \t]*")
_RE_INDENT_ZERO_RESIDUAL = re.compile(
    r"\bindent_newline:0,?[ \t]*|(?:^|(?<=\s)):0(?:,[ \t]*|(?=[ \t]*(?:[\r\n]|$)))|(?<=\d):0(?=,[ \t]*(?:[\r\n]|$))"
)
_RE_SNAKE_ID_RESIDUAL = re.compile(
    r"(?:(?<=\s)|^),[a-z][a-z0-9]*(?:_[a-z0-9]+)+\s+(?=[A-ZÀ-ÖØ-Þa-zà-öø-ÿ])"
)
_RE_LOC_ID_RESIDUAL = re.compile(r"(?:(?<=:\s)|(?<=\s)|^),\d{2,7}\s+(?=[A-Za-zÀ-ÖØ-öø-ÿ'\"])", re.MULTILINE)
_RE_STYLE_RESIDUAL = re.compile(r"(?:^|(?<=\s)):(?:[A-Za-z][A-Za-z0-9_]*|\d{1,2})\b\s*")
_RE_CTRL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_RE_HASH_CLOSE = re.compile(r"#!")
_RE_HASH_OPEN = re.compile(r"#[A-Za-z0-9_:;.,{}\-]+(?:\s+)?")
_RE_DUP_WORD = re.compile(r"\b([A-Za-zÀ-ÖØ-öø-ÿ]{2,})\s+(\1)\b", re.IGNORECASE)
_RE_TRADE_GOOD_TOKEN = re.compile(
    r"(?:^|(?<=\n))\s*,\s*trade_good_[A-Za-z0-9_]+\b\s*|\btrade_good_[A-Za-z0-9_]+\b\s*"
)
_RE_MONTHS_IT = r"(?:Gennaio|Febbraio|Marzo|Aprile|Maggio|Giugno|Luglio|Agosto|Settembre|Ottobre|Novembre|Dicembre)"
_RE_DATE_ORDINAL_FIRST = re.compile(rf"\b1st(?=\s+{_RE_MONTHS_IT}\b)", re.IGNORECASE)
_RE_DATE_ORDINAL_OTHER = re.compile(rf"\b([2-9]|[12]\d|3[01])(?:st|nd|rd|th)(?=\s+{_RE_MONTHS_IT}\b)", re.IGNORECASE)
_RE_MARKET_ORDINAL = re.compile(r"\b(Mercato|posizione)\s+(\d+)(?:st|nd|rd|th)\b", re.IGNORECASE)
_RE_TEXT_NORMALIZATION_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bEmpty District Slot\b", re.IGNORECASE), "Slot distretto vuoto"),
    (re.compile(r"\bCostruisci un nuovo TIPO\b"), "Costruisci un nuovo edificio"),
    (re.compile(r"\bQueued:", re.IGNORECASE), "In coda:"),
    (re.compile(r"\bBaseline:", re.IGNORECASE), "Valore base:"),
    (re.compile(r"\bAbandon Lands\b", re.IGNORECASE), "Abbandona terre"),
    (re.compile(r"(?<![A-Za-z])Raze(?![A-Za-z])"), "Radi al suolo"),
)


def _normalize_italian_ui_fragments(text: str) -> str:
    txt = _RE_TRADE_GOOD_TOKEN.sub("", text)
    txt = _RE_DATE_ORDINAL_FIRST.sub("1°", txt)
    txt = _RE_DATE_ORDINAL_OTHER.sub(r"\1", txt)
    txt = _RE_MARKET_ORDINAL.sub(r"\1 \2º", txt)
    for pattern, replacement in _RE_TEXT_NORMALIZATION_RULES:
        txt = pattern.sub(replacement, txt)
    return txt


def _replace_icon(match: re.Match[str]) -> str:
    key = match.group(1).lower()
    word = ICON_MAP.get(key)
    if word:
        return f" {word} "
    return " "


def clean_jomini_text(raw: str | None) -> str:
    """Strip Jomini color escapes, tooltip prefixes, markup tags and binary icon placeholders."""
    if not raw:
        return ""
    txt = str(raw)
    txt = _RE_TOOLTIP_PREFIX.sub("", txt)
    txt = _RE_ICON.sub(_replace_icon, txt)
    txt = txt.replace("\x15indent_newline:0", " ")
    txt = _RE_CTRL_SEQ.sub("", txt)
    txt = _RE_RGBA_RESIDUAL.sub(" ", txt)
    txt = _RE_CONCEPT_RESIDUAL.sub("", txt)
    txt = _RE_INDENT_ZERO_RESIDUAL.sub("", txt)
    txt = _RE_STYLE_RESIDUAL.sub("", txt)
    txt = _RE_CTRL_CHARS.sub("", txt)
    txt = _RE_HASH_CLOSE.sub("", txt)
    txt = _RE_HASH_OPEN.sub("", txt)
    txt = _RE_SNAKE_ID_RESIDUAL.sub("", txt)
    txt = _RE_LOC_ID_RESIDUAL.sub("", txt)
    txt = _normalize_italian_ui_fragments(txt)
    lines: list[str] = []
    for line in txt.replace("\r\n", "\n").split("\n"):
        cleaned_line = " ".join(line.split()).rstrip(",").strip()
        if cleaned_line:
            cleaned_line = _RE_DUP_WORD.sub(r"\2", cleaned_line)
            lines.append(cleaned_line)
    return ", ".join(lines)


_RE_RATIO_NUMERIC_TOKEN = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")


def deduplicate_widget_labels(labels: list[str] | tuple[str, ...]) -> list[str]:
    """Deduplicate labels preserving order while keeping the denominator after '/' in numeric ratios."""
    out: list[str] = []
    seen: set[str] = set()
    prev = ""
    for raw in labels:
        if prev == "/" and _RE_RATIO_NUMERIC_TOKEN.match(raw.strip()):
            seen.add(raw)
            out.append(raw)
        elif raw not in seen:
            seen.add(raw)
            out.append(raw)
        prev = raw.strip()
    return out


def resolve_fallback_label(widget_name: str) -> str:
    """Return Italian fallback label for a known widget name, or empty string."""
    if not widget_name:
        return ""
    return WIDGET_NAME_FALLBACKS.get(widget_name, "")


_HINT_SUFFIX_RE = re.compile(r",\s*premi\s+Diviso\s+per\s+dettagli\b", re.IGNORECASE)
_SYNTHETIC_INDEX_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(Tratto\s+(?:virtù|peccato)\s+fede)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Slot\s+tratto\s+sovrano)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Tratto(?:\s+personalità)?)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Incarico(?:\s+[^,()]+?)?)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Titolo\s+posseduto)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Titolo\s+De\s+Iure)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Rivendicazione)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Relazione\s+diplomatica)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Stemma\s+titolo\s+familiare)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Possedimento)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Erede\s+in\s+successione)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Merce\s+(?:di\s+base|commerciale))\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Contromisura\s+intrigo)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Controllo\s+automazione\s+esercito)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Slot\s+edificio(?:\s+nel\s+distretto)?)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Distretto\s+Regolare|Slot\s+Distretto)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Traccia\s+potenziamento)\s+livello\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Legge\s+del\s+reame)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Dottrina\s+fede)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Modificatore\s+complotto)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(
        r"\b(Opzione(?:\s+(?:attività|decisione|stile\s+di\s+vita|aspirazione\s+casata|commercio|automazione\s+eserciti|burattino))?)\s+\d+(?=\s*(?:[,(]|$))"
    ),
    re.compile(r"\b(Slot\s+manufatto)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Mandato\s+diarchia)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Successore\s+reggenza)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Modificatore)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Dogma\s+fede)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Tradizione\s+culturale)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Pilastro\s+culturale)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Perk\s+stile\s+di\s+vita)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Retaggio\s+dinastico)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Avviso\s+importante)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(DLC)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Crea\s+sovrano\s+speciale)\s+\d+(?=\s*(?:[,(]|$))"),
    re.compile(r"\b(Scheda)\s+\d+(?=\s*(?:[,(]|$))"),
)

_GENERIC_PORTRAIT_EXACT: frozenset[str] = frozenset(
    {
        "ritratto personaggio",
        "ritratto personaggio a sinistra",
        "ritratto personaggio a destra",
        "ritratto personaggio centrale",
        "ritratto personaggio selezionato",
        "stemma titolo o casata",
        "seleziona personaggio",
    }
)
_GENERIC_PORTRAIT_PREFIXES: tuple[str, ...] = (
    "ritratto: coniuge",
    "ritratto: familiare",
    "ritratto: erede",
    "ritratto: signore",
    "ritratto: detentore",
    "ritratto: attuale detentore",
    "ritratto: primo coniuge",
    "ritratto: secondo coniuge",
    "ritratto: destinatario proposta",
    "ritratto: potenziale alleato",
    "ritratto: proprietario",
    "ritratto sovrano giocatore",
    "successore reggenza",
    "capo casata:",
    "capo famiglia",
)
_GENERIC_OPTION_PREFIXES: tuple[str, ...] = (
    "mandato diarchia",
    "stemma casata in classifica",
    "incarico ",
    "merce di base",
    "merce commerciale",
    "merce varie",
    "merce rotta",
    "controllo commercio",
    "controllo rotta",
    "controllo mercato",
    "bene correlato",
    "controllo baratto",
    "elemento dazi",
    "elemento mercanti",
    "elemento avamposti",
    "elemento rotte",
    "titolo posseduto",
    "titolo de iure",
    "rivendicazione",
    "relazione diplomatica",
    "stemma titolo familiare",
    "stemma reame ",
    "erede in successione",
    "contromisura intrigo",
    "controllo automazione esercito",
    "modificatori attivi personaggio",
    "fede e rito",
    "slot edificio",
    "traccia potenziamento",
    "livello edificio successivo",
    "distretto regolare",
    "slot distretto",
    "avviso importante",
    "offerta diplomatica",
    "legge del reame",
    "dottrina fede",
    "modificatore complotto",
    "opzione ",
    "slot manufatto",
    "slot tratto sovrano",
    "cambia tratto di educazione",
    "tratto di personalità",
    "altro tratto",
    "modificatore",
    "dogma fede",
    "tradizione culturale",
    "pilastro culturale",
    "perk stile di vita",
    "retaggio dinastico",
    "titolo primario",
    "titolo in elenco",
    "guerra in elenco",
    "edificio costruibile",
    "edificio costruito",
    "edificio non disponibile",
    "livello edificio attuale",
    "grande opera",
    "edificio speciale",
    "dettagli manufatto",
    "manufatto equipaggiato",
    "tradizione attività selezionata",
    "contea membro della fazione",
    "epidemia vicina",
    "avviso epidemia",
    "grande guerra santa",
    "punto di adunata",
    "punto di raduno",
    "rivendicazioni di ",
)
_MOUSE_HINT_PHRASES: tuple[str, ...] = (
    "fai clic ",
    "clicca per visitare",
    "clicca ",
    "clic destro",
    "clic sinistro",
    "tasto destro",
    "tasto sinistro",
    "tieni premuto",
    "passa il cursore",
    "sposta il cursore",
    "pulsante sinistro del mouse",
    "pulsante destro del mouse",
)
_EXACT_UNTRANSLATED_TOOLTIP_MAP: dict[str, str] = {
    "create your own adventurer": "Crea il tuo Avventuriero",
    "create your own noble family": "Crea la tua Famiglia Nobile",
}


def strip_synthetic_index(label: str) -> str:
    """Remove synthetic numbering suffixes from fallback labels while keeping real game numbers."""
    txt = _HINT_SUFFIX_RE.sub("", (label or "").strip())
    for pat in _SYNTHETIC_INDEX_RES:
        txt = pat.sub(r"\1", txt)
    return " ".join(txt.split()).strip(" ,")


def needs_tooltip_enrichment(
    label: str,
    name: str = "",
    kind_value: str = "",
    path: str = "",
    interactive: bool = True,
) -> bool:
    """Return True when a control displays a generic/indexed placeholder needing Cooltip NPC/option text."""
    if not interactive:
        return False
    low = strip_synthetic_index(label).lower()
    if not low:
        return bool(
            kind_value == "portrait"
            or name in (
                "trait_icon",
                "doctrine_group_icon",
                "scheme_modifier_icon",
                "locked_council_task",
                "faith_virtue_trait",
                "faith_sin_trait",
                "action_icon",
            )
        )
    if low in ("opzione", "scheda", "possedimento", "dlc", "stemma", "stemma casata", "crea sovrano speciale"):
        return True
    if name == "maa_entry" and low[:1].isdigit():
        return True
    if low.startswith("tratto") or ": tratto" in low:
        return True
    if low in _GENERIC_PORTRAIT_EXACT:
        return True
    if any(low.startswith(pfx) for pfx in _GENERIC_PORTRAIT_PREFIXES):
        return True
    if any(low.startswith(pfx) for pfx in _GENERIC_OPTION_PREFIXES):
        return True
    if low.startswith("opzione burattino"):
        return True
    if kind_value == "portrait" and low == "casata e dinastia":
        return True
    return False


def _strip_mouse_hint_clauses(part: str) -> str:
    """Drop mouse-instruction clauses joined with ', ' while keeping real entity text before them."""
    kept: list[str] = []
    for raw_clause in (part or "").split(", "):
        clause = " ".join(raw_clause.split()).strip(" .;")
        if not clause:
            continue
        low_c = clause.lower()
        if any(low_c.startswith(hp) for hp in _MOUSE_HINT_PHRASES):
            continue
        cut_pos: int | None = None
        for hp in _MOUSE_HINT_PHRASES:
            idx = low_c.find(hp)
            if idx > 0 and (cut_pos is None or idx < cut_pos):
                cut_pos = idx
        if cut_pos is not None:
            clause = clause[:cut_pos].strip(" ,;(-")
        if clause:
            kept.append(clause)
    return ", ".join(kept)


def summarize_tooltip_for_item(
    base_label: str,
    raw_tooltip: str,
    max_segments: int = 4,
    max_chars: int = 240,
) -> tuple[str, str]:
    """Extract concise NPC/option name and description from raw Cooltip with Variable-First ordering for choices."""
    raw = (raw_tooltip or "").strip()
    if not raw:
        return ("", "")

    candidates: list[str] = []
    for chunk in raw.replace("\r\n", "\n").split("\n"):
        for part in chunk.split(". "):
            raw_seg = " ".join(part.split()).strip(" .;")
            if not raw_seg:
                continue
            mapped = _EXACT_UNTRANSLATED_TOOLTIP_MAP.get(raw_seg.lower())
            if mapped is not None:
                seg = mapped
            else:
                seg = _strip_mouse_hint_clauses(raw_seg)
                if not seg:
                    continue
                seg = _EXACT_UNTRANSLATED_TOOLTIP_MAP.get(seg.lower(), seg)
            if seg not in candidates:
                candidates.append(seg)

    if not candidates:
        return ("", "")

    chosen: list[str] = []
    cur_len = 0
    for seg in candidates:
        sep = 2 if chosen else 0
        if chosen and (len(chosen) >= max_segments or cur_len + sep + len(seg) > max_chars):
            break
        chosen.append(seg)
        cur_len += sep + len(seg)

    if not chosen:
        first = candidates[0]
        if len(first) > max_chars:
            cut = first[: max_chars - 3].rsplit(" ", 1)[0].strip(" ,;.")
            first = (cut or first[: max_chars - 3]) + "..."
        chosen = [first]

    concise_tip = ". ".join(chosen)
    clean_base = strip_synthetic_index(base_label)
    low_base = clean_base.lower()
    low_tip = concise_tip.lower()

    if not clean_base or low_base in _GENERIC_PORTRAIT_EXACT or low_base.startswith("ritratto personaggio"):
        merged_label = concise_tip
    elif low_base.startswith("ritratto sovrano giocatore"):
        merged_label = concise_tip if low_tip.startswith("sovrano") else f"Sovrano Giocatore: {concise_tip}"
    elif low_base.startswith("ritratto: "):
        role_raw = clean_base[len("Ritratto: ") :].strip()
        if "(opinione" in role_raw.lower() and "opinione" in low_tip:
            role_raw = role_raw.split("(opinione", 1)[0].strip()
        merged_label = concise_tip if low_tip.startswith(role_raw.lower()) else f"{role_raw}: {concise_tip}"
    elif low_base in ("opzione", "scheda", "possedimento", "merce di base", "merce commerciale", "dlc", "crea sovrano speciale"):
        merged_label = concise_tip
    elif low_base.startswith(("merce di base, saldo ", "merce commerciale, saldo ")):
        saldo_part = clean_base.split(",", 1)[1].strip()
        rest = ". ".join(chosen[1:])
        merged_label = f"{chosen[0]} ({saldo_part}). {rest}" if rest else f"{chosen[0]} ({saldo_part})"
    elif ": tratto" in low_base:
        owner, role_part = clean_base.split(":", 1)
        merged_label = f"{owner.strip()}: {concise_tip}, {role_part.strip()}"
    elif low_base in low_tip or low_tip.startswith(low_base):
        merged_label = concise_tip
    else:
        merged_label = f"{concise_tip}, {clean_base}"

    return (merged_label, concise_tip)
