# -*- coding: UTF-8 -*-
"""Semantic enrichment for portraits, anonymous stepper buttons, and list rows."""

from __future__ import annotations

from dataclasses import replace
import re

from .gameplay_classifier import (
    ROW_SORT_TOL_COMPACT_PX,
    extract_council_card_key,
    inject_age_into_label,
    reading_order_key,
)
from .models import RawNode, WidgetKind
from .text_cleaner import DECORATIVE_WIDGET_NAMES, clean_jomini_text, resolve_fallback_label
from .window_catalog import resolve_path_fallback

LIST_ROW_CONTAINERS: tuple[str, ...] = (
    "CPdxGuiFixedGridBox",
    "CPdxGuiDynamicGridBox",
    "option_grid",
    "title_grid",
    "populated_list",
    "landless_rulers_list",
    "pinned_characters",
    "units",
    "decisions_list",
    "scheme_list",
    "faction_list",
    "characters_grid",
    "decisions_in_group",
    "holding_realm_list_item",
    "targeting_factions_grid",
    "owner_member_grid",
    "competitors_grid",
    "regular_law_items",
    "maa_tiles",
    "tenets_in_group",
    "tenets_in_group_compact",
    "camp_purpose_items",
    "nomad_dominance_items",
    "mandala_dominance_items",
    "company_size_levels",
    "laws_grid",
    "artifacts_list",
    "artifact_claims_list",
    "traits_grid",
)

_CARD_SKILL_NAMES: tuple[str, ...] = (
    "Diplomazia",
    "Marziale",
    "Amministrazione",
    "Intrigo",
    "Erudizione",
)

NON_STEPPER_WIDGET_NAMES: frozenset[str] = frozenset(
    {
        "track_icon",
        "building_button",
        "current_building",
        "next_building",
        "district_button",
        "non_operational_district_button",
        "filters",
        "filter_button",
        "sort_order",
        "rite_button",
        "camp_purpose_button",
        "locked_council_task",
        "doctrine_group_icon",
        "scheme_modifier_icon",
        "faith_virtue_trait",
        "faith_sin_trait",
        "modifier_icon",
        "tenet_icon",
        "tradition_icon",
        "pillar_icon",
        "perk_unlocked",
        "legacy_icon",
        "action_icon",
    }
)

_NON_STEPPER_PATH_FRAGS: tuple[str, ...] = (
    "/scheme_countermeasure_icons",
    "/council_position_tasks",
    "/task_items",
    "/regular_law_items",
    "/crown_laws",
    "/realm_laws",
    "/mandala emperor laws",
    "/law_choices",
    "/activity_planner",
    "/house_aspiration",
    "automation_controls",
    "/character_interaction_menu_window",
    "/family_main_view",
    "/parents_grandparents_spouses",
    "/holding_view",
    "/market_balances_tutorial_uses_this",
    "/build_queue_window",
    "/potential_building_icons",
    "/potential_district_icons",
    "/holding_type_selection_view",
    "/coat_of_arms_page/",
    "/emblem_selection/",
    "/skills/skill_buttons/",
    "/mp_info/",
    "/tab_game_setup/",
    "/generate_sons_amount",
    "/generate_daughters_amount",
    "/realm/title_and_government/",
    "/appearance_customizer_view/",
    "/copy_paste_dna/",
    "/window_treasury_budget_change/",
    "/royal_court_window/",
    "/domicile_window/",
    "/window_manage_tax_slots/",
    "/government_administration_window/",
    "/raid_window",
    "/siege_window",
    "/great_project/",
    "/plan_great_project/",
    "/camp_purpose_items",
    "/nomad_dominance_items",
    "/mandala_dominance_items",
    "/company_size_levels",
    "/tenets_in_group",
    "/tenets_in_group_compact",
    "/culture_window/",
    "/faith_window/",
    "/dynasty_legacy_window/",
    "/barter_window/",
    "/trade_market_interaction_window/",
    "/trade_route_planner_window/",
    "/tolls_subwindow/",
    "/modify_vassal_contract_interaction_window",
)

_CONTEXTUAL_CHOICE_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("law", "Legge del reame", ("/regular_law_items/", "/crown_laws/", "/realm_laws/", "/mandala emperor laws/", "/law_choices/")),
    ("activity", "Opzione attività", ("/activity_planner/", "/activity_intent")),
    ("decision", "Opzione decisione", ("/decision_view_widget", "/decisiondetail_view/")),
    ("lifestyle", "Opzione stile di vita", ("/character_lifestyle_window/", "/focus_area/", "/perk_tree")),
    ("artifact", "Slot manufatto", ("/artifact_slot_tabs/", "/court_artifact_slots/")),
    ("aspiration", "Opzione aspirazione casata", ("/house_aspiration",)),
)


def _find_container_label_by_name(nodes: tuple[RawNode, ...], target_name: str) -> str:
    for n in nodes:
        if n.name == target_name and n.label.strip():
            return n.label.strip()
    return ""


def _resolve_councillor_portrait_label(node: RawNode, nodes: tuple[RawNode, ...]) -> str:
    # Slice the segment belonging to this councillor card (do not stop at council_position_tasks
    # because council_task_info and hbox_council_task_assist follow it in window_council.gui).
    own_card_key = extract_council_card_key(node.path)
    card_labels: list[RawNode] = []
    try:
        idx = nodes.index(node)
    except ValueError:
        idx = -1
    if idx >= 0:
        for nxt in nodes[idx + 1 :]:
            low_p = nxt.path.lower()
            if own_card_key:
                nxt_card_key = extract_council_card_key(nxt.path)
                if nxt_card_key and nxt_card_key != own_card_key:
                    break
                if not nxt_card_key:
                    break
            elif (
                "/councillor_portrait" in low_p
                or nxt.name in ("councillor_portrait", "councillor_portrait_blank", "councillor_portrait_blank_liege")
                or (nxt.kind == WidgetKind.PORTRAIT and nxt.class_name != "CGuiGfxTypeCoatOfArmsButton" and "coa" not in nxt.name.lower())
            ):
                break
            if (
                not nxt.interactive
                and nxt.label.strip()
                and "/council_position_tasks/" not in low_p
                and "/potential_council_position_tasks/" not in low_p
            ):
                card_labels.append(nxt)
    if not card_labels:
        dx_max = max(280.0, node.width * 2.2) if node.width > 1.0 else 320.0
        dy_max = max(140.0, node.height * 1.1) if node.height > 1.0 else 160.0
        card_labels = [
            n
            for n in nodes
            if not n.interactive
            and n.label.strip()
            and abs(n.sort_y - node.sort_y) <= dy_max
            and -60.0 <= (n.sort_x - node.sort_x) <= dx_max
            and (not own_card_key or extract_council_card_key(n.path) == own_card_key)
        ]
    parts: list[str] = []
    seen_low: set[str] = set()
    for lbl_node in card_labels:
        txt = clean_jomini_text(lbl_node.label)
        if not txt or txt.lower() in seen_low:
            continue
        if lbl_node.name == "skill_value":
            item_txt = f"abilità {txt}"
        elif "opinion" in lbl_node.name.lower() or (txt[0:1] in "+-" and txt[1:].isdigit()):
            item_txt = f"opinione {txt}"
        elif lbl_node.name == "location":
            item_txt = f"incarico su {txt}"
        elif lbl_node.name == "eta":
            item_txt = f"tempo residuo {txt}"
        else:
            item_txt = txt
        seen_low.add(txt.lower())
        parts.append(item_txt)
        if len(parts) >= 8:
            break
    if parts:
        return "Consigliere: " + ", ".join(parts)
    return "Consigliere"


def _resolve_portrait_label(node: RawNode, nodes: tuple[RawNode, ...]) -> str:
    if node.label.strip():
        return node.label.strip()
    if node.class_name == "CGuiGfxTypeCoatOfArmsButton":
        return "Stemma Titolo o Casata"
    if node.name == "tutorial_highlight_bottom_left_portrait_button":
        return "Ritratto Sovrano Giocatore (F1)"
    low_path = node.path.lower()
    if "/holder_info/" in low_path:
        return "Ritratto: Detentore della Contea"
    if "/councillor_portrait" in low_path:
        return _resolve_councillor_portrait_label(node, nodes)
    if "/court_position_items/" in low_path:
        # Full multi-label card aggregation happens in _aggregate_court_position_cards
        return "Posizione di Corte"
    if "/selected_character_info/" in low_path:
        parent_prefix = node.path.rsplit("/", 1)[0]
        rel_name = next(
            (
                clean_jomini_text(n.label)
                for n in nodes
                if not n.interactive
                and n.name == "character_name"
                and n.label.strip()
                and parent_prefix in n.path
            ),
            "",
        )
        if rel_name:
            return f"Personaggio correlato: {rel_name}"
        sel_name = (_find_container_label_by_name(nodes, "character_name") or _find_container_label_by_name(nodes, "character_name_create")).rstrip(", ")
        if sel_name:
            return f"Ritratto: {sel_name}"
        return "Ritratto personaggio selezionato"
    if "/religious_superior/" in low_path:
        return "Ritratto: Superiore Religioso"
    if "/liege/" in low_path or "/liege_etc_area/" in low_path or "/liege_portrait/" in low_path:
        return "Ritratto: Signore"
    if "/suzerain/" in low_path:
        return "Ritratto: Sovrano Tributario"
    if "/host/" in low_path:
        return "Ritratto: Ospite di Corte"
    if "/imprisoned_by/" in low_path:
        return "Ritratto: Carceriere"
    if "/hostage_home_court/" in low_path:
        return "Ritratto: Corte d'Origine"
    if "/heir_player/" in low_path or "/heir_primary/" in low_path:
        near_op = next(
            (
                clean_jomini_text(n.label)
                for n in nodes
                if not n.interactive
                and n.label.strip()
                and -24.0 <= (n.sort_y - node.sort_y) <= max(node.height, 140.0) + 40.0
                and abs(n.sort_x - node.sort_x) < 160.0
                and (n.label.strip()[:1] in "+-" and n.label.strip()[1:].isdigit())
            ),
            "",
        )
        return f"Ritratto: Erede (opinione {near_op})" if near_op else "Ritratto: Erede"
    if "/heir/" in low_path or "/player_heir/" in low_path:
        return "Ritratto: Erede"
    if "/potential/" in low_path:
        return "Slot disponibile: Trova Coniuge o Concubina"
    if "/parents_grandparents_spouses/" in low_path and "/children/" in low_path:
        return "Ritratto: Genitore"
    if "/grandparents/" in low_path:
        return "Ritratto: Nonno o Nonna"
    if "/siblings/" in low_path:
        return "Ritratto: Fratello o Sorella"
    if "/children/" in low_path:
        return "Ritratto: Figlio o Figlia"
    if "/concubines/" in low_path:
        return "Ritratto: Concubina"
    if "/spouse/" in low_path or "/primary_spouse/" in low_path or "/main_characters/cpdxguicontainer/" in low_path:
        return "Ritratto: Coniuge"
    if "portrait_left" in low_path:
        return "Ritratto personaggio a sinistra"
    if "portrait_right" in low_path:
        return "Ritratto personaggio a destra"
    if "portrait_center" in low_path:
        return "Ritratto personaggio centrale"
    if "tutorial_highlight_main_character_button" in low_path or "/main_characters/" in low_path:
        cname = _find_container_label_by_name(nodes, "character_name").rstrip(", ")
        if cname:
            return f"Ritratto: {cname}"
        return "Ritratto personaggio selezionato"
    parent_prefix = node.path.rsplit("/", 1)[0]
    box_h = max(node.height, 120.0)
    nearby = [
        clean_jomini_text(n.label)
        for n in nodes
        if not n.interactive
        and n.label.strip()
        and not _is_numeric_badge(n.label)
        and parent_prefix in n.path
        and -24.0 <= (n.sort_y - node.sort_y) <= box_h + 36.0
    ]
    if nearby:
        return f"Ritratto: {nearby[0]}"
    return "Ritratto personaggio"


