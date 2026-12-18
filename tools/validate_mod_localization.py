# -*- coding: UTF-8 -*-
"""Read-only static validator for CK3 Italian localization mods against CK3 1.21.1.1."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import difflib
import json
from pathlib import Path
import re

DEFAULT_CK3_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Crusader Kings III")
DEFAULT_MOD_DIR = Path.home() / "OneDrive" / "Documenti" / "Paradox Interactive" / "Crusader Kings III" / "mod" / "mod_converted"
if not DEFAULT_MOD_DIR.exists():
    DEFAULT_MOD_DIR = Path(r"C:\Users\nemex\OneDrive\Documenti\Paradox Interactive\Crusader Kings III\mod\mod_converted")

_LOC_LINE_RE = re.compile(r'^\s*([A-Za-z0-9_.\-\']+):\d*\s+"(.*)"\s*(?:#.*)?$')
_TOKEN_RE = re.compile(r"\[([^\[\]]+)\]")
_CUSTOM_RE = re.compile(r"(?<![A-Za-z0-9_])Custom(?:2)?\(\s*'([^']+)'")
_CONCEPT_CALL_RE = re.compile(r"(?<![A-Za-z0-9_])Concept\(\s*'([^']+)'")
_BUILTIN_TOP_CALLS: frozenset[str] = frozenset({"Concept", "Select_CString", "SelectLocalization", "AddLocalizationIf", "AddTextIf", "Concatenate"})
_GUI_KEY_REF_RE = re.compile(r'(?:tooltip|text|title|raw_tooltip|default_text)\s*=\s*"([A-Za-z0-9_.\-]+)"')
_DOT_METHOD_RE = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)")
_DOT_CALL_RE = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_TOP_CALL_RE = re.compile(r"^([A-Za-z0-9_]+)\s*\(")
_ROOT_SCOPE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\.")

# Valid Italian grammar helpers and engine aliases not defined verbatim in vanilla English tokens
_ALLOWED_CUSTOM_NAMES: frozenset[str] = frozenset(
    {
        "Custom",
        "Custom2",
        "LocalPlayerString",
        "GetName",
        "GetUIName",
        "GetShortUIName",
    }
)

_ALLOWED_CALLED_METHODS: frozenset[str] = frozenset(
    {
        "Custom",
        "Custom2",
        "GetEffectDescriptionWithoutNeeds",
    }
)

_INTENTIONAL_EMPTY_KEYS: frozenset[str] = frozenset(
    {
        "CHARACTER_NAME_MY",
        "CHARACTER_NAME_MY_CAPITALIZED",
        "DEFAULT_TITLE_NAME_ARTICLE",
        "CHARACTER_POSS_CHECK",
        "CHARACTER_POSS",
        "num_suffix_0",
        "disease_ill_article",
        "mercenary_company_vanguard_of_kilwa_article",
        "mercenary_company_sofala_guardians_article",
        "mercenary_company_league_of_gods_house_article",
        "mercenary_company_gray_league_article",
        "mercenary_company_rhaetian_column_article",
        "POSSESSIVE_CHECK",
        "POSSESSIVE_GENERAL",
        "SUPPRESS",
    }
)

_INTENTIONAL_EMPTY_PREFIXES: tuple[str, ...] = (
    "CustomLoc_",
    "doctrine_parameter_",
    "my_realm_window_",
    "scheme_countermeasure_parameter_",
)

_TAG_OPEN_RE = re.compile(r"(?<!\\)#([A-Za-z_][A-Za-z0-9_;:]*)")
_TAG_CLOSE_RE = re.compile(r"(?<!\\)#!")
_ALLOWED_COMPOUND_PIPE_FLAGS: frozenset[str] = frozenset({"lE", "UE", "Vl"})


@dataclass(frozen=True)
class LocIssue:
    """Single localization or GUI validation error."""

    category: str
    key: str
    rel_file: str
    line_no: int
    detail: str


def _load_loc_map(
    dirs: list[Path], *, track_malformed: bool = False
) -> tuple[dict[str, tuple[str, Path, int]], dict[str, list[tuple[Path, int]]], list[tuple[Path, int, str]]]:
    entries: dict[str, tuple[str, Path, int]] = {}
    duplicates: dict[str, list[tuple[Path, int]]] = {}
    malformed: list[tuple[Path, int, str]] = []
    for d in dirs:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*l_english.yml")):
            raw_text = p.read_text(encoding="utf-8-sig", errors="replace")
            for idx, line in enumerate(raw_text.splitlines(), 1):
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or stripped.startswith("l_english:"):
                    continue
                m = _LOC_LINE_RE.match(line)
                if not m:
                    if track_malformed:
                        malformed.append((p, idx, stripped[:100]))
                    continue
                k, val = m.group(1), m.group(2)
                if k in entries:
                    duplicates.setdefault(k, [(entries[k][1], entries[k][2])]).append((p, idx))
                entries[k] = (val, p, idx)
    return entries, duplicates, malformed


def _collect_game_concepts(dirs: list[Path]) -> set[str]:
    concepts: set[str] = set()
    for d in dirs:
        if not d.exists():
            continue
        for p in d.rglob("*.txt"):
            txt = p.read_text(encoding="utf-8-sig", errors="replace")
            for m in re.finditer(r"^([a-zA-Z0-9_]+)\s*=\s*\{", txt, re.MULTILINE):
                c = m.group(1)
                concepts.add(c)
                concepts.add(c + "_i")
            for m in re.finditer(r"alias\s*=\s*\{([^}]+)\}", txt, re.DOTALL):
                for a in re.findall(r"[a-zA-Z0-9_]+", m.group(1)):
                    concepts.add(a)
                    concepts.add(a + "_i")
    return concepts


def _collect_texticons(dirs: list[Path]) -> set[str]:
    icons: set[str] = set()
    for d in dirs:
        if not d.exists():
            continue
        for p in d.rglob("*.gui"):
            txt = p.read_text(encoding="utf-8-sig", errors="replace")
            for m in re.finditer(r"\btexticon\s*=\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", txt):
                im = re.search(r'\bicon\s*=\s*"?([A-Za-z0-9_.\-]+)"?', m.group(1))
                if im:
                    icons.add(im.group(1))
    return icons


def _collect_custom_locs(dirs: list[Path]) -> set[str]:
    names: set[str] = set()
    for d in dirs:
        if not d.exists():
            continue
        for p in d.rglob("*.txt"):
            txt = p.read_text(encoding="utf-8-sig", errors="replace")
            for m in re.finditer(r"^([A-Za-z0-9_]+)\s*=\s*\{", txt, re.MULTILINE):
                names.add(m.group(1))
    return names


def _collect_regex_ids(dirs: list[Path], pattern: re.Pattern[str]) -> set[str]:
    """Collect script IDs matching pattern from comment-stripped Paradox .txt files."""
    ids: set[str] = set()
    for d in dirs:
        if not d.exists():
            continue
        for p in d.rglob("*.txt"):
            txt = p.read_text(encoding="utf-8-sig", errors="replace")
            cleaned = re.sub(r"#.*", "", txt)
            for m in pattern.finditer(cleaned):
                ids.add(m.group(1))
    return ids


def _collect_def_ids(dirs: list[Path]) -> set[str]:
    """Collect top-level script object IDs from Paradox common definition directories."""
    return _collect_regex_ids(dirs, re.compile(r"^([A-Za-z_][A-Za-z0-9_.\-]*)\s*=\s*\{", re.MULTILINE))


def _collect_script_values(dirs: list[Path]) -> set[str]:
    """Collect top-level script value identifiers from common/script_values directories."""
    return _collect_regex_ids(dirs, re.compile(r"^([A-Za-z_][A-Za-z0-9_.\-]*)\s*=", re.MULTILINE))


def _collect_titles(dirs: list[Path]) -> set[str]:
    """Collect landed title keys (e/k/d/c/b/h_*) from common/landed_titles directories."""
    return _collect_regex_ids(dirs, re.compile(r"\b([ekdcbh]_[A-Za-z0-9_\-]+)\s*=\s*\{"))


def _collect_exe_symbols(exe_path: Path) -> set[str]:
    if not exe_path.exists():
        return set()
    data = exe_path.read_bytes()
    return {m.group(0).decode("ascii") for m in re.finditer(rb"(?<=\x00)[A-Za-z_][A-Za-z0-9_]{2,70}(?=\x00)", data)}


def _collect_gui_keys(gui_dir: Path) -> set[str]:
    keys: set[str] = set()
    if not gui_dir.exists():
        return keys
    for p in gui_dir.rglob("*.gui"):
        txt = p.read_text(encoding="utf-8-sig", errors="replace")
        for m in _GUI_KEY_REF_RE.finditer(txt):
            keys.add(m.group(1))
    return keys


def _collect_gui_and_binding_symbols(ck3_dir: Path) -> tuple[set[str], set[str], set[str]]:
    methods: set[str] = set()
    calls: set[str] = set()
    called_methods: set[str] = set()
    for base in (ck3_dir / "game" / "gui", ck3_dir / "game" / "data_binding"):
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p.suffix not in (".gui", ".txt"):
                continue
            txt = p.read_text(encoding="utf-8-sig", errors="replace")
            for m in _TOKEN_RE.finditer(txt):
                expr = m.group(1).split("|")[0].strip()
                for dm in _DOT_METHOD_RE.findall(expr):
                    methods.add(dm)
                for dmc in _DOT_CALL_RE.findall(expr):
                    called_methods.add(dmc)
                for fn in re.findall(r"(?<![A-Za-z0-9_.])([A-Za-z_][A-Za-z0-9_]*)\s*\(", expr):
                    calls.add(fn)
            for m in re.finditer(r"^\s*macro\s*=\s*\{\s*definition\s*=\s*\"([A-Za-z_][A-Za-z0-9_]*)", txt, re.MULTILINE):
                calls.add(m.group(1))
    return methods, calls, called_methods


def _validate_gui_overrides(ck3_dir: Path, mod_dir: Path) -> list[LocIssue]:
    issues: list[LocIssue] = []
    steam_gui = ck3_dir / "game" / "gui"
    mod_gui = mod_dir / "gui"
    if not mod_gui.exists():
        return issues
    for mp in sorted(mod_gui.rglob("*.gui")):
        rel = mp.relative_to(mod_gui)
        vp = steam_gui / rel
        if not vp.exists():
            continue
        ml = mp.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        vl = vp.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        if vp.read_bytes().startswith(b"\xef\xbb\xbf") and not mp.read_bytes().startswith(b"\xef\xbb\xbf"):
            issues.append(
                LocIssue(
                    category="missing_gui_utf8_bom",
                    key=rel.as_posix(),
                    rel_file=(Path("gui") / rel).as_posix(),
                    line_no=1,
                    detail="BOM UTF-8 mancante in override .gui rispetto a vanilla",
                )
            )
        changed = sum(1 for l in difflib.unified_diff(vl, ml, n=0) if l.startswith(("+", "-")) and not l.startswith(("+++", "---")))
        if changed > 10:
            issues.append(
                LocIssue(
                    category="gui_override_drift",
                    key=rel.as_posix(),
                    rel_file=(Path("gui") / rel).as_posix(),
                    line_no=1,
                    detail=f"Override GUI diverge da vanilla ({changed} righe modificate) e puo nascondere patch Florin",
                )
            )
    return issues


def validate_mod(ck3_dir: Path, mod_dir: Path) -> dict[str, object]:
    """Validate mod localization and GUI overrides against CK3 1.21.1.1 sources."""
    van_entries, _, _ = _load_loc_map(
        [
            ck3_dir / "game" / "localization",
            ck3_dir / "clausewitz" / "localization",
            ck3_dir / "jomini" / "localization",
        ]
    )
    mod_entries, mod_duplicates, mod_malformed = _load_loc_map([mod_dir / "localization"], track_malformed=True)

    # Detect file-level duplicate overrides where vanilla moved keys to another file
    van_key_to_rel: dict[str, str] = {}
    for base in (ck3_dir / "game" / "localization",):
        if base.exists():
            for p in base.rglob("*l_english.yml"):
                rel = p.relative_to(base).as_posix()
                for line in p.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                    m = _LOC_LINE_RE.match(line)
                    if m:
                        van_key_to_rel[m.group(1)] = rel

    concepts = _collect_game_concepts(
        [ck3_dir / "game" / "common" / "game_concepts", mod_dir / "common" / "game_concepts"]
    )
    concepts.update(_collect_texticons([ck3_dir / "game" / "gui", mod_dir / "gui"]))
    custom_locs = _collect_custom_locs(
        [
            ck3_dir / "game" / "common" / "customizable_localization",
            mod_dir / "common" / "customizable_localization",
        ]
    )
    trait_ids = _collect_def_ids(
        [ck3_dir / "game" / "common" / "traits", mod_dir / "common" / "traits"]
    )
    modif_ids = _collect_def_ids(
        [
            ck3_dir / "game" / "common" / "modifiers",
            ck3_dir / "game" / "common" / "opinion_modifiers",
            mod_dir / "common" / "modifiers",
            mod_dir / "common" / "opinion_modifiers",
        ]
    )
    script_value_ids = _collect_script_values(
        [ck3_dir / "game" / "common" / "script_values", mod_dir / "common" / "script_values"]
    )
    decision_ids = _collect_def_ids(
        [ck3_dir / "game" / "common" / "decisions", mod_dir / "common" / "decisions"]
    )
    building_ids = _collect_def_ids(
        [ck3_dir / "game" / "common" / "buildings", mod_dir / "common" / "buildings"]
    )
    title_ids = _collect_titles(
        [ck3_dir / "game" / "common" / "landed_titles", mod_dir / "common" / "landed_titles"]
    )
    indented_block_re = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.\-]*)\s*=\s*\{", re.MULTILINE)
    faith_ids = _collect_def_ids(
        [ck3_dir / "game" / "common" / "religion" / "faith_types", mod_dir / "common" / "religion" / "faith_types"]
    )
    rite_ids = _collect_def_ids(
        [ck3_dir / "game" / "common" / "religion" / "rite_types", mod_dir / "common" / "religion" / "rite_types"]
    )
    doctrine_ids = _collect_regex_ids(
        [ck3_dir / "game" / "common" / "religion" / "doctrine_types", mod_dir / "common" / "religion" / "doctrine_types"],
        indented_block_re,
    )
    tenet_ids = _collect_regex_ids(
        [ck3_dir / "game" / "common" / "religion" / "tenet_types", mod_dir / "common" / "religion" / "tenet_types"],
        indented_block_re,
    )
    great_project_ids = _collect_def_ids(
        [ck3_dir / "game" / "common" / "great_projects" / "types", mod_dir / "common" / "great_projects" / "types"]
    )
    focus_ids = _collect_def_ids(
        [ck3_dir / "game" / "common" / "focuses", mod_dir / "common" / "focuses"]
    )
    ref_checks = (
        ("GetTrait", "invalid_trait_id", trait_ids),
        ("GetModifier", "invalid_modifier_id", modif_ids),
        ("ScriptValue", "invalid_script_value_id", script_value_ids),
        ("GetDecisionWithKey", "invalid_decision_id", decision_ids),
        ("GetBuildingType", "invalid_building_id", building_ids),
        ("GetTitleByKey", "invalid_title_id", title_ids),
        ("GetFaithByKey", "invalid_faith_id", faith_ids),
        ("GetRiteByKey", "invalid_rite_id", rite_ids),
        ("GetDoctrineType", "invalid_doctrine_id", doctrine_ids),
        ("GetTenetType", "invalid_tenet_id", tenet_ids),
        ("GetGreatProjectType", "invalid_great_project_id", great_project_ids),
        ("GetFocus", "invalid_focus_id", focus_ids),
    )
    exe_syms = _collect_exe_symbols(ck3_dir / "binaries" / "ck3.exe")
    gui_keys = _collect_gui_keys(ck3_dir / "game" / "gui")
    gui_methods, gui_calls, gui_called_methods = _collect_gui_and_binding_symbols(ck3_dir)

    van_exprs_global: set[str] = set()
    van_roots_global: set[str] = set()
    van_methods_global: set[str] = set(gui_methods)
    van_called_methods: set[str] = set(gui_called_methods)
    van_calls_global: set[str] = set(gui_calls) | set(_BUILTIN_TOP_CALLS)
    van_single_flags: set[str] = set()
    for val, _, _ in van_entries.values():
        for raw_t in _TOKEN_RE.findall(val):
            in_sq_v = False
            p_v = -1
            for idx_v, ch_v in enumerate(raw_t):
                if ch_v == "'":
                    in_sq_v = not in_sq_v
                elif ch_v == "|" and not in_sq_v:
                    p_v = idx_v
                    break
            if p_v != -1:
                for seg_v in raw_t[p_v + 1 :].split("|"):
                    s_v = seg_v.strip()
                    if s_v:
                        van_single_flags.add(s_v)
                expr = raw_t[:p_v].strip()
            else:
                expr = raw_t.strip()
            van_exprs_global.add(expr)
            for dm in _DOT_METHOD_RE.findall(expr):
                van_methods_global.add(dm)
            for dmc in _DOT_CALL_RE.findall(expr):
                van_called_methods.add(dmc)
            for fn in re.findall(r"(?<![A-Za-z0-9_.])([A-Za-z_][A-Za-z0-9_]*)\s*\(", expr):
                van_calls_global.add(fn)
            rm = _ROOT_SCOPE_RE.match(expr)
            if rm:
                van_roots_global.add(rm.group(1))

    issues: list[LocIssue] = []
    issues.extend(_validate_gui_overrides(ck3_dir, mod_dir))

    # File-level checks on mod localization: UTF-8 BOM, l_english header, shadowed vanilla keys, duplicate keys
    mod_loc_root = mod_dir / "localization"
    if mod_loc_root.exists():
        for mp in sorted(mod_loc_root.rglob("*l_english.yml")):
            raw_b = mp.read_bytes()
            rel_m = mp.relative_to(mod_dir).as_posix()
            if not raw_b.startswith(b"\xef\xbb\xbf"):
                issues.append(LocIssue("missing_utf8_bom", mp.name, rel_m, 1, f"BOM UTF-8 mancante in {rel_m}"))
            lines_m = raw_b.decode("utf-8-sig", errors="replace").splitlines()
            first_non_empty = next((ln_s.strip() for ln_s in lines_m if ln_s.strip() and not ln_s.strip().startswith("#")), "")
            if not first_non_empty.startswith("l_english:"):
                issues.append(LocIssue("missing_lang_header", mp.name, rel_m, 1, f"Header l_english: mancante/invalido in {rel_m}"))
            van_shadow = ck3_dir / "game" / "localization" / mp.relative_to(mod_loc_root)
            if van_shadow.exists():
                for ln_no_v, ln_v in enumerate(van_shadow.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
                    mv_shadow = _LOC_LINE_RE.match(ln_v)
                    if mv_shadow:
                        vk = mv_shadow.group(1)
                        if vk not in mod_entries:
                            issues.append(
                                LocIssue(
                                    "missing_shadowed_vanilla_key",
                                    vk,
                                    rel_m,
                                    ln_no_v,
                                    f"Chiave vanilla '{vk}' oscurata dal file ombra {rel_m}",
                                )
                            )
    mod_cl_root = mod_dir / "common" / "customizable_localization"
    if mod_cl_root.exists():
        for cp_txt in sorted(mod_cl_root.rglob("*.txt")):
            raw_cl = cp_txt.read_bytes()
            rel_cl = cp_txt.relative_to(mod_dir).as_posix()
            if not raw_cl.startswith(b"\xef\xbb\xbf"):
                issues.append(LocIssue("missing_custom_loc_bom", cp_txt.name, rel_cl, 1, f"BOM UTF-8 mancante in {rel_cl}"))
            for ln_no_cl, ln_cl in enumerate(raw_cl.decode("utf-8-sig", errors="replace").splitlines(), 1):
                if ln_cl.lstrip().startswith("//"):
                    issues.append(
                        LocIssue(
                            "malformed_custom_loc_comment",
                            cp_txt.name,
                            rel_cl,
                            ln_no_cl,
                            f"Commento C++ '//' non valido in {rel_cl}:{ln_no_cl}",
                        )
                    )
    for dup_k, dup_locs in sorted(mod_duplicates.items()):
        p_first, ln_first = dup_locs[-1]
        try:
            rel_dup = p_first.relative_to(mod_dir).as_posix()
        except ValueError:
            rel_dup = str(p_first)
        issues.append(LocIssue("duplicate_key", dup_k, rel_dup, ln_first, f"Chiave duplicata ({len(dup_locs)} occorrenze)"))
    for mp_bad, ln_bad, raw_bad in mod_malformed:
        try:
            rel_bad = mp_bad.relative_to(mod_dir).as_posix()
        except ValueError:
            rel_bad = str(mp_bad)
        issues.append(LocIssue("malformed_line", mp_bad.name, rel_bad, ln_bad, f"Riga YAML malformata: {raw_bad}"))

    # Check trade_system duplicate keys moved to trade_profit_history in 1.21.1.1
    mod_eng_root = mod_dir / "localization"
    if mod_eng_root.exists():
        for k, (_, p, line_no) in mod_entries.items():
            try:
                mod_rel = p.relative_to(mod_eng_root).as_posix()
            except ValueError:
                continue
            van_rel = van_key_to_rel.get(k)
            if van_rel and van_rel != mod_rel and k.startswith("MSG_TRADE_ROUTE_"):
                issues.append(
                    LocIssue(
                        category="duplicate_moved_key",
                        key=k,
                        rel_file=mod_rel,
                        line_no=line_no,
                        detail=f"Chiave spostata in vanilla 1.21.1.1 verso {van_rel}",
                    )
                )

    def _has_balanced_brackets(text: str) -> tuple[bool, list[str]]:
        toks: list[str] = []
        depth = 0
        start = -1
        for idx_c, ch in enumerate(text):
            if ch == "[":
                if depth != 0:
                    return False, []
                depth += 1
                start = idx_c
            elif ch == "]":
                depth -= 1
                if depth < 0:
                    return False, []
                toks.append(text[start + 1 : idx_c])
                start = -1
        return depth == 0, toks

    def _split_call_args(inner: str) -> list[str]:
        args: list[str] = []
        cur: list[str] = []
        depth = 0
        in_sq = False
        i_pos = 0
        while i_pos < len(inner):
            ch = inner[i_pos]
            if in_sq:
                cur.append(ch)
                if ch == "'":
                    nxt = inner[i_pos + 1] if i_pos + 1 < len(inner) else ""
                    if nxt in ("", ",", ")", " ", "\t"):
                        in_sq = False
            else:
                if ch == "'":
                    in_sq = True
                    cur.append(ch)
                elif ch == "(":
                    depth += 1
                    cur.append(ch)
                elif ch == ")":
                    depth -= 1
                    cur.append(ch)
                elif ch == "," and depth == 0:
                    args.append("".join(cur).strip())
                    cur = []
                    i_pos += 1
                    continue
                else:
                    cur.append(ch)
            i_pos += 1
        args.append("".join(cur).strip())
        return args

    _CALL_ARITIES: dict[str, tuple[int, int]] = {
        "Select_CString": (3, 3),
        "SelectLocalization": (3, 3),
        "Concept": (2, 2),
        "AddLocalizationIf": (2, 3),
        "AddTextIf": (2, 2),
    }

    def _tag_diff(text: str) -> int:
        stripped = re.sub(r"\[[^\[\]]*\]", "", text)
        return len(_TAG_OPEN_RE.findall(stripped)) - len(_TAG_CLOSE_RE.findall(stripped))

    all_known_loc_keys: set[str] = set(van_entries.keys()) | set(mod_entries.keys())

    for k, (mv, mp, line_no) in mod_entries.items():
        vv_ent = van_entries.get(k)
        vv = vv_ent[0] if vv_ent is not None else None
        if vv is not None and mv == vv:
            continue
        rel_f = mp.relative_to(mod_dir).as_posix()

        # Check accidentally emptied or self-key-corrupted overrides
        if (
            mv == ""
            and k not in _INTENTIONAL_EMPTY_KEYS
            and not k.startswith(_INTENTIONAL_EMPTY_PREFIXES)
            and (vv is None or vv != "")
        ):
            issues.append(LocIssue("empty_override", k, rel_f, line_no, f"Valore svuotato rispetto al vanilla o mod-only vuoto in {k}"))
            continue
        if (k + ":") in mv:
            issues.append(LocIssue("self_key_in_value", k, rel_f, line_no, f"Nome chiave ripetuto nel valore di {k}"))
            continue

        # Check corrupted $VAR$ placeholders (spaces or translated non-ASCII identifiers) and unknown $key$ refs
        mv_no_sq = re.sub(r"'[^']*'", "", mv)
        dollar_err = False
        for dm_var in re.finditer(r"\$([^\$]+)\$", mv_no_sq):
            inner_v = dm_var.group(1)
            if " " in inner_v or not re.fullmatch(r"[A-Za-z0-9_.\-|+=^*,:;/%]+", inner_v):
                if vv is None or dm_var.group(0) not in vv:
                    issues.append(LocIssue("invalid_dollar_var", k, rel_f, line_no, f"Variabile $...$ malformata o tradotta '{dm_var.group(0)}'"))
                    dollar_err = True
                    break
        if not dollar_err:
            vv_dollar_refs = (
                {m.group(1) for m in re.finditer(r"\$([A-Za-z0-9_.\-]+)(?:\|[^\$]*)?\$", vv)}
                if vv is not None
                else set()
            )
            for dm_ref in re.finditer(r"\$([A-Za-z0-9_.\-]+)(?:\|[^\$]*)?\$", mv_no_sq):
                ref_key = dm_ref.group(1)
                if ref_key not in all_known_loc_keys and (vv is None or ref_key not in vv_dollar_refs):
                    if vv is not None or any(c.islower() for c in ref_key):
                        issues.append(LocIssue("invalid_dollar_key_ref", k, rel_f, line_no, f"Riferimento chiave ${ref_key}$ inesistente in {k}"))
                        dollar_err = True
                        break
        if dollar_err:
            continue

        # Check unbalanced #TAG / #! formatting pairs and dropped or stray leading #! closes
        dropped_leading_close = vv is not None and vv.startswith("#!") and not mv.startswith("#!")
        stray_leading_close = (
            mv.startswith("#!")
            and not (vv is not None and vv.startswith("#!"))
            and len(_TAG_OPEN_RE.findall(mv)) == 0
        )
        if (vv is not None and _tag_diff(vv) == 0 and _tag_diff(mv) != 0) or dropped_leading_close or stray_leading_close:
            issues.append(LocIssue("unbalanced_format_tags", k, rel_f, line_no, f"Tag #TAG / #! sbilanciati in {k}"))
            continue

        # Check unescaped inner quotes mismatch and mixed/odd quotes or guillemets
        unesc_q = len(re.findall(r'(?<!\\)"', mv))
        v_unesc_q = len(re.findall(r'(?<!\\)"', vv)) if vv is not None else 0
        if unesc_q > 0 and (vv is None or unesc_q != v_unesc_q):
            issues.append(LocIssue("unescaped_quotes", k, rel_f, line_no, f"Virgolette non escapate ({unesc_q} vs {v_unesc_q}) in {k}"))
            continue
        esc_q = len(re.findall(r'\\"', mv))
        tot_q = unesc_q + esc_q
        v_tot_q = (v_unesc_q + len(re.findall(r'\\"', vv))) if vv is not None else 0
        g_open = mv.count("«")
        g_close = mv.count("»")
        if (
            (unesc_q > 0 and esc_q > 0)
            or (g_open != g_close and (vv is None or v_tot_q % 2 == 0))
            or (
                (g_open > 0 or g_close > 0)
                and (tot_q % 2 == 1)
                and ((g_open - g_close + (1 if esc_q % 2 else 0)) != 0 or g_open == g_close)
            )
            or (
                tot_q % 2 == 1
                and (vv is None or v_tot_q % 2 == 0 or (g_open == g_close == 0 and tot_q != v_tot_q))
            )
        ):
            issues.append(
                LocIssue(
                    "asymmetric_or_odd_quotes",
                    k,
                    rel_f,
                    line_no,
                    f"Virgolette/caporali asimmetrici o dispari (unesc={unesc_q}, esc={esc_q}, g={g_open}/{g_close}) in {k}",
                )
            )
            continue

        # Check likely truncated overrides relative to CK3 vanilla
        if vv is not None and vv != "":
            mv_s = mv.rstrip()
            vv_s = vv.rstrip()
            vv_closed = bool(re.search(r'(?:[.!?)"\'\]]|#!|\\n)\s*$', vv))
            is_nl_only = mv.strip() == "" and ("\\n" in mv or "\n" in mv)
            is_q_trunc = mv.endswith("\\") or (len(vv) >= 60 and len(mv) < 0.45 * len(vv) and ('"' in vv or "\\n" in vv))
            is_sq_trunc = (
                len(vv) >= 35
                and ('"' in vv or '\\"' in vv)
                and len(mv) < 0.70 * len(vv)
                and mv.count('"') == 0
                and mv.count('\\"') == 0
                and not ("«" in mv and "»" in mv)
                and (vv.count('"') + vv.count('\\"')) >= 2
            )
            is_severe_markup_cut = (
                len(vv) >= 60
                and len(mv) < 0.12 * len(vv)
                and ("#EMP" in vv or " — " in vv or (mv != mv_s and not mv_s.endswith((".", "!", "?"))))
            )
            missing_quote = ('"' in vv or '\\"' in vv) and ('"' not in mv and '\\"' not in mv)
            missing_sq_quote = (vv_s.endswith("'") or " '" in vv) and mv.count("'") <= vv.count("'") - 2
            is_dangling_cut = (
                vv_closed
                and mv != mv_s
                and not vv.endswith(" ")
                and len(mv_s) >= 2
                and not mv_s.endswith((".", "!", "?", "]", ")", "#!", "'", '"', "»", ";", ","))
                and (missing_quote or missing_sq_quote or "#EMP" in vv or mv_s.endswith(":") or len(mv) < 0.25 * len(vv))
            )
            is_nl_trunc = (
                (mv_s.endswith("\\n\\n") or mv_s.endswith("\\n"))
                and not (vv_s.endswith("\\n\\n") or vv_s.endswith("\\n"))
                and (
                    len(mv) < 0.85 * len(vv)
                    or (('"' in vv or '\\"' in vv or "\u201c" in vv) and not ('"' in mv or '\\"' in mv or "\u201c" in mv or "\u00ab" in mv))
                    or vv.count("[Glossary(") > mv.count("[Glossary(")
                    or vv.count("[AddLocalizationIf(") > mv.count("[AddLocalizationIf(")
                )
            )
            mv_words = mv_s.lower().split()
            is_dropped_only_expr = (
                mv.count("[") < vv.count("[")
                and len(mv) <= 50
                and len(vv) >= 40
                and bool(mv_words)
                and mv_words[-1] in {"che", "di", "da", "per", "the", "of", "e", "ed", "and"}
            )
            if (
                is_nl_only
                or is_q_trunc
                or is_sq_trunc
                or is_severe_markup_cut
                or is_dangling_cut
                or is_nl_trunc
                or is_dropped_only_expr
            ):
                issues.append(
                    LocIssue(
                        "truncated_override",
                        k,
                        rel_f,
                        line_no,
                        f"Valore probabilmente troncato ({len(mv)} vs {len(vv)} char vanilla) in {k}",
                    )
                )
                continue

        m_ok, raw_tokens = _has_balanced_brackets(mv)
        v_ok = _has_balanced_brackets(vv)[0] if vv is not None else True
        if not m_ok and v_ok:
            issues.append(LocIssue("unbalanced_brackets", k, rel_f, line_no, f"Parentesi quadre sbilanciate o annidate in {k}"))
            continue

        # Curly typography quotes inside Jomini expressions (outside straight-quoted literals)
        for raw_t in raw_tokens:
            t_no_sq = re.sub(r"'[^']*'", "", raw_t)
            if "\u2018" in t_no_sq or "\u2019" in t_no_sq or "\u201c" in t_no_sq or "\u201d" in t_no_sq:
                issues.append(LocIssue("curly_quotes_in_expr", k, rel_f, line_no, f"Apici tipografici curvi dentro [{raw_t}]"))

        v_exprs = {t.split("|")[0].strip() for t in _TOKEN_RE.findall(vv)} if vv is not None else set()
        seen_err = False
        for raw_t in raw_tokens:
            if "||" in raw_t and (vv is None or "||" not in vv):
                issues.append(LocIssue("syntax_pipe_error", k, rel_f, line_no, f"Doppia pipe '||' non valida in [{raw_t}]"))
                seen_err = True
                break
            in_sq_t = False
            pipe_idx = -1
            for idx_t, ch_t in enumerate(raw_t):
                if ch_t == "'":
                    in_sq_t = not in_sq_t
                elif ch_t == "|" and not in_sq_t:
                    pipe_idx = idx_t
                    break
            if pipe_idx != -1:
                fmt_all = raw_t[pipe_idx + 1 :]
                fmt_segs = [s.strip() for s in fmt_all.split("|")]
                if (vv is None or raw_t not in vv) and (
                    any(s == "" for s in fmt_segs)
                    or not all(s in van_single_flags or s in _ALLOWED_COMPOUND_PIPE_FLAGS for s in fmt_segs)
                ):
                    issues.append(LocIssue("syntax_pipe_error", k, rel_f, line_no, f"Formato pipe non valido in [{raw_t}]"))
                    seen_err = True
                    break
                expr = raw_t[:pipe_idx].strip()
            else:
                expr = raw_t.strip()

            expr_no_sq_suf = re.sub(r"'[^']*'", "''", expr)
            if (vv is None or raw_t not in vv) and re.search(r"\)\s*(?:[^.\s\)\],]|\()", expr_no_sq_suf):
                issues.append(LocIssue("syntax_paren_suffix", k, rel_f, line_no, f"Suffisso non valido dopo ')' in [{raw_t}]"))
                seen_err = True
                break

            if not expr or expr in v_exprs or expr in van_exprs_global:
                continue

            # Check balanced parentheses and single quotes (plus reject \' inside expressions not verbatim in vanilla)
            in_sq = False
            parens = 0
            prev_bs = False
            pq_err = ""
            for ec in expr:
                if ec == "\\" and not prev_bs:
                    prev_bs = True
                    continue
                if ec == "'" and not prev_bs:
                    in_sq = not in_sq
                elif ec == "'" and prev_bs:
                    pq_err = f"Apice escapato non valido in [{expr}]"
                    break
                elif not in_sq:
                    if ec == "(":
                        parens += 1
                    elif ec == ")":
                        parens -= 1
                        if parens < 0:
                            pq_err = f"Parentesi chiusa ) senza aperta in [{expr}]"
                            break
                prev_bs = False
            if not pq_err and in_sq:
                pq_err = f"Apice singolo non chiuso in [{expr}]"
            if not pq_err and parens != 0:
                pq_err = f"Parentesi tonde sbilanciate ({parens}) in [{expr}]"
            if pq_err:
                issues.append(LocIssue("unbalanced_parens_or_quotes", k, rel_f, line_no, pq_err))
                seen_err = True
                break

            # Check arity and inner unescaped apostrophes in standard Paradox loc calls
            for fn_name, (min_a, max_a) in _CALL_ARITIES.items():
                for cm in re.finditer(rf"(?<![A-Za-z0-9_.]){fn_name}\s*\(", expr):
                    pos = cm.end() - 1
                    d2 = 0
                    end = -1
                    for j_idx in range(pos, len(expr)):
                        if expr[j_idx] == "(":
                            d2 += 1
                        elif expr[j_idx] == ")":
                            d2 -= 1
                            if d2 == 0:
                                end = j_idx
                                break
                    if end > pos:
                        args_list = _split_call_args(expr[pos + 1 : end])
                        for a_val in args_list:
                            a_s = a_val.strip()
                            if a_s.startswith("'") and a_s.endswith("'") and len(a_s) >= 2 and "'" in a_s[1:-1]:
                                issues.append(
                                    LocIssue(
                                        "unbalanced_parens_or_quotes",
                                        k,
                                        rel_f,
                                        line_no,
                                        f"Apostrofo non consentito dentro literal {a_s} in {fn_name}(...)",
                                    )
                                )
                                seen_err = True
                                break
                        if seen_err:
                            break
                        if not (min_a <= len(args_list) <= max_a):
                            issues.append(
                                LocIssue(
                                    "invalid_call_arity",
                                    k,
                                    rel_f,
                                    line_no,
                                    f"Numero argomenti non valido ({len(args_list)}) per {fn_name}(...) in [{expr}]",
                                )
                            )
                            seen_err = True
                            break
                if seen_err:
                    break
            if seen_err:
                break

            # Top-level commas outside parentheses & dot spacing errors
            d_top = 0
            sq_top = False
            has_top_comma = False
            for ch_e in expr:
                if ch_e == "'":
                    sq_top = not sq_top
                elif not sq_top:
                    if ch_e == "(":
                        d_top += 1
                    elif ch_e == ")":
                        d_top -= 1
                    elif ch_e == "," and d_top == 0:
                        has_top_comma = True
                        break
            if has_top_comma:
                issues.append(LocIssue("syntax_dot_error", k, rel_f, line_no, f"Virgola top-level non valida in [{expr}]"))
                seen_err = True
                break

            expr_no_lit = re.sub(r"'[^']*'", "''", expr)
            if (
                ".." in expr_no_lit
                or expr_no_lit.endswith(".")
                or re.search(r"\.\s+[A-Za-z_]", expr_no_lit)
                or re.search(r"\s+\.[A-Za-z_]", expr_no_lit)
            ):
                issues.append(LocIssue("syntax_dot_error", k, rel_f, line_no, f"Errore sintassi punto/spazio in [{expr}]"))
                seen_err = True
                break

            if re.fullmatch(r"[A-Za-z\u00e0-\u00ff0-9_\- ]+", expr) and not expr.isdigit():
                if expr not in concepts and expr.lower() not in concepts:
                    issues.append(LocIssue("invalid_concept", k, rel_f, line_no, f"Concetto/icona inesistente [{expr}]"))
                    seen_err = True
                    break

            for cc in _CONCEPT_CALL_RE.findall(expr):
                if cc not in concepts:
                    issues.append(LocIssue("invalid_concept_call", k, rel_f, line_no, f"Concept('{cc}') inesistente"))
                    seen_err = True
                    break
            if seen_err:
                break

            for cn in _CUSTOM_RE.findall(expr):
                if cn not in custom_locs:
                    issues.append(LocIssue("invalid_custom_loc", k, rel_f, line_no, f"Custom('{cn}') inesistente"))
                    seen_err = True
                    break
            if seen_err:
                break

            for dm in _DOT_METHOD_RE.findall(expr):
                if dm not in van_methods_global and dm not in exe_syms and dm not in _ALLOWED_CUSTOM_NAMES:
                    issues.append(LocIssue("invalid_dot_method", k, rel_f, line_no, f"Metodo inesistente '.{dm}' in [{expr}]"))
                    seen_err = True
                    break
            if seen_err:
                break

            for dmc in _DOT_CALL_RE.findall(expr):
                if dmc not in van_called_methods and dmc not in _ALLOWED_CALLED_METHODS:
                    issues.append(
                        LocIssue("invalid_dot_method", k, rel_f, line_no, f"Chiamata metodo inesistente '.{dmc}(...)' in [{expr}]")
                    )
                    seen_err = True
                    break
            if seen_err:
                break

            for fn_g, cat_g, target_ids in ref_checks:
                for gm in re.finditer(rf"\b{fn_g}\(\s*'([^']*)'", expr):
                    oid = gm.group(1)
                    if oid != oid.strip():
                        issues.append(
                            LocIssue("whitespace_in_id", k, rel_f, line_no, f"Spazi iniziali/finali nell'ID '{oid}' in [{expr}]")
                        )
                        seen_err = True
                        break
                    if target_ids and oid not in target_ids and (vv is None or oid not in vv):
                        issues.append(LocIssue(cat_g, k, rel_f, line_no, f"ID {fn_g}('{oid}') inesistente in [{expr}]"))
                        seen_err = True
                        break
                if seen_err:
                    break
            if seen_err:
                break

            for gl in re.finditer(r"\bGlossary\(\s*'[^']*'\s*,\s*'([^']+)'", expr):
                g_key = gl.group(1)
                if g_key not in all_known_loc_keys:
                    issues.append(LocIssue("invalid_glossary_key", k, rel_f, line_no, f"Chiave Glossary inesistente o errata '{g_key}' in [{expr}]"))
                    seen_err = True
                    break
            if seen_err:
                break

            m_fn = _TOP_CALL_RE.match(expr)
            if m_fn:
                fn = m_fn.group(1)
                if fn not in van_calls_global:
                    issues.append(LocIssue("invalid_top_call", k, rel_f, line_no, f"Funzione top-level inesistente '{fn}' in [{expr}]"))
                    seen_err = True
                    break

            if vv is not None:
                rm = _ROOT_SCOPE_RE.match(expr)
                if rm:
                    root_id = rm.group(1)
                    if (
                        root_id not in van_roots_global
                        and root_id not in exe_syms
                        and not root_id.startswith("Loc_")
                        and not re.search(rf"(?<![A-Za-z0-9_]){re.escape(root_id)}(?![A-Za-z0-9_])", vv)
                    ):
                        issues.append(LocIssue("invalid_root_scope", k, rel_f, line_no, f"Scope radice sconosciuto '{root_id}' in [{expr}]"))
                        seen_err = True
                        break

    gui_issue_count = sum(1 for i in issues if i.key in gui_keys or i.category == "gui_override_drift")
    return {
        "ck3_dir": str(ck3_dir),
        "mod_dir": str(mod_dir),
        "vanilla_keys": len(van_entries),
        "mod_keys": len(mod_entries),
        "total_issues": len(issues),
        "gui_issues": gui_issue_count,
        "issues": [
            {
                "category": i.category,
                "key": i.key,
                "rel_file": i.rel_file,
                "line_no": i.line_no,
                "detail": i.detail,
            }
            for i in issues
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate mod_converted against CK3 1.21.1.1")
    parser.add_argument("--ck3-dir", type=Path, default=DEFAULT_CK3_DIR)
    parser.add_argument("--mod-dir", type=Path, default=DEFAULT_MOD_DIR)
    parser.add_argument("--json", action="store_true", help="Output full JSON report")
    args = parser.parse_args(argv)

    rep = validate_mod(args.ck3_dir, args.mod_dir)
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(
            f"Validazione mod_converted: {rep['mod_keys']} chiavi mod, "
            f"{rep['vanilla_keys']} chiavi vanilla, {rep['total_issues']} anomalie "
            f"({rep['gui_issues']} in area GUI)."
        )
        for item in rep["issues"][:40]:
            print(f" - [{item['category']}] {item['key']} ({item['rel_file']}:{item['line_no']}): {item['detail']}")
    return 0 if int(rep["total_issues"]) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
