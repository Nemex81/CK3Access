"""Political information requested from a character sheet. UI owns all state."""
from dataclasses import dataclass, replace
from concurrent.futures import Future
import re
from threading import Event, Thread
from time import monotonic
from typing import Any

from .models import ProviderStatus, ScreenZone, UISnapshot, WidgetKind, WidgetNode
from .opening_summary import build_opening_summary

_AUTO_LOAD_DEBOUNCE_S = 0.40


@dataclass(frozen=True)
class RealmBorderEntry:
    neighbor_char_id: int
    neighbor_name: str
    neighbor_title_key: str
    neighbor_title_name: str
    border_county_keys: tuple[str, ...]
    border_county_names: tuple[str, ...]
    neighbor_realm_size: int = 0
    neighbor_age: int | None = None
    relation_kind: str = ""
    is_maritime: bool = False
    direction: str = ""


@dataclass(frozen=True)
class VassalTerritoryEntry:
    vassal_char_id: int
    vassal_name: str
    county_keys: tuple[str, ...]
    county_names: tuple[str, ...]


@dataclass(frozen=True)
class CharacterRealmIntel:
    subject_char_id: int
    borders: tuple[RealmBorderEntry, ...]
    vassals: tuple[VassalTerritoryEntry, ...]
    partial: bool = False
    sea_borders: tuple[RealmBorderEntry, ...] = ()
    own_county_keys: tuple[str, ...] = ()
    own_county_names: tuple[str, ...] = ()
    coastal_county_names: tuple[str, ...] = ()
    total_realm_counties: int = 0


def _button(dialog, zone, name, label, tip, index, used):
    wid = (dialog.dialog_id ^ (0xB0AD00 + index)) & 0x7FFFFFFFFFFFFFFF
    while not wid or wid in used:
        wid += 1
    used.add(wid)
    return WidgetNode(
        widget_id=wid,
        name=name,
        class_name="CPdxGuiPushButton",
        kind=WidgetKind.BUTTON,
        label=label,
        tooltip=tip,
        has_tooltip=True,
        zone_key=zone,
        path=f"/character_window/{dialog.subject_char_id}/{zone}/synthetic_{index}",
    )


def _info_label(dialog, zone, name, label, tip, index, used):
    wid = (dialog.dialog_id ^ (0xB0AD00 + index)) & 0x7FFFFFFFFFFFFFFF
    while not wid or wid in used:
        wid += 1
    used.add(wid)
    return WidgetNode(
        widget_id=wid,
        name=name,
        class_name="CPdxGuiTextbox",
        kind=WidgetKind.LABEL,
        label=label,
        tooltip=tip,
        has_tooltip=bool(tip),
        interactive=False,
        client_point=None,
        zone_key=zone,
        path=f"/character_window/{dialog.subject_char_id}/{zone}/synthetic_{index}",
    )


def _brief(names, limit):
    rest = len(names) - limit
    return ", ".join(names[:limit]) + (f" e altre {rest}" if rest > 0 else "")


def _vassals(zone, intel):
    by_id = {v.vassal_char_id: v for v in intel.vassals if v.vassal_char_id}
    items = []
    for item in zone.items:
        v = by_id.get(item.character_id)
        if item.name.startswith("open_vassals_tab_proxy:"):
            if "territori mappati" not in item.tooltip and by_id:
                summary = ". ".join(f"{v.vassal_name}, {len(v.county_names)}" for v in intel.vassals[:4])
                partial_note = " Dati parziali." if intel.partial else ""
                count_note = f", {len(by_id)} vassalli con territori mappati"
                new_label = item.label if "territori mappati" in item.label else item.label + count_note
                item = replace(
                    item,
                    label=new_label,
                    tooltip=f"{item.tooltip} Vassalli con territori mappati, {len(by_id)}. {summary}.{partial_note}",
                    has_tooltip=True,
                )
        elif v and v.county_names and ", Territori:" not in item.label:
            detail = ", Territori: " + _brief(v.county_names, 4)
            item = replace(item, label=item.label + detail, tooltip=item.tooltip + detail, has_tooltip=True)
        items.append(item)
    return replace(zone, items=tuple(items))


def _format_border_meta(b: RealmBorderEntry) -> str:
    bits: list[str] = []
    if b.relation_kind:
        bits.append(b.relation_kind)
    if b.neighbor_age is not None:
        bits.append(f"{b.neighbor_age} anni")
    if b.neighbor_realm_size > 0:
        bits.append("1 contea" if b.neighbor_realm_size == 1 else f"{b.neighbor_realm_size} contee")
    if b.direction:
        bits.append(f"a {b.direction}")
    return f" ({', '.join(bits)})" if bits else ""