def _label_stepper_pairs(working: list[RawNode]) -> None:
    """Detect side-by-side small anonymous buttons (e.g. Difficulty arrows) and label them."""
    small_groups: dict[str, list[int]] = {}
    for idx, n in enumerate(working):
        if (
            n.interactive
            and not n.label.strip()
            and n.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP)
            and n.name not in DECORATIVE_WIDGET_NAMES
            and n.name not in NON_STEPPER_WIDGET_NAMES
            and 1.0 < n.width <= 115.0
            and 1.0 < n.height <= 115.0
        ):
            parent = n.path.rsplit("/", 1)[0]
            small_groups.setdefault(parent, []).append(idx)

    for parent, idxs in small_groups.items():
        if len(idxs) != 2:
            continue
        low_parent = parent.lower()
        if any(frag in low_parent for frag in _NON_STEPPER_PATH_FRAGS):
            continue
        if (
            all(working[i].kind == WidgetKind.BUTTON_GROUP for i in idxs)
            and any(seg in low_parent for seg in ("/cpdxguifixedgridbox", "/characters_grid", "/family"))
        ):
            continue
        i_a, i_b = idxs
        na, nb = working[i_a], working[i_b]
        if abs(na.sort_y - nb.sort_y) > 50.0 or abs(na.sort_x - nb.sort_x) > 760.0:
            continue
        # Inspect sibling labels sharing grandparent container (e.g. game_rules_mini)
        grand = parent.rsplit("/", 1)[0] if "/" in parent else parent
        avg_y = 0.5 * (na.sort_y + nb.sort_y)
        grand_prefix = f"{grand}/" if grand else ""
        # Never pair small apply buttons inside containers hosting EDIT boxes (e.g. MP game_name/game_password)
        if grand_prefix and any(n.kind == WidgetKind.EDIT and grand_prefix in n.path for n in working):
            continue
        grand_labels = [
            n.label.strip().rstrip(":")
            for n in working
            if not n.interactive
            and n.label.strip()
            and grand_prefix
            and grand_prefix in n.path
            and abs(n.sort_y - avg_y) <= 130.0
        ]
        ctx_labels = grand_labels or [
            n.label.strip().rstrip(":")
            for n in working
            if not n.interactive
            and n.label.strip()
            and abs(n.sort_y - avg_y) <= 80.0
        ]
        # Preserve distinct readable tokens in horizontal order
        uniq = list(dict.fromkeys(clean_jomini_text(x) for x in ctx_labels if x))
        if not uniq:
            continue
        prefix = ", ".join(uniq[:2])
        left_i, right_i = (i_a, i_b) if na.sort_x <= nb.sort_x else (i_b, i_a)
        working[left_i] = replace(working[left_i], label=f"{prefix}, valore precedente")
        working[right_i] = replace(working[right_i], label=f"{prefix}, valore successivo")


_GRID_PARENT_NAMES: frozenset[str] = frozenset(LIST_ROW_CONTAINERS)


def _is_grid_parent_segment(seg: str) -> bool:
    """Return True if a path segment represents a real repeated grid or list container."""
    base = seg.split("[", 1)[0]
    if base in _GRID_PARENT_NAMES:
        return True
    return base.endswith(("_grid", "_items", "_scrollbox"))


def _list_container_prefix(path: str) -> str | None:
    """Return the innermost repeated list/grid container prefix in path, if any."""
    best_pos = -1
    best_prefix: str | None = None
    for marker in LIST_ROW_CONTAINERS:
        token = f"/{marker}/"
        pos = path.rfind(token)
        if pos > best_pos:
            best_pos = pos
            best_prefix = path[: pos + len(token) - 1]
    return best_prefix


def _grid_card_prefix(path: str) -> str | None:
    """Return the innermost indexed card prefix ``.../<grid_parent>/<child>[k]`` if inside a real grid/list."""
    parts = [s for s in path.strip("/").split("/") if s]
    for idx in range(len(parts) - 1, 0, -1):
        seg = parts[idx]
        lb = seg.rfind("[")
        if lb <= 0 or not seg.endswith("]"):
            continue
        if not seg[lb + 1 : -1].isdigit():
            continue
        if _is_grid_parent_segment(parts[idx - 1]):
            return "/" + "/".join(parts[: idx + 1])
    return None


def _missing_trait_suffix(existing_label: str, paths: list[str] | tuple[str, ...]) -> str:
    joined = " ".join(p.lower() for p in paths)
    low_lbl = (existing_label or "").lower()
    tags: list[str] = []
    if "inheritable_trait" in joined and "ereditario" not in low_lbl:
        tags.append("ereditario")
    if "virtue_trait" in joined and "virtù" not in low_lbl:
        tags.append("virtù")
    if "sin_trait" in joined and "peccato" not in low_lbl:
        tags.append("peccato")
    return f" ({', '.join(tags)})" if tags else ""


def _find_overlapping_trait_map(trait_nodes: list[tuple[int, RawNode]]) -> tuple[set[int], dict[int, list[str]]]:
    """Identify duplicate trait_icon layers at identical coordinates inside the same icon_trait box."""
    dropped: set[int] = set()
    merged_paths: dict[int, list[str]] = {}
    kept: list[tuple[int, RawNode]] = []
    for idx, n in trait_nodes:
        if n.sort_x == 0.0 and n.sort_y == 0.0:
            kept.append((idx, n))
            merged_paths[idx] = [n.path]
            continue
        grand = n.path.rsplit("/", 2)[0]
        match_idx: int | None = None
        for k_idx, kn in kept:
            if kn.sort_x == 0.0 and kn.sort_y == 0.0:
                continue
            if (
                abs(kn.sort_x - n.sort_x) < 6.0
                and abs(kn.sort_y - n.sort_y) < 6.0
                and kn.path.rsplit("/", 2)[0] == grand
            ):
                match_idx = k_idx
                break
        if match_idx is not None:
            dropped.add(idx)
            merged_paths[match_idx].append(n.path)
        else:
            kept.append((idx, n))
            merged_paths[idx] = [n.path]
    return dropped, merged_paths


def _aggregate_character_grid_cards(working: list[RawNode]) -> list[RawNode]:
    """Segment /characters_grid/ strictly per CGuiPortraitButton card in tree order."""
    grids: dict[str, list[int]] = {}
    for idx, n in enumerate(working):
        lp = n.path.lower()
        if "/characters_grid/" not in lp or "/title_history_window/" in lp:
            continue
        prefix = _list_container_prefix(n.path)
        if prefix:
            grids.setdefault(prefix, []).append(idx)

    consumed_global_idxs: set[int] = set()
    for _, g_indices in grids.items():
        portrait_pos_list = [
            pos for pos, gi in enumerate(g_indices) if working[gi].class_name == "CGuiPortraitButton"
        ]
        if not portrait_pos_list:
            continue

        for k, p_pos in enumerate(portrait_pos_list):
            p_global_idx = g_indices[p_pos]
            p_node = working[p_global_idx]
            end_pos = portrait_pos_list[k + 1] if k + 1 < len(portrait_pos_list) else len(g_indices)
            seg_indices = g_indices[p_pos + 1 : end_pos]

            rite_pos = next((j for j, gi in enumerate(seg_indices) if working[gi].name == "rite_button"), -1)
            traits_pos = next(
                (j for j, gi in enumerate(seg_indices) if "traits_grid" in working[gi].path.lower() or working[gi].name == "trait_icon"),
                -1,
            )

            opinion = ""
            skills: list[str] = []
            culture = ""
            faith = ""
            prison_type = ""
            imprisoned_time = ""
            is_powerful_vassal = False
            mass_locked = False
            claims_count = ""
            other_labels: list[str] = []
            primary_btn_lbl = ""

            for j, gi in enumerate(seg_indices):
                cn = working[gi]
                low_p = cn.path.lower()
                low_n = cn.name.lower()
                if low_n in ("rite_button", "faith_button") and not faith:
                    f_raw = clean_jomini_text(cn.label)
                    if not f_raw or f_raw.lower() in ("fede", "religione", "faith", "religion"):
                        f_tip = (cn.static_tooltip or "").splitlines()
                        f_raw = clean_jomini_text(f_tip[0]) if f_tip else ""
                    if f_raw and f_raw.lower() not in ("fede", "religione", "faith", "religion"):
                        faith = f_raw
                if low_n == "powerful_vassal":
                    is_powerful_vassal = True
                if low_n == "lock_from_mass_actions":
                    mass_locked = bool(cn.selected)
                if cn.kind == WidgetKind.BUTTON and not cn.name and cn.width >= 240.0 and cn.label.strip():
                    primary_btn_lbl = clean_jomini_text(cn.label)
                if cn.kind == WidgetKind.BUTTON_GROUP and cn.label.strip():
                    toks = [t.strip() for t in clean_jomini_text(cn.label).split(",") if t.strip()]
                    for tok in toks:
                        if tok.isdigit() and "claim" not in low_p:
                            if not claims_count:
                                claims_count = tok
                        elif not tok.lower().startswith("casata") and not culture:
                            culture = tok
                    continue
                if cn.interactive or not cn.label.strip():
                    continue
                txt = clean_jomini_text(cn.label)
                consumed_global_idxs.add(gi)
                if not txt:
                    continue
                tlow = txt.lower()
                if low_n == "powerful_vassal" or tlow == "vassallo potente":
                    is_powerful_vassal = True
                elif low_n == "imprisoned_time":
                    if not imprisoned_time:
                        imprisoned_time = txt
                elif low_n == "type" and "/prisoner_data/" in low_p:
                    if not prison_type:
                        prison_type = txt
                elif "opinion" in low_n or "/portrait_opinion/" in low_p:
                    if not opinion:
                        opinion = txt
                elif "/skills_grid/" in low_p:
                    skills.append(txt)
                elif rite_pos >= 0 and j > rite_pos and not _is_numeric_badge(txt):
                    if not culture:
                        culture = txt
                elif cn.name != "date" and _is_numeric_badge(txt):
                    if traits_pos >= 0 and j > traits_pos and not claims_count and txt.isdigit():
                        claims_count = txt
                else:
                    other_labels.append(txt)

            char_name = other_labels[0] if other_labels else ""
            roles = other_labels[1:] if len(other_labels) > 1 else []
            if not char_name and primary_btn_lbl:
                char_name = primary_btn_lbl.split(",", 1)[0].strip()

            p_base = clean_jomini_text(p_node.label)
            if not char_name and p_base and not p_base.lower().startswith("ritratto"):
                who = p_base
            else:
                who = char_name or "Personaggio"
            card_parts: list[str] = [who]
            card_parts.extend(roles)
            if opinion:
                card_parts.append(f"Opinione {opinion}")
            if claims_count:
                card_parts.append(f"Rivendicazioni {claims_count}")
            if culture:
                card_parts.append(f"Cultura {culture}")
            if skills:
                if len(skills) == len(_CARD_SKILL_NAMES):
                    card_parts.append(
                        "Abilità: " + ", ".join(f"{sname} {sval}" for sname, sval in zip(_CARD_SKILL_NAMES, skills))
                    )
                else:
                    card_parts.append("Abilità: " + ", ".join(skills))

            if "/court_window/" in p_node.path.lower():
                joined_low = ", ".join(card_parts).lower()
                if faith and faith.lower() not in joined_low:
                    card_parts.append(f"Fede {faith}")
                if prison_type and prison_type.lower() not in joined_low:
                    card_parts.append(prison_type)
                if imprisoned_time and imprisoned_time.lower() not in joined_low:
                    card_parts.append(imprisoned_time)
                if mass_locked and "escluso da azioni di massa" not in joined_low:
                    card_parts.append("escluso da azioni di massa")
                if is_powerful_vassal and "vassallo potente" not in joined_low:
                    card_parts.append("vassallo potente")

            card_lbl = ", ".join(card_parts)
            if p_node.character_age is not None and "/court_window/" in p_node.path.lower():
                card_lbl = inject_age_into_label(card_lbl, p_node.character_age)
            working[p_global_idx] = replace(p_node, label=card_lbl)

            card_trait_nodes = [(gi, working[gi]) for gi in seg_indices if working[gi].interactive and working[gi].name == "trait_icon"]
            dup_trait_idxs, trait_paths_by_gi = _find_overlapping_trait_map(card_trait_nodes)
            consumed_global_idxs.update(dup_trait_idxs)

            local_trait_idx = 0
            for gi in seg_indices:
                if gi in dup_trait_idxs:
                    continue
                cn = working[gi]
                if not cn.interactive:
                    continue
                low_p = cn.path.lower()
                if cn.kind == WidgetKind.BUTTON and not cn.name and cn.width >= 240.0 and cn.label.strip():
                    lbl_now = clean_jomini_text(cn.label)
                    toks = [t.strip() for t in lbl_now.split(",") if t.strip()]
                    if skills and len(skills) == len(_CARD_SKILL_NAMES) and "abilità:" not in lbl_now.lower():
                        raw_skills_str = ", ".join(skills)
                        if raw_skills_str in lbl_now:
                            named_skills = "Abilità: " + ", ".join(f"{sn} {sv}" for sn, sv in zip(_CARD_SKILL_NAMES, skills))
                            lbl_now = lbl_now.replace(raw_skills_str, named_skills, 1)
                            toks = [t.strip() for t in lbl_now.split(",") if t.strip()]
                    elif not skills and "abilità:" not in lbl_now.lower() and len(toks) >= 7:
                        if all(t.isdigit() and 0 <= int(t) <= 130 for t in toks[1:7]):
                            age_tok = f"Età {toks[1]}"
                            sk_tok = "Abilità: " + ", ".join(f"{sn} {sv}" for sn, sv in zip(_CARD_SKILL_NAMES, toks[2:7]))
                            lbl_now = ", ".join([toks[0], age_tok, sk_tok] + toks[7:])
                            toks = [t.strip() for t in lbl_now.split(",") if t.strip()]
                    if toks and toks[-1].isdigit() and int(toks[-1]) >= 50 and "forza militare" not in lbl_now.lower():
                        parts_lbl = [t.strip() for t in lbl_now.split(",") if t.strip()]
                        if parts_lbl and parts_lbl[-1].isdigit():
                            parts_lbl[-1] = f"Forza militare {parts_lbl[-1]}"
                            lbl_now = ", ".join(parts_lbl)
                    if opinion and f"opinione {opinion}".lower() not in lbl_now.lower():
                        lbl_now = f"{lbl_now}, Opinione {opinion}"
                    if (
                        "marriage_interaction_window" in low_p
                        or "concubine_interaction_window" in low_p
                        or "window_puppet_selection" in low_p
                        or "potential_" in low_p
                        or "appoint_" in low_p
                        or "tax_collector" in low_p
                        or "activity_guest_list" in low_p
                    ):
                        if not lbl_now.lower().startswith("seleziona"):
                            lbl_now = f"Seleziona candidato: {lbl_now}"
                    working[gi] = replace(cn, label=lbl_now)
                elif cn.name == "trait_icon":
                    local_trait_idx += 1
                    t_paths = trait_paths_by_gi.get(gi, [low_p])
                    t_lbl = clean_jomini_text(cn.label)
                    if t_lbl:
                        suffix = _missing_trait_suffix(t_lbl, t_paths)
                        if ":" in t_lbl or t_lbl.lower().startswith(who.lower()):
                            working[gi] = replace(cn, label=f"{t_lbl}{suffix}")
                        else:
                            working[gi] = replace(cn, label=f"{who}: {t_lbl}{suffix}")
                    else:
                        suffix = _missing_trait_suffix("", t_paths)
                        working[gi] = replace(cn, label=f"{who}: Tratto {local_trait_idx}{suffix}")
                elif cn.name == "rite_button":
                    working[gi] = replace(cn, label=f"Fede e rito di {who}")
                elif cn.name == "lock_from_mass_actions":
                    working[gi] = replace(cn, label=f"Escludi {who} dalle azioni di massa")
                elif cn.kind == WidgetKind.BUTTON_GROUP:
                    if "claim" in low_p:
                        working[gi] = replace(cn, label=f"Rivendicazioni di {who}")
                    else:
                        extra = clean_jomini_text(cn.label)
                        if extra and claims_count and culture:
                            working[gi] = replace(cn, label=f"Casata, rivendicazioni ({claims_count}) e cultura ({culture}) di {who}")
                        elif extra:
                            working[gi] = replace(cn, label=f"Casata e cultura di {who}: {extra}")
                        else:
                            working[gi] = replace(cn, label=f"Casata di {who}")
                elif cn.kind == WidgetKind.BUTTON and cn.name in (
                    "add_to_position",
                    "reassign_to_position",
                    "swap_position",
                    "recruit_guest",
                ):
                    default_council_lbl = {
                        "add_to_position": "Assegna al consiglio",
                        "reassign_to_position": "Riassegna al consiglio",
                        "swap_position": "Scambia seggio",
                        "recruit_guest": "Recluta ospite",
                    }[cn.name]
                    cur_txt = clean_jomini_text(cn.label) or default_council_lbl
                    if who.lower() not in cur_txt.lower():
                        working[gi] = replace(cn, label=f"{cur_txt}: {who}")
                    elif cur_txt != cn.label:
                        working[gi] = replace(cn, label=cur_txt)
                elif cn.kind == WidgetKind.BUTTON and cn.name in (
                    "ransom",
                    "release",
                    "execute",
                    "lock_from_mass_actions",
                ):
                    cur_txt = clean_jomini_text(cn.label) or resolve_fallback_label(cn.name)
                    if cur_txt and who.lower() not in cur_txt.lower():
                        working[gi] = replace(cn, label=f"{cur_txt}: {who}")
                    elif not cur_txt:
                        working[gi] = replace(cn, label=who)
                elif cn.kind == WidgetKind.BUTTON and cn.name and cn.label.strip():
                    cur_txt = clean_jomini_text(cn.label)
                    if cur_txt and len(cur_txt) <= 28 and who.lower() not in cur_txt.lower():
                        working[gi] = replace(cn, label=f"{cur_txt}: {who}")
                elif cn.kind == WidgetKind.BUTTON and not cn.label.strip():
                    if not cn.name:
                        if cn.width >= 240.0:
                            working[gi] = replace(cn, label=f"Seleziona {who}")
                        elif any("ospite" in r.lower() for r in roles):
                            working[gi] = replace(cn, label=f"Recluta a corte: {who}")
                        else:
                            working[gi] = replace(cn, label=f"Azione per {who}")

    if not consumed_global_idxs:
        return working
    return [n for idx, n in enumerate(working) if idx not in consumed_global_idxs]


