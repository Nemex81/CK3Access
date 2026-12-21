"""Read-only, on-demand political geography. All object addresses are scan-local."""
from __future__ import annotations

from collections import OrderedDict, defaultdict
import json
import logging
import math
from pathlib import Path
import struct
import time
from typing import Any

from ..ck3_core.character_realm_flow import CharacterRealmIntel, RealmBorderEntry, VassalTerritoryEntry
from ..ck3_core.tactical_map import decode_jomini_date
from ..ck3_core.text_cleaner import clean_jomini_text
from .win32_memory_backend import (
    Win32MemoryBackend,
    _K32,
    open_readonly_process_handle,
    read_bytes_from_handle,
)

_log = logging.getLogger(__name__)

_INVALID_HANDLE = 0xFFFFFFFF
_MAX_PTR = 0x7FFFFFFFFFFF
_REALM_TTL = 30.0
_CAMERA_RAW_LEVELS = {"b_": 1, "c_": 2, "d_": 3}
_RAW_LEVELS = {"b_": 1, "c_": 2, "d_": 3, "k_": 4, "e_": 5, "h_": 6}
_READ_ERROR = object()
_SKIP_VACANT = object()


def _valid_handle(value: int) -> int:
    return value if 0 < value < _INVALID_HANDLE else 0


def camera_tier(raw: int, key: str) -> int:
    return raw - 1 if _CAMERA_RAW_LEVELS.get(key[:2]) == raw else -1


def _ptr(value: int) -> bool:
    return 0x10000 <= value <= _MAX_PTR