def _build_border_details(
    dialog,
    group_key: str,
    group_label: str,
    county_names: tuple[str, ...],
    title: str,
    used: set[int],
    seed_idx: int,
    *,
    is_maritime: bool = False,
) -> tuple[WidgetNode, ...]:
    det: list[WidgetNode] = []
    prefix = "Contea oltremare" if is_maritime else "Contea di confine"
    for j, cname in enumerate(county_names):
        clean_c = cname.strip().replace("|", " ")
        if not clean_c:
            continue
        btn = _button(
            dialog,
            "entity_focus",
            f"synthetic_border_county:{clean_c}|{title}",
            f"{prefix}: {clean_c}, Invio per cercare",
            f"{clean_c}. Invio apre Trova Titolo.",
            seed_idx + j,
            used,
        )
        det.append(replace(btn, group_key=group_key, group_label=group_label))
    if title:
        tbtn = _button(
            dialog,
            "entity_focus",
            f"synthetic_border_county:{title}|{title}",
            f"Cerca titolo governante: {title}",
            f"{title}. Invio apre Trova Titolo.",
            seed_idx + len(county_names) + 1,
            used,
        )
        det.append(replace(tbtn, group_key=group_key, group_label=group_label))
    return tuple(det)


def enrich_character_window_realm_intel(dialog, intel):
    if (
        dialog.screen_key != "character_window"
        or not intel
        or not dialog.subject_char_id
        or dialog.subject_char_id != intel.subject_char_id
    ):
        return dialog
    zones = [_vassals(z, intel) if z.key in ("vassals", "relations_and_court") else z for z in dialog.zones]
    has_borders = any(
        w.name.startswith(("synthetic_border:", "synthetic_sea_border:")) or w.name == "synthetic_borders_empty"
        for w in dialog.all_items
    )
    new_entity_details: list[tuple[str, tuple[WidgetNode, ...]]] = list(getattr(dialog, "entity_details", ()) or ())
    if not has_borders:
        used = {w.widget_id for w in dialog.all_items}
        items: list[WidgetNode] = []
        idx_seq = 0
        total_borders = len(intel.borders)
        total_sea = len(intel.sea_borders)
        partial_suffix = " (dati parziali)" if intel.partial else ""

        # Summary card when realm county / maritime data are available
        if intel.total_realm_counties > 0 or intel.coastal_county_names or total_sea > 0:
            sum_bits: list[str] = []
            if intel.total_realm_counties > 0:
                direct = len(intel.own_county_names)
                vassal_c = max(0, intel.total_realm_counties - direct)
                sum_bits.append(f"{intel.total_realm_counties} contee totali ({direct} personali, {vassal_c} vassalli)")
            if intel.coastal_county_names:
                sum_bits.append(f"{len(intel.coastal_county_names)} contee costiere")
            else:
                sum_bits.append("nessun confine marittimo")
            sum_bits.append(f"{total_borders} vicini terrestri")
            sum_bits.append(f"{total_sea} vicini oltremare")
            items.append(
                _info_label(
                    dialog,
                    "realm_controls",
                    "synthetic_realm_summary",
                    f"Riepilogo Territori: {', '.join(sum_bits)}{partial_suffix}",
                    ", ".join(sum_bits),
                    idx_seq,
                    used,
                )
            )
            idx_seq += 1

        # Coastal counties Master-Detail group
        if intel.coastal_county_names:
            first_coast = intel.coastal_county_names[0].strip().replace("|", " ")
            gk_coast = "realm_coastal"
            lbl_coast = f"Confini marittimi del reame: {len(intel.coastal_county_names)} contee costiere ({_brief(intel.coastal_county_names, 4)})"
            tip_coast = f"Contee costiere: {', '.join(intel.coastal_county_names)}. Control più Freccia Destra per elenco completo."
            c_btn = _button(dialog, "realm_controls", f"synthetic_own_county:{first_coast}|", lbl_coast, tip_coast, idx_seq, used)
            items.append(replace(c_btn, group_key=gk_coast, group_label="Confini marittimi"))
            idx_seq += 1
            coast_det = _build_border_details(
                dialog, gk_coast, "Confini marittimi", intel.coastal_county_names, "", used, 5000, is_maritime=True
            )
            if coast_det:
                new_entity_details.append((gk_coast, coast_det))

        if total_borders:
            shown = intel.borders[:25]
            for i, b in enumerate(shown):
                county = next((x.strip() for x in b.border_county_names if x.strip()), "").replace("|", " ")
                title = b.neighbor_title_name.strip().replace("|", " ")
                desc = ", ".join(filter(None, (b.neighbor_name, title or b.neighbor_title_key.replace("_", " "))))
                meta_txt = _format_border_meta(b)
                label = f"Confine con {desc}{meta_txt}: {_brief(b.border_county_names, 3)}"
                tip = (
                    f"{desc}{meta_txt}. {', '.join(b.border_county_names)}. "
                    f"Invio apre Trova Titolo sulla contea {county}. "
                    f"Shift più Invio apre Trova Titolo sul governante ({title or county}). "
                    "Control più Freccia Destra per tutte le contee."
                )
                if i == 0 and intel.partial:
                    tip = f"Dati parziali. {tip}"
                if i == len(shown) - 1 and total_borders > 25:
                    extra = f" Mostrati i primi 25 di {total_borders} vicini."
                    label += extra
                    tip += extra
                gk = f"realm_border_{i}"
                btn = _button(dialog, "realm_controls", f"synthetic_border:{county}|{title}", label, tip, idx_seq, used)
                items.append(replace(btn, group_key=gk, group_label=desc or f"Confine {i + 1}"))
                idx_seq += 1
                det = _build_border_details(
                    dialog, gk, desc or f"Confine {i + 1}", b.border_county_names, title, used, 1000 + i * 50
                )
                if det:
                    new_entity_details.append((gk, det))
        elif not total_sea:
            empty_label = f"Nessun confine terrestre rilevato{partial_suffix}"
            empty_tip = "Nessun territorio confinante rilevato per questo personaggio." + (
                " Lettura parziale." if intel.partial else ""
            )
            items.append(_info_label(dialog, "realm_controls", "synthetic_borders_empty", empty_label, empty_tip, idx_seq, used))
            idx_seq += 1

        # Overseas maritime neighbors Master-Detail
        if total_sea:
            shown_sea = intel.sea_borders[:25]
            for i, sb in enumerate(shown_sea):
                county = next((x.strip() for x in sb.border_county_names if x.strip()), "").replace("|", " ")
                title = sb.neighbor_title_name.strip().replace("|", " ")
                desc = ", ".join(filter(None, (sb.neighbor_name, title or sb.neighbor_title_key.replace("_", " "))))
                meta_txt = _format_border_meta(sb)
                label = f"Vicino oltremare: {desc}{meta_txt}: confini marittimi verso {_brief(sb.border_county_names, 3)}"
                tip = (
                    f"{desc}{meta_txt}. Coste vicine: {', '.join(sb.border_county_names)}. "
                    f"Invio apre Trova Titolo sulla contea {county}. "
                    f"Shift più Invio apre Trova Titolo sul governante ({title or county}). "
                    "Control più Freccia Destra per tutte le coste."
                )
                if i == len(shown_sea) - 1 and total_sea > 25:
                    extra = f" Mostrati i primi 25 di {total_sea} vicini oltremare."
                    label += extra
                    tip += extra
                gk = f"realm_sea_{i}"
                btn = _button(dialog, "realm_controls", f"synthetic_sea_border:{county}|{title}", label, tip, idx_seq, used)
                items.append(replace(btn, group_key=gk, group_label=desc or f"Oltremare {i + 1}"))
                idx_seq += 1
                det = _build_border_details(
                    dialog,
                    gk,
                    desc or f"Oltremare {i + 1}",
                    sb.border_county_names,
                    title,
                    used,
                    3000 + i * 50,
                    is_maritime=True,
                )
                if det:
                    new_entity_details.append((gk, det))

        rc_idx = next((i for i, z in enumerate(zones) if z.key == "realm_controls"), None)
        if rc_idx is not None:
            rc_zone = zones[rc_idx]
            zone_title = rc_zone.title
            if intel.partial and " (dati parziali)" not in zone_title:
                zone_title = f"{zone_title} (dati parziali)"
            zones[rc_idx] = replace(rc_zone, title=zone_title, items=rc_zone.items + tuple(items))
        else:
            zone_title = f"Territori e Confini{partial_suffix}"
            pos = next((i for i, z in enumerate(zones) if z.key == "window_actions"), len(zones))
            zones.insert(pos, ScreenZone("realm_controls", zone_title, tuple(items)))
    return replace(dialog, zones=tuple(zones), entity_details=tuple(new_entity_details))


