"""Political information requested from a character sheet. UI owns all state."""
from dataclasses import dataclass, replace
from concurrent.futures import Future
from threading import Thread
from time import monotonic

from .models import ProviderStatus, ScreenZone, WidgetKind, WidgetNode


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
    return WidgetNode(widget_id=wid, name=name, class_name="CPdxGuiPushButton",
                      kind=WidgetKind.BUTTON, label=label, tooltip=tip, has_tooltip=True,
                      zone_key=zone, path=f"/character_window/{dialog.subject_char_id}/{zone}/synthetic_{index}")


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
                item = replace(item, tooltip=f"{item.tooltip} Vassalli con territori mappati, {len(by_id)}. {summary}", has_tooltip=True)
        elif v and v.county_names and ", Territori:" not in item.label:
            detail = ", Territori: " + _brief(v.county_names, 4)
            item = replace(item, label=item.label + detail, tooltip=item.tooltip + detail, has_tooltip=True)
        items.append(item)
    return replace(zone, items=tuple(items))


def enrich_character_window_realm_intel(dialog, intel):
    if (dialog.screen_key != "character_window" or not intel or not dialog.subject_char_id
            or dialog.subject_char_id != intel.subject_char_id):
        return dialog
    zones = [_vassals(z, intel) if z.key == "vassals" else z for z in dialog.zones]
    if intel.borders and not any(z.key == "borders" for z in zones):
        used = {w.widget_id for w in dialog.all_items}
        items = []
        for i, b in enumerate(intel.borders[:25]):
            county = next((x.strip() for x in b.border_county_names if x.strip()), "").replace("|", " ")
            title = b.neighbor_title_name.strip().replace("|", " ")
            desc = ", ".join(filter(None, (b.neighbor_name, title or b.neighbor_title_key.replace("_", " "))))
            label = f"Confine con {desc}: {_brief(b.border_county_names, 3)}"
            tip = (f"{desc}. {', '.join(b.border_county_names)}. Invio cerca la contea {county}. "
                   f"Shift più Invio cerca {title or county}. Digita il nome in Trova Titolo. "
                   "Sul risultato premi Shift più Invio per centrare la mappa.")
            items.append(_button(dialog, "borders", f"synthetic_border:{county}|{title}", label, tip, i, used))
        keys = [z.key for z in zones]
        pos = next((keys.index(k)+1 for k in ("vassals", "key_ties") if k in keys),
                   next((i for i,k in enumerate(keys) if k in ("relations_and_court", "character_grid_details",
                                                               "realm_controls", "window_actions")), len(keys)))
        zones.insert(pos, ScreenZone("borders", "Confini Territoriali", tuple(items)))
    return replace(dialog, zones=tuple(zones))


@dataclass
class _Session:
    key: tuple
    job: Future | None = None
    token: tuple | None = None
    intel: CharacterRealmIntel | None = None
    expires: float = 0
    original: object = None
    rendered: object = None


def _say(ctrl, message):
    ctrl._speech.speak_interrupt(message, allow_duplicate=True)


def reset(ctrl):
    if getattr(ctrl, "_realm_session", None):
        ctrl._realm_session = None
        invalidate = getattr(ctrl._world_reader, "invalidate_realm_cache", None)
        if invalidate:
            invalidate()


def _read(reader, atlas, cid, future):
    try:
        token = reader.realm_context(cid)
        data = reader.read_character_realm_intel(cid, atlas) if token else None
        future.set_result((token, data, monotonic() + 30))
    except Exception as exc:
        future.set_exception(exc)


def _valid(ctrl, session):
    try:
        return bool(session.token and monotonic() < session.expires and
                    ctrl._world_reader.realm_context(session.key[-1]) == session.token)
    except Exception:
        return False