def _aggregate_court_position_cards(working: list[RawNode]) -> list[RawNode]:
    """Aggregate /court_position_items/ cards (filled & vacant) with position, NPC, aptitude, salary, opinion."""
    cp_indices = [idx for idx, n in enumerate(working) if "/court_position_items/" in n.path.lower()]
    if not cp_indices:
        return working

    cards: list[list[int]] = []
    cur_card: list[int] = []
    seen_body_content = False

    for gi in cp_indices:
        n = working[gi]
        lp = n.path.lower()
        is_portrait = n.kind == WidgetKind.PORTRAIT and n.class_name != "CGuiGfxTypeCoatOfArmsButton"
        is_vacant_hire = (
            n.kind == WidgetKind.BUTTON
            and not n.name
            and "/task_items/" not in lp
            and (n.height >= 120.0 or n.width >= 120.0 or not cur_card)
        )
        starts_new = is_portrait or (is_vacant_hire and (not cur_card or seen_body_content))
        if starts_new and cur_card:
            cards.append(cur_card)
            cur_card = []
            seen_body_content = False
        cur_card.append(gi)
        if not n.interactive and n.label.strip():
            seen_body_content = True
        elif "/task_items/" in lp:
            seen_body_content = True
    if cur_card:
        cards.append(cur_card)

    consumed_global_idxs: set[int] = set()
    for seg in cards:
        portrait_gi = next(
            (gi for gi in seg if working[gi].kind == WidgetKind.PORTRAIT and working[gi].class_name != "CGuiGfxTypeCoatOfArmsButton"),
            None,
        )
        hire_gi = next(
            (
                gi
                for gi in seg
                if working[gi].kind == WidgetKind.BUTTON
                and not working[gi].name
                and "/task_items/" not in working[gi].path.lower()
                and (working[gi].height >= 120.0 or working[gi].width >= 120.0)
            ),
            None,
        )

        card_texts: list[str] = []
        seen_low: set[str] = set()
        for gi in seg:
            cn = working[gi]
            lp = cn.path.lower()
            if "/task_items/" in lp:
                break
            if cn.interactive or not cn.label.strip():
                continue
            txt = clean_jomini_text(cn.label)
            consumed_global_idxs.add(gi)
            if not txt:
                continue
            if "opinion" in cn.name.lower() or (txt[0:1] in "+-" and txt[1:].isdigit()):
                fmt = f"opinione {txt}"
            else:
                fmt = txt
            tlow = fmt.lower()
            if tlow not in seen_low:
                seen_low.add(tlow)
                card_texts.append(fmt)

        active_task_lbl = ""
        for gi in seg:
            cn = working[gi]
            if "/task_items/" in cn.path.lower() and cn.interactive:
                t_raw = clean_jomini_text(cn.label)
                if not t_raw or t_raw.lower() in ("incarico", "incarico posizione", "task"):
                    t_lines = (cn.static_tooltip or "").splitlines()
                    t_raw = clean_jomini_text(t_lines[0]) if t_lines else ""
                if t_raw.lower().endswith("(attivo)"):
                    t_raw = t_raw[: -len("(attivo)")].strip()
                t_lbl = t_raw or "Incarico posizione"
                if cn.selected and "attivo" not in t_lbl.lower():
                    working[gi] = replace(cn, label=f"{t_lbl} (attivo)")
                    if not active_task_lbl:
                        active_task_lbl = t_raw or t_lbl
                elif not cn.label.strip():
                    working[gi] = replace(cn, label=t_lbl)
                elif cn.selected and not active_task_lbl:
                    active_task_lbl = t_raw or t_lbl

        if not card_texts:
            continue

        pos_name = next((t for t in card_texts if not t.startswith("opinione ")), card_texts[0])
        joined = ", ".join(card_texts)
        if hire_gi is not None:
            working[hire_gi] = replace(working[hire_gi], label=f"Posizione di Corte vacante: {joined}, assegna personaggio")
            if portrait_gi is not None:
                # Vacant placeholder shadow sits beneath the clickable appoint button
                consumed_global_idxs.add(portrait_gi)
        elif portrait_gi is not None:
            cp_lbl = f"Posizione di Corte: {joined}"
            if active_task_lbl and active_task_lbl.lower() not in cp_lbl.lower():
                cp_lbl = f"{cp_lbl}, incarico {active_task_lbl}"
            cp_node = working[portrait_gi]
            if cp_node.character_age is not None:
                cp_lbl = inject_age_into_label(cp_lbl, cp_node.character_age)
            working[portrait_gi] = replace(cp_node, label=cp_lbl)

        for gi in seg:
            cn = working[gi]
            if cn.name == "fire_courtier":
                working[gi] = replace(cn, label=f"Licenzia {pos_name}")
            elif cn.name == "replace_courtier":
                working[gi] = replace(cn, label=f"Sostituisci {pos_name}")
            elif cn.name == "automate_position":
                working[gi] = replace(cn, label=f"Automazione {pos_name}")

    if not consumed_global_idxs:
        return working
    return [n for idx, n in enumerate(working) if idx not in consumed_global_idxs]


def _absorb_councillor_card_labels(working: list[RawNode]) -> list[RawNode]:
    """Remove redundant textbox fragments already rolled into councillor portrait summaries."""
    consumed: set[int] = set()
    for idx, n in enumerate(working):
        if "/councillor_portrait" not in n.path.lower() or n.kind != WidgetKind.PORTRAIT:
            continue
        if not n.label.startswith("Consigliere:"):
            continue
        own_card_key = extract_council_card_key(n.path)
        for j in range(idx + 1, len(working)):
            nxt = working[j]
            lp = nxt.path.lower()
            if own_card_key:
                nxt_card_key = extract_council_card_key(nxt.path)
                if nxt_card_key != own_card_key:
                    break
            elif (
                "/councillor_portrait" in lp
                or nxt.name in ("councillor_portrait", "councillor_portrait_blank", "councillor_portrait_blank_liege")
                or (nxt.kind == WidgetKind.PORTRAIT and nxt.class_name != "CGuiGfxTypeCoatOfArmsButton" and "coa" not in nxt.name.lower())
            ):
                break
            if (
                not nxt.interactive
                and nxt.label.strip()
                and "/council_position_tasks/" not in lp
                and "/potential_council_position_tasks/" not in lp
            ):
                consumed.add(j)
    if not consumed:
        return working
    return [n for idx, n in enumerate(working) if idx not in consumed]


def _merge_row_texts_into_button(
    working: list[RawNode],
    btn_idx: int,
    row_texts: list[tuple[int, RawNode]],
    absorbed_label_idxs: set[int],
) -> None:
    """Merge sorted row text labels into working[btn_idx] without duplicates and mark labels absorbed."""
    if not row_texts:
        return
    row_texts.sort(key=lambda pair: reading_order_key(pair[1], row_tol_px=ROW_SORT_TOL_COMPACT_PX))
    cur_label = working[btn_idx].label.strip()
    existing_tokens = {t.strip().lower() for t in cur_label.split(",") if t.strip()}
    additions: list[str] = []
    additions_low: set[str] = set()
    for lbl_idx, lbl in row_texts:
        txt = lbl.label.strip()
        tlow = txt.lower()
        is_skill_val = "/skills_grid/" in lbl.path.lower() or lbl.name == "skill_value"
        if txt and (is_skill_val or (tlow not in existing_tokens and tlow not in additions_low)):
            additions.append(txt)
            additions_low.add(tlow)
            absorbed_label_idxs.add(lbl_idx)
    if additions:
        merged = ", ".join([cur_label] + additions) if cur_label else ", ".join(additions)
        working[btn_idx] = replace(working[btn_idx], label=merged)


def _select_2d_row_texts(
    btn_idx: int,
    btn: RawNode,
    btns: list[tuple[int, RawNode]],
    lbls: list[tuple[int, RawNode]],
    absorbed_label_idxs: set[int],
) -> list[tuple[int, RawNode]]:
    """Select row labels matching btn on Y, using nearest-X when 2+ horizontal columns exist (>=60px)."""
    tol_y = max(28.0, btn.height * 0.52)
    same_y_pairs = [(bi, b) for bi, b in btns if abs(b.sort_y - btn.sort_y) <= tol_y]
    multi_col = len(same_y_pairs) > 1 and (
        max(b.sort_x for _, b in same_y_pairs) - min(b.sort_x for _, b in same_y_pairs) >= 60.0
    )
    row_texts: list[tuple[int, RawNode]] = []
    for lbl_idx, lbl in lbls:
        if lbl_idx in absorbed_label_idxs:
            continue
        if abs(lbl.sort_y - btn.sort_y) > tol_y:
            continue
        if multi_col:
            nearest_idx = min(
                same_y_pairs,
                key=lambda pair: (abs(lbl.sort_x - pair[1].sort_x), pair[0]),
            )[0]
            if nearest_idx != btn_idx:
                continue
        row_texts.append((lbl_idx, lbl))
    return row_texts