@dataclass
class _Session:
    key: tuple
    job: Future | None = None
    token: tuple | None = None
    intel: CharacterRealmIntel | None = None
    expires: float = 0
    last_check: float = 0.0
    original: object = None
    rendered: object = None
    opened_at: float = 0.0
    auto_triggered: bool = False
    auto_silent: bool = False
    intel_from_auto: bool = False


def _say_user(ctrl, message):
    ctrl._speech.speak_interrupt(message, allow_duplicate=True)


def _can_announce_async(ctrl, snap) -> bool:
    if snap is None:
        return False
    if getattr(ctrl, "_help_session", None) is not None and ctrl._help_session.is_open:
        return False
    if getattr(ctrl, "_editing_mode", False) or getattr(ctrl, "_map_explorer_active", False):
        return False
    if ctrl._blocking_modal_screen(snap) is not None:
        return False
    active = ctrl._select_active_screen(snap)
    return active is not None and active.screen_key == "character_window"


def _say_async(ctrl, snap, message):
    if _can_announce_async(ctrl, snap):
        ctrl._speech.speak_queue(message)


def _record_error(ctrl, message):
    speech = getattr(ctrl, "_speech", None)
    if speech is not None:
        play_err = getattr(speech, "play_error", None)
        if callable(play_err):
            play_err()
    log_fn = getattr(ctrl, "_log", None)
    if callable(log_fn):
        log_fn(f"realm_intel: {message}")
    diag = getattr(ctrl, "_diagnostics", None)
    if diag is not None:
        rec = getattr(diag, "record_event", None)
        if callable(rec):
            rec("realm_intel", message)