def _render(ctrl, session, screen):
    if any(z.key == "realm_controls" for z in screen.zones) and session.original is not None:
        screen = session.original
    session.original = screen
    if session.job and session.job.done():
        try:
            session.token, data, session.expires = session.job.result()
            if data and data.subject_char_id == session.key[-1] and _valid(ctrl, session):
                session.intel = data
                _say(ctrl, ("Dati parziali. " if data.partial else "") +
                     f"Confini e territori. {len(data.borders)} vicini, {len(data.vassals)} vassalli mappati.")
            else:
                _say(ctrl, "Territori non disponibili o partita cambiata. Riprova in pausa.")
        except Exception:
            _say(ctrl, "Lettura dei territori non riuscita.")
        session.job = None
    if session.intel and not _valid(ctrl, session):
        session.intel = None
        _say(ctrl, "Dati territoriali da aggiornare.")
    zones = [z for z in screen.zones if z.key != "realm_controls"]
    index = next((i for i,z in enumerate(zones) if z.key == "window_actions"), len(zones))
    load = _button(screen, "realm_controls", "synthetic_realm_load", "Carica confini e territori",
                   "Invio per aggiornare i dati territoriali.", 30, {w.widget_id for w in screen.all_items})
    zones.insert(index, ScreenZone("realm_controls", "Territori", (load,)))
    session.rendered = enrich_character_window_realm_intel(replace(screen, zones=tuple(zones)), session.intel)
    return session.rendered


def maybe_enrich_character_snapshot(ctrl, snap):
    screen = next((s for s in snap.screens if s.screen_key == "character_window"), None) if (
        snap and snap.status == ProviderStatus.READY) else None
    session = getattr(ctrl, "_realm_session", None)
    if not screen:
        reset(ctrl)
        return snap
    key = (snap.pid, screen.dialog_id, screen.subject_char_id)
    if not session or session.key != key:
        reset(ctrl)
        session = ctrl._realm_session = _Session(key)
    previous = session.rendered
    result = _render(ctrl, session, screen)
    if previous is not None and tuple(z.key for z in previous.zones) != tuple(z.key for z in result.zones):
        z_idx, i_idx = ctrl._get_cursor(previous)
        zone = previous.zones[z_idx]
        old_item = zone.items[i_idx] if zone.items else None
        target = next((i for i,z in enumerate(result.zones) if z.key == zone.key), None)
        if target is None:
            target = next(i for i,z in enumerate(result.zones) if z.key == "realm_controls")
            i_idx = 0
        elif old_item:
            i_idx = next((i for i,w in enumerate(result.zones[target].items)
                          if w.widget_id == old_item.widget_id), 0)
        ctrl._set_cursor(result.screen_key, target, i_idx)
    return replace(snap, screens=tuple(result if s is screen else s for s in snap.screens))


def is_realm_item(item):
    return item.name == "synthetic_realm_load" or item.name.startswith("synthetic_border:")


def activate(ctrl, snap, scr, item, right_click):
    session = getattr(ctrl, "_realm_session", None)
    reader = ctrl._world_reader
    if not session or session.key != (snap.pid, scr.dialog_id, scr.subject_char_id):
        _say(ctrl, "Scheda cambiata. Ricarica i territori.")
    elif item.name == "synthetic_realm_load":
        busy = getattr(ctrl, "_realm_job", None)
        if not scr.subject_char_id or not reader or ctrl._map_atlas is None:
            _say(ctrl, "Personaggio, lettore o atlante non disponibile.")
        elif busy and not busy.done():
            _say(ctrl, "Lettura in corso.")
        else:
            reader.invalidate_realm_cache()
            session.intel = None
            session.job = ctrl._realm_job = Future()
            try:
                Thread(target=_read, args=(reader, ctrl._map_atlas, scr.subject_char_id, session.job),
                       daemon=True, name="CK3Realm").start()
            except RuntimeError:
                session.job = ctrl._realm_job = None
                _say(ctrl, "Impossibile avviare la lettura dei territori.")
            else:
                _say(ctrl, "Caricamento confini e territori.")
    elif (not session.intel or not _valid(ctrl, session) or session.rendered is None
          or item not in session.rendered.all_items):
        _say(ctrl, "Dati scaduti. Ricarica i territori.")
    else:
        county, _, title = item.name.partition(":")[2].partition("|")
        query = title if right_click and title else county
        try:
            opened = query and ctrl._executor.open_find_title("")
        except Exception:
            opened = False
        if opened:
            prefix = "Titolo assente, uso la contea. " if right_click and not title else ""
            _say(ctrl, f"{prefix}In Trova Titolo digita {query}.")
        else:
            _say(ctrl, "Ricerca del confine non disponibile.")
    return True