def _aggregate_list_rows(working: list[RawNode]) -> list[RawNode]:
    """Attach external row/card labels to primary controls inside indexed cards and 2D/1D grid rows."""
    card_labels_by_prefix: dict[str, list[tuple[int, RawNode]]] = {}
    card_btns_by_prefix: dict[str, list[tuple[int, RawNode]]] = {}
    list_labels_by_prefix: dict[str, list[tuple[int, RawNode]]] = {}
    list_btns_by_prefix: dict[str, list[tuple[int, RawNode]]] = {}

    for idx, n in enumerate(working):
        low_p_skip = n.path.lower()
        if (
            "/characters_grid/" in n.path
            or "/character_interaction_menu_window/" in low_p_skip
            or "/traits_expanded/" in low_p_skip
            or "/titles_expanded/" in low_p_skip
            or "/coat_of_arms_page/" in low_p_skip
            or "/dynasty_customization_window/" in low_p_skip
            or "/dynasty_house_customization_window/" in low_p_skip
            or "/title_customization_window/" in low_p_skip
            or "/emblem_instances_panel/" in low_p_skip
            or "/coa_designer" in low_p_skip
            or "/patterns_scrollbox/" in low_p_skip
            or "/emblem_layouts_scrollbox/" in low_p_skip
            or "/emblem_textures_scrollbox/" in low_p_skip
            or "/color_selections/" in low_p_skip
            or "/emblem_instances/" in low_p_skip
            or "/emblem_instances_scrollbox/" in low_p_skip
            or "/window_message_settings/" in low_p_skip
            or "/jomini_settings_window/" in low_p_skip
            or "/game_rules/" in low_p_skip
            or "/game_rules_window/" in low_p_skip
        ):
            continue
        card_prefix = _grid_card_prefix(n.path)
        if card_prefix:
            if n.interactive:
                card_btns_by_prefix.setdefault(card_prefix, []).append((idx, n))
            elif n.label.strip():
                card_labels_by_prefix.setdefault(card_prefix, []).append((idx, n))
            continue
        prefix = _list_container_prefix(n.path)
        if not prefix:
            continue
        if n.interactive:
            list_btns_by_prefix.setdefault(prefix, []).append((idx, n))
        elif n.label.strip():
            list_labels_by_prefix.setdefault(prefix, []).append((idx, n))

    absorbed_label_idxs: set[int] = set()

    # Level 1: strict per-card aggregation inside indexed grid/list children [k] (supports tall multi-column cards)
    for card_prefix, btns in card_btns_by_prefix.items():
        lbls = card_labels_by_prefix.get(card_prefix)
        if not lbls:
            continue
        if len(btns) == 1:
            btn_idx, _ = btns[0]
            avail = [(li, ln) for li, ln in lbls if li not in absorbed_label_idxs]
            _merge_row_texts_into_button(working, btn_idx, avail, absorbed_label_idxs)
            continue
        for btn_idx, btn in btns:
            row_texts = _select_2d_row_texts(btn_idx, btn, btns, lbls, absorbed_label_idxs)
            _merge_row_texts_into_button(working, btn_idx, row_texts, absorbed_label_idxs)

    # Level 2: unindexed container rows with nearest-X disambiguation when >=2 horizontal columns exist
    for prefix, btns in list_btns_by_prefix.items():
        lbls = list_labels_by_prefix.get(prefix)
        if not lbls:
            continue
        for btn_idx, btn in btns:
            row_texts = _select_2d_row_texts(btn_idx, btn, btns, lbls, absorbed_label_idxs)
            _merge_row_texts_into_button(working, btn_idx, row_texts, absorbed_label_idxs)

    return [n for idx, n in enumerate(working) if idx not in absorbed_label_idxs]


def _dedupe_and_label_character_traits(working: list[RawNode]) -> list[RawNode]:
    """Deduplicate overlapping trait layers, pair traits_expanded RAM names, and number remaining trait icons."""
    all_traits = [(idx, n) for idx, n in enumerate(working) if n.name == "trait_icon"]
    if not all_traits:
        return working

    dup_idxs, merged_paths = _find_overlapping_trait_map(all_traits)
    consumed_idxs: set[int] = set(dup_idxs)

    expanded_lbls = [
        (idx, n)
        for idx, n in enumerate(working)
        if not n.interactive
        and n.kind == WidgetKind.LABEL
        and n.label.strip()
        and "/traits_expanded/" in n.path.lower()
        and ("/personality_traits_grid/" in n.path.lower() or "/traits_grid/" in n.path.lower())
    ]

    trait_idx = 0
    for idx, n in all_traits:
        if idx in dup_idxs:
            continue
        low_p = n.path.lower()
        base = "Tratto personalità" if ("personality_traits" in low_p or "personality_trait" in low_p) else "Tratto"
        t_paths = merged_paths.get(idx, [low_p])
        existing_lbl = clean_jomini_text(n.label)
        if existing_lbl:
            suffix = _missing_trait_suffix(existing_lbl, t_paths)
            if suffix:
                working[idx] = replace(n, label=f"{existing_lbl}{suffix}")
            continue
        suffix = _missing_trait_suffix("", t_paths)

        if "/traits_expanded/" in low_p and expanded_lbls:
            best: tuple[float, int, str] | None = None
            for l_idx, ln in expanded_lbls:
                if l_idx in consumed_idxs:
                    continue
                dx = abs(ln.sort_x - n.sort_x)
                dy = ln.sort_y - n.sort_y
                if dx <= 70.0 and -10.0 <= dy <= 130.0:
                    txt = clean_jomini_text(ln.label)
                    if txt:
                        dist = abs(dy) + dx * 2.0
                        if best is None or dist < best[0]:
                            best = (dist, l_idx, txt)
            if best is not None:
                _, used_lbl_idx, trait_name = best
                consumed_idxs.add(used_lbl_idx)
                working[idx] = replace(n, label=f"{trait_name}, {base}{suffix}")
                continue

        trait_idx += 1
        hint = ", premi Diviso per dettagli" if trait_idx == 1 else ""
        working[idx] = replace(n, label=f"{base} {trait_idx}{suffix}{hint}")

    if not consumed_idxs:
        return working
    return [n for idx, n in enumerate(working) if idx not in consumed_idxs]


def _is_numeric_badge(text: str) -> bool:
    stripped = text.strip().lstrip("+-").replace(".", "").replace(",", "").replace("/", "")
    return not stripped or stripped.isdigit()