def reset(ctrl, *, invalidate_cache: bool = False):
    cancel = getattr(ctrl, "_realm_cancel", None)
    if cancel is not None:
        cancel.set()
    ctrl._realm_session = None
    ctrl._pending_find_title_query = ""
    ctrl._pending_find_title_until_ms = 0
    if invalidate_cache:
        invalidate = getattr(ctrl._world_reader, "invalidate_realm_cache", None)
        if callable(invalidate):
            invalidate()


def _read(reader, atlas, cid, future, cancel_event):
    try:
        token = reader.realm_context(cid)
        if cancel_event is not None and cancel_event.is_set():
            future.set_result((token, None, 0.0))
            return
        data = reader.read_character_realm_intel(cid, atlas, cancel_event=cancel_event) if token else None
        future.set_result((token, data, monotonic() + 30))
    except Exception as exc:
        future.set_exception(exc)


def _valid(ctrl, session, *, force_check: bool = False):
    try:
        now = monotonic()
        if not session.token or now >= session.expires:
            return False
        if not force_check and (now - session.last_check) < 2.0:
            return True
        session.last_check = now
        return ctrl._world_reader.realm_context(session.key[-1]) == session.token
    except Exception:
        return False


def _is_on_realm_controls(ctrl, previous) -> bool:
    if previous is None or not previous.zones:
        return False
    try:
        z_idx, _ = ctrl._get_cursor(previous)
    except Exception:
        return False
    return 0 <= z_idx < len(previous.zones) and previous.zones[z_idx].key == "realm_controls"


def _start_read_job(ctrl, session, reader, atlas, char_id, *, force_refresh: bool, silent: bool) -> bool:
    busy = getattr(ctrl, "_realm_job", None)
    if busy and not busy.done():
        if silent:
            return False
        if session.job is busy:
            session.auto_silent = False
            _say_user(ctrl, "Lettura già in corso.")
        else:
            prev_cancel = getattr(ctrl, "_realm_cancel", None)
            if prev_cancel is not None:
                prev_cancel.set()
            _say_user(ctrl, "Chiusura lettura precedente in corso. Riprova tra un istante.")
        return False
    if force_refresh:
        inv_fn = getattr(reader, "invalidate_realm_cache", None)
        if callable(inv_fn):
            inv_fn()
        session.intel = None
        session.intel_from_auto = False
    session.auto_silent = silent
    cancel = Event()
    ctrl._realm_cancel = cancel
    session.job = ctrl._realm_job = Future()
    try:
        Thread(
            target=_read,
            args=(reader, atlas, char_id, session.job, cancel),
            daemon=True,
            name="CK3Realm",
        ).start()
    except RuntimeError:
        session.job = ctrl._realm_job = None
        ctrl._realm_cancel = None
        session.auto_silent = False
        session.auto_triggered = True
        if not silent:
            _record_error(ctrl, "Impossibile avviare la lettura dei territori.")
            _say_user(ctrl, "Impossibile avviare la lettura dei territori.")
        return False
    session.auto_triggered = True
    return True