def _int(value: Any) -> int:
    return int(value, 16) if isinstance(value, str) else int(value)


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _u64(data: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", data, offset)[0]


class RealmReaderMixin:
    def _init_realm(self) -> None:
        self._realm_generation = 0
        self._realm_cache = OrderedDict()
        self._province_adjacencies = None
        self._coastal_provinces = None
        self._sea_adjacencies = None

    def invalidate_realm_cache(self) -> None:
        with self._cache_lock:
            self._realm_generation += 1
            self._realm_cache.clear()

    def _realm_bytes(self, pid, addr, size):
        # The provider validates PID and schema at the start and end of the scan.
        # Hold its lock for one RPM only. Reattaching per province enumerates all processes.
        provider = self._provider
        backend = getattr(provider, "_backend", None)
        if backend is None or not hasattr(provider, "_lock"):
            return self._read_bytes(addr, size)
        with provider._lock:
            if provider._closed or backend.pid != pid or not provider._validated_base:
                return None
            return backend.read_bytes(addr, size)

    def _character_ptr(self, pid, characters, cid, offsets, read_fn=None):
        def read(addr, size):
            if not _ptr(addr) or not 0 < size <= 4096:
                return None
            raw = read_fn(addr, size) if read_fn is not None else self._realm_bytes(pid, addr, size)
            return raw if raw and len(raw) == size else None

        id_off, mag_off, magic, tbl, cap = [_int(offsets[k]) for k in (
            "char_id_off", "char_magic_off", "char_magic_val", "pool_table_ptr", "pool_cap")]
        header = read(characters, max(tbl + 8, cap + 4))
        slot = cid & 0xFFFFFF
        if not header or not slot < _u32(header, cap) <= 2_000_000 or not _ptr(_u64(header, tbl)):
            return 0
        row = read(_u64(header, tbl) + slot * 16, 16)
        ptr = _u64(row, 8) if row else 0
        meta = read(ptr, max(id_off, mag_off) + 4)
        return ptr if meta and magic and _u32(meta, id_off) == cid and _u32(meta, mag_off) == magic else 0

    def _realm_state(self, char_id: int):
        if not _valid_handle(char_id):
            return None
        with self._cache_lock:
            generation = self._realm_generation
        pid, base, schema = self._provider.get_validated_process_info()
        wms = schema.get("world_map_schema") or {}
        if pid <= 0 or not _ptr(base) or not wms.get("available"):
            return None
        globals_ = wms["globals_rva"]
        offsets = wms["offsets"]
        def obj(name):
            rva = _int(globals_[name])
            return pointer(base + rva) if 0 < rva < 0x100000000 else 0

        def pointer(addr):
            raw = self._realm_bytes(pid, addr, 8)
            return _u64(raw, 0) if raw else 0

        gs, characters, titles = obj("g_GameState"), obj("g_CharPool"), obj("g_TitlePool")
        if not all(map(_ptr, (gs, characters, titles))):
            return None
        world = pointer(gs + _int(offsets["gamestate_world_ptr"]))
        date = self._realm_bytes(pid, gs + _int(offsets["gamestate_date_hours"]), 4)
        if not _ptr(world) or not date or len(date) != 4:
            return None
        if not self._character_ptr(pid, characters, char_id, offsets):
            return None
        with self._cache_lock:
            if generation != self._realm_generation:
                return None
        return (pid, world, _u32(date, 0), generation), characters, titles, offsets

    def realm_context(self, char_id: int):
        try:
            state = self._realm_state(char_id)
            return state[0] if state else None
        except (KeyError, OSError, TypeError, ValueError, struct.error, OverflowError) as exc:
            _log.debug("realm_context failed for char_id=%s: %s", char_id, exc)
            return None

    def _load_neighbors(self):
        with self._cache_lock:
            cached = self._province_adjacencies
        if cached is not None:
            return cached
        data = json.loads(Path(__file__).with_name("province_adjacencies.json").read_text("utf-8"))
        if data["schema_version"] != 1:
            return None
        graph = {int(k): tuple(v) for k, v in data["adjacencies"].items()}
        if any(not 0 < i < 65536 or any(n not in graph or i not in graph[n] or i == n for n in edges)
               for i, edges in graph.items()):
            return None
        with self._cache_lock:
            if self._province_adjacencies is None:
                self._province_adjacencies = graph
            return self._province_adjacencies

    def _load_maritime(self):
        with self._cache_lock:
            c_cached = self._coastal_provinces
            s_cached = self._sea_adjacencies
        if c_cached is not None and s_cached is not None:
            return c_cached, s_cached
        try:
            data = json.loads(Path(__file__).with_name("province_adjacencies.json").read_text("utf-8"))
            coastal = frozenset(int(x) for x in data.get("coastal_provinces", ()))
            sea_adj = {int(k): tuple(int(v) for v in vs) for k, vs in (data.get("sea_adjacencies") or {}).items()}
        except Exception:
            coastal, sea_adj = frozenset(), {}
        with self._cache_lock:
            self._coastal_provinces = coastal
            self._sea_adjacencies = sea_adj
        return coastal, sea_adj

    @staticmethod
    def _cardinal_direction(src_xy: tuple[float, float] | None, dst_xy: tuple[float, float] | None) -> str:
        if not src_xy or not dst_xy:
            return ""
        dx = dst_xy[0] - src_xy[0]
        dy = dst_xy[1] - src_xy[1]  # CK3 atlas: y increases northward
        if abs(dx) < 1.0 and abs(dy) < 1.0:
            return ""
        angle = math.degrees(math.atan2(dy, dx))
        dirs = ("Est", "Nord-Est", "Nord", "Nord-Ovest", "Ovest", "Sud-Ovest", "Sud", "Sud-Est")
        idx = int(((angle + 22.5) % 360.0) // 45.0)
        return dirs[idx]

    def read_character_realm_intel(
        self,
        char_id: int,
        map_atlas: Any,
        *,
        cancel_event: Any = None,
    ) -> CharacterRealmIntel | None:
        try:
            state = self._realm_state(char_id)
            if not state:
                return None
            token, characters, titles, offsets = state
            key = (*token, char_id)
            with self._cache_lock:
                if token[-1] != self._realm_generation:
                    return None
                cached = self._realm_cache.get(key)
                if cached and time.monotonic() - cached[0] < _REALM_TTL:
                    self._realm_cache.move_to_end(key)
                    return cached[1]
            graph = self._load_neighbors()
            if not graph:
                return None
            scan = _RealmScan(
                self,
                token,
                char_id,
                map_atlas,
                characters,
                titles,
                offsets,
                cancel_event=cancel_event,
            )
            result = scan.collect(graph)
            if cancel_event is not None and cancel_event.is_set():
                return None
            if result is None or self.realm_context(char_id) != token:
                return None
            with self._cache_lock:
                if self._realm_generation != token[-1]:
                    return None
                self._realm_cache[key] = (time.monotonic(), result)
                self._realm_cache.move_to_end(key)
                if len(self._realm_cache) > 32:
                    self._realm_cache.popitem(last=False)
            return result
        except (AttributeError, KeyError, OSError, TypeError, ValueError, struct.error, OverflowError) as exc:
            _log.warning("read_character_realm_intel failed for char_id=%s: %s", char_id, exc)
            return None


class _RealmScan:
    def __init__(self, reader, token, subject, atlas, characters, titles, offsets, *, cancel_event=None):
        self.reader = reader
        self.token = token
        self.subject = subject
        self.atlas = atlas
        self.characters = characters
        self.titles = titles
        self.o = {k: _int(v) for k, v in offsets.items() if k.startswith(
            ("title_", "char_", "pool_", "world_prov_", "prov_"))}
        self.cancel_event = cancel_event
        self._scan_handle: int | None = None
        self.partial = False
        self.nodes = {}
        self.names = {}
        self.ages = {}

    def block(self, ptr, size):
        if not _ptr(ptr) or not 0 < size <= 32_000_000 or ptr + size - 1 > _MAX_PTR:
            return None
        if self._scan_handle is not None:
            data = read_bytes_from_handle(self._scan_handle, ptr, size)
        else:
            data = self.reader._realm_bytes(self.token[0], ptr, size)
        return data if data and len(data) == size else None

    def _read_std_str(self, buf: bytes, off: int, *, clean_ui: bool = False) -> str:
        if not buf or off < 0 or off + 32 > len(buf):
            return ""
        size, cap = struct.unpack_from("<QQ", buf, off + 16)
        if not 0 < size <= min(cap, 2048) or not 15 <= cap <= 65536:
            return ""
        raw = buf[off:off + size] if cap == 15 else self.block(_u64(buf, off), size)
        if not raw:
            return ""
        text = raw.decode("utf8", "replace")
        if not text or "\ufffd" in text:
            return ""
        return clean_jomini_text(text) if clean_ui else text

    def table(self, pool):
        o = self.o
        head = self.block(pool, max(o["pool_table_ptr"] + 8, o["pool_cap"] + 4))
        if not head:
            return None
        cap = _u32(head, o["pool_cap"])
        if not 0 < cap <= 2_000_000:
            return None
        return self.block(_u64(head, o["pool_table_ptr"]), cap * 16)

    def title(self, tid):
        o = self.o
        slot = (tid & 0xFFFFFF) * 16
        if slot + 16 > len(self.slots):
            return None
        ptr = _u64(self.slots, slot + 8)
        row_size = max(
            o["title_id_off"] + 4,
            o["title_magic_off"] + 4,
            o["title_holder_id"] + 4,
            o["title_liege_id"] + 4,
            o["title_template_ptr"] + 8,
        )
        row = self.block(ptr, row_size)
        magic_val = o.get("title_magic_val", 0x4C616E64)
        if not row or _u32(row, o["title_id_off"]) != tid or _u32(row, o["title_magic_off"]) != magic_val:
            return None
        tmpl_size = max(o["title_template_tier_off"] + 4, o["title_template_key_stdstr"] + 32)
        tmpl = self.block(_u64(row, o["title_template_ptr"]), tmpl_size)
        if not tmpl:
            return None
        tier = _u32(tmpl, o["title_template_tier_off"])
        key = self._read_std_str(tmpl, o["title_template_key_stdstr"], clean_ui=False)
        if not key or (key[:2] in _RAW_LEVELS and _RAW_LEVELS[key[:2]] != tier):
            return None
        return (_valid_handle(_u32(row, o["title_holder_id"])),
                _valid_handle(_u32(row, o["title_liege_id"])), tier, key)

    def chain(self, tid):
        seen, line = set(), []
        saw_barony = False
        for _ in range(8):
            if not tid or tid in seen:
                return _READ_ERROR
            seen.add(tid)
            if tid not in self.nodes:
                resolved = self.title(tid)
                self.nodes[tid] = resolved if resolved is not None else _READ_ERROR
            node = self.nodes[tid]
            if node is _READ_ERROR:
                return _READ_ERROR
            cid, liege_tid, tier, key = node
            if line and tier <= line[-1][2]:
                return _READ_ERROR
            if line or key.startswith("c_"):
                if not cid:
                    return _READ_ERROR
                line.append((cid, key, tier))
            elif key.startswith("b_"):
                saw_barony = True
                if not liege_tid:
                    return _SKIP_VACANT
            else:
                return _SKIP_VACANT if saw_barony and not line else _READ_ERROR
            tid = liege_tid
            if not tid:
                return line if line else (_SKIP_VACANT if saw_barony else _READ_ERROR)
        return _READ_ERROR

    def name(self, cid):
        if cid not in self.names:
            o = self.o
            ptr = self.reader._character_ptr(self.token[0], self.characters, cid, o, read_fn=self.block)
            buf = self.block(ptr + o["char_first_name_stdstr"], 32) if ptr else None
            raw_name = self._read_std_str(buf, 0, clean_ui=True) if buf else ""
            self.names[cid] = " ".join(raw_name.replace("_", " ").split()) if raw_name else ""
            if not self.names[cid]:
                self.partial = True
        return self.names[cid]

    def age(self, cid):
        if cid not in self.ages:
            o = self.o
            b_off = _int(o.get("char_birth_date_hours", "0x64"))
            date_hours = self.token[2]
            ptr = self.reader._character_ptr(self.token[0], self.characters, cid, o, read_fn=self.block)
            if not ptr or not date_hours:
                self.ages[cid] = None
                return None
            raw = self.block(ptr + b_off, 4)
            if not raw or len(raw) != 4:
                self.ages[cid] = None
                return None
            birth_hours = struct.unpack("<i", raw)[0]
            try:
                cy, cm, cd = decode_jomini_date(date_hours)
                by, bm, bd = decode_jomini_date(birth_hours)
                val = cy - by - (1 if (cm, cd) < (bm, bd) else 0)
                self.ages[cid] = val if 0 <= val <= 150 else None
            except Exception:
                self.ages[cid] = None
        return self.ages[cid]

    def label(self, key):
        return ((self.atlas.get_title(key) or {}).get("n") or "").strip()

    def counties(self, keys):
        ordered = tuple(sorted(keys, key=lambda k: (self.label(k).casefold(), k)))
        return ordered, tuple(self.label(k) for k in ordered)

    def collect(self, graph):
        provider = self.reader._provider
        backend = getattr(provider, "_backend", None)
        dedicated_handle: int | None = None
        if isinstance(backend, Win32MemoryBackend) and hasattr(provider, "_lock"):
            with provider._lock:
                if not provider._closed and backend.pid == self.token[0] and bool(provider._validated_base):
                    dedicated_handle = open_readonly_process_handle(self.token[0])
        self._scan_handle = dedicated_handle
        try:
            return self._collect_with_handle(graph)
        finally:
            self._scan_handle = None
            if dedicated_handle is not None:
                try:
                    _K32.CloseHandle(dedicated_handle)
                except Exception:
                    pass

    def _collect_with_handle(self, graph):
        o = self.o
        self.slots = self.table(self.titles)
        hdr_low = min(o["world_prov_arr"], o["world_prov_cnt"])
        hdr_len = max(o["world_prov_arr"] + 8, o["world_prov_cnt"] + 4) - hdr_low
        if not 0 < hdr_len <= 4096:
            return None
        header = self.block(self.token[1] + hdr_low, hdr_len)
        if not header or not self.slots:
            return None
        count = _u32(header, o["world_prov_cnt"] - hdr_low)
        if not 0 < count <= 65536:
            return None
        provinces = self.block(_u64(header, o["world_prov_arr"] - hdr_low), count * 8)
        if not provinces:
            return None
        coastal_provs, sea_adj = self.reader._load_maritime()
        lines, ours, lieges = {}, set(), {self.subject}
        vassals, borders, titles = defaultdict(set), defaultdict(set), {}
        sea_borders_map, sea_titles = defaultdict(set), {}
        own_counties, direct_own_counties, coastal_own_counties = set(), set(), set()
        realm_county_sets: dict[int, set[str]] = defaultdict(set)
        low = min(o["prov_title_id"], o["prov_magic_off"])
        length = max(o["prov_title_id"], o["prov_magic_off"]) + 4 - low
        for index, province in enumerate(graph):
            if index % 64 == 0:
                if self.cancel_event is not None and self.cancel_event.is_set():
                    return None
                if self.token[-1] != self.reader._realm_generation:
                    return None
            ptr = _u64(provinces, province * 8) if 0 < province < count else 0
            row = self.block(ptr + low, length) if _ptr(ptr) else None
            if not row or _u32(row, o["prov_magic_off"] - low) != o["prov_magic_val"]:
                self.partial = True
                continue
            line = self.chain(_valid_handle(_u32(row, o["prov_title_id"] - low)))
            if line is _SKIP_VACANT:
                continue
            if line is _READ_ERROR or not line:
                self.partial = True
                continue
            lines[province] = line
            county_key = line[0][1]
            holders = [entry[0] for entry in line]
            for h_cid in holders:
                realm_county_sets[h_cid].add(county_key)
            if self.subject in holders:
                ours.add(province)
                own_counties.add(county_key)
                if province in coastal_provs:
                    coastal_own_counties.add(county_key)
                pos = holders.index(self.subject)
                lieges.update(holders[pos:])
                if pos == 0:
                    direct_own_counties.add(county_key)
                else:
                    vassals[holders[pos - 1]].add(county_key)
        if not lines:
            return None

        # Compute centroid of subject's own counties for cardinal direction hints
        src_pts: list[tuple[float, float]] = []
        for ck in own_counties:
            tinfo = self.atlas.get_title(ck) or {}
            if "x" in tinfo and "y" in tinfo:
                src_pts.append((float(tinfo["x"]), float(tinfo["y"])))
        src_xy = (
            sum(p[0] for p in src_pts) / len(src_pts),
            sum(p[1] for p in src_pts) / len(src_pts),
        ) if src_pts else None

        neighbor_rel: dict[int, str] = {}
        for province in ours:
            for adjacent in graph[province]:
                if adjacent in ours or adjacent not in lines:
                    continue
                line = lines[adjacent]
                holders_adj = [entry[0] for entry in line]
                cid, key, tier = next(
                    (node for node in reversed(line) if node[0] not in lieges),
                    next((node for node in reversed(line) if node[0] == line[0][0]), line[0]),
                )
                borders[cid].add(line[0][1])
                titles[cid] = min(titles.get(cid, (-tier, key)), (-tier, key))
                if cid not in neighbor_rel:
                    neighbor_rel[cid] = "vassallo stesso signore" if any(h in lieges for h in holders_adj) else "indipendente"

        # Overseas maritime neighbors (exclude land borders to avoid duplicates)
        if sea_adj:
            for province in ours:
                for adjacent in sea_adj.get(province, ()):
                    if adjacent in ours or adjacent not in lines:
                        continue
                    line = lines[adjacent]
                    holders_adj = [entry[0] for entry in line]
                    cid, key, tier = next(
                        (node for node in reversed(line) if node[0] not in lieges),
                        next((node for node in reversed(line) if node[0] == line[0][0]), line[0]),
                    )
                    if cid in borders:
                        continue
                    sea_borders_map[cid].add(line[0][1])
                    sea_titles[cid] = min(sea_titles.get(cid, (-tier, key)), (-tier, key))
                    if cid not in neighbor_rel:
                        neighbor_rel[cid] = "vassallo stesso signore" if any(h in lieges for h in holders_adj) else "indipendente"

        def _make_entry(cid: int, keys: set[str], t_key: str, *, is_maritime: bool) -> RealmBorderEntry:
            c_keys, c_names = self.counties(keys)
            dst_xy = None
            for ck in c_keys:
                ti = self.atlas.get_title(ck) or {}
                if "x" in ti and "y" in ti:
                    dst_xy = (float(ti["x"]), float(ti["y"]))
                    break
            return RealmBorderEntry(
                cid,
                self.name(cid),
                t_key,
                self.label(t_key),
                c_keys,
                c_names,
                neighbor_realm_size=len(realm_county_sets.get(cid, ())),
                neighbor_age=self.age(cid),
                relation_kind=neighbor_rel.get(cid, ""),
                is_maritime=is_maritime,
                direction=self.reader._cardinal_direction(src_xy, dst_xy),
            )

        neighbors = [_make_entry(cid, keys, titles[cid][1], is_maritime=False) for cid, keys in borders.items()]
        sea_neighbors = [_make_entry(cid, keys, sea_titles[cid][1], is_maritime=True) for cid, keys in sea_borders_map.items()]
        entries = [VassalTerritoryEntry(cid, self.name(cid), *self.counties(keys)) for cid, keys in vassals.items()]
        neighbors.sort(key=lambda e: (-len(e.border_county_keys), e.neighbor_name.casefold(), e.neighbor_char_id))
        sea_neighbors.sort(key=lambda e: (-len(e.border_county_keys), e.neighbor_name.casefold(), e.neighbor_char_id))
        entries.sort(key=lambda e: (-len(e.county_keys), e.vassal_name.casefold(), e.vassal_char_id))
        direct_keys, direct_names = self.counties(direct_own_counties)
        _, coastal_names = self.counties(coastal_own_counties)
        return CharacterRealmIntel(
            self.subject,
            tuple(neighbors),
            tuple(entries),
            partial=self.partial,
            sea_borders=tuple(sea_neighbors),
            own_county_keys=direct_keys,
            own_county_names=direct_names,
            coastal_county_names=coastal_names,
            total_realm_counties=len(own_counties),
        )