def _label_contextual_icon_buttons(working: list[RawNode]) -> None:
    """Label icon-only gameplay controls using parent path hints and nearby labels."""
    label_nodes = [n for n in working if not n.interactive and n.label.strip()]

    def _nearest_text(
        ref: RawNode,
        *,
        dy: float = 160.0,
        dx: float = 450.0,
        prefer_names: tuple[str, ...] = (),
        required_path_frag: str = "",
    ) -> str:
        cands: list[tuple[int, float, float, str]] = []
        for ln in label_nodes:
            if required_path_frag and required_path_frag not in ln.path.lower():
                continue
            ddx = abs(ln.sort_x - ref.sort_x)
            ddy = abs(ln.sort_y - ref.sort_y)
            if ddy > dy or ddx > dx:
                continue
            txt = clean_jomini_text(ln.label)
            if not txt or _is_numeric_badge(txt):
                continue
            prio = 0 if ln.name in prefer_names else 1
            cands.append((prio, ddy, ddx, txt))
        if not cands:
            return ""
        cands.sort(key=lambda item: (item[0], item[1], item[2]))
        return cands[0][3]

    def _card_role_before(ref_idx: int) -> str:
        for prev in reversed(working[:ref_idx]):
            plbl = clean_jomini_text(prev.label)
            if (
                prev.kind == WidgetKind.PORTRAIT
                or "councillor_portrait" in prev.path.lower()
                or plbl.startswith(("Consigliere:", "Posizione di Corte vacante:", "Posizione di Corte:"))
            ):
                for pfx in ("Consigliere:", "Posizione di Corte vacante:", "Posizione di Corte:"):
                    if plbl.startswith(pfx):
                        rest = plbl[len(pfx) :].strip()
                        return rest.split(",", 1)[0].strip()
                break
        for prev in reversed(working[:ref_idx]):
            if not prev.interactive and prev.label.strip():
                txt = clean_jomini_text(prev.label)
                if txt and not _is_numeric_badge(txt):
                    return txt
        return ""

    map_mode_anchors = [
        n
        for n in working
        if ("map_mode_" in n.name.lower() or "map_mode_" in n.path.lower())
        and n.width > 0.0
    ]
    dlc_label_anchors = [
        n
        for n in working
        if not n.interactive
        and n.kind == WidgetKind.LABEL
        and clean_jomini_text(n.label).rstrip(":").strip().lower() == "dlc"
    ]
    custom_ruler_anchors = [
        n
        for n in working
        if n.interactive
        and n.kind == WidgetKind.BUTTON
        and clean_jomini_text(n.label).strip().lower() == "crea il tuo governante"
    ]

    # Pre-assign DLC bar labels (frontend_bookmarks bottom_panel & lobbyview dlc_collection)
    dlc_groups: dict[str, list[tuple[int, RawNode]]] = {"lobby": [], "bm": []}
    for idx, n in enumerate(working):
        if (
            not n.interactive
            or n.label.strip()
            or n.name
            or n.kind != WidgetKind.BUTTON
            or n.width < 18.0
            or n.height < 18.0
        ):
            continue
        low_p = n.path.lower()
        if "/lobbyview/" in low_p and "/dlc_collection/" in low_p:
            dlc_groups["lobby"].append((idx, n))
        elif "/frontend_bookmarks/" in low_p and "/bottom_panel/" in low_p and dlc_label_anchors:
            if any(
                abs(n.sort_y - anc.sort_y) <= 70.0 and n.sort_x > anc.sort_x
                for anc in dlc_label_anchors
            ):
                dlc_groups["bm"].append((idx, n))

    for group in dlc_groups.values():
        if not group:
            continue
        ordered = sorted(group, key=lambda pair: (pair[1].sort_x, pair[1].sort_y))
        parent_counts: dict[str, int] = {}
        for _, item in ordered:
            par = item.path.rsplit("/", 1)[0]
            parent_counts[par] = parent_counts.get(par, 0) + 1
        majority_parent = max(parent_counts.items(), key=lambda kv: kv[1])[0]
        show_all_idx = -1
        if len(ordered) >= 2:
            right_idx, right_node = ordered[-1]
            right_par = right_node.path.rsplit("/", 1)[0]
            # Distinct outer-container, smaller width, or trailing icon in DLC bar is button_show_dlc_list
            if (
                right_par != majority_parent
                or right_node.width < max(x.width for _, x in ordered[:-1]) - 1.0
                or len(ordered) >= 3
            ):
                show_all_idx = right_idx
        dlc_num = 0
        for item_idx, item in ordered:
            if item_idx == show_all_idx:
                working[item_idx] = replace(item, label="Elenco completo DLC")
            else:
                dlc_num += 1
                working[item_idx] = replace(item, label=f"DLC {dlc_num}")

    council_counts: dict[str, int] = {}
    court_task_counts: dict[str, int] = {}
    choice_counts: dict[str, int] = {}
    intrigue_cnt = 0
    title_cnt = 0
    claim_cnt = 0
    diplo_cnt = 0
    fam_coa_cnt = 0
    auto_cnt = 0
    bldg_cnt = 0
    custom_ruler_cnt = 0

    for idx, n in enumerate(working):
        low_p = n.path.lower()
        if n.interactive and "/claims/" in low_p and n.kind == WidgetKind.BUTTON:
            raw_t = clean_jomini_text(n.label).strip()
            if not raw_t or raw_t in ("+", "KEY_KP_PLUS"):
                working[idx] = replace(n, label="Espandi o comprimi rivendicazioni")
                continue
            if (raw_t.startswith("+") and raw_t[1:].isdigit()) or raw_t.isdigit():
                working[idx] = replace(n, label=f"Espandi o comprimi rivendicazioni ({raw_t})")
                continue
        if n.interactive and "/char_view_titles/" in low_p and n.kind == WidgetKind.BUTTON:
            raw_t = clean_jomini_text(n.label).strip()
            if not raw_t or raw_t in ("+", "KEY_KP_PLUS"):
                working[idx] = replace(n, label="Espandi o comprimi titoli posseduti")
                continue
            if (raw_t.startswith("+") and raw_t[1:].isdigit()) or raw_t.isdigit():
                working[idx] = replace(n, label=f"Espandi o comprimi titoli posseduti ({raw_t})")
                continue
        if n.interactive and n.name == "button_dismiss" and "/current_situation/" in low_p:
            parent_lbl = ""
            for prev in reversed(working[:idx]):
                prev_lp = prev.path.lower()
                if (
                    "/current_situation/" in prev_lp
                    and prev.interactive
                    and prev.name != "button_dismiss"
                    and prev.label.strip()
                    and low_p.startswith(prev_lp + "/")
                ):
                    parent_lbl = clean_jomini_text(prev.label)
                    break
            if parent_lbl:
                working[idx] = replace(n, label=f"Ignora suggerimento: {parent_lbl}")
            elif not n.label.strip():
                working[idx] = replace(n, label="Ignora suggerimento")
            continue
        if n.interactive and n.name == "suggestions_button":
            lbl_s = clean_jomini_text(n.label)
            if lbl_s and lbl_s.isdigit():
                working[idx] = replace(n, label=f"Suggerimenti: {lbl_s}")
            elif not lbl_s:
                working[idx] = replace(n, label="Suggerimenti e Situazione Corrente")
            continue
        if n.interactive and n.name == "replace":
            role = _card_role_before(idx)
            if role:
                working[idx] = replace(n, label=f"Sostituisci {role}")
            continue
        if not n.interactive or n.label.strip():
            continue
        new_lbl = ""
        if "/council_position_tasks/" in low_p or "/potential_council_position_tasks/" in low_p:
            tip_low_ct = clean_jomini_text(n.static_tooltip).lower()
            if tip_low_ct in ("chiudi", "close", "close_tooltip") or "close_tooltip" in (n.static_tooltip or "").lower():
                working[idx] = replace(n, label="Chiudi")
                continue
            role = _card_role_before(idx) or _nearest_text(n, dy=260.0, dx=480.0, prefer_names=("title",)) or "Consiglio"
            council_counts[role] = council_counts.get(role, 0) + 1
            new_lbl = f"Incarico {role} {council_counts[role]}"
        elif "/task_items/" in low_p:
            pos = _card_role_before(idx) or _nearest_text(n, dy=150.0, dx=560.0) or "Corte"
            court_task_counts[pos] = court_task_counts.get(pos, 0) + 1
            new_lbl = f"Incarico {pos} {court_task_counts[pos]}"
        elif (
            "/court_window/" in low_p
            and "/characters_grid/" not in low_p
            and not n.name
            and "/tabs/" not in low_p
            and "/header/" not in low_p
            and "/cpdxguiscrollarea/" not in low_p
            and n.kind == WidgetKind.BUTTON
        ):
            pos = ""
            for nxt in working[idx + 1 :]:
                if nxt.kind == WidgetKind.PORTRAIT:
                    break
                if not nxt.interactive and nxt.label.strip():
                    cand = clean_jomini_text(nxt.label)
                    if cand and not _is_numeric_badge(cand):
                        pos = cand
                        break
            if not pos:
                pos = _card_role_before(idx)
            if pos:
                new_lbl = f"Assegna o gestisci {pos}"
        elif "/intrigue_window/" in low_p and "_icons/" in low_p and n.kind == WidgetKind.BUTTON:
            intrigue_cnt += 1
            cur_lbl = clean_jomini_text(n.label or "")
            if cur_lbl and not cur_lbl.lower().startswith(("opzione ", "pulsante ")):
                continue
            new_lbl = f"Contromisura intrigo {intrigue_cnt}"
        elif ("/claims_box/" in low_p or n.name == "claim") and n.kind == WidgetKind.BUTTON_GROUP:
            claim_cnt += 1
            new_lbl = f"Rivendicazione {claim_cnt}"
        elif "/diplomacy_items/" in low_p and n.kind == WidgetKind.BUTTON_GROUP:
            diplo_cnt += 1
            new_lbl = f"Relazione diplomatica {diplo_cnt}"
        elif "/family_main_view/" in low_p and n.kind == WidgetKind.BUTTON_GROUP:
            fam_coa_cnt += 1
            new_lbl = f"Stemma titolo familiare {fam_coa_cnt}"
        elif (
            "/action_items/" in low_p
            and "/actions/" in low_p
            and "/current_situation/" not in low_p
            and n.kind == WidgetKind.BUTTON
            and not n.name
        ):
            working[idx] = replace(
                n,
                name="mark_all_actions_read",
                label="Segna tutti i suggerimenti come letti",
            )
            continue
        elif "/char_view_titles/" in low_p and n.kind == WidgetKind.BUTTON_GROUP:
            if "claim" in low_p:
                claim_cnt += 1
                new_lbl = f"Rivendicazione {claim_cnt}"
            else:
                title_cnt += 1
                new_lbl = f"Titolo posseduto {title_cnt}"
        elif "/skills_culture_religion/" in low_p and n.kind == WidgetKind.BUTTON_GROUP:
            new_lbl = "Modificatori attivi personaggio"
        elif "/char_view_house_area/" in low_p and n.kind == WidgetKind.BUTTON_GROUP:
            hname = _nearest_text(n, dy=280.0, dx=280.0, required_path_frag="char_view_house_area")
            new_lbl = f"Casata: {hname}" if hname else "Casata e Dinastia"
        elif "/name_and_traits/" in low_p and not n.name and n.kind == WidgetKind.BUTTON:
            new_lbl = "Espandi o comprimi tratti"
        elif "automation_controls" in low_p and not n.name and n.kind == WidgetKind.BUTTON:
            auto_cnt += 1
            if auto_cnt == 1:
                new_lbl = "Attiva o disattiva Automazione Eserciti"
            elif auto_cnt == 2:
                new_lbl = "Impostazioni Automazione Eserciti"
            else:
                new_lbl = f"Opzione Automazione Eserciti {auto_cnt}"
        elif (
            "/holding_view/" in low_p
            and "building" in low_p
            and "/potential_building_icons/" not in low_p
            and "/potential_district_icons/" not in low_p
            and not n.name
            and n.kind == WidgetKind.BUTTON
        ):
            bldg_cnt += 1
            new_lbl = f"Slot edificio {bldg_cnt}"
        elif n.name == "camp_purpose_button":
            choice_counts["law"] = choice_counts.get("law", 0) + 1
            new_lbl = f"Legge del reame {choice_counts['law']}"
        elif n.name == "doctrine_group_icon" or ("/faith_window/" in low_p and "doctrine" in low_p):
            choice_counts["doctrine"] = choice_counts.get("doctrine", 0) + 1
            new_lbl = f"Dottrina fede {choice_counts['doctrine']}"
        elif n.name == "scheme_modifier_icon":
            choice_counts["scheme_mod"] = choice_counts.get("scheme_mod", 0) + 1
            cur_lbl = clean_jomini_text(n.label or "")
            if cur_lbl and not cur_lbl.lower().startswith(("opzione ", "pulsante ")):
                continue
            new_lbl = f"Modificatore complotto {choice_counts['scheme_mod']}"
        elif n.name == "faith_virtue_trait":
            choice_counts["faith_virtue"] = choice_counts.get("faith_virtue", 0) + 1
            new_lbl = f"Tratto virtù fede {choice_counts['faith_virtue']}"
        elif n.name == "faith_sin_trait":
            choice_counts["faith_sin"] = choice_counts.get("faith_sin", 0) + 1
            new_lbl = f"Tratto peccato fede {choice_counts['faith_sin']}"
        elif n.name == "modifier_icon":
            choice_counts["modifier"] = choice_counts.get("modifier", 0) + 1
            new_lbl = f"Modificatore {choice_counts['modifier']}"
        elif n.name == "tenet_icon":
            choice_counts["tenet"] = choice_counts.get("tenet", 0) + 1
            new_lbl = f"Dogma fede {choice_counts['tenet']}"
        elif n.name == "tradition_icon":
            choice_counts["tradition"] = choice_counts.get("tradition", 0) + 1
            new_lbl = f"Tradizione culturale {choice_counts['tradition']}"
        elif n.name == "pillar_icon":
            choice_counts["pillar"] = choice_counts.get("pillar", 0) + 1
            new_lbl = f"Pilastro culturale {choice_counts['pillar']}"
        elif n.name == "perk_unlocked":
            choice_counts["perk"] = choice_counts.get("perk", 0) + 1
            new_lbl = f"Perk stile di vita {choice_counts['perk']} (sbloccato)"
        elif n.name == "legacy_icon":
            choice_counts["legacy"] = choice_counts.get("legacy", 0) + 1
            new_lbl = f"Retaggio dinastico {choice_counts['legacy']}"
        elif "/ruler_designer/" in low_p and "trait" in low_p and n.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP):
            choice_counts["rd_trait"] = choice_counts.get("rd_trait", 0) + 1
            new_lbl = f"Slot tratto sovrano {choice_counts['rd_trait']}"
        elif (
            "/main_characters/" in low_p
            and not ("/lobbyview/" in low_p and "/house/" in low_p)
            and n.kind == WidgetKind.BUTTON_GROUP
            and not n.name
        ):
            if "/liege" in low_p:
                new_lbl = "Stemma reame Signore"
            elif "/heir" in low_p:
                new_lbl = "Stemma reame Erede"
            elif "/suzerain" in low_p:
                new_lbl = "Stemma reame Sovrano tributario"
            else:
                continue
        elif "/lobbyview/" in low_p and "/house/" in low_p and n.kind == WidgetKind.BUTTON_GROUP and not n.label.strip():
            house_cands = [
                (abs(ln.sort_y - n.sort_y) + abs(ln.sort_x - n.sort_x), clean_jomini_text(ln.label))
                for ln in label_nodes
                if "/tab_character/" in ln.path.lower()
                and abs(ln.sort_x - n.sort_x) <= 140.0
                and -20.0 <= (ln.sort_y - n.sort_y) <= 180.0
            ]
            house_cands = [(d, txt) for d, txt in house_cands if txt and not _is_numeric_badge(txt)]
            if house_cands:
                house_cands.sort(key=lambda item: item[0])
                new_lbl = f"Stemma Casata: {house_cands[0][1]}"
            else:
                new_lbl = "Stemma Casata"
        elif (
            not n.label.strip()
            and not n.name
            and n.interactive
            and n.kind == WidgetKind.BUTTON
            and 20.0 <= n.width <= 90.0
            and 20.0 <= n.height <= 90.0
            and map_mode_anchors
            and any(
                abs(n.sort_y - m.sort_y) <= 45.0 and 0.0 < (n.sort_x - m.sort_x) <= 180.0
                for m in map_mode_anchors
            )
        ):
            new_lbl = "Altre modalità mappa (espandi o comprimi)"
        elif (
            not n.label.strip()
            and not n.name
            and n.interactive
            and n.kind == WidgetKind.BUTTON
            and 24.0 <= n.width <= 115.0
            and 24.0 <= n.height <= 115.0
            and custom_ruler_anchors
            and any(
                20.0 <= (n.sort_y - anc.sort_y) <= 180.0
                and abs(n.sort_x - anc.sort_x) <= max(anc.width * 0.6, 400.0)
                for anc in custom_ruler_anchors
            )
        ):
            custom_ruler_cnt += 1
            anc_ref = next(
                (
                    anc
                    for anc in custom_ruler_anchors
                    if 20.0 <= (n.sort_y - anc.sort_y) <= 180.0
                    and abs(n.sort_x - anc.sort_x) <= max(anc.width * 0.6, 400.0)
                ),
                None,
            )
            if anc_ref is not None:
                anc_cx = anc_ref.client_point.x if anc_ref.client_point is not None else (anc_ref.sort_x + anc_ref.width * 0.5)
                n_cx = n.client_point.x if n.client_point is not None else (n.sort_x + n.width * 0.5)
                if anc_cx > 0.0 and abs(n_cx - anc_cx) > 1.0:
                    new_lbl = "Crea il tuo Avventuriero" if n_cx < anc_cx else "Crea la tua Famiglia Nobile"
            if not new_lbl:
                if custom_ruler_cnt == 1:
                    new_lbl = "Crea il tuo Avventuriero"
                elif custom_ruler_cnt == 2:
                    new_lbl = "Crea la tua Famiglia Nobile"
                else:
                    new_lbl = f"Crea sovrano speciale {custom_ruler_cnt}"
        else:
            for key, prefix_it, frags in _CONTEXTUAL_CHOICE_RULES:
                if any(frag in low_p for frag in frags):
                    choice_counts[key] = choice_counts.get(key, 0) + 1
                    new_lbl = f"{prefix_it} {choice_counts[key]}"
                    break

        if new_lbl:
            working[idx] = replace(n, label=new_lbl)


_RE_BRACKET_IDX = re.compile(r"\[(\d+)\]")


def _node_x_pos(n: RawNode) -> float:
    if n.sort_x != 0.0:
        return n.sort_x
    return float(n.client_point.x) if n.client_point is not None else 0.0


def _extract_bracket_index(path: str) -> int | None:
    parts = [seg for seg in (path or "").split("/") if seg]
    for seg in reversed(parts[-2:]):
        m = _RE_BRACKET_IDX.search(seg)
        if m:
            return int(m.group(1))
    return None