def _render(ctrl, session, snap, screen, previous):
    if any(z.key == "realm_controls" for z in screen.zones) and session.original is not None:
        screen = session.original
    session.original = screen
    in_entity_focus = bool(
        getattr(ctrl, "_entity_focus_group_key", "")
        and getattr(ctrl, "_entity_focus_screen_key", "") == "character_window"
    )
    if session.job and session.job.done():
        was_silent = session.auto_silent
        try:
            session.token, data, session.expires = session.job.result()
            if data and data.subject_char_id == session.key[-1] and _valid(ctrl, session, force_check=True):
                session.intel = data
                session.intel_from_auto = was_silent
                partial_pfx = "Dati parziali. " if data.partial else ""
                limit_note = f" Mostrati i primi 25 di {len(data.borders)} vicini." if len(data.borders) > 25 else ""
                if was_silent:
                    if not in_entity_focus and _is_on_realm_controls(ctrl, previous):
                        _say_async(
                            ctrl,
                            snap,
                            f"{partial_pfx}Confini pronti: {len(data.borders)} vicini, {len(data.vassals)} vassalli mappati.{limit_note} Premi Freccia Giù per scorrere.",
                        )
                else:
                    nav_hint = (
                        " Premi Control più Freccia Sinistra per tornare alla scheda e poi raggiungi Territori e Confini."
                        if in_entity_focus
                        else " Premi Freccia Giù per scorrere i confini."
                    )
                    _say_async(
                        ctrl,
                        snap,
                        f"{partial_pfx}Confini e territori. {len(data.borders)} vicini, {len(data.vassals)} vassalli mappati.{limit_note}{nav_hint}",
                    )
            elif was_silent:
                session.intel = None
                session.intel_from_auto = False
            else:
                _say_async(ctrl, snap, "Territori non disponibili o partita cambiata. Riprova in pausa.")
        except Exception:
            if was_silent:
                session.intel = None
                session.intel_from_auto = False
            else:
                _say_async(ctrl, snap, "Lettura dei territori non riuscita.")
        session.job = None
        session.auto_silent = False
    elif session.intel and not _valid(ctrl, session):
        was_auto = session.intel_from_auto
        session.intel = None
        session.intel_from_auto = False
        if not was_auto or (not in_entity_focus and _is_on_realm_controls(ctrl, previous)):
            _say_async(ctrl, snap, "Dati territoriali da aggiornare.")

    if (
        getattr(ctrl, "_auto_load_territories", True)
        and session.intel is None
        and session.job is None
        and not session.auto_triggered
        and screen.subject_char_id > 0
        and getattr(ctrl, "_world_reader", None) is not None
    ):
        atlas = getattr(ctrl, "_map_atlas", None)
        atlas_ok = atlas is not None and (not callable(getattr(atlas, "is_available", None)) or atlas.is_available())
        if atlas_ok and (monotonic() - session.opened_at) >= _AUTO_LOAD_DEBOUNCE_S and _can_announce_async(ctrl, snap):
            _start_read_job(
                ctrl,
                session,
                ctrl._world_reader,
                atlas,
                screen.subject_char_id,
                force_refresh=False,
                silent=True,
            )

    zones = [z for z in screen.zones if z.key != "realm_controls"]
    index = next((i for i, z in enumerate(zones) if z.key == "window_actions"), len(zones))
    if session.intel is not None:
        partial_load = " (dati parziali)" if session.intel.partial else ""
        load_label = f"Aggiorna confini e territori{partial_load}"
        load_tip = "Invio per aggiornare i dati territoriali. Freccia Giù per scorrere i confini." + (
            " Dati parziali." if partial_load else ""
        )
    elif session.job is not None and not session.job.done():
        load_label = "Caricamento confini e territori in corso"
        load_tip = "Lettura dei dati territoriali in corso."
    else:
        load_label = "Carica confini e territori"
        load_tip = "Invio per caricare confini e territori."
    load = _button(
        screen,
        "realm_controls",
        "synthetic_realm_load",
        load_label,
        load_tip,
        30,
        {w.widget_id for w in screen.all_items},
    )
    zones.insert(index, ScreenZone("realm_controls", "Territori e Confini", (load,)))
    session.rendered = enrich_character_window_realm_intel(replace(screen, zones=tuple(zones)), session.intel)
    return session.rendered


