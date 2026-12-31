# -*- coding: UTF-8 -*-
"""Dedicated pure-Python classifiers for Phase 6 Activities/Court 2D, Phase 7 Florin 1.21, and Phase 8 DLC/Ruler Designer."""

from __future__ import annotations

from dataclasses import replace
import math
import re

from .dlc_court_accolades_tax_classifier import disambiguate_subpanel_close
from .gameplay_classifier import (
    CANONICAL_ZONE_TITLE_ACTIONS,
    CANONICAL_ZONE_TITLE_FILTERS,
    CANONICAL_ZONE_TITLE_TABS,
    extract_narrative_texts,
    make_zone,
    map_shortcuts,
    node_to_widget,
)
from .models import RawContainer, RawNode, ScreenDialog, ScreenZone, WidgetKind, WidgetNode
from .realm_strategy_classifier import build_partitioned_dialog
from .text_cleaner import clean_jomini_text
from .trade_windows_classifier import (
    classify_trade_route_planner_and_subwindows,
    classify_trade_window_and_subwindows,
)

ACTIVITIES_AND_DLC_SPECIALIZED_ROOTS: frozenset[str] = frozenset(
    {
        "activity_planner",
        "travel_planner_window",
        "travel_route_edit_window",
        "royal_court_window",
        "inventory_view",
        "trade_window",
        "trade_route_planner_window",
        "government_republic_window",
        "window_gdp_guelph_ghibelline",
        "window_pam_christian_church",
        "cardinals_window",
        "domicile_window",
        "government_administration_window",
        "merit_pool_characters_window",
        "task_contract",
        "window_move_domicile",
        "window_manage_tax_slots",
        "window_treasury_budget_change",
        "assembly_window",
        "decision_approval_window",
        "window_situation",
        "great_project",
        "plan_great_project",
        "epidemics_window",
        "ruler_designer",
        "save_ruler_window",
        "load_ruler_window",
        "dynasty_customization_window",
        "dynasty_house_customization_window",
        "title_customization_window",
    }
)