def _enrich_ruler_designer_nodes(working: list[RawNode]) -> None:
    """Enrich anonymous skill +/- buttons, identity/culture/faith/traits/family/age, and CoA/Appearance controls."""
    if not any(
        any(
            frag in (n.path or "").lower()
            for frag in (
                "/ruler_designer/",
                "/skills/skill_buttons/",
                "/coat_of_arms_page/",
                "/appearance_customizer_view/",
                "/faith_selection/",
                "/culture_selection/",
                "/trait_selection_panel/",
                "/dynasty_detail_input/",
                "/title_detail_input/",
                "/dynasty_customization_window/",
                "/dynasty_house_customization_window/",
                "/title_customization_window/",
                "/coa_designer",
                "/emblem_instances_panel/",
                "/details_input/",
            )
        )
        for n in working
    ):
        return

    # 1. Raggruppamento per blocchi contigui /skills/skill_buttons/skill_item (pre-ordine piatto)
    skill_blocks: list[list[tuple[int, RawNode]]] = []
    cur_block: list[tuple[int, RawNode]] = []
    has_skill_name = False
    for idx, n in enumerate(working):
        lp = (n.path or "").lower()
        if "/skills/skill_buttons/skill_item" in lp:
            if n.name == "skill_name" and has_skill_name:
                if cur_block:
                    skill_blocks.append(cur_block)
                cur_block = []
                has_skill_name = False
            if n.name == "skill_name":
                has_skill_name = True
            cur_block.append((idx, n))
        else:
            if cur_block:
                skill_blocks.append(cur_block)
                cur_block = []
                has_skill_name = False
    if cur_block:
        skill_blocks.append(cur_block)

    for blk in skill_blocks:
        s_name = ""
        s_level = ""
        s_val = ""
        s_val_pair: tuple[int, RawNode] | None = None
        btns: list[tuple[int, RawNode]] = []
        for idx, n in blk:
            if n.name == "skill_name":
                s_name = clean_jomini_text(n.label)
            elif n.name == "skill_level":
                s_level = clean_jomini_text(n.label)
            elif n.name == "skill_value":
                s_val = clean_jomini_text(n.label)
                s_val_pair = (idx, n)
            elif n.interactive and n.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP):
                btns.append((idx, n))
        if not s_name or not btns:
            continue
        details = ", ".join(p for p in (s_val, s_level) if p)
        val_x = _node_x_pos(s_val_pair[1]) if s_val_pair is not None else 0.0
        for pos, (b_idx, btn) in enumerate(btns):
            if btn.name == "decrease_skill":
                act = "Riduci"
            elif btn.name == "increase_skill":
                act = "Aumenta"
            elif s_val_pair is not None:
                bx = _node_x_pos(btn)
                if (bx != 0.0 or val_x != 0.0) and abs(bx - val_x) > 0.5:
                    act = "Riduci" if bx < val_x else "Aumenta"
                else:
                    act = "Riduci" if b_idx < s_val_pair[0] else "Aumenta"
            else:
                act = "Riduci" if pos == 0 else "Aumenta"
            lbl = f"{act} {s_name} ({details})" if details else f"{act} {s_name}"
            working[b_idx] = replace(btn, label=lbl)

    # 2. main_designer: Fede, Cultura, Dinastia/Titolo, Nome, Tratti, Famiglia, Eta'
    culture_hdr_y = 0.0
    culture_hdr_idx = -1
    for idx, n in enumerate(working):
        if "/culture_and_faith/" in (n.path or "").lower() and not n.interactive:
            txt = clean_jomini_text(n.label)
            if txt.lower() == "cultura":
                culture_hdr_y = n.sort_y if n.sort_y != 0.0 else (float(n.client_point.y) if n.client_point else 0.0)
                culture_hdr_idx = idx
                break

    faith_txts: list[str] = []
    culture_txts: list[str] = []
    age_txts: list[str] = []
    for idx, n in enumerate(working):
        lp = (n.path or "").lower()
        if n.interactive or not n.label.strip():
            continue
        txt = clean_jomini_text(n.label)
        if not txt:
            continue
        low = txt.lower()
        if "/culture_and_faith/" in lp:
            if low in ("fede", "cultura", "ritardo", "branco ritardo"):
                continue
            ny = n.sort_y if n.sort_y != 0.0 else (float(n.client_point.y) if n.client_point else 0.0)
            is_culture = (ny > culture_hdr_y > 0.0) or (culture_hdr_idx >= 0 and idx > culture_hdr_idx and not (0.0 < ny < culture_hdr_y))
            bucket = culture_txts if is_culture else faith_txts
            if txt not in bucket:
                bucket.append(txt)
        elif "/physical/age/" in lp:
            if low not in ("età", "eta") and txt not in age_txts:
                age_txts.append(txt)

    faith_summary = ", ".join(faith_txts)
    culture_summary = ", ".join(culture_txts)
    realm_btns: list[tuple[int, RawNode]] = []
    sons_btns: list[tuple[int, RawNode]] = []
    sons_val_pair: tuple[int, RawNode] | None = None
    daughters_btns: list[tuple[int, RawNode]] = []
    daughters_val_pair: tuple[int, RawNode] | None = None
    pers_t_cnt = 0
    other_t_cnt = 0
    title_edit_cnt = 0
    details_edit_cnt = 0
    copy_paste_btns: list[tuple[int, RawNode]] = []
    cam_rot_btns: list[tuple[int, RawNode]] = []

    for idx, n in enumerate(working):
        lp = (n.path or "").lower()
        if n.name == "sons_value" or (not n.interactive and "/generate_sons_amount/" in lp and clean_jomini_text(n.label).isdigit()):
            sons_val_pair = (idx, n)
        elif n.name == "daughters_value" or (not n.interactive and "/generate_daughters_amount/" in lp and clean_jomini_text(n.label).isdigit()):
            daughters_val_pair = (idx, n)
        elif n.name == "dice_icon" and "/random_name/" in lp and not n.enabled:
            working[idx] = replace(n, interactive=False)
            continue

        if n.name == "scrollbar_age" and "/physical/age/" in lp and age_txts:
            age_desc = f"{age_txts[0]} ({', '.join(age_txts[1:])})" if len(age_txts) > 1 else age_txts[0]
            working[idx] = replace(n, label=f"Età del sovrano: {age_desc}")
            continue

        if n.kind == WidgetKind.EDIT and n.interactive:
            cur_clean = clean_jomini_text(n.label).lower()
            is_generic_edit = (not cur_clean) or cur_clean == "casella di testo"
            if is_generic_edit:
                if "/main_designer/" in lp and "/name/" in lp:
                    working[idx] = replace(n, label="Nome del sovrano")
                    continue
                if "/dynasty_detail_input/" in lp and "/name_field/" in lp:
                    working[idx] = replace(n, label="Nome della dinastia")
                    continue
                if "/dynasty_detail_input/" in lp and "/motto_field/" in lp:
                    working[idx] = replace(n, label="Motto della casata")
                    continue
                if "/title_detail_input/" in lp:
                    title_edit_cnt += 1
                    working[idx] = replace(n, label="Nome del titolo" if title_edit_cnt == 1 else "Aggettivo del titolo")
                    continue
                if "/details_input/" in lp:
                    details_edit_cnt += 1
                    if "/title_customization_window/" in lp:
                        working[idx] = replace(n, label="Nome del titolo" if details_edit_cnt == 1 else "Aggettivo del titolo")
                    elif "/dynasty_house_customization_window/" in lp:
                        working[idx] = replace(n, label="Nome della casata" if details_edit_cnt == 1 else "Motto della casata")
                    else:
                        working[idx] = replace(n, label="Nome della dinastia" if details_edit_cnt == 1 else "Motto della casata")
                    continue

        if not n.interactive:
            continue

        if n.name == "reset" and "/culture_and_faith/" in lp:
            working[idx] = replace(
                n,
                label=f"Cambia Fede o Rito (attuale: {faith_summary})" if faith_summary else "Cambia Fede o Rito",
            )
            continue
        if "/culture_and_faith/" in lp and n.kind == WidgetKind.BUTTON and not n.name and not n.label.strip():
            working[idx] = replace(
                n,
                label=f"Cambia Cultura (attuale: {culture_summary})" if culture_summary else "Cambia Cultura",
            )
            continue
        if "/dynasty_house/" in lp and n.kind == WidgetKind.BUTTON and not n.name and not n.label.strip():
            working[idx] = replace(n, label="Personalizza Dinastia e Stemma")
            continue
        if "/realm/title_and_government/title/" in lp and n.kind == WidgetKind.BUTTON and not n.name and not n.label.strip():
            realm_btns.append((idx, n))
            continue
        if n.name == "random_faith_name":
            cur_f = clean_jomini_text(n.label)
            working[idx] = replace(
                n,
                label=f"Nome casuale (Fede: {cur_f})" if cur_f else "Nome casuale per fede",
            )
            continue
        if n.name == "random_culture_name":
            cur_c = clean_jomini_text(n.label)
            working[idx] = replace(
                n,
                label=f"Nome casuale (Cultura: {cur_c})" if cur_c else "Nome casuale per cultura",
            )
            continue
        if "/traits/" in lp and n.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP):
            if n.name == "add_trait_button":
                if "/personality_traits/" in lp:
                    working[idx] = replace(n, label="Aggiungi tratto di personalità")
                elif "/other_traits/" in lp:
                    working[idx] = replace(n, label="Aggiungi altro tratto")
                continue
            if not n.label.strip():
                if "/education_trait/" in lp:
                    working[idx] = replace(n, label="Cambia tratto di educazione")
                    continue
                if "/personality_traits/" in lp:
                    pers_t_cnt += 1
                    working[idx] = replace(n, label=f"Tratto di personalità {pers_t_cnt} (Rimuovi)")
                    continue
                if "/other_traits/" in lp:
                    other_t_cnt += 1
                    working[idx] = replace(n, label=f"Altro tratto {other_t_cnt} (Rimuovi)")
                    continue
        if "/generate_sons_amount/" in lp and n.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP):
            sons_btns.append((idx, n))
            continue
        if "/generate_daughters_amount/" in lp and n.kind in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP):
            daughters_btns.append((idx, n))
            continue
        if "/copy_paste_dna/" in lp and n.kind == WidgetKind.BUTTON and not n.label.strip():
            copy_paste_btns.append((idx, n))
            continue
        if "/appearance_customizer_view/" in lp and not n.label.strip():
            rot_probe = f"{n.name} {n.shortcut_hint} {n.static_tooltip} {lp}".lower()
            if any(k in rot_probe for k in ("rotate_left", "rotate left", "ruotare a sinistra", "a sinistra")):
                working[idx] = replace(n, label="Ruota a sinistra")
                continue
            if any(k in rot_probe for k in ("rotate_right", "rotate right", "ruotare a destra", "a destra")):
                working[idx] = replace(n, label="Ruota a destra")
                continue
            if any(k in rot_probe for k in ("rotate_up", "rotate up", "ruotare su", "in alto")):
                working[idx] = replace(n, label="Ruota in alto")
                continue
            if any(k in rot_probe for k in ("rotate_down", "rotate down", "ruotare verso il basso", "verso il basso", "in basso")):
                working[idx] = replace(n, label="Ruota in basso")
                continue
            if "rotate" in rot_probe or "ruota" in rot_probe or "/camera_rotation/" in lp:
                cam_rot_btns.append((idx, n))
                continue

    if realm_btns:
        realm_btns.sort(key=lambda pair: (_node_x_pos(pair[1]), pair[0]))
        working[realm_btns[0][0]] = replace(realm_btns[0][1], label="Personalizza Titolo e Stemma Reame")
        if len(realm_btns) >= 2:
            working[realm_btns[1][0]] = replace(realm_btns[1][1], label="Ripristina Titolo Storico")

    for btns_grp, val_pair, noun in (
        (sons_btns, sons_val_pair, "figli maschi"),
        (daughters_btns, daughters_val_pair, "figlie femmine"),
    ):
        if not btns_grp:
            continue
        val_txt = clean_jomini_text(val_pair[1].label) if val_pair is not None else ""
        val_x = _node_x_pos(val_pair[1]) if val_pair is not None else 0.0
        suffix = f" ({val_txt})" if val_txt else ""
        for pos, (b_idx, btn) in enumerate(btns_grp):
            if btn.name in ("decrease_amount", "decrease"):
                act = "Riduci"
            elif btn.name in ("increase_amount", "increase"):
                act = "Aumenta"
            elif val_pair is not None:
                bx = _node_x_pos(btn)
                if (bx != 0.0 or val_x != 0.0) and abs(bx - val_x) > 0.5:
                    act = "Riduci" if bx < val_x else "Aumenta"
                else:
                    act = "Riduci" if b_idx < val_pair[0] else "Aumenta"
            else:
                act = "Riduci" if pos == 0 else "Aumenta"
            working[b_idx] = replace(btn, label=f"{act} {noun}{suffix}")

    if len(copy_paste_btns) >= 2:
        copy_paste_btns.sort(key=lambda pair: (_node_x_pos(pair[1]), pair[0]))
        working[copy_paste_btns[0][0]] = replace(copy_paste_btns[0][1], label="Copia DNA negli appunti")
        working[copy_paste_btns[1][0]] = replace(copy_paste_btns[1][1], label="Incolla DNA dagli appunti")
    elif len(copy_paste_btns) == 1:
        b_idx, btn = copy_paste_btns[0]
        lbl = "Copia DNA negli appunti" if "copy" in btn.name.lower() else "Incolla DNA dagli appunti"
        working[b_idx] = replace(btn, label=lbl)

    if cam_rot_btns:
        rot_labels = ("Ruota a sinistra", "Ruota a destra", "Ruota in alto", "Ruota in basso")
        for pos, (b_idx, btn) in enumerate(cam_rot_btns):
            lbl = (
                rot_labels[pos]
                if len(cam_rot_btns) == len(rot_labels)
                else f"Ruota visuale {pos + 1}"
            )
            working[b_idx] = replace(btn, label=lbl)

    # 2b. appearance_customizer_view: blocchi /gene_entry/ (scrollbar_morph_gene & vbox_color_picker)
    gene_blocks: list[list[tuple[int, RawNode]]] = []
    cur_gblk: list[tuple[int, RawNode]] = []
    for idx, n in enumerate(working):
        lp = (n.path or "").lower()
        if "/gene_entry/" in lp:
            if cur_gblk and not n.interactive and n.label.strip() and not clean_jomini_text(n.label).isdigit() and any(
                bn.name == "scrollbar_morph_gene" for _, bn in cur_gblk
            ):
                gene_blocks.append(cur_gblk)
                cur_gblk = []
            cur_gblk.append((idx, n))
        else:
            if cur_gblk:
                gene_blocks.append(cur_gblk)
                cur_gblk = []
    if cur_gblk:
        gene_blocks.append(cur_gblk)

    for gblk in gene_blocks:
        g_name = ""
        g_val = ""
        for _, gn in gblk:
            if gn.name == "scrollbar_morph_gene" or gn.kind == WidgetKind.SLIDER:
                continue
            txt = clean_jomini_text(gn.label)
            if not txt:
                continue
            if txt.isdigit() and not g_val:
                g_val = txt
            elif not g_name and not gn.interactive:
                g_name = txt
            elif not g_name and txt != "Parametro aspetto":
                g_name = txt
        if not g_name:
            continue
        for g_idx, gn in gblk:
            glp = (gn.path or "").lower()
            if gn.name == "scrollbar_morph_gene":
                working[g_idx] = replace(gn, label=f"{g_name}: {g_val}" if g_val else g_name)
            elif "/vbox_color_picker/" in glp and gn.interactive and not gn.label.strip():
                working[g_idx] = replace(gn, label=f"Selettore colore: {g_name}")

    # 3. Editor Stemma (coat_of_arms_page e finestre host CoA)
    emblem_cat = ""
    for n in working:
        lp = (n.path or "").lower()
        if "/emblem_texture_categories/" in lp or n.name == "emblem_texture_categories":
            cand_cat = clean_jomini_text(n.label)
            if cand_cat:
                emblem_cat = cand_cat
                break

    pag_btns: list[tuple[int, RawNode]] = []
    grid_counters: dict[str, int] = {}
    for idx, n in enumerate(working):
        if not n.interactive or n.kind not in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP):
            continue
        lp = (n.path or "").lower()
        if "/emblem_instances_panel/" in lp and "/color_button_tabs/" in lp and clean_jomini_text(n.label).lower() == "emblemi":
            working[idx] = replace(n, label="Galleria emblemi")
            continue
        if "/emblem_selection/" in lp and "/emblem_instances/" not in lp and not n.name and not n.label.strip():
            pag_btns.append((idx, n))
            continue
        if "/coa_designer_top_left_buttons/" in lp and not n.name and not n.label.strip():
            working[idx] = replace(n, label="Copia stemma negli appunti")
            continue
        if "/dynasty_detail_input/" in lp and "/name_field/" in lp and not n.name and not n.label.strip():
            working[idx] = replace(n, label="Nome dinastia casuale")
            continue
        if "/details_input/" in lp and "/name_field/" in lp and not n.name and not n.label.strip():
            working[idx] = replace(n, label="Nome casuale")
            continue
        if "/detail_emblem_list/" in lp and "/emblem_instances_scrollbox/" not in lp and not n.name and not n.label.strip():
            working[idx] = replace(n, label="Aggiungi livello emblema")
            continue
        if "/emblem_instances_scrollbox/" in lp and n.name not in DECORATIVE_WIDGET_NAMES:
            base_lbl = clean_jomini_text(n.label)
            if not base_lbl:
                b_idx = _extract_bracket_index(n.path)
                if b_idx is not None:
                    num = b_idx + 1
                else:
                    grid_counters["detail_slot"] = grid_counters.get("detail_slot", 0) + 1
                    num = grid_counters["detail_slot"]
                base_lbl = f"Livello emblema {num}"
            if "invio modifica" not in base_lbl.lower():
                working[idx] = replace(n, label=f"{base_lbl} (Invio modifica, Maiusc+Invio rimuovi)")
            continue
        if "/emblem_textures_scrollbox/" in lp and n.name not in DECORATIVE_WIDGET_NAMES:
            if n.label.strip():
                continue
            b_idx = _extract_bracket_index(n.path)
            if b_idx is not None:
                num = b_idx + 1
            else:
                grid_counters["emblem"] = grid_counters.get("emblem", 0) + 1
                num = grid_counters["emblem"]
            lbl = f"Emblema {num} ({emblem_cat})" if emblem_cat else f"Emblema {num}"
            working[idx] = replace(n, label=lbl)
            continue
        if "/patterns_scrollbox/" in lp and n.name not in DECORATIVE_WIDGET_NAMES:
            if n.label.strip():
                continue
            b_idx = _extract_bracket_index(n.path)
            if b_idx is not None:
                num = b_idx + 1
            else:
                grid_counters["pattern"] = grid_counters.get("pattern", 0) + 1
                num = grid_counters["pattern"]
            working[idx] = replace(n, label=f"Modello sfondo {num}")
            continue
        if "/emblem_layouts_scrollbox/" in lp and n.name not in DECORATIVE_WIDGET_NAMES:
            if n.label.strip():
                continue
            b_idx = _extract_bracket_index(n.path)
            if b_idx is not None:
                num = b_idx + 1
            else:
                grid_counters["layout"] = grid_counters.get("layout", 0) + 1
                num = grid_counters["layout"]
            working[idx] = replace(n, label=f"Disposizione emblemi {num}")
            continue
        if "/color_selections/" in lp and n.name not in DECORATIVE_WIDGET_NAMES:
            if n.label.strip():
                continue
            b_idx = _extract_bracket_index(n.path)
            if b_idx is not None:
                num = b_idx + 1
            else:
                grid_counters["color"] = grid_counters.get("color", 0) + 1
                num = grid_counters["color"]
            working[idx] = replace(n, label=f"Colore tavolozza {num}")
            continue
        if "/emblem_instances/" in lp and n.name not in DECORATIVE_WIDGET_NAMES:
            if n.label.strip():
                continue
            b_idx = _extract_bracket_index(n.path)
            if b_idx is not None:
                num = b_idx + 1
            else:
                grid_counters["slot"] = grid_counters.get("slot", 0) + 1
                num = grid_counters["slot"]
            working[idx] = replace(n, label=f"Slot emblema {num}")

    if len(pag_btns) >= 2:
        pag_btns.sort(key=lambda pair: (_node_x_pos(pair[1]), pair[0]))
        working[pag_btns[0][0]] = replace(pag_btns[0][1], label="Pagina emblemi precedente")
        working[pag_btns[-1][0]] = replace(pag_btns[-1][1], label="Pagina emblemi successiva")