def _remap_cursor(zones_prev, z_idx, i_idx, zones_next):
    if not zones_prev or not (0 <= z_idx < len(zones_prev)):
        return None
    zone = zones_prev[z_idx]
    old_item = zone.items[i_idx] if (0 <= i_idx < len(zone.items)) else None
    target = next((i for i, z in enumerate(zones_next) if z.key == zone.key), None)
    if target is None:
        if zone.key == "active_wars":
            target = next(
                (i for i, z in enumerate(zones_next) if z.key == "diplomacy"),
                next(
                    (i for i, z in enumerate(zones_next) if z.key == "tabs"),
                    min(z_idx, len(zones_next) - 1) if zones_next else 0,
                ),
            )
        else:
            target = next((i for i, z in enumerate(zones_next) if z.key == "realm_controls"), 0)
        new_i = 0
    elif old_item is not None:
        new_i = next((i for i, w in enumerate(zones_next[target].items) if w.widget_id == old_item.widget_id), 0)
    else:
        new_i = 0
    return (target, new_i)


def maybe_enrich_character_snapshot(ctrl, snap):
    screen = (
        next((s for s in snap.screens if s.screen_key == "character_window"), None)
        if (snap and snap.status == ProviderStatus.READY)
        else None
    )
    session = getattr(ctrl, "_realm_session", None)
    if not screen:
        reset(ctrl)
        return snap
    key = (snap.pid, screen.dialog_id, screen.subject_char_id)
    if not session or session.key != key:
        reset(ctrl)
        session = ctrl._realm_session = _Session(key, opened_at=monotonic())
    previous = session.rendered
    result = _render(ctrl, session, snap, screen, previous)
    in_entity_focus = bool(
        getattr(ctrl, "_entity_focus_group_key", "")
        and getattr(ctrl, "_entity_focus_screen_key", "") == result.screen_key
    )
    if previous is not None and tuple(z.key for z in previous.zones) != tuple(z.key for z in result.zones):
        if in_entity_focus:
            saved = getattr(ctrl, "_entity_focus_saved_cursor", None)
            if saved is not None:
                remapped = _remap_cursor(previous.zones, saved[0], saved[1], result.zones)
                if remapped is not None:
                    ctrl._entity_focus_saved_cursor = remapped
        elif previous.zones:
            z_idx, i_idx = ctrl._get_cursor(previous)
            remapped = _remap_cursor(previous.zones, z_idx, i_idx, result.zones)
            if remapped is not None:
                ctrl._set_cursor(result.screen_key, remapped[0], remapped[1])
    if not in_entity_focus:
        raw_cur = getattr(ctrl, "_cursor_by_screen", {}).get(result.screen_key)
        if (
            raw_cur is not None
            and 0 <= raw_cur[0] < len(result.zones)
            and result.zones[raw_cur[0]].key == "realm_controls"
            and raw_cur[1] >= len(result.zones[raw_cur[0]].items)
        ):
            ctrl._set_cursor(result.screen_key, raw_cur[0], 0)
    return replace(snap, screens=tuple(result if s is screen else s for s in snap.screens))


def is_realm_item(item):
    return item.name == "synthetic_realm_load" or item.name.startswith(
        ("synthetic_border:", "synthetic_sea_border:", "synthetic_border_county:", "synthetic_own_county:")
    )


def activate(ctrl, snap, scr, item, right_click):
    session = getattr(ctrl, "_realm_session", None)
    reader = ctrl._world_reader
    if not session or session.key != (snap.pid, scr.dialog_id, scr.subject_char_id):
        _say_user(ctrl, "Scheda cambiata. Ricarica i territori.")
    elif item.name == "synthetic_realm_load":
        if right_click:
            _say_user(ctrl, "Premi Invio per caricare o aggiornare confini e territori.")
            return True
        atlas = getattr(ctrl, "_map_atlas", None)
        if not scr.subject_char_id:
            msg = "Identificativo del personaggio non rilevato nella scheda."
            _record_error(ctrl, msg)
            _say_user(ctrl, msg)
            return True
        if not reader:
            msg = "Lettore stato mondo non disponibile."
            _record_error(ctrl, msg)
            _say_user(ctrl, msg)
            return True
        if atlas is None or (callable(getattr(atlas, "is_available", None)) and not atlas.is_available()):
            msg = "Atlante geografico non caricato."
            _record_error(ctrl, msg)
            _say_user(ctrl, msg)
            return True
        started = _start_read_job(
            ctrl,
            session,
            reader,
            atlas,
            scr.subject_char_id,
            force_refresh=(session.intel is not None),
            silent=False,
        )
        if started:
            play_act = getattr(ctrl._speech, "play_activate", None)
            if callable(play_act):
                play_act()
            _say_user(ctrl, "Caricamento confini e territori.")
    elif (
        not session.intel
        or not _valid(ctrl, session, force_check=True)
        or session.rendered is None
        or (
            item not in session.rendered.all_items
            and not any(item in grp for _, grp in (getattr(session.rendered, "entity_details", ()) or ()))
        )
    ):
        _say_user(ctrl, "Dati scaduti. Ricarica i territori.")
    else:
        county, _, title = item.name.partition(":")[2].partition("|")
        query = title if right_click and title else county
        if not query:
            _record_error(ctrl, "Bersaglio confine non disponibile.")
            _say_user(ctrl, "Bersaglio confine non disponibile.")
            return True
        try:
            opened = ctrl._executor.open_find_title(query)
        except Exception:
            opened = False
        if opened:
            arm_find_title_prefill(ctrl, query)
            play_act = getattr(ctrl._speech, "play_activate", None)
            if callable(play_act):
                play_act()
            prefix = "Titolo assente, uso la contea. " if right_click and not title else ""
            _say_user(ctrl, f"{prefix}Apro Trova Titolo per {query}.")
        else:
            _record_error(ctrl, "Ricerca del confine non disponibile.")
            _say_user(ctrl, "Ricerca del confine non disponibile.")
    return True