def _route_planner_or_travel(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if (
        ln in ("start_button", "confirm_button", "progress_planning", "change_destination", "edit_route_tutorial_uses_this", "change_intent")
        or any(k in lp for k in ("/travel_route", "/destination", "/danger", "/speed", "/start"))
    ):
        return "main"
    return "options_and_stops"


def _skip_royal_court(w: WidgetNode, lp: str, ln: str) -> bool:
    if "court_scene_image" in lp or "fps" in w.label.lower():
        return True
    if "/court_artifact_slots/" in lp and not w.enabled:
        return True
    if not w.interactive and ln in ("below_base_level", "above_base_level", "new_base_level", "background"):
        return True
    if not (math.isfinite(w.sort_x) and math.isfinite(w.sort_y)):
        return True
    if w.progress_val is not None and not math.isfinite(w.progress_val):
        return True
    return False


def _sanitize_finite_raw_nodes(nodes: tuple[RawNode, ...]) -> tuple[RawNode, ...]:
    out: list[RawNode] = []
    for n in nodes:
        sx = n.sort_x if math.isfinite(n.sort_x) else 0.0
        sy = n.sort_y if math.isfinite(n.sort_y) else 0.0
        pv = n.progress_val if (n.progress_val is not None and math.isfinite(n.progress_val)) else None
        pmin = n.progress_min if math.isfinite(n.progress_min) else 0.0
        pmax = n.progress_max if math.isfinite(n.progress_max) else 0.0
        if sx != n.sort_x or sy != n.sort_y or pv != n.progress_val or pmin != n.progress_min or pmax != n.progress_max:
            out.append(replace(n, sort_x=sx, sort_y=sy, progress_val=pv, progress_min=pmin, progress_max=pmax))
        else:
            out.append(n)
    return tuple(out)


def _refine_r81_institution_nodes(root: str, enriched_nodes: tuple[RawNode, ...]) -> tuple[RawNode, ...]:
    """Refine R8.1 anonymous slot tabs, theme tabs, DPI-scaled 46x46 group buttons, and secondary panel closes."""
    out: list[RawNode] = []
    tab_seq = 0
    grp_seq = 0
    for n in enriched_nodes:
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        cur = clean_jomini_text(n.label)
        cur_low = cur.lower()
        tip = clean_jomini_text(n.static_tooltip)
        new_label = cur

        if root == "domicile_window" and ln == "artifact_slot_type":
            if not cur or cur_low.startswith(("opzione ", "scheda ")):
                tab_seq += 1
                new_label = f"Slot manufatto {tab_seq}"
        elif root == "government_administration_window" and "/open_themes_tab/" in lp and n.interactive:
            if not cur or cur_low.startswith(("opzione ", "scheda ")):
                tab_seq += 1
                new_label = f"Scheda temi amministrativi {tab_seq}"
        elif root == "window_gdp_guelph_ghibelline" and n.interactive and n.width <= 96.0 and n.height <= 96.0:
            # In window_gdp_guelph_ghibelline.gui, faction group 46x46 buttons always carry a tooltip whereas 25x25 pagination arrows do not
            if tip and (cur_low.endswith(("valore precedente", "valore successivo")) or not cur or cur_low.startswith("opzione ")):
                new_label = tip
            elif not tip and n.width <= 44.0 and n.height <= 44.0 and (
                cur_low.endswith(("valore precedente", "valore successivo")) or not cur or cur_low.startswith("opzione ")
            ):
                if cur_low.endswith("valore precedente"):
                    new_label = "Pagina precedente cronologia"
                elif cur_low.endswith("valore successivo"):
                    new_label = "Pagina successiva cronologia"
                else:
                    siblings = [
                        other
                        for other in enriched_nodes
                        if other.interactive
                        and other.width <= 44.0
                        and other.height <= 44.0
                        and abs(other.sort_y - n.sort_y) <= 10.0
                        and not clean_jomini_text(other.static_tooltip)
                    ]
                    if len(siblings) >= 2:
                        ordered = sorted(siblings, key=lambda o: o.sort_x)
                        new_label = "Pagina precedente cronologia" if n.widget_id == ordered[0].widget_id else "Pagina successiva cronologia"
            elif not tip and (not cur or cur_low.startswith("opzione ")):
                grp_seq += 1
                new_label = f"Gruppo fazione {grp_seq}"
        elif root == "royal_court_window":
            if (
                not ln
                and not tip
                and lp.endswith("/royal_court_window/cpdxguiwidget/cpdxguiflowcontainer/cpdxguipushbutton")
                and (not cur or cur_low.startswith("opzione "))
            ):
                new_label = "Modalità Schermata Corte"
            elif ln in ("current_value_bar_below_baseline", "current_value_bar_meeting_baseline") and cur_low.startswith("current value bar"):
                new_label = re.sub(
                    r"^current value bar\s+(?:below|meeting)(?:\s+valore base|\s+baseline)?",
                    "Magnificenza corte attuale",
                    cur,
                    flags=re.IGNORECASE,
                )
            elif ln == "tab_artifact_tutorial_uses_this" and cur.isascii() and cur.isdigit() and int(cur) > 0:
                new_label = f"Manufatti di Corte ({cur} novità)"
        elif ln == "button_close" and n.interactive:
            new_label = disambiguate_subpanel_close(root, n, cur)

        out.append(replace(n, label=new_label) if new_label != n.label else n)
    return tuple(out)


def _route_royal_court(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or ln in (
        "tab_throne_tutorial_uses_this",
        "tab_artifact_tutorial_uses_this",
        "tab_grandeur_tutorial_uses_this",
        "tab_visuals",
    ):
        return "tabs"
    if "/court_event_window/" in lp:
        return "court_event"
    if "/court_amenity" in lp or "/court_grandeur" in lp or "/grandeur" in lp or "amenity" in ln:
        return "amenities_and_grandeur"
    if "/inspiration" in lp or "inspiration" in ln:
        return "inspirations"
    if "/artifacts_list/" in lp or "/artifact_claims_list/" in lp or "/court_artifact_slots/" in lp or "/artifact" in lp:
        return "artifacts_and_claims"
    return "main"


def _route_inventory(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if ln == "equipped_artifact_button" or any(k in lp for k in ("/artifact_slot_tabs/", "/equipped_inventory_artifacts_top_bar/")):
        return "equipped_slots"
    return "artifacts_list"


def _route_florin_institution(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or ln in (
        "christian_church_button_tab_1",
        "christian_church_button_tab_2",
        "christian_church_button_tab_schism",
        "republic_overview_tab_tutorial_uses_this",
        "republic_families_tab_tutorial_uses_this",
        "republic_assembly_tab_tutorial_uses_this",
    ):
        return "tabs"
    if any(
        k in lp
        for k in (
            "/catalyst_entries/",
            "/history_entries/",
            "/republic_tier_law_levels/",
            "/characters_grid/",
            "/named_effect_sets/",
            "/cardinal",
            "/college_of_cardinals/",
        )
    ):
        return "participants_and_catalysts"
    return "main"


_RE_DOMICILE_ANON_HEADER_LABEL = re.compile(
    r"/domicile_window(?:/cpdxguiwidget){2,4}/cpdxguitextbox$"
)


def _is_domicile_window_control(lp: str, width: float, height: float) -> bool:
    if not lp.endswith("/domicile_window/cpdxguiwidget/cpdxguiwidget/cpdxguihboxlayout/cpdxguipushbutton"):
        return False
    ratio = float(width) / max(float(height), 1.0)
    return 0.8 <= ratio <= 1.25


def _refine_domicile_nodes(enriched_nodes: tuple[RawNode, ...]) -> tuple[RawNode, ...]:
    """Scale-independent cleanup for domicile_window duplicate wrappers, header hitboxes, empty slots and window controls."""
    slot_children: list[RawNode] = [
        m
        for m in enriched_nodes
        if (m.name or "").lower() == "building_slot_empty" or (m.name or "").lower().startswith("building_banner")
    ]

    win_ctrl_ids: list[int] = [
        n.widget_id
        for n in sorted(
            (
                nd
                for nd in enriched_nodes
                if nd.interactive and _is_domicile_window_control((nd.path or "").lower(), nd.width, nd.height)
            ),
            key=lambda nd: nd.sort_x,
        )
    ]
    win_ctrl_pos = {wid: idx for idx, wid in enumerate(win_ctrl_ids)}
    win_ctrl_count = len(win_ctrl_ids)

    parents = [nd for nd in enriched_nodes if (nd.name or "").lower() == "domicile_building_item"]
    parents_with_child: set[int] = set()
    for m in slot_children:
        mpt = m.client_point
        best_parent_id: int | None = None
        best_dist_sq: float | None = None
        path_fallback_ids: list[int] = []
        for p in parents:
            if p.widget_id == m.widget_id:
                continue
            pt = p.client_point
            pw = float(p.width)
            ph = float(p.height)
            if pt is not None and mpt is not None and pw > 0.0 and ph > 0.0:
                dx = abs(mpt.x - pt.x)
                dy = abs(mpt.y - pt.y)
                if dx <= pw * 0.5 and dy <= ph * 0.5:
                    norm_d2 = (dx / (pw * 0.5)) ** 2 + (dy / (ph * 0.5)) ** 2
                    if best_dist_sq is None or norm_d2 < best_dist_sq:
                        best_dist_sq = norm_d2
                        best_parent_id = p.widget_id
                continue
            plp = (p.path or "").lower()
            mlp = (m.path or "").lower()
            seg = plp.rsplit("/", 1)[-1] if plp else ""
            if plp and "[" in seg and "]" in seg and mlp.startswith(f"{plp}/"):
                path_fallback_ids.append(p.widget_id)
        if best_parent_id is not None:
            parents_with_child.add(best_parent_id)
        elif len(path_fallback_ids) == 1:
            parents_with_child.add(path_fallback_ids[0])

    def _has_slot_child(parent_node: RawNode) -> bool:
        return parent_node.widget_id in parents_with_child

    out: list[RawNode] = []
    dom_item_seq = 0
    empty_seq = 0
    locked_seq = 0
    seen_header_labels: set[str] = set()
    for n in enriched_nodes:
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        cur = clean_jomini_text(n.label)
        cur_low = cur.lower()
        tip = clean_jomini_text(n.static_tooltip)
        sc_hint = (n.shortcut_hint or "").strip()
        ratio = float(n.width) / max(float(n.height), 1.0)

        # Skip redundant graphic wrapper domicile_building_item when its slot child is visible
        if ln == "domicile_building_item":
            if _has_slot_child(n):
                continue
            if not cur or cur_low.startswith("opzione "):
                dom_item_seq += 1
                out.append(replace(n, label=f"Slot edificio domicilio {dom_item_seq}"))
                continue

        # Distinguish available vs locked empty domicile building slots
        if ln == "building_slot_empty" and (
            not cur or cur_low.startswith("opzione ") or cur_low == "slot edificio domicilio vuoto"
        ):
            if n.enabled:
                empty_seq += 1
                out.append(replace(n, label=f"Slot edificio vuoto {empty_seq} (disponibile)"))
            else:
                locked_seq += 1
                out.append(replace(n, label=f"Slot edificio bloccato {locked_seq}"))
            continue

        # Skip hover-only header animation hitboxes (scale-independent aspect ratio >= 4.0)
        if (
            n.interactive
            and lp.endswith("/domicile_window/cpdxguiwidget/cpdxguiwidget/cpdxguipushbutton")
            and not ln
            and (not cur or cur_low.startswith("opzione "))
            and not sc_hint
            and not tip
            and ratio >= 4.0
        ):
            continue

        # Deduplicate identical non-interactive header labels across different anonymous wrapper depths
        if not n.interactive and cur and _RE_DOMICILE_ANON_HEADER_LABEL.search(lp):
            if cur_low in seen_header_labels:
                continue
            seen_header_labels.add(cur_low)

        # Label the 3 square top-right window controls (hide UI, go to location, close)
        if n.widget_id in win_ctrl_pos and (not cur or cur_low.startswith("opzione ")):
            idx = win_ctrl_pos[n.widget_id]
            if sc_hint.lower() in ("esc", "escape") or (win_ctrl_count == 3 and idx == 2):
                new_lbl = "Chiudi"
            elif tip:
                new_lbl = tip
            elif idx == 0:
                new_lbl = "Nascondi o mostra interfaccia domicilio"
            elif idx == 1:
                new_lbl = "Centra visuale sul domicilio"
            else:
                new_lbl = "Azione domicilio"
            out.append(replace(n, label=new_lbl))
            continue

        out.append(n)
    return tuple(out)


def _route_domicile(w: WidgetNode, lp: str, ln: str) -> str:
    if w.interactive and _is_domicile_window_control(lp, w.width, w.height):
        return "window_actions"
    if (
        w.kind == WidgetKind.TAB
        or ln == "button_tab_vertical_bookmark"
        or "/bookmarks" in lp
        or (
            "/cpdxguiflowcontainer/" in lp
            and w.label in ("Panoramica", "Patroni", "Seguaci", "Discepoli", "Debitori", "Manufatti", "Scheda Domicilio")
        )
    ):
        return "tabs"
    if any(
        k in lp
        for k in (
            "/follower",
            "/debtors_list/",
            "/disciples_list/",
            "/patrons_list/",
            "/equippable_artifacts_list/",
            "/bookmark_artifacts/",
            "/bookmark_followers/",
        )
    ):
        return "followers_and_patrons"
    if ln in ("construct_button", "upgrade_button", "internal_slot_in_queue") or any(
        k in lp for k in ("/construction", "/internal_slot_in_queue")
    ):
        return "construction"
    return "main"


def _route_administration(w: WidgetNode, lp: str, ln: str) -> str:
    if (
        w.kind == WidgetKind.TAB
        or "/open_themes_tab/" in lp
        or ln in ("open_families_tab", "open_family_tab", "open_themes_tab")
    ):
        return "tabs"
    if ln in (
        "admin_panel_character_item_child_exam",
        "admin_panel_character_item_exams",
        "admin_panel_character_item_merit_rank",
    ) or any(k in lp for k in ("/merit_rank", "/exam")):
        return "exams_and_merit"
    if any(
        k in lp
        for k in (
            "/powerful_families/",
            "/families_in_group/",
            "/house_list/",
            "/your_family/",
            "/characters_grid/",
        )
    ):
        return "families_and_vassals"
    return "main"


def _route_task_contract(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB or ln in ("success_tab", "failure_tab"):
        return "tabs"
    if any(k in lp for k in ("/reward", "/outcome", "/success", "/failure")):
        return "outcomes"
    return "main"


def _route_move_domicile(w: WidgetNode, lp: str, ln: str) -> str:
    if any(k in lp for k in ("/travel", "/option", "/danger", "/speed")):
        return "options"
    return "main"


def _route_tax_slots(w: WidgetNode, lp: str, ln: str) -> str:
    if any(k in lp for k in ("/taxpayer_box/", "/vassal", "/assigned_vassals")):
        return "taxpayers"
    return "main"


def _route_treasury_budget(w: WidgetNode, lp: str, ln: str) -> str:
    if ln in ("confirm_button", "reset_button", "apply_button", "cancel_button") or any(
        k in lp for k in ("/confirm", "/reset")
    ):
        return "confirm"
    return "main"


def _route_assembly(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if any(k in lp for k in ("/characters_grid/", "/faction", "/voter", "/member")):
        return "participants"
    return "main"


def _route_decision_approval(w: WidgetNode, lp: str, ln: str) -> str:
    if any(k in lp for k in ("/voter", "/character", "/characters_grid/", "/reason")):
        return "voters"
    return "main"


def _route_situation(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if any(
        k in lp
        for k in ("/catalyst", "/phase", "/participant", "/characters_grid/", "/involved", "/history_entries/")
    ):
        return "participants_and_catalysts"
    return "main"


def _route_great_project(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if any(k in lp for k in ("/contribution", "/contributor", "/requirement", "/phase", "/characters_grid/")):
        return "contributions"
    return "main"


def _route_epidemics(w: WidgetNode, lp: str, ln: str) -> str:
    if w.kind == WidgetKind.TAB:
        return "tabs"
    if any(k in lp for k in ("/measure", "/isolation", "/treatment", "/decision")):
        return "measures"
    return "main"


def _route_merit_pool(w: WidgetNode, lp: str, ln: str) -> str:
    return "main"


def _extract_ruler_designer_points_summary(raw_nodes: tuple[RawNode, ...]) -> str:
    cur_val = ""
    max_val = ""
    avail_parts: list[str] = []
    for n in raw_nodes:
        lp = (n.path or "").lower()
        if "/points/" in lp and n.name == "current" and not cur_val:
            cur_val = clean_jomini_text(n.label)
        elif "/points/" in lp and not n.name and not max_val:
            txt = clean_jomini_text(n.label)
            m = re.search(r"(\d+)\s*$", txt)
            if m and ("limite" in txt.lower() or "achievement" in txt.lower() or "limit" in txt.lower()):
                max_val = m.group(1)
        elif "/achievements_availability_box/" in lp and not n.interactive:
            txt = clean_jomini_text(n.label)
            if txt and txt not in avail_parts and not txt.lower().startswith("gli achievements sono"):
                avail_parts.append(txt)
    if not cur_val:
        return ""
    limit_str = max_val or "400"
    avail_txt = ""
    for p in avail_parts:
        low = p.lower()
        if low in ("risultati:", "achievements:"):
            continue
        avail_txt = p
        break
    if avail_txt:
        return f"Punti personalizzazione: {cur_val}/{limit_str} (Risultati: {avail_txt})"
    return f"Punti personalizzazione: {cur_val}/{limit_str}"


def _build_coat_of_arms_editor_dialog(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    identity_items: list[WidgetNode] = []
    tools_items: list[WidgetNode] = []
    gallery_items: list[WidgetNode] = []
    confirm_items: list[WidgetNode] = []
    seen_texts: set[str] = set()

    root = container.root_name
    coa_desc = ""
    for rn in raw_nodes:
        rlp = (rn.path or "").lower()
        if "/coa_designer_previews/" not in rlp:
            continue
        tip = clean_jomini_text(rn.static_tooltip)
        if not tip:
            continue
        pos = tip.lower().find("stemma:")
        if pos >= 0:
            coa_desc = tip[pos:].strip()
            break
    if coa_desc:
        identity_items.append(
            WidgetNode(
                widget_id=container.container_id ^ 0xC0A1,
                name="coa_preview_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=coa_desc,
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="coa_identity_and_actions",
            )
        )

    has_title_coa = root == "title_customization_window" or any(
        "/title_detail_input/" in (n.path or "").lower() or (n.name or "").lower() == "title_finish_button"
        for n in enriched_nodes
    )
    has_house_coa = root == "dynasty_house_customization_window"
    for n in enriched_nodes:
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        if not n.interactive:
            if not include_labels:
                continue
            txt = clean_jomini_text(n.label)
            if not txt or txt in seen_texts:
                continue
            if txt == "Stemma" and any(
                frag in lp
                for frag in (
                    "/emblem_textures_scrollbox/",
                    "/emblem_instances/",
                    "/emblem_instances_scrollbox/",
                    "/patterns_scrollbox/",
                    "/emblem_layouts_scrollbox/",
                )
            ):
                continue
            seen_texts.add(txt)
            if any(frag in lp for frag in ("/dynasty_detail_input/", "/title_detail_input/", "/details_input/")):
                identity_items.append(node_to_widget(n, "coa_identity_and_actions", txt))
            elif any(frag in lp for frag in ("/detail_emblem_list/", "/detail_edit_scrollbars/")):
                gallery_items.append(node_to_widget(n, "coa_gallery", txt))
            else:
                tools_items.append(node_to_widget(n, "coa_tabs_and_tools", txt))
            continue

        if (
            ln in ("save_button", "load_button", "finish_button", "dynasty_finish_button", "title_finish_button", "start_button")
            or "/finish_buttons/" in lp
        ):
            confirm_items.append(node_to_widget(n, "confirm_and_save"))
        elif (
            any(
                frag in lp
                for frag in (
                    "/emblem_textures_scrollbox/",
                    "/patterns_scrollbox/",
                    "/emblem_layouts_scrollbox/",
                    "/color_selections/",
                    "/emblem_instances/",
                    "/emblem_instances_scrollbox/",
                    "/detail_emblem_list/",
                    "/detail_edit_scrollbars/",
                )
            )
            or ln == "emblem_texture_categories"
            or "/emblem_texture_categories/" in lp
            or "/emblem_selection/" in lp
        ):
            gallery_items.append(node_to_widget(n, "coa_gallery"))
        elif (
            any(
                frag in lp
                for frag in (
                    "/dynasty_detail_input/",
                    "/title_detail_input/",
                    "/details_input/",
                    "/coa_designer_top_left_buttons/",
                    "/start_panel/",
                )
            )
            or ln
            in (
                "undo_edit",
                "redo_edit",
                "dice_icon",
                "definite_form",
                "button_custom_mode",
                "button_adjusted_mode",
                "randomize",
                "copy",
                "paste",
                "reset_to_original",
                "reset_to_historical",
                "save_to_disk",
            )
        ):
            identity_items.append(node_to_widget(n, "coa_identity_and_actions"))
        else:
            tools_items.append(node_to_widget(n, "coa_tabs_and_tools"))

    zones: list[ScreenZone] = []
    if identity_items:
        if has_title_coa:
            id_title = "Identità Titolo e Colori"
        elif has_house_coa:
            id_title = "Identità Casata e Azioni Rapide"
        else:
            id_title = "Identità Dinastica e Azioni Rapide"
        zones.append(make_zone("coa_identity_and_actions", id_title, identity_items))
    if tools_items:
        zones.append(make_zone("coa_tabs_and_tools", "Schede e Strumenti Stemma", tools_items))
    if gallery_items:
        zones.append(make_zone("coa_gallery", "Galleria Modelli, Emblemi e Colori", gallery_items))
    if confirm_items:
        zones.append(make_zone("confirm_and_save", "Conferma e Salvataggio", confirm_items))
    if not zones:
        zones.append(make_zone("coa_identity_and_actions", "Identità Dinastica e Azioni Rapide", []))

    if root == "dynasty_customization_window":
        dlg_title = "Personalizza Dinastia e Stemma"
    elif root == "dynasty_house_customization_window":
        dlg_title = "Personalizza Casata e Stemma"
    elif root == "title_customization_window":
        dlg_title = "Personalizza Titolo e Stemma"
    else:
        dlg_title = "Editor Stemma Titolo" if has_title_coa else "Editor Stemma Dinastia"

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key=root or "ruler_designer",
        title=dlg_title,
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=f"Editor Stemma. {coa_desc}" if coa_desc else f"Editor Stemma, {len(gallery_items)} elementi in galleria",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _build_appearance_customizer_dialog(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    cat_items: list[WidgetNode] = []
    slider_items: list[WidgetNode] = []
    confirm_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    seen_texts: set[str] = set()

    for n in enriched_nodes:
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        if not n.interactive:
            if not include_labels:
                continue
            txt = clean_jomini_text(n.label)
            if not txt or txt in seen_texts:
                continue
            seen_texts.add(txt)
            if "/gene_sliders/" in lp or "/ethnicity_panel/" in lp or "/gene_editor/" in lp:
                slider_items.append(node_to_widget(n, "appearance_sliders", txt))
            else:
                cat_items.append(node_to_widget(n, "appearance_categories", txt))
            continue

        lbl_low = clean_jomini_text(n.label).lower()
        if ln == "button_close":
            action_items.append(node_to_widget(n, "window_actions", "Chiudi personalizzazione aspetto"))
        elif (
            ln in ("save_button", "load_button", "finish_button")
            or lbl_low in ("conferma", "fine", "salva", "carica", "indietro")
        ):
            confirm_items.append(node_to_widget(n, "confirm_and_save"))
        elif (
            n.kind == WidgetKind.SLIDER
            or ln in ("scrollbar_morph_gene", "scrollbar_weight")
            or "/gene_sliders/" in lp
            or "/ethnicity_panel/" in lp
            or "/gene_editor/" in lp
            or "/vbox_color_picker/" in lp
        ):
            slider_items.append(node_to_widget(n, "appearance_sliders"))
        else:
            cat_items.append(node_to_widget(n, "appearance_categories"))

    zones: list[ScreenZone] = []
    if cat_items:
        zones.append(make_zone("appearance_categories", "Categorie Aspetto, Sesso e Illuminazione", cat_items))
    if slider_items:
        zones.append(make_zone("appearance_sliders", "Parametri Morfologici ed Etnie", slider_items))
    if confirm_items:
        zones.append(make_zone("confirm_and_save", "Salva, Carica e Conferma", confirm_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))
    if not zones:
        zones.append(make_zone("appearance_categories", "Categorie Aspetto, Sesso e Illuminazione", []))

    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="ruler_designer",
        title="Personalizza Aspetto e DNA",
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=f"Personalizza Aspetto e DNA, {len(slider_items)} parametri",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _build_save_ruler_dialog(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    form_items: list[WidgetNode] = []
    confirm_items: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    for n in enriched_nodes:
        ln = (n.name or "").lower()
        lbl_low = clean_jomini_text(n.label).lower()
        if not n.interactive:
            if include_labels and clean_jomini_text(n.label):
                form_items.append(node_to_widget(n, "save_form"))
            continue
        if ln == "button_close":
            action_items.append(node_to_widget(n, "window_actions", "Chiudi finestra salvataggio"))
        elif ln in ("save_button", "confirm_button") or lbl_low in ("salva", "conferma", "annulla", "indietro"):
            confirm_items.append(node_to_widget(n, "confirm_and_save"))
        else:
            form_items.append(node_to_widget(n, "save_form"))
    zones: list[ScreenZone] = []
    if form_items:
        zones.append(make_zone("save_form", "Nome Salvataggio Sovrano", form_items))
    if confirm_items:
        zones.append(make_zone("confirm_and_save", "Conferma e Azioni", confirm_items))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))
    if not zones:
        zones.append(make_zone("save_form", "Nome Salvataggio Sovrano", []))
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="save_ruler_window",
        title="Salva Sovrano Personalizzato",
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text="Salva Sovrano Personalizzato",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _build_load_ruler_dialog(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    saved_items: list[WidgetNode] = []
    detail_items: list[WidgetNode] = []
    load_actions: list[WidgetNode] = []
    action_items: list[WidgetNode] = []
    for n in enriched_nodes:
        if n.is_dropdown_option:
            continue
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        lbl_clean = clean_jomini_text(n.label)
        lbl_low = lbl_clean.lower()
        if not n.interactive:
            txt = lbl_clean
            if txt and ("/character_info/" in lp or include_labels):
                detail_items.append(node_to_widget(n, "ruler_details", txt))
            continue
        # Ignore full-screen transparent backdrop button_normal (RulerDesignerLoadWindow.Cancel)
        if not ln and not lbl_low and "/cpdxguiscrollarea/" not in lp:
            continue
        if ln == "button_close":
            action_items.append(node_to_widget(n, "window_actions", "Chiudi carica sovrano"))
        elif (
            ln in ("load_button", "delete_button", "load_options_dropdown")
            or n.kind == WidgetKind.DROPDOWN
            or lbl_low in ("carica", "elimina", "indietro", "annulla")
        ):
            load_actions.append(node_to_widget(n, "load_actions"))
        else:
            item_lbl = re.sub(r",\s*/\s*,\s*(\d+)\s*,\s*", r" su \1 ", lbl_clean)
            item_lbl = re.sub(r",\s*/\s*,\s*", " su ", item_lbl)
            item_lbl = re.sub(r"\s{2,}", " ", item_lbl).strip(" ,")
            saved_items.append(node_to_widget(n, "saved_rulers", item_lbl or None))
    zones: list[ScreenZone] = []
    if saved_items:
        zones.append(make_zone("saved_rulers", "Sovrani Salvati", saved_items))
    if detail_items:
        zones.append(make_zone("ruler_details", "Dettagli Sovrano Selezionato", detail_items))
    if load_actions:
        zones.append(make_zone("load_actions", "Caricamento ed Eliminazione", load_actions))
    if action_items:
        zones.append(make_zone("window_actions", "Azioni Finestra", action_items))
    if not zones:
        zones.append(make_zone("saved_rulers", "Sovrani Salvati", []))
    count_txt = (
        "nessun salvataggio"
        if not saved_items
        else ("1 salvataggio" if len(saved_items) == 1 else f"{len(saved_items)} salvataggi")
    )
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="load_ruler_window",
        title="Carica Sovrano Personalizzato",
        is_modal=True,
        zones=tuple(zones),
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=f"Carica Sovrano Personalizzato, {count_txt}",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _route_ruler_designer_zone(w: RawNode | WidgetNode, has_trait_panel: bool) -> str:
    lp = (w.path or "").lower()
    ln = (w.name or "").lower()
    lbl_low = clean_jomini_text(w.label).lower()
    if "/faith_selection/" in lp:
        return "faith_selection"
    if "/culture_selection/" in lp:
        return "culture_selection"
    if "/trait_selection_panel/" in lp:
        return "trait_selection"
    if ln in ("button_close", "button_minimize"):
        return "window_actions"
    if (
        ln in ("save_button", "load_button", "finish_button", "dynasty_finish_button", "title_finish_button", "start_button")
        or "/finish_buttons/" in lp
        or (
            w.interactive
            and w.kind == WidgetKind.BUTTON
            and lbl_low in ("conferma", "salva", "carica", "indietro", "fine", "avvia", "termina")
        )
    ):
        return "confirm_and_save"
    if (
        ln in ("scrollbar_age", "scrollbar_weight", "scrollbar_morph_gene", "edit_appearance", "customize_portrait")
        or lbl_low == "randomizza aspetto"
        or any(k in lp for k in ("/middle_portrait/", "/gene_sliders/", "/ethnicity_panel/", "/coat_of_arms_page/", "/gene_editor/"))
    ):
        return "appearance_and_dna"
    if (
        ln in ("increase_skill", "decrease_skill", "add_trait_button", "remove_icon")
        or any(
            k in lp
            for k in (
                "/skill_buttons/",
                "/education_trait/",
                "/personality_traits/",
                "/other_traits/",
                "/current_traits",
                "/traits/",
                "/personality_trait_selection_list/",
                "/other_trait_selection_list/",
                "/education_trait_selection_list/",
            )
        )
    ):
        if has_trait_panel and any(k in lp for k in ("_trait_selection_list/",)):
            return "trait_selection"
        return "skills_and_traits"
    if w.kind == WidgetKind.DROPDOWN or (
        w.kind == WidgetKind.EDIT and not ("/main_designer/" in lp and "/name/" in lp)
    ):
        return "search_and_filters"
    return "main"


def _build_ruler_designer_main_dialog(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    has_trait_panel = any(
        n.interactive and "/trait_selection_panel/" in (n.path or "").lower()
        for n in enriched_nodes
    )
    points_summary = _extract_ruler_designer_points_summary(raw_nodes)

    zones_map: dict[str, list[WidgetNode]] = {
        "faith_selection": [],
        "culture_selection": [],
        "trait_selection": [],
        "main": [],
        "skills_and_traits": [],
        "appearance_and_dna": [],
        "confirm_and_save": [],
        "search_and_filters": [],
        "window_actions": [],
    }
    noise_low = {
        "ritardo",
        "branco ritardo",
        "customizzazione punti",
        "limite per gli achievements: 400",
        "sesso",
        "orientamento sessuale",
    }
    raw_summary_parts: list[str] = []
    seen_summary: set[str] = set()
    age_val = ""
    faith_vals: list[str] = []
    cult_vals: list[str] = []

    for n in enriched_nodes:
        lp = (n.path or "").lower()
        ln = (n.name or "").lower()
        txt = clean_jomini_text(n.label)
        tlow = txt.lower()
        if not n.interactive:
            if txt and ln not in ("header_text",) and not txt.isdigit():
                if points_summary:
                    if "/physical/age/" in lp and not age_val and tlow not in ("età", "eta") and tlow not in noise_low:
                        age_val = txt
                else:
                    if txt not in seen_summary:
                        seen_summary.add(txt)
                        raw_summary_parts.append(txt)
            if include_labels and txt and tlow not in noise_low:
                if points_summary and (ln in ("points_bar", "points_bar_over_limit") or tlow.startswith("punti personalizzazione:")):
                    continue
                zkey = _route_ruler_designer_zone(n, has_trait_panel)
                zones_map[zkey].append(node_to_widget(n, zkey, txt))
            continue

        zkey = _route_ruler_designer_zone(n, has_trait_panel)
        zones_map[zkey].append(node_to_widget(n, zkey))
        if n.name == "scrollbar_age" and "età del sovrano:" in tlow and not age_val:
            age_val = txt.split(":", 1)[1].strip()
        elif n.name == "reset" and "/culture_and_faith/" in lp and "attuale:" in tlow:
            faith_vals.append(txt.split("attuale:", 1)[1].rstrip(") ").strip())
        elif "/culture_and_faith/" in lp and tlow.startswith("cambia cultura (attuale:"):
            cult_vals.append(txt.split("attuale:", 1)[1].rstrip(") ").strip())

    if points_summary:
        sum_parts = [points_summary]
        if age_val:
            sum_parts.append(f"Età: {age_val}")
        if faith_vals:
            sum_parts.append(f"Fede: {faith_vals[0]}")
        if cult_vals:
            sum_parts.append(f"Cultura: {cult_vals[0]}")
        card_lbl = ", ".join(sum_parts)
    else:
        card_lbl = ", ".join(raw_summary_parts[:10])

    if card_lbl:
        zones_map["main"].insert(
            0,
            WidgetNode(
                widget_id=container.container_id ^ 0x5010,
                name="ruler_designer_summary_card",
                class_name="SummaryLabel",
                kind=WidgetKind.LABEL,
                label=card_lbl,
                enabled=True,
                visible=True,
                interactive=False,
                zone_key="main",
            ),
        )

    ordered_specs: tuple[tuple[str, str], ...] = (
        ("faith_selection", "Selezione Fede e Rito"),
        ("culture_selection", "Selezione Cultura"),
        ("trait_selection", "Selezione Tratti"),
        ("main", "Identità, Cultura e Fede"),
        ("skills_and_traits", "Abilità e Tratti"),
        ("appearance_and_dna", "Aspetto e DNA"),
        ("confirm_and_save", "Conferma e Salvataggio"),
        ("search_and_filters", "Ricerca e Filtri"),
        ("window_actions", "Azioni Finestra"),
    )
    zones = tuple(make_zone(zk, zt, zones_map[zk]) for zk, zt in ordered_specs if zones_map[zk])
    return ScreenDialog(
        dialog_id=container.container_id,
        screen_key="ruler_designer",
        title="Creatore di Sovrani",
        is_modal=True,
        zones=zones,
        narrative_texts=extract_narrative_texts(raw_nodes),
        raw_root_name=container.root_name,
        summary_text=card_lbl or "Creatore di Sovrani",
        active_shortcuts=map_shortcuts(container.active_shortcuts),
    )


def _classify_merit_pool_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    return build_partitioned_dialog(
        container,
        raw_nodes,
        enriched_nodes,
        include_labels,
        zone_specs=(
            ("main", "Candidati e Graduatoria Merito"),
            ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
            ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
        ),
        classifier_fn=_route_merit_pool,
        summary_card_name="merit_pool_summary_card",
        summary_zone_key="main",
        is_modal=True,
    )


def _classify_government_admin_single(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    refined = _refine_r81_institution_nodes("government_administration_window", enriched_nodes)
    return build_partitioned_dialog(
        container,
        raw_nodes,
        refined,
        include_labels,
        zone_specs=(
            ("main", "Temi, Investimenti e Azioni"),
            ("exams_and_merit", "Esami, Gradi e Merito"),
            ("families_and_vassals", "Famiglie Potenti e Vassalli"),
            ("tabs", "Schede Amministrazione"),
            ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
            ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
        ),
        classifier_fn=_route_administration,
        summary_card_name="admin_summary_card",
        summary_zone_key="main",
    )


def classify_government_administration_and_subwindows(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> list[tuple[int, ScreenDialog]]:
    """Classify government_administration_window and extract nested merit_pool_characters_window when open."""
    has_merit = any("/merit_pool_characters_window/" in (n.path or "").lower() for n in raw_nodes) or any(
        "/merit_pool_characters_window/" in (n.path or "").lower() for n in enriched_nodes
    )
    if not has_merit:
        dlg = _classify_government_admin_single(container, raw_nodes, enriched_nodes, include_labels)
        return [(5, dlg)]

    merit_raw = tuple(n for n in raw_nodes if "/merit_pool_characters_window/" in (n.path or "").lower())
    main_raw = tuple(n for n in raw_nodes if "/merit_pool_characters_window/" not in (n.path or "").lower())
    merit_enr = tuple(n for n in enriched_nodes if "/merit_pool_characters_window/" in (n.path or "").lower())
    main_enr = tuple(n for n in enriched_nodes if "/merit_pool_characters_window/" not in (n.path or "").lower())

    out: list[tuple[int, ScreenDialog]] = []
    if merit_enr or merit_raw:
        merit_c = replace(
            container,
            container_id=container.container_id ^ 0x3301,
            root_name="merit_pool_characters_window",
            nodes=merit_raw,
            is_native_modal=True,
        )
        merit_dlg = _classify_merit_pool_window(merit_c, merit_raw, merit_enr, include_labels)
        if merit_dlg.all_items or merit_dlg.narrative_texts:
            out.append((-2, merit_dlg))
    if main_enr or main_raw:
        parent_dlg = _classify_government_admin_single(
            replace(container, nodes=main_raw),
            main_raw,
            main_enr,
            include_labels,
        )
        if parent_dlg.all_items or parent_dlg.narrative_texts:
            out.append((5, parent_dlg))
    return out


def classify_activities_or_dlc_window(
    container: RawContainer,
    raw_nodes: tuple[RawNode, ...],
    enriched_nodes: tuple[RawNode, ...],
    include_labels: bool,
) -> ScreenDialog:
    """Classify Phase 6 Activities/Court, Phase 7 Florin 1.21, and Phase 8 DLC/Ruler Designer windows."""
    root = container.root_name
    if root in ("activity_planner", "travel_planner_window", "travel_route_edit_window"):
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Sintesi e Avvio"),
                ("options_and_stops", "Opzioni, Tappe e Invitati"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_planner_or_travel,
            summary_card_name="planner_summary_card",
            summary_zone_key="main",
        )
    if root == "royal_court_window":
        safe_raw = _refine_r81_institution_nodes(
            root,
            _sanitize_finite_raw_nodes(tuple(n for n in raw_nodes if math.isfinite(n.sort_x) and math.isfinite(n.sort_y))),
        )
        safe_enr = _refine_r81_institution_nodes(root, enriched_nodes)
        return build_partitioned_dialog(
            container,
            safe_raw,
            safe_enr,
            include_labels,
            zone_specs=(
                ("court_event", "Evento di Corte Attivo"),
                ("main", "Sala del Trono e Azioni Corte"),
                ("amenities_and_grandeur", "Comodità e Grandiosità di Corte"),
                ("inspirations", "Ispirazioni e Artigiani"),
                ("artifacts_and_claims", "Manufatti e Rivendicazioni"),
                ("tabs", "Camere e Schede Corte"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_royal_court,
            summary_card_name="royal_court_summary_card",
            summary_zone_key="main",
            skip_node_fn=_skip_royal_court,
        )
    if root == "inventory_view":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("equipped_slots", "Slot Equipaggiamento"),
                ("artifacts_list", "Manufatti e Rivendicazioni"),
                ("tabs", "Schede Inventario"),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_inventory,
            summary_card_name="inventory_summary_card",
            summary_zone_key="equipped_slots",
        )
    if root == "trade_window":
        res = classify_trade_window_and_subwindows(container, raw_nodes, enriched_nodes, include_labels)
        if res:
            return res[0][1]
    if root == "trade_route_planner_window":
        res = classify_trade_route_planner_and_subwindows(container, raw_nodes, enriched_nodes, include_labels)
        if res:
            return res[0][1]
    if root in (
        "government_republic_window",
        "window_gdp_guelph_ghibelline",
        "window_pam_christian_church",
        "cardinals_window",
    ):
        refined = _refine_r81_institution_nodes(root, enriched_nodes)
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Stato, Fasi e Azioni Istituzionali"),
                ("participants_and_catalysts", "Partecipanti, Famiglie o Catalizzatori"),
                ("tabs", CANONICAL_ZONE_TITLE_TABS),
                ("search_and_filters", CANONICAL_ZONE_TITLE_FILTERS),
                ("window_actions", CANONICAL_ZONE_TITLE_ACTIONS),
            ),
            classifier_fn=_route_florin_institution,
            summary_card_name="institution_summary_card",
            summary_zone_key="main",
        )
    if root == "domicile_window":
        refined = _refine_domicile_nodes(_refine_r81_institution_nodes(root, enriched_nodes))
        return build_partitioned_dialog(
            container,
            raw_nodes,
            refined,
            include_labels,
            zone_specs=(
                ("main", "Edifici e Slot Domicilio"),
                ("construction", "Costruzione e Potenziamento"),
                ("followers_and_patrons", "Seguaci, Patroni e Gestione"),
                ("tabs", "Schede Domicilio"),
                ("search_and_filters", "Ricerca e Filtri"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_domicile,
            summary_card_name="domicile_summary_card",
            summary_zone_key="main",
        )
    if root == "government_administration_window":
        return _classify_government_admin_single(container, raw_nodes, enriched_nodes, include_labels)
    if root == "merit_pool_characters_window":
        return _classify_merit_pool_window(container, raw_nodes, enriched_nodes, include_labels)
    if root == "task_contract":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Dettagli e Accettazione Contratto"),
                ("outcomes", "Esiti e Ricompense"),
                ("tabs", "Schede Contratto"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_task_contract,
            summary_card_name="contract_summary_card",
            summary_zone_key="main",
        )
    if root == "window_move_domicile":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Trasferimento Domicilio e Conferma"),
                ("options", "Opzioni di Viaggio"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_move_domicile,
            summary_card_name="move_domicile_summary_card",
            summary_zone_key="main",
        )
    if root == "window_manage_tax_slots":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Esattori e Decreti Fiscali"),
                ("taxpayers", "Vassalli e Contribuenti"),
                ("search_and_filters", "Ricerca e Filtri"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_tax_slots,
            summary_card_name="tax_slots_summary_card",
            summary_zone_key="main",
        )
    if root == "window_treasury_budget_change":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Voci di Bilancio e Tesoreria"),
                ("confirm", "Conferma e Ripristina"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_treasury_budget,
            summary_card_name="treasury_summary_card",
            summary_zone_key="main",
        )
    if root == "assembly_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Assemblea e Votazioni"),
                ("participants", "Fazioni e Membri"),
                ("tabs", "Schede Assemblea"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_assembly,
            summary_card_name="assembly_summary_card",
            summary_zone_key="main",
        )
    if root == "decision_approval_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Richiesta Approvazione e Voti"),
                ("voters", "Votanti e Motivi"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_decision_approval,
            summary_card_name="decision_approval_summary_card",
            summary_zone_key="main",
            is_modal=True,
        )
    if root == "window_situation":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Stato Situazione e Decisioni"),
                ("participants_and_catalysts", "Fasi, Catalizzatori e Partecipanti"),
                ("tabs", "Schede Situazione"),
                ("search_and_filters", "Ricerca e Filtri"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_situation,
            summary_card_name="situation_summary_card",
            summary_zone_key="main",
        )
    if root in ("great_project", "plan_great_project"):
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Grande Progetto e Avanzamento"),
                ("contributions", "Contributi e Requisiti"),
                ("tabs", "Schede Progetto"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_great_project,
            summary_card_name="great_project_summary_card",
            summary_zone_key="main",
        )
    if root == "epidemics_window":
        return build_partitioned_dialog(
            container,
            raw_nodes,
            enriched_nodes,
            include_labels,
            zone_specs=(
                ("main", "Epidemie Attive e Contagio"),
                ("measures", "Misure e Isolamento"),
                ("tabs", "Schede Epidemie"),
                ("search_and_filters", "Ricerca e Filtri"),
                ("window_actions", "Azioni Finestra"),
            ),
            classifier_fn=_route_epidemics,
            summary_card_name="epidemics_summary_card",
            summary_zone_key="main",
        )
    if root == "save_ruler_window":
        return _build_save_ruler_dialog(container, raw_nodes, enriched_nodes, include_labels)
    if root == "load_ruler_window":
        return _build_load_ruler_dialog(container, raw_nodes, enriched_nodes, include_labels)
    if root in ("dynasty_customization_window", "dynasty_house_customization_window", "title_customization_window"):
        return _build_coat_of_arms_editor_dialog(container, raw_nodes, enriched_nodes, include_labels)
    has_main_designer = any(
        n.interactive and "/main_designer/" in (n.path or "").lower()
        for n in enriched_nodes
    )
    has_coa_editor = any(
        n.interactive
        and any(frag in (n.path or "").lower() for frag in ("/coa_designer", "/coat_of_arms_page/", "/dynasty_detail_input/", "/title_detail_input/", "/editor_panel/"))
        for n in enriched_nodes
    )
    has_appearance_customizer = any(
        n.interactive and "/appearance_customizer_view/" in (n.path or "").lower()
        for n in enriched_nodes
    )
    if has_coa_editor and not has_main_designer:
        return _build_coat_of_arms_editor_dialog(container, raw_nodes, enriched_nodes, include_labels)
    if has_appearance_customizer and not has_main_designer:
        return _build_appearance_customizer_dialog(container, raw_nodes, enriched_nodes, include_labels)
    return _build_ruler_designer_main_dialog(container, raw_nodes, enriched_nodes, include_labels)
