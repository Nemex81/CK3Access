"""Political information requested from a character sheet. UI owns all state."""
from dataclasses import dataclass, replace
from concurrent.futures import Future
from threading import Event, Thread
from time import monotonic

from .models import ProviderStatus, ScreenZone, WidgetKind, WidgetNode

_AUTO_LOAD_DEBOUNCE_S = 0.40


@dataclass(frozen=True)
class RealmBorderEntry:
    neighbor_char_id: int
    neighbor_name: str
    neighbor_title_key: str
    neighbor_title_name: str
    border_county_keys: tuple[str, ...]
    border_county_names: tuple[str, ...]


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


def enrich_character_window_realm_intel(dialog, intel):
    if (
        dialog.screen_key != "character_window"
        or not intel
        or not dialog.subject_char_id
        or dialog.subject_char_id != intel.subject_char_id
    ):
        return dialog
    zones = [_vassals(z, intel) if z.key == "vassals" else z for z in dialog.zones]
    has_borders = any(
        w.name.startswith("synthetic_border:") or w.name == "synthetic_borders_empty" for w in dialog.all_items
    )
    if not has_borders:
        used = {w.widget_id for w in dialog.all_items}
        items = []
        total_borders = len(intel.borders)
        partial_suffix = " (dati parziali)" if intel.partial else ""
        if total_borders:
            shown = intel.borders[:25]
            for i, b in enumerate(shown):
                county = next((x.strip() for x in b.border_county_names if x.strip()), "").replace("|", " ")
                title = b.neighbor_title_name.strip().replace("|", " ")
                desc = ", ".join(filter(None, (b.neighbor_name, title or b.neighbor_title_key.replace("_", " "))))
                label = f"Confine con {desc}: {_brief(b.border_county_names, 3)}"
                tip = (
                    f"{desc}. {', '.join(b.border_county_names)}. Invio cerca la contea {county}. "
                    f"Shift più Invio cerca {title or county}. Digita il nome in Trova Titolo. "
                    "Sul risultato premi Shift più Invio per centrare la mappa."
                )
                if i == 0 and intel.partial:
                    tip = f"Dati parziali. {tip}"
                if i == len(shown) - 1 and total_borders > 25:
                    extra = f" Mostrati i primi 25 di {total_borders} vicini."
                    label += extra
                    tip += extra
                items.append(_button(dialog, "realm_controls", f"synthetic_border:{county}|{title}", label, tip, i, used))
        else:
            empty_label = f"Nessun confine terrestre rilevato{partial_suffix}"
            empty_tip = "Nessun territorio confinante rilevato per questo personaggio." + (
                " Lettura parziale." if intel.partial else ""
            )
            items.append(_info_label(dialog, "realm_controls", "synthetic_borders_empty", empty_label, empty_tip, 0, used))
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
    return replace(dialog, zones=tuple(zones))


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
        session.intel is None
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
    return item.name == "synthetic_realm_load" or item.name.startswith("synthetic_border:")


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
        or item not in session.rendered.all_items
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
            opened = ctrl._executor.open_find_title("")
        except Exception:
            opened = False
        if opened:
            play_act = getattr(ctrl._speech, "play_activate", None)
            if callable(play_act):
                play_act()
            prefix = "Titolo assente, uso la contea. " if right_click and not title else ""
            _say_user(ctrl, f"{prefix}In Trova Titolo digita {query}.")
        else:
            _record_error(ctrl, "Ricerca del confine non disponibile.")
            _say_user(ctrl, "Ricerca del confine non disponibile.")
    return True