def arm_find_title_prefill(ctrl, query: str, *, timeout_ms: int = 2200) -> None:
    clean_q = " ".join((query or "").split()).strip()
    if not clean_q:
        ctrl._pending_find_title_query = ""
        ctrl._pending_find_title_until_ms = 0
        return
    now_ms = int(ctrl._clock_ms()) if callable(getattr(ctrl, "_clock_ms", None)) else 0
    ctrl._pending_find_title_query = clean_q
    ctrl._pending_find_title_until_ms = now_ms + int(timeout_ms)


def handle_find_title_prefill(ctrl, active_scr, now: int) -> bool:
    """Exit edit mode and auto-focus first title_button after prefilled open_find_title(query)."""
    pending_q = str(getattr(ctrl, "_pending_find_title_query", "") or "").strip()
    if not pending_q or active_scr.screen_key != "find_title_view":
        return False
    until_ms = int(getattr(ctrl, "_pending_find_title_until_ms", 0) or 0)
    res_z_idx = next(
        (i for i, z in enumerate(active_scr.zones) if z.key == "results" and z.items),
        None,
    )
    if res_z_idx is not None:
        res_zone = active_scr.zones[res_z_idx]
        first_idx = next(
            (i for i, it in enumerate(res_zone.items) if it.name == "title_button"),
            0,
        )
        ctrl._editing_mode = False
        ctrl._editing_saw_native_focus = False
        ctrl._editing_grace_until_ms = 0
        ctrl._awaiting_native_edit_escape = False
        ctrl._pending_find_title_query = ""
        ctrl._pending_find_title_until_ms = 0
        ctrl._set_cursor(active_scr.screen_key, res_z_idx, first_idx)
        total = len(res_zone.items)
        first_item = res_zone.items[first_idx]
        first_lbl = (first_item.label or "").strip()
        # Keep announcement concise and actionable without repeating redundant hint suffixes.
        count_txt = "Trovato 1 risultato." if total == 1 else f"Trovati {total} risultati."
        msg = f"{count_txt} {first_lbl}, {first_idx + 1} di {total}." if first_lbl else f"{count_txt} {first_idx + 1} di {total}."
        play_move = getattr(ctrl._speech, "play_move", None)
        if callable(play_move):
            play_move()
        ctrl._speech.speak_interrupt(msg, allow_duplicate=True)
        return True
    if until_ms > 0 and now >= until_ms:
        ctrl._editing_mode = False
        ctrl._editing_saw_native_focus = False
        ctrl._editing_grace_until_ms = 0
        ctrl._awaiting_native_edit_escape = False
        ctrl._pending_find_title_query = ""
        ctrl._pending_find_title_until_ms = 0
        play_err = getattr(ctrl._speech, "play_error", None)
        if callable(play_err):
            play_err()
        ctrl._speech.speak_interrupt(f"Nessun risultato trovato per {pending_q}.", allow_duplicate=True)
        return True
    return False


