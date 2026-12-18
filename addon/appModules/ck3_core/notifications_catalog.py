# -*- coding: UTF-8 -*-
"""Pure notifications catalog, RAM alert/feed label mapping, and HUD bucket extractor."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .gameplay_classifier import ROW_SORT_TOL_STANDARD_PX, sort_by_reading_order
from .models import RawContainer, WidgetNode
from .text_cleaner import DECORATIVE_WIDGET_NAMES

NATIVE_ALT_F_SCREEN_KEYS: frozenset[str] = frozenset(
    {
        "army_window",
        "window_message_settings",
        "faith_window",
        "holy_site_window",
        "holy_site_creation_window",
        "my_realm_window",
        "character_window",
        "character_interaction_confirmation_window",
    }
)

_EXACT_ALT_F_RE = re.compile(r"(?<![a-z0-9+])(?:alt più f|alt\+f)(?![0-9a-z+])")
_ALT_F_DISQUALIFYING_MODIFIERS: tuple[str, ...] = (
    "control più ",
    "control+",
    "ctrl+",
    "shift più ",
    "shift+",
    "nvda più ",
    "nvda+",
)


def has_exact_native_alt_f_shortcut(active_shortcuts: tuple[str, ...]) -> bool:
    """Return True only when active_shortcuts exposes exact Alt+F (never Alt+F1..F12 or Ctrl+Alt+F)."""
    for sc in active_shortcuts or ():
        low = " ".join((sc or "").lower().split())
        if not low:
            continue
        combo = low.rsplit(":", 1)[-1].strip() if ":" in low else low
        if combo in ("alt più f", "alt+f"):
            return True
        if _EXACT_ALT_F_RE.search(combo) and not any(mod in combo for mod in _ALT_F_DISQUALIFYING_MODIFIERS):
            return True
    return False

ALERT_TYPE_LABELS_IT: dict[str, str] = {
    "action_take_decision": "Decisione disponibile",
    "action_plan_great_project": "Grande progetto pianificabile",
    "action_contribute_to_great_project": "Contributo a grande progetto disponibile",
    "action_can_host_activity": "Attività organizzabile",
    "action_can_join_open_activity": "Attività aperta a cui partecipare",
    "action_invited_to_activity": "Invito a un'attività",
    "action_awaiting_coronation": "Incoronazione in attesa",
    "action_can_choose_dynasty_perk": "Eredità dinastica disponibile",
    "action_no_heir": "Nessun erede del giocatore",
    "action_no_player_heir_but_replacement_exists_gameover_risk": "Nessun erede della tua dinastia, rischio fine partita",
    "action_primary_heir_wrong_dynasty_no_replacement_exists": "Erede primario di dinastia diversa, rischio fine partita",
    "action_primary_heir_wrong_dynasty_but_replacement_exists": "Erede primario di dinastia diversa",
    "action_nominate_successor": "Nomina un successore",
    "action_can_choose_lifestyle": "Nessuno stile di vita scelto",
    "action_can_spend_perk_point": "Punti talento disponibili",
    "action_lifestyle_diplo": "Punti talento disponibili, Diplomazia",
    "action_lifestyle_intrigue": "Punti talento disponibili, Intrigo",
    "action_lifestyle_learning": "Punti talento disponibili, Erudizione",
    "action_lifestyle_martial": "Punti talento disponibili, Marziale",
    "action_lifestyle_stewarship": "Punti talento disponibili, Amministrazione",
    "action_lifestyle_wanderer": "Punti talento disponibili, Viandante",
    "action_adult_player_heir_not_married": "Erede non sposato",
    "action_adult_ruler_not_married": "Sovrano non sposato",
    "action_non_adult_ruler_not_betrothed": "Sovrano minore non promesso sposo",
    "action_betrothed_can_marry": "Promessi sposi pronti al matrimonio",
    "action_grand_wedding_can_marry": "Grande matrimonio pronto da celebrare",
    "mercenary_contract_expiring": "Contratto mercenario in scadenza",
    "action_dying": "Sovrano in fin di vita",
    "action_being_raided": "Territorio sotto razzia",
    "action_above_domain_limit": "Limite del dominio superato",
    "action_above_vassal_limit": "Limite dei vassalli superato",
    "action_empty_council_position": "Posto vacante nel Consiglio",
    "action_dangerous_faction_targeting_me": "Fazione pericolosa contro di te",
    "action_mega_duke_penalty": "Troppe contee possedute",
    "action_missing_ghw_beneficiary": "Nessun beneficiario per la Grande Guerra Santa",
    "action_ghw_participation_alert": "Partecipazione pendente alla Grande Guerra Santa",
    "action_has_unopened_court_event": "Evento di corte disponibile",
    "action_has_open_court_event": "Riprendi evento di corte",
    "action_has_courtier_or_guest_with_inspiration": "Persona ispirata sponsorizzabile",
    "action_appoint_tax_collector": "Nomina un esattore fiscale",
    "action_assign_tax_payers": "Assegna contribuenti fiscali",
    "action_inherit_legend": "Eredita una leggenda",
    "action_promote_legend": "Avvia una leggenda",
    "action_promote_foreign_legend": "Promuovi una leggenda",
    "action_upgrade_legend": "Potenzia la tua leggenda",
    "action_laamp_support_expiring_legend": "Sostegno alla leggenda in scadenza",
    "action_laamp_camp_purpose": "Scopo dell'accampamento disponibile",
    "action_low_fertility": "Fertilità del sovrano molto bassa",
    "action_switch_to_tributary": "Passaggio a tributario disponibile",
    "action_upgrade_dominance": "Potenziamento predominio disponibile",
    "action_can_select_house_ambition": "Ambizione di casata selezionabile",
    "action_elevate_republic_tier": "Elevazione grado repubblica disponibile",
    "action_above_trade_post_limit": "Limite basi commerciali superato",
    "action_merchant_company_purpose": "Scopo compagnia mercantile disponibile",
    "action_increase_company_size": "Espansione compagnia mercantile disponibile",
    "action_create_trade_route": "Nuova rotta commerciale disponibile",
    "action_assign_trader": "Assegna un mercante",
    "action_excommunicated_recovery": "Revoca scomunica disponibile",
    "action_losing_realm_to_clerical_region": "Perdita di terre alla successione",
    "action_pam_decision_confession": "Decisione di confessione disponibile",
    "action_can_select_personal_tenet": "Dottrina personale selezionabile",
    "action_targeted_by_mass_rite_conversion": "Conversione di massa in corso",
    "action_too_many_celestial_province_types": "Limite tipi di provincia superato",
    "action_too_many_celestial_province_types_2": "Limite tipi di provincia superato",
    "action_no_mandala_aspect": "Nessun aspetto mandala selezionato",
    "action_can_upgrade_mandala_aspect": "Potenzia aspetto mandala",
    "action_no_mandala_decree": "Nessun decreto mandala attivo",
    "action_targeted_by_grand_campaign": "Bersaglio di Grande Campagna",
    "action_can_upgrade_house_aspiration": "Potenzia aspirazione di casata",
    "action_no_house_aspiration": "Nessuna aspirazione di casata scelta",
    "action_landless_admin_escape_to_realm": "Fuga verso altro reame disponibile",
}

FEED_MACRO_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("all", "Tutte"),
    ("war", "Guerra e Battaglie"),
    ("diplomacy", "Diplomazia e Reame"),
    ("family", "Famiglia e Dinastia"),
    ("schemes", "Intrighi e Segreti"),
    ("court", "Corte, Fede e Cultura"),
    ("events", "Attività, Epidemie ed Eventi"),
)

FEED_GROUP_TO_MACRO: dict[str, str] = {
    "war": "war",
    "battle": "war",
    "character": "family",
    "family": "family",
    "dynasty": "family",
    "death": "family",
    "house_bloc": "family",
    "title": "diplomacy",
    "realm": "diplomacy",
    "diplomacy": "diplomacy",
    "domain": "diplomacy",
    "administrative": "diplomacy",
    "republic": "diplomacy",
    "merchant": "diplomacy",
    "nomadic": "diplomacy",
    "scheme": "schemes",
    "secret": "schemes",
    "council": "court",
    "artifact": "court",
    "court": "court",
    "culture": "court",
    "religion": "court",
    "holy_order": "court",
    "accolade": "court",
    "situation": "events",
    "activity": "events",
    "struggle": "events",
    "legend": "events",
    "epidemic": "events",
    "adventurer": "events",
    "natural_disaster": "events",
    "mandala": "events",
    "default": "events",
}

FEED_GROUP_LABELS_IT: dict[str, str] = {
    "war": "Guerra",
    "battle": "Battaglia",
    "character": "Personaggio",
    "family": "Famiglia",
    "dynasty": "Dinastia",
    "death": "Decesso",
    "house_bloc": "Blocco Casate",
    "title": "Titoli",
    "realm": "Reame",
    "diplomacy": "Diplomazia",
    "domain": "Dominio",
    "administrative": "Amministrazione",
    "republic": "Repubblica",
    "merchant": "Commercio",
    "nomadic": "Nomadi",
    "scheme": "Intrigo",
    "secret": "Segreto",
    "council": "Consiglio",
    "artifact": "Manufatto",
    "court": "Corte",
    "culture": "Cultura",
    "religion": "Religione",
    "holy_order": "Ordine Sacro",
    "accolade": "Onorificenza",
    "situation": "Situazione",
    "activity": "Attività",
    "struggle": "Conflitto Storico",
    "legend": "Leggenda",
    "epidemic": "Epidemia",
    "adventurer": "Avventuriero",
    "natural_disaster": "Calamità",
    "mandala": "Mandala",
    "default": "Evento",
}

_PERSISTENT_BANNER_PATHS: tuple[str, ...] = (
    "/hud_situations_tutorial_uses_this/",
)

_PROGRESS_BANNER_PATHS: tuple[str, ...] = (
    "/in_progress_systems/",
    "/wars/",
    "/great_holy_wars/",
    "/raids_on_me/",
    "/raids_by_me/",
    "/player_schemes/",
    "/involved_activity/",
    "/player_inspirations/",
    "/task_contracts/",
)

_PROGRESS_BANNER_NAMES: frozenset[str] = frozenset(
    {
        "activity_button",
        "activity_travel_button",
        "button_hud_travel_primary",
        "button_hud_scheme",
        "open_diarchy_tutorial_uses_this",
        "voting_session_item",
        "tutorial_highlight_lifestyle_hud_button",
    }
)

_PERSISTENT_BANNER_NAMES: frozenset[str] = frozenset(
    {
        "situation_banner_item",
        "struggle_banner_tutorial_uses_this",
        "dynastic_cycle_highlight",
        "situation_group_banner_item",
        "epidemics_hud",
    }
)

REACTIVE_ADVICE_LABELS_IT: dict[str, str] = {
    "action_reactive_advice_admin_gov": "Consiglio tutorial: governo amministrativo",
    "action_reactive_advice_admin_gov_troops": "Consiglio tutorial: truppe amministrative",
    "action_reactive_advice_agent_scheme_rework": "Consiglio tutorial: agenti e complotti",
    "action_reactive_advice_army_automation": "Consiglio tutorial: automazione armate",
    "action_reactive_advice_artifact_inventory": "Consiglio tutorial: inventario manufatti",
    "action_reactive_advice_bankruptcy": "Consiglio tutorial: bancarotta e debiti",
    "action_reactive_advice_bastards": "Consiglio tutorial: figli illegittimi",
    "action_reactive_advice_bishop_endorsement": "Consiglio tutorial: approvazione del vescovo",
    "action_reactive_advice_building_needs": "Consiglio tutorial: fabbisogno costruzioni",
    "action_reactive_advice_china_council": "Consiglio tutorial: consiglio imperiale",
    "action_reactive_advice_christian_situation": "Consiglio tutorial: situazione cristianità",
    "action_reactive_advice_clerical_regions": "Consiglio tutorial: regioni clericali",
    "action_reactive_advice_company_direction": "Consiglio tutorial: direzione compagnia",
    "action_reactive_advice_construction_queue": "Consiglio tutorial: coda costruzioni",
    "action_reactive_advice_county_control": "Consiglio tutorial: controllo della contea",
    "action_reactive_advice_court_positions": "Consiglio tutorial: posizioni di corte",
    "action_reactive_advice_dynamic_culture": "Consiglio tutorial: cultura dinamica",
    "action_reactive_advice_dynastic_cycle": "Consiglio tutorial: ciclo dinastico",
    "action_reactive_advice_ecclesiastical_ruler": "Consiglio tutorial: sovrano ecclesiastico",
    "action_reactive_advice_education": "Consiglio tutorial: educazione eredi",
    "action_reactive_advice_encyclopedia": "Consiglio tutorial: enciclopedia di gioco",
    "action_reactive_advice_epidemics": "Consiglio tutorial: epidemie",
    "action_reactive_advice_fabricate_claim": "Consiglio tutorial: fabbricare rivendicazione",
    "action_reactive_advice_favorite_child": "Consiglio tutorial: figlio preferito",
    "action_reactive_advice_great_projects": "Consiglio tutorial: grandi progetti",
    "action_reactive_advice_great_steppe": "Consiglio tutorial: grande steppa",
    "action_reactive_advice_house_unity": "Consiglio tutorial: unità della casata",
    "action_reactive_advice_imprisoned": "Consiglio tutorial: gestione prigionieri",
    "action_reactive_advice_kurultai": "Consiglio tutorial: kurultai",
    "action_reactive_advice_laamp_contract_move": "Consiglio tutorial: contratti e spostamento campo",
    "action_reactive_advice_landless_adventurer": "Consiglio tutorial: avventuriero senza terra",
    "action_reactive_advice_lead_your_soryo_bloc": "Consiglio tutorial: guidare il blocco soryo",
    "action_reactive_advice_legitimacy": "Consiglio tutorial: legittimità",
    "action_reactive_advice_mercenaries": "Consiglio tutorial: mercenari",
    "action_reactive_advice_merchant_introduction": "Consiglio tutorial: guida al commercio",
    "action_reactive_advice_merit_candidacy": "Consiglio tutorial: candidature al merito",
    "action_reactive_advice_meritocratic_governor": "Consiglio tutorial: governatore meritocratico",
    "action_reactive_advice_migration": "Consiglio tutorial: migrazione",
    "action_reactive_advice_natural_disasters": "Consiglio tutorial: calamità naturali",
    "action_reactive_advice_personal_beliefs": "Consiglio tutorial: convinzioni personali",
    "action_reactive_advice_plague_resistance": "Consiglio tutorial: resistenza alle pesti",
    "action_reactive_advice_protect_against_factions": "Consiglio tutorial: difesa dalle fazioni",
    "action_reactive_advice_protecting_against_hostile_schemes": "Consiglio tutorial: difesa dai complotti ostili",
    "action_reactive_advice_puppets": "Consiglio tutorial: stati fantoccio",
    "action_reactive_advice_regency_for_liege": "Consiglio tutorial: reggenza per il signore",
    "action_reactive_advice_regency_for_regent": "Consiglio tutorial: ruolo di reggente",
    "action_reactive_advice_religion_rites": "Consiglio tutorial: riti religiosi",
    "action_reactive_advice_republican_politics": "Consiglio tutorial: politica repubblicana",
    "action_reactive_advice_rightful_liege": "Consiglio tutorial: signore legittimo",
    "action_reactive_advice_royal_court": "Consiglio tutorial: corte reale",
    "action_reactive_advice_set_future_regent": "Consiglio tutorial: designare futuro reggente",
    "action_reactive_advice_should_form_hybrid_culture": "Consiglio tutorial: cultura ibrida",
    "action_reactive_advice_soryo_intro": "Consiglio tutorial: introduzione soryo",
    "action_reactive_advice_soryo_regent_become_shogun": "Consiglio tutorial: diventare shogun",
    "action_reactive_advice_sponsor_construction": "Consiglio tutorial: sponsorizzare costruzioni",
    "action_reactive_advice_struggle": "Consiglio tutorial: conflitto regionale",
    "action_reactive_advice_succession": "Consiglio tutorial: successione",
    "action_reactive_advice_tax_collector": "Consiglio tutorial: esattori fiscali",
    "action_reactive_advice_tooltip_modes": "Consiglio tutorial: modalità tooltip",
    "action_reactive_advice_tours_picking_vassals": "Consiglio tutorial: scelta vassalli per viaggio",
    "action_reactive_advice_treasury": "Consiglio tutorial: tesoreria",
    "action_reactive_advice_tributaries": "Consiglio tutorial: tributari",
    "action_reactive_advice_tutorial_schemes": "Consiglio tutorial: guida ai complotti",
    "action_reactive_advice_tutorial_war": "Consiglio tutorial: guida alla guerra",
    "action_reactive_advice_varangian_adventure": "Consiglio tutorial: avventura variaga",
    "action_reactive_advice_welcome_to_japan": "Consiglio tutorial: benvenuto in Giappone",
    "action_reactive_advice_women_in_china": "Consiglio tutorial: donne nella Cina imperiale",
}

_RE_BARENUM_OR_PCT = re.compile(r"^[+-]?\d+(?:[.,]\d+)?%?$")


def format_alert_key_label(key: str, *, is_dangerous: bool = False) -> str:
    """Format a CImportantActionType key into a clear Italian alert label."""
    norm = (key or "").strip()
    if not norm:
        return "Avviso importante pericoloso" if is_dangerous else "Avviso importante"
    lbl = ALERT_TYPE_LABELS_IT.get(norm)
    if not lbl:
        lbl = REACTIVE_ADVICE_LABELS_IT.get(norm)
    if not lbl and norm.startswith("action_reactive_advice_"):
        topic = norm[len("action_reactive_advice_") :].replace("_", " ").strip()
        lbl = f"Consiglio tutorial: {topic}" if topic else "Consiglio tutorial"
    if not lbl:
        cleaned = norm[7:] if norm.startswith("action_") else norm
        lbl = cleaned.replace("_", " ").strip().capitalize() or "Avviso importante"
    if is_dangerous:
        low = lbl.lower()
        if "pericolos" not in low and "rischio" not in low and "fin di vita" not in low:
            lbl = f"{lbl}, pericoloso"
    return lbl


def classify_feed_metadata(
    group_key: str = "",
    type_key: str = "",
    icon_key: str = "",
    style: int = 0,
) -> tuple[str, str, str]:
    """Return (macro_category_key, group_label_it, style_label_it) for a native feed message."""
    gk = (group_key or "").strip().lower()
    ik = (icon_key or "").strip().lower()
    tk = (type_key or "").strip().lower()

    if gk and gk != "default" and gk in FEED_GROUP_TO_MACRO:
        macro = FEED_GROUP_TO_MACRO[gk]
        group_lbl = FEED_GROUP_LABELS_IT.get(gk, "Evento")
    else:
        probe = f"{ik} {tk}".strip()
        if any(tok in probe for tok in ("war", "battle", "siege", "raid", "army", "combat")):
            macro, group_lbl = "war", "Guerra"
        elif any(tok in probe for tok in ("alliance", "contract", "title", "law", "faction", "tax", "realm", "truce", "vassal")):
            macro, group_lbl = "diplomacy", "Diplomazia"
        elif any(tok in probe for tok in ("marriage", "child", "dynasty", "death", "birth", "heir", "spouse")):
            macro, group_lbl = "family", "Famiglia"
        elif any(tok in probe for tok in ("secret", "spy", "scheme", "murder", "hook", "blackmail")):
            macro, group_lbl = "schemes", "Intrigo"
        elif any(tok in probe for tok in ("council", "marshal", "bishop", "court", "artifact", "culture", "religion", "faith")):
            macro, group_lbl = "court", "Corte e Fede"
        else:
            macro, group_lbl = "events", FEED_GROUP_LABELS_IT.get(gk, "")

    style_lbl = "Positivo" if style == 2 else ("Negativo" if style == 3 else "")
    return macro, group_lbl, style_lbl


def get_feed_category_label(category_key: str) -> str:
    """Return localized Italian title for a feed macro-category key."""
    for key, title in FEED_MACRO_CATEGORIES:
        if key == category_key:
            return title
    return "Tutte"


def cycle_feed_category(current_key: str, step: int) -> str:
    """Cycle feed macro-category key forward (+1) or backward (-1)."""
    keys = [k for k, _ in FEED_MACRO_CATEGORIES]
    if not keys:
        return "all"
    idx = keys.index(current_key) if current_key in keys else 0
    return keys[(idx + step) % len(keys)]


@dataclass(frozen=True)
class FeedEntry:
    """Structured native feed item enriched with macro-category, group, and style."""

    text: str
    category_key: str = "events"
    group_key: str = "default"
    group_label: str = ""
    style: int = 0
    tooltip: str = ""
    can_open: bool = False

    def format_display_label(self) -> str:
        """Render concise linear label with optional group and style prefix."""
        tags: list[str] = []
        if self.group_label:
            tags.append(self.group_label)
        if self.style == 2:
            tags.append("Positivo")
        elif self.style == 3:
            tags.append("Negativo")
        if not tags:
            return self.text
        prefix = ", ".join(tags)
        if self.text.lower().startswith(prefix.lower()):
            return self.text
        return f"{prefix}: {self.text}"


@dataclass(frozen=True)
class HudNotificationBuckets:
    """Grouped HUD alerts, diplomatic offers, suggestions toggle, active progress, and persistent banners."""

    alert_nodes: tuple[WidgetNode, ...] = ()
    diplomatic_nodes: tuple[WidgetNode, ...] = ()
    suggestions_button: WidgetNode | None = None
    unread_suggestions_count: int = 0
    has_dangerous_suggestion: bool = False
    banner_nodes: tuple[WidgetNode, ...] = ()
    progress_items: tuple[WidgetNode, ...] = ()


def _enrich_progress_or_banner_label(low_p: str, name: str, raw_lbl: str) -> str:
    txt = " ".join((raw_lbl or "").split()).strip()
    is_bare = (not txt) or bool(_RE_BARENUM_OR_PCT.match(txt))
    if "/great_holy_wars/" in low_p:
        return f"Grande Guerra Santa ({txt})" if is_bare and txt else (txt or "Grande Guerra Santa")
    if "/raids_on_me/" in low_p:
        return f"Razzia subita ({txt})" if is_bare and txt else (txt or "Razzia subita")
    if "/raids_by_me/" in low_p:
        return f"Razzia in corso ({txt})" if is_bare and txt else (txt or "Razzia in corso")
    if "/wars/" in low_p:
        return f"Guerra attiva ({txt})" if is_bare and txt else (txt or "Guerra attiva")
    if "/player_schemes/" in low_p:
        return f"Complotto in corso ({txt})" if is_bare and txt else (txt or "Complotto in corso")
    if "/involved_activity/" in low_p or "activity" in (name or "").lower():
        return f"Attività in corso ({txt})" if is_bare and txt else (txt or "Attività in corso")
    if "/traveling/" in low_p or "travel" in (name or "").lower():
        return f"Viaggio in corso ({txt})" if is_bare and txt else (txt or "Viaggio in corso")
    if "/player_inspirations/" in low_p:
        return f"Ispirazione in corso ({txt})" if is_bare and txt else (txt or "Ispirazione in corso")
    if "/task_contracts/" in low_p:
        return f"Contratto avventuriero ({txt})" if is_bare and txt else (txt or "Contratto avventuriero")
    return txt or _banner_fallback_label(name)


def _banner_fallback_label(name: str) -> str:
    low = (name or "").lower()
    if "war" in low:
        return "Guerra attiva"
    if "scheme" in low or "lifestyle_hud" in low:
        return "Intrigo attivo"
    if "travel" in low:
        return "Viaggio in corso"
    if "activity" in low:
        return "Attività in corso"
    if "diarchy" in low:
        return "Diarchia attiva"
    if "voting" in low:
        return "Sessione di votazione"
    if "epidemic" in low:
        return "Allerta epidemia"
    if "struggle" in low:
        return "Conflitto storico"
    if "dynastic_cycle" in low:
        return "Ciclo dinastico"
    if "situation" in low:
        return "Situazione attiva"
    if "raise_troops" in low:
        return "Raduna tutte le armate"
    if "disband" in low:
        return "Congeda tutte le armate"
    return "Banner attivo"


def _make_widget_node(n, zone_key: str, label: str, *, sec: str = "") -> WidgetNode:
    return WidgetNode(
        widget_id=n.widget_id,
        name=n.name,
        class_name=n.class_name,
        kind=n.kind,
        label=label,
        secondary_text=sec,
        tooltip=n.static_tooltip,
        enabled=n.enabled,
        visible=True,
        selected=n.selected,
        interactive=n.interactive,
        client_point=n.client_point,
        width=n.width,
        height=n.height,
        edit_text=n.edit_text,
        path=n.path,
        scrollable=n.scrollable,
        sort_y=n.sort_y,
        sort_x=n.sort_x,
        progress_val=n.progress_val,
        progress_min=n.progress_min,
        progress_max=n.progress_max,
        shortcut_hint=n.shortcut_hint,
        has_tooltip=n.has_tooltip,
        scroll_area=n.scroll_area,
        zone_key=zone_key,
        prev_point=n.prev_point,
        next_point=n.next_point,
        progress_step=n.progress_step,
        progress_page_step=n.progress_page_step,
    )


def extract_hud_notification_buckets(raw_containers: tuple[RawContainer, ...] | list[RawContainer]) -> HudNotificationBuckets:
    """Group live HUD notifications into alerts, diplomatic offers, suggestions, progress, and banners."""
    alert_nodes: list[WidgetNode] = []
    diplomatic_nodes: list[WidgetNode] = []
    suggestions_button: WidgetNode | None = None
    unread_count = 0
    has_dangerous = False
    banner_nodes: list[WidgetNode] = []
    progress_nodes: list[WidgetNode] = []
    seen_ids: set[int] = set()
    alert_idx = 0
    diplo_idx = 0

    for c in raw_containers or ():
        if c.root_name == "ingame_topbar":
            for n in c.nodes:
                if not n.interactive:
                    continue
                if n.name == "build_queue_button_tutorial_uses_this" and n.widget_id not in seen_ids:
                    raw_bq = " ".join((n.label or "").split()).strip()
                    if raw_bq.isdigit() and int(raw_bq) > 0:
                        seen_ids.add(n.widget_id)
                        progress_nodes.append(
                            _make_widget_node(
                                n,
                                "in_progress",
                                f"Coda costruzioni attiva ({raw_bq})",
                                sec="Invio oppure Virgola apre Coda Costruzioni",
                            )
                        )
                    elif raw_bq and not raw_bq.isdigit():
                        seen_ids.add(n.widget_id)
                        progress_nodes.append(
                            _make_widget_node(
                                n,
                                "in_progress",
                                f"Coda costruzioni: {raw_bq}",
                                sec="Invio oppure Virgola apre Coda Costruzioni",
                            )
                        )
                    continue
                if n.name != "action_icon":
                    continue
                low_p = (n.path or "").lower()
                raw_lbl = " ".join((n.label or "").split()).strip()
                if "/diplomatic_items/" in low_p:
                    diplo_idx += 1
                    lbl = raw_lbl if raw_lbl and raw_lbl != "Offerta diplomatica" else f"Offerta diplomatica {diplo_idx}"
                    diplomatic_nodes.append(
                        _make_widget_node(
                            n,
                            "priorities",
                            lbl,
                            sec="Invio apre, Shift più Invio rifiuta o chiude",
                        )
                    )
                else:
                    alert_idx += 1
                    lbl = raw_lbl if raw_lbl and raw_lbl != "Avviso importante" else f"Avviso importante {alert_idx}"
                    alert_nodes.append(
                        _make_widget_node(
                            n,
                            "priorities",
                            lbl,
                            sec="Invio apre, Shift più Invio scarta, NVDA più D dettagli",
                        )
                    )
        elif c.root_name == "action_items":
            sugg_lbl_count = 0
            for n in c.nodes:
                if n.name == "suggestions_button" and n.interactive:
                    suggestions_button = _make_widget_node(
                        n,
                        "priorities",
                        "Situazione Corrente e Suggerimenti",
                        sec="Invio oppure Tab per aprire la lista completa",
                    )
                    sugg_txt = (n.label or "").strip()
                    if sugg_txt.isdigit():
                        sugg_lbl_count = int(sugg_txt)
                elif n.name == "actions_number_dangerous":
                    txt = (n.label or "").strip()
                    if txt.isdigit():
                        unread_count = int(txt)
                        has_dangerous = True
                elif n.name == "actions_number" and not has_dangerous:
                    txt = (n.label or "").strip()
                    if txt.isdigit():
                        unread_count = int(txt)
            if unread_count == 0 and sugg_lbl_count > 0:
                unread_count = sugg_lbl_count
        elif c.root_name in ("outliner_window", "hud_outliner"):
            for n in c.nodes:
                if n.widget_id in seen_ids:
                    continue
                low_p = (n.path or "").lower()
                low_n = (n.name or "").lower()
                if low_n in DECORATIVE_WIDGET_NAMES:
                    continue
                raw_lbl = " ".join((n.label or "").split()).strip()
                if low_n == "onmap_siege_icon":
                    seen_ids.add(n.widget_id)
                    lbl = f"Assedio sul possedimento: {raw_lbl}" if raw_lbl else "Assedio sul possedimento"
                    progress_nodes.append(_make_widget_node(n, "in_progress", lbl))
                elif low_n == "onmap_raid_icon":
                    seen_ids.add(n.widget_id)
                    lbl = f"Razzia sul possedimento: {raw_lbl}" if raw_lbl else "Razzia sul possedimento"
                    progress_nodes.append(_make_widget_node(n, "in_progress", lbl))
                elif low_n == "domicile_construction_info" or (
                    "/holding_item/" in low_p
                    and n.interactive
                    and (
                        (n.progress_val is not None and n.progress_val > 0)
                        or any(tok in raw_lbl.lower() for tok in ("costru", "miglior", "assedi", "razzia", "%"))
                    )
                ):
                    if not raw_lbl:
                        continue
                    seen_ids.add(n.widget_id)
                    lbl = raw_lbl if any(raw_lbl.lower().startswith(p) for p in ("costru", "assedi", "razzi", "coda")) else f"Costruzione possedimento: {raw_lbl}"
                    progress_nodes.append(_make_widget_node(n, "in_progress", lbl))
        elif c.root_name in ("bottom_bar", "meta_info"):
            for n in c.nodes:
                if not n.interactive or n.widget_id in seen_ids:
                    continue
                low_p = (n.path or "").lower()
                low_n = (n.name or "").lower()
                if low_n in DECORATIVE_WIDGET_NAMES:
                    continue
                is_meta_army_btn = c.root_name == "meta_info" and (
                    "raise_troops" in low_n
                    or "disband" in low_n
                    or any(tok in (n.label or "").lower() for tok in ("raduna", "congeda", "armat", "truppe"))
                )
                is_progress_node = c.root_name == "bottom_bar" and (
                    any(tok in low_p for tok in _PROGRESS_BANNER_PATHS)
                    or low_n in _PROGRESS_BANNER_NAMES
                )
                is_bottom_banner = (
                    c.root_name == "bottom_bar"
                    and not is_progress_node
                    and (
                        any(tok in low_p for tok in _PERSISTENT_BANNER_PATHS)
                        or low_n in _PERSISTENT_BANNER_NAMES
                    )
                )
                if not (is_meta_army_btn or is_progress_node or is_bottom_banner):
                    continue
                seen_ids.add(n.widget_id)
                lbl = _enrich_progress_or_banner_label(low_p, n.name, n.label)
                if is_progress_node:
                    progress_nodes.append(_make_widget_node(n, "in_progress", lbl))
                else:
                    banner_nodes.append(_make_widget_node(n, "alerts_and_banners", lbl))

    sort_by_reading_order(alert_nodes, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(diplomatic_nodes, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(progress_nodes, row_tol_px=ROW_SORT_TOL_STANDARD_PX)
    sort_by_reading_order(banner_nodes, row_tol_px=ROW_SORT_TOL_STANDARD_PX)

    return HudNotificationBuckets(
        alert_nodes=tuple(alert_nodes),
        diplomatic_nodes=tuple(diplomatic_nodes),
        suggestions_button=suggestions_button,
        unread_suggestions_count=unread_count,
        has_dangerous_suggestion=has_dangerous,
        banner_nodes=tuple(banner_nodes),
        progress_items=tuple(progress_nodes),
    )