def _label_remaining_unlabeled_controls(working: list[RawNode]) -> None:
    """Assign fallback choice/tab labels to remaining unlabeled controls so include_labels=False never drops them."""
    rem_opt_cnt = 0
    rem_tab_cnt = 0
    for idx, n in enumerate(working):
        if not n.interactive or n.label.strip():
            continue
        if n.kind not in (WidgetKind.BUTTON, WidgetKind.BUTTON_GROUP, WidgetKind.TAB):
            continue
        if n.name in DECORATIVE_WIDGET_NAMES or n.name.endswith("_shortcut") or resolve_fallback_label(n.name):
            continue
        lp = n.path.lower()
        if (
            "/search_controls/" in lp
            or "/holding_view_buildings_area/" in lp
            or "/holding_view/cpdxguiwindow/" in lp
            or "/interaction_widget/" in lp
            or "/interaction_widget[" in lp
            or "/character_interaction_menu_window/" in lp
            or "/trade_market_window/" in lp
            or "/trade_window/" in lp
            or "/trade_route_planner_window/" in lp
            or "/window_trade_good/" in lp
            or "/barter_window/" in lp
            or "/trade_market_interaction_window/" in lp
            or "/build_queue_window/" in lp
            or "/holding_type_selection_view/" in lp
        ):
            continue
        if (0.0 < n.width < 18.0) or (0.0 < n.height < 18.0):
            continue
        if not n.name and (
            (n.width >= 1500.0 and n.height >= 800.0)
            or (n.sort_x <= 12.0 and n.sort_y <= 12.0 and n.width >= 1100.0 and n.height >= 650.0)
        ):
            continue
        if n.width == 0.0 and n.height == 0.0 and not lp:
            continue
        if n.kind == WidgetKind.TAB:
            rem_tab_cnt += 1
            working[idx] = replace(n, label=f"Scheda {rem_tab_cnt}")
        else:
            rem_opt_cnt += 1
            working[idx] = replace(n, label=f"Opzione {rem_opt_cnt}")


def _pair_sibling_checkbox_labels(working: list[RawNode]) -> list[RawNode]:
    """Pair unlabeled/generic TOGGLE checkboxes with sibling CPdxGuiTextbox labels on the same HBox row."""
    consumed_idxs: set[int] = set()
    changed = False
    for idx, n in enumerate(working):
        if not n.interactive or n.kind != WidgetKind.TOGGLE:
            continue
        cur_lbl = clean_jomini_text(n.label).strip()
        if cur_lbl and cur_lbl.lower() != "casella di spunta":
            continue
        parent = n.path.rsplit("/", 1)[0]
        grand = parent.rsplit("/", 1)[0] if "/" in parent else ""
        best: tuple[int, float, float, int, str] | None = None
        for l_idx, ln in enumerate(working):
            if l_idx in consumed_idxs or ln.interactive or ln.kind != WidgetKind.LABEL or not ln.label.strip():
                continue
            ln_parent = ln.path.rsplit("/", 1)[0]
            if ln_parent == parent:
                prio = 0
            elif grand and ln_parent.startswith(grand + "/") and any(
                seg in grand.lower() for seg in ("/multiple_selection_options", "/options_grid", "/option")
            ):
                prio = 1
            else:
                continue
            dy = abs(ln.sort_y - n.sort_y)
            both_zero = n.sort_y == 0.0 and ln.sort_y == 0.0
            if not both_zero and dy > 24.0:
                continue
            dx = ln.sort_x - n.sort_x
            if not both_zero and (n.sort_x > 0.0 or ln.sort_x > 0.0) and dx < -30.0:
                continue
            txt = clean_jomini_text(ln.label)
            if not txt:
                continue
            score = (prio, dy, abs(dx), l_idx, txt)
            if best is None or score[:3] < best[:3]:
                best = score
        if best is not None:
            _, _, _, used_idx, txt = best
            working[idx] = replace(n, label=txt)
            consumed_idxs.add(used_idx)
            changed = True
    if not consumed_idxs and not changed:
        return working
    return [n for i, n in enumerate(working) if i not in consumed_idxs]


_SPECIALIZED_BG_SKIP_PATHS: tuple[str, ...] = (
    "/character_window/",
    "/holding_view/",
    "/holding_type_selection_view/",
    "/build_queue_window/",
    "/title_view_window/",
    "/my_realm_window/",
    "/trade_market_window/",
    "/trade_window/",
    "/trade_route_planner_window/",
    "/window_trade_good/",
    "/barter_window/",
    "/trade_market_interaction_window/",
    "/marriage_interaction_window/",
    "/find_title_view/",
    "/interaction_widget/",
    "/interaction_widget[",
    "/character_interaction_menu_window/",
    "/characters_grid/",
)


def _pair_sibling_button_group_labels(working: list[RawNode]) -> None:
    """Pair unlabeled interactive BUTTON_GROUP nodes in generic windows with same-parent HBox static labels."""
    for idx, n in enumerate(working):
        if not n.interactive or n.kind != WidgetKind.BUTTON_GROUP or n.label.strip():
            continue
        if n.name in DECORATIVE_WIDGET_NAMES or resolve_fallback_label(n.name):
            continue
        lp = n.path.lower()
        if any(frag in lp for frag in _SPECIALIZED_BG_SKIP_PATHS):
            continue
        parent = n.path.rsplit("/", 1)[0]
        if not parent:
            continue
        matches: list[tuple[float, int, str]] = []
        for l_idx, ln in enumerate(working):
            if ln.interactive or ln.kind != WidgetKind.LABEL or not ln.label.strip():
                continue
            if ln.path.rsplit("/", 1)[0] != parent:
                continue
            both_zero = n.sort_y == 0.0 and ln.sort_y == 0.0
            dy = abs(ln.sort_y - n.sort_y)
            if not both_zero and dy > 24.0:
                continue
            dx = ln.sort_x - n.sort_x
            if not both_zero and (n.sort_x > 0.0 or ln.sort_x > 0.0) and dx < -10.0:
                continue
            txt = clean_jomini_text(ln.label)
            if txt:
                matches.append((ln.sort_x, l_idx, txt))
        if matches:
            matches.sort(key=lambda t: (t[0], t[1]))
            uniq = list(dict.fromkeys(m[2] for m in matches))[:3]
            if uniq:
                working[idx] = replace(n, label=", ".join(uniq))