def resolve_tab_target_zone(scr, tab_entry: tuple[str, str, str]) -> int:
    if not scr.zones:
        return 0
    tab_bar_keys = frozenset({"tabs", "tabs_and_map", "lifestyles"})
    skip_keys = frozenset({"tabs", "tabs_and_map", "lifestyles", "search_and_filters", "window_actions"})
    t_zone, t_name, t_label = tab_entry
    hay = f"{t_name} {t_label}".lower()
    preferred_keys: tuple[str, ...] = ()
    if scr.screen_key == "my_realm_window":
        if "domain" in hay or "dominio" in hay:
            preferred_keys = ("domain_holdings",)
        elif "vassal" in hay or "subject" in hay or "sudd" in hay:
            preferred_keys = ("vassals_and_subjects",)
        elif "succession" in hay or "successione" in hay or "heir" in hay or "ered" in hay:
            preferred_keys = ("succession_and_heirs",)
        elif "law" in hay or "legg" in hay:
            preferred_keys = ("realm_overview",)
    elif scr.screen_key == "character_window":
        if any(tok in hay for tok in ("vassal", "subject", "sudd", "subordin", "sottopost")):
            preferred_keys = ("vassals", "relations_and_court")
        elif any(tok in hay for tok in ("family", "famig", "relat", "relaz", "court", "corte")):
            preferred_keys = ("relations_and_court",)
    elif scr.screen_key == "intrigue_window":
        if "hook" in hay or "ganc" in hay or "secret" in hay or "segret" in hay:
            preferred_keys = ("my_hooks", "secrets_known_to_me", "hooks_on_me", "my_secrets")
        elif "puppet" in hay or "burattin" in hay or "marionett" in hay:
            preferred_keys = ("puppets",)
        else:
            preferred_keys = ("schemes", "countermeasures", "discovered_schemes")

    for pk in preferred_keys:
        for idx, z in enumerate(scr.zones):
            if z.key == pk and z.items:
                return idx

    tokens = [tok for tok in re.findall(r"[a-zà-ù]{4,}", t_label.lower()) if tok not in ("scheda", "tab")]
    if tokens:
        for idx, z in enumerate(scr.zones):
            if z.key in tab_bar_keys or not z.items:
                continue
            z_hay = f"{z.key} {z.title}".lower()
            if any(tok in z_hay for tok in tokens):
                return idx

    for idx, z in enumerate(scr.zones):
        if z.key not in skip_keys and z.key != t_zone and z.items:
            return idx
    for idx, z in enumerate(scr.zones):
        if z.key not in tab_bar_keys and z.items:
            return idx
    return 0


def announce_tab_switch(ctrl, active_scr, changed_entry: tuple[str, str, str], now: int) -> None:
    tab_label = (changed_entry[2] or changed_entry[1] or "Scheda").strip()
    target_z = resolve_tab_target_zone(active_scr, changed_entry)
    ctrl._set_cursor(active_scr.screen_key, target_z, 0)
    first_txt = ctrl._format_current(active_scr)
    if active_scr.screen_key == "intrigue_window":
        summary = build_opening_summary(active_scr)
        msg = f"{summary} {first_txt}".strip() if summary else f"Scheda {tab_label}. {first_txt}"
    else:
        msg = f"Scheda {tab_label}. {first_txt}"
    ctrl._speech.play_move()
    if ctrl._speech.priority_engine.is_critical_speaking(now):
        ctrl._speech.speak_queue(msg, allow_duplicate=True)
    else:
        ctrl._speech.speak_interrupt(msg, allow_duplicate=True)


def open_character_interactions(ctrl: Any, snap: UISnapshot) -> bool:
    """Open the main character interaction menu via right-click from any zone inside character_window."""
    if (
        getattr(ctrl, "_tactical_war_mode", False)
        or getattr(ctrl, "_map_radar_mode", False)
        or getattr(ctrl, "_feed_mode", False)
        or getattr(ctrl, "_hud_mode", False)
        or getattr(ctrl, "_world_war_menu", None) is not None
    ):
        return False
    base_scr = (
        ctrl._select_active_base_screen(snap)
        if hasattr(ctrl, "_select_active_base_screen")
        else ctrl._select_active_screen(snap)
    )
    if base_scr is None or base_scr.screen_key != "character_window":
        return False
    portraits = [w for w in base_scr.all_items if w.interactive and w.kind == WidgetKind.PORTRAIT]
    main_portrait = (
        next((w for w in portraits if "tutorial_highlight_main_character_button" in (w.path or "").lower()), None)
        or next((w for w in portraits if w.zone_key == "stats_and_traits"), None)
        or next((w for w in portraits if "interazioni" in (w.label or "").lower()), None)
    )
    if main_portrait is None:
        return False
    return bool(ctrl._activate_item(snap, base_scr, main_portrait, right_click=True))