_COURT_AMENITY_KEYS: tuple[tuple[str, str], ...] = (
    ("court_amenity_fashion", "Comodità Moda"),
    ("court_amenity_lodgings", "Comodità Alloggi"),
    ("court_amenity_dining", "Comodità Cibo"),
    ("court_amenity_servants", "Comodità Servitù"),
)


def _domicile_bookmark_label(n: RawNode) -> str:
    """Resolve a descriptive Italian label for domicile_window vertical bookmark tabs via tooltip/shortcut/path."""
    probe = f"{n.static_tooltip} {n.shortcut_hint} {n.path}".lower()
    if "panoram" in probe or "overview" in probe:
        return "Panoramica"
    if "patron" in probe or "contact" in probe or "contatt" in probe or "mecenat" in probe:
        return "Patroni"
    if "seguac" in probe or "follower" in probe:
        return "Seguaci"
    if "discepol" in probe or "disciple" in probe or "anzian" in probe:
        return "Discepoli"
    if "debitor" in probe or "debtor" in probe:
        return "Debitori"
    if "manufatt" in probe or "artifact" in probe or "artefatt" in probe:
        return "Manufatti"
    sc = (n.shortcut_hint or "").strip().lower()
    if sc == "tab_1" or sc.endswith((" più 1", "+1")):
        return "Panoramica"
    if sc == "tab_2" or sc.endswith((" più 2", "+2")):
        return "Patroni"
    if sc == "tab_3" or sc.endswith((" più 3", "+3")):
        return "Seguaci"
    return "Scheda Domicilio"


def _enrich_treasury_budget_steppers(working: list[RawNode]) -> None:
    """Enrich '<' and '>' steppers inside window_treasury_budget_change with row category and current value."""
    treasury_labels = [
        n
        for n in working
        if "/window_treasury_budget_change/" in (n.path or "").lower()
        and not n.interactive
        and n.label.strip()
        and n.label.strip() not in ("<", ">")
    ]
    if not treasury_labels:
        return
    for idx, n in enumerate(working):
        lp = (n.path or "").lower()
        if "/window_treasury_budget_change/" not in lp or not n.interactive:
            continue
        cur = n.label.strip()
        nlow = n.name.lower()
        if cur == "<" or "decrease" in nlow:
            act = "Riduci bilancio"
        elif cur == ">" or "increase" in nlow:
            act = "Aumenta bilancio"
        else:
            continue
        tol_y = max(28.0, n.height * 0.6)
        row_lbls = [
            ln
            for ln in treasury_labels
            if abs(ln.sort_y - n.sort_y) <= tol_y or (n.sort_y == 0.0 and ln.sort_y == 0.0)
        ]
        row_lbls.sort(key=lambda ln: (_node_x_pos(ln), ln.sort_y))
        pct_vals: list[str] = []
        other_num_vals: list[str] = []
        cat_candidates: list[str] = []
        for ln in row_lbls:
            txt = clean_jomini_text(ln.label)
            if not txt:
                continue
            if "%" in txt:
                pct_vals.append(txt)
            elif any(ch.isdigit() for ch in txt) and not any(ch.isalpha() for ch in txt) and len(txt) <= 16:
                other_num_vals.append(txt)
            elif any(ch.isalpha() for ch in txt):
                cat_candidates.append(txt)
            elif any(ch.isdigit() for ch in txt) and len(txt) <= 16:
                other_num_vals.append(txt)
        cat_txt = cat_candidates[0] if cat_candidates else ""
        val_txt = pct_vals[0] if pct_vals else (other_num_vals[0] if other_num_vals else "")
        if cat_txt and val_txt:
            lbl = f"{act}: {cat_txt} ({val_txt})"
        elif cat_txt:
            lbl = f"{act}: {cat_txt}"
        elif val_txt:
            lbl = f"{act} ({val_txt})"
        else:
            lbl = act
        working[idx] = replace(n, label=lbl)


def _enrich_royal_court_amenity_radios(working: list[RawNode]) -> None:
    """Number the 5 radio buttons of each court amenity tier inside royal_court_window."""
    groups: dict[str, list[tuple[int, RawNode]]] = {}
    for idx, n in enumerate(working):
        lp = (n.path or "").lower()
        if "/royal_court_window/" not in lp or not n.interactive:
            continue
        if n.name not in ("button_radio", "button_checkbox") and "radio" not in n.name.lower():
            continue
        for key, title in _COURT_AMENITY_KEYS:
            if (
                f"/{key}/" in lp
                or lp.endswith(f"/{key}/button_radio")
                or lp.endswith(f"/{key}/button_checkbox")
            ):
                groups.setdefault(title, []).append((idx, n))
                break
    for title, items in groups.items():
        items.sort(key=lambda pair: (_node_x_pos(pair[1]), pair[0]))
        for level, (idx, node) in enumerate(items, 1):
            cur = node.label.strip().lower()
            if not cur or cur in (
                "button_radio",
                "button_checkbox",
                "casella di spunta",
                "seleziona elemento",
                title.lower(),
            ):
                working[idx] = replace(node, label=f"{title}: livello {level}")


def _cluster_tax_slot_groups(
    raw_items: list[tuple[int, RawNode]],
) -> list[list[tuple[int, RawNode]]]:
    """Group tax-slot buttons by indexed card prefix when present, otherwise by relative Y proximity (<= 16px)."""
    by_card: dict[str, list[tuple[int, RawNode]]] = {}
    unindexed: list[tuple[int, RawNode]] = []
    for idx, n in raw_items:
        card = _grid_card_prefix(n.path)
        if card:
            by_card.setdefault(card, []).append((idx, n))
        else:
            unindexed.append((idx, n))

    groups = list(by_card.values())
    if unindexed:
        unindexed.sort(key=lambda pair: (pair[1].sort_y, _node_x_pos(pair[1]), pair[0]))
        cur_group: list[tuple[int, RawNode]] = []
        anchor_y = 0.0
        for item in unindexed:
            y = item[1].sort_y
            if not cur_group or abs(y - anchor_y) <= 16.0:
                if not cur_group:
                    anchor_y = y
                cur_group.append(item)
            else:
                groups.append(cur_group)
                cur_group = [item]
                anchor_y = y
        if cur_group:
            groups.append(cur_group)
    return groups


def _enrich_tax_slot_round_buttons(working: list[RawNode]) -> None:
    """Disambiguate round action buttons inside window_manage_tax_slots by container path and tooltip."""
    collector_raw: list[tuple[int, RawNode]] = []
    taxpayer_raw: list[tuple[int, RawNode]] = []
    for idx, n in enumerate(working):
        lp = (n.path or "").lower()
        if "/window_manage_tax_slots/" not in lp or not n.interactive:
            continue
        cur = n.label.strip().lower()
        if n.name not in ("", "button_round") or cur not in ("", "button_round", "seleziona elemento"):
            continue
        if n.name == "" and n.kind != WidgetKind.BUTTON:
            continue
        if "/tax_collector_slot_item/" in lp or ("/tax_slot_list/" in lp and "/taxpayer_box/" not in lp):
            collector_raw.append((idx, n))
        elif "/taxpayer_box/" in lp or "/tax_slot_info/" in lp:
            taxpayer_raw.append((idx, n))

    for items in _cluster_tax_slot_groups(collector_raw):
        items.sort(key=lambda pair: (_node_x_pos(pair[1]), pair[0]))
        for pos, (idx, node) in enumerate(items):
            tip_probe = f"{node.static_tooltip} {node.shortcut_hint}".lower()
            low_path = (node.path or "").lower()
            if any(k in tip_probe for k in ("remove", "rimuovi", "licenzia", "dismiss", "fuoco")) or "/remove" in low_path:
                lbl = "Rimuovi esattore"
            elif any(k in tip_probe for k in ("replace", "assign", "sostitu", "assegna")) or "/replace" in low_path:
                lbl = "Sostituisci esattore"
            elif pos == 0:
                lbl = "Sostituisci esattore"
            else:
                lbl = "Rimuovi esattore"
            working[idx] = replace(node, label=lbl)

    for items in _cluster_tax_slot_groups(taxpayer_raw):
        items.sort(key=lambda pair: (_node_x_pos(pair[1]), pair[0]))
        for pos, (idx, node) in enumerate(items):
            tip_probe = f"{node.static_tooltip} {node.shortcut_hint}".lower()
            low_path = (node.path or "").lower()
            if any(k in tip_probe for k in ("obligation", "decree", "obblig", "decret")) or any(
                k in low_path for k in ("/obligation", "/decree")
            ):
                lbl = "Obblighi esattoria"
            elif any(
                k in tip_probe for k in ("vassal", "manage", "gestisci", "gestione", "vassall", "contribuent", "taxpayer")
            ) or any(k in low_path for k in ("/vassal", "/assigned_vassals")):
                lbl = "Gestisci vassalli esattoria"
            else:
                lbl = "Obblighi esattoria" if pos == 0 else "Gestisci vassalli esattoria"
            working[idx] = replace(node, label=lbl)


def _enrich_dlc_and_florin_controls(working: list[RawNode]) -> None:
    """Apply deterministic control labeling for Treasury, Royal Court amenities, Tax Slots, and Domicile bookmarks."""
    has_treasury = False
    has_court = False
    has_tax = False
    for idx, n in enumerate(working):
        lp = (n.path or "").lower()
        if "/window_treasury_budget_change/" in lp:
            has_treasury = True
        if "/royal_court_window/" in lp:
            has_court = True
        if "/window_manage_tax_slots/" in lp:
            has_tax = True
        if "/domicile_window/" in lp and n.interactive:
            sc_low = (n.shortcut_hint or "").strip().lower()
            is_bookmark = (
                n.name == "button_tab_vertical_bookmark"
                or "/bookmarks" in lp
                or (
                    not n.name
                    and (
                        n.kind == WidgetKind.TAB
                        or sc_low.startswith("tab_")
                        or sc_low.endswith((" più 1", " più 2", " più 3", "+1", "+2", "+3"))
                        or _domicile_bookmark_label(n) != "Scheda Domicilio"
                    )
                )
            )
            if is_bookmark:
                cur = n.label.strip().lower()
                if (
                    not cur
                    or cur in ("button_tab_vertical_bookmark", "apri o chiudi voce", "seleziona elemento")
                    or cur.startswith("scheda")
                ):
                    working[idx] = replace(n, label=_domicile_bookmark_label(n))
        elif n.interactive and not n.label.strip():
            sc = (n.shortcut_hint or "").strip().lower()
            tip = (n.static_tooltip or "").lower()
            if sc == "mass_directives" or ("/my_realm_window/" in lp and sc in ("alt più d", "alt+d")):
                working[idx] = replace(n, label="Direttive di massa ai vassalli")
            elif "give_vassal_directive" in tip or (
                "direttiv" in tip
                and any(root in lp for root in ("/my_realm_window/", "/government_administration_window/", "/admin_vassal_detail"))
            ):
                working[idx] = replace(n, label="Impartisci direttiva al vassallo")

    if has_treasury:
        _enrich_treasury_budget_steppers(working)
    if has_court:
        _enrich_royal_court_amenity_radios(working)
    if has_tax:
        _enrich_tax_slot_round_buttons(working)


def enrich_and_aggregate_nodes(nodes: tuple[RawNode, ...]) -> tuple[RawNode, ...]:
    """Enrich unlabeled portraits/traits/steppers/buttons and fold list-row labels onto row controls."""
    if not nodes:
        return ()
    working: list[RawNode] = []
    alert_idx = 0
    diplo_idx = 0
    for n in nodes:
        if n.name in DECORATIVE_WIDGET_NAMES:
            continue
        lbl = n.label.strip()
        if n.name == "action_icon" and n.interactive:
            if "/diplomatic_items/" in (n.path or "").lower():
                if not lbl or lbl == "Offerta diplomatica":
                    diplo_idx += 1
                    lbl = f"Offerta diplomatica {diplo_idx}"
            elif not lbl or lbl == "Avviso importante":
                alert_idx += 1
                lbl = f"Avviso importante {alert_idx}"
        elif not lbl:
            if n.kind == WidgetKind.PORTRAIT and "/characters_grid/" not in n.path:
                lbl = _resolve_portrait_label(n, nodes)
            elif n.kind != WidgetKind.PORTRAIT:
                lbl = resolve_fallback_label(n.name) or resolve_path_fallback(n.path)
        working.append(replace(n, label=lbl) if lbl != n.label else n)

    working = _aggregate_character_grid_cards(working)
    working = _aggregate_court_position_cards(working)
    working = _absorb_councillor_card_labels(working)
    working = _dedupe_and_label_character_traits(working)
    _enrich_ruler_designer_nodes(working)
    _label_contextual_icon_buttons(working)
    _enrich_dlc_and_florin_controls(working)
    _label_stepper_pairs(working)
    working = _pair_sibling_checkbox_labels(working)
    working = _aggregate_list_rows(working)
    _pair_sibling_button_group_labels(working)
    _label_remaining_unlabeled_controls(working)
    return tuple(working)
