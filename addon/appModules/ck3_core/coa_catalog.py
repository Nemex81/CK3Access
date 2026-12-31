# -*- coding: UTF-8 -*-
"""Pure Italian heraldry catalog and humanizers for CK3 Coat of Arms Designer."""

from __future__ import annotations

import colorsys
import re

from .i18n import t

COA_PALETTE_COLORS_IT: dict[str, str] = {
    "red": "Rosso",
    "red_dark": "Rosso scuro",
    "orange": "Arancione",
    "yellow": "Giallo",
    "yellow_light": "Giallo chiaro",
    "white": "Bianco",
    "grey": "Grigio",
    "black": "Nero",
    "brown": "Marrone",
    "green": "Verde",
    "green_light": "Verde chiaro",
    "blue_light": "Azzurro",
    "blue": "Blu",
    "blue_dark": "Blu scuro",
    "purple": "Viola",
}

COA_PATTERNS_IT: dict[str, str] = {
    "pattern__solid_designer.dds": "Tinta unita (1 colore)",
    "pattern_solid.dds": "Tinta unita (1 colore)",
    "pattern_horizontal_split_01.dds": "Troncato orizzontale (2 colori)",
    "pattern_horizontal_split_02.dds": "Troncato orizzontale ondulato (2 colori)",
    "pattern_horizontal_stripes_01.dds": "Fasciato stretto orizzontale (2 colori)",
    "pattern_tricolor_horizontal_01.dds": "Tricolore orizzontale (3 colori)",
    "pattern_barry_04.dds": "Fasciato a 4 fasce (2 colori)",
    "pattern_barry_06.dds": "Fasciato a 6 fasce (2 colori)",
    "pattern_barruly_special.dds": "Burellato speciale (2 colori)",
    "pattern_barruly_08.dds": "Burellato a 8 fasce (2 colori)",
    "pattern_barruly_10.dds": "Burellato a 10 fasce (2 colori)",
    "pattern_barruly_12.dds": "Burellato a 12 fasce (2 colori)",
    "pattern_waves_01.dds": "Onde orizzontali (2 colori)",
    "pattern_vertical_split_01.dds": "Partito verticale (2 colori)",
    "pattern_vertical_stripes_02.dds": "Palato largo verticale (2 colori)",
    "pattern_vertical_stripes_01.dds": "Palato stretto verticale (2 colori)",
    "pattern_diagonal_split_01.dds": "Trinciato diagonale da destra (2 colori)",
    "pattern_diagonal_split_02.dds": "Tagliato diagonale da sinistra (2 colori)",
    "pattern_bend_01.dds": "Banda diagonale destra (2 colori)",
    "pattern_bend_02.dds": "Sbarra diagonale sinistra (2 colori)",
    "temp_pattern_bendy_special.dds": "Bandato diagonale speciale (2 colori)",
    "pattern_tricolor_bend_01.dds": "Tricolore in banda diagonale (3 colori)",
    "pattern_tricolor_bend_02.dds": "Tricolore in sbarra diagonale (3 colori)",
    "pattern_checkers_diagonal_01.dds": "Losangato diagonale (2 colori)",
    "pattern_chevron_01.dds": "Scaglione (2 colori)",
    "pattern_vertical_split_jagged_01.dds": "Partito seghettato (2 colori)",
    "pattern_cross_01.dds": "Croce piana (2 colori)",
    "pattern_cross_02.dds": "Croce bordata (3 colori)",
    "pattern_shield_03_small.dds": "Scudetto centrale piccolo (2 colori)",
    "pattern_shield_01.dds": "Scudetto centrale bordato (2 colori)",
    "pattern_shield_02.dds": "Scudo con bordura (2 colori)",
    "pattern_checkers_02.dds": "Scaccato a 2 colonne (2 colori)",
    "pattern_checkers_06.dds": "Scaccato a 6 colonne (2 colori)",
    "pattern_checkers_08.dds": "Scaccato a 8 colonne (2 colori)",
    "pattern_checkers_12.dds": "Scaccato a 12 colonne (2 colori)",
    "pattern_quarter.dds": "Inquartato a 4 quadranti (2 colori)",
    "pattern_ttt.dds": "Motivo a T araldico (2 colori)",
    "pattern_stepped_pyramid.dds": "Piramide a gradoni (2 colori)",
    "pattern_triangle_01.dds": "Punta triangolare (2 colori)",
    "pattern_checkers_01.dds": "Scaccato base (2 colori)",
    "pattern_chief.dds": "Capo superiore (2 colori)",
    "pattern_horizontal_bar_01.dds": "Fascia orizzontale centrale (3 colori)",
}

COA_LAYOUTS_IT: dict[str, str] = {
    "coa_designer_no_emblem": "Nessun emblema (solo sfondo)",
    "coa_designer_single_centre": "1 emblema al centro",
    "coa_designer_diagonal_duo": "2 emblemi in diagonale",
    "coa_designer_diagonal_trio": "3 emblemi in diagonale",
    "coa_designer_layout_4": "Disposizione 4 (2 emblemi)",
    "coa_designer_layout_5": "Disposizione 5 (3 emblemi)",
    "coa_designer_layout_6": "Disposizione 6 (3 emblemi)",
    "coa_designer_layout_7": "Disposizione 7 (6 emblemi)",
    "coa_designer_layout_8": "Disposizione 8 (5 emblemi)",
    "coa_designer_layout_9": "Disposizione 9 (33 emblemi)",
    "coa_designer_layout_10": "Disposizione 10 (5 emblemi)",
    "coa_designer_layout_11": "Disposizione 11 (2 emblemi)",
    "coa_designer_layout_12": "Disposizione 12 (6 emblemi)",
    "coa_designer_layout_13": "Disposizione 13 (8 emblemi)",
    "coa_designer_layout_14": "Disposizione 14 (1 emblema)",
    "coa_designer_layout_15": "Disposizione 15 (3 emblemi)",
    "coa_designer_layout_16": "Disposizione 16 (3 emblemi)",
    "coa_designer_layout_17": "Disposizione 17 (4 emblemi)",
    "coa_designer_layout_18": "Disposizione 18 (7 emblemi)",
    "coa_designer_layout_19": "Disposizione 19 (4 emblemi)",
    "coa_designer_layout_20": "Disposizione 20 (17 emblemi)",
    "coa_designer_layout_21": "Disposizione 21 (5 emblemi)",
    "coa_designer_layout_22": "Disposizione 22 (7 emblemi)",
    "coa_designer_layout_23": "Disposizione 23 (4 emblemi)",
    "coa_designer_layout_24": "Disposizione 24 (8 emblemi)",
    "coa_designer_layout_25": "Disposizione 25 (3 emblemi)",
    "coa_designer_layout_26": "Disposizione 26 (3 emblemi)",
    "coa_designer_layout_27": "Disposizione 27 (4 emblemi)",
    "coa_designer_layout_28": "Disposizione 28 (11 emblemi)",
    "coa_designer_layout_29": "Disposizione 29 (8 emblemi)",
    "coa_designer_layout_30": "Disposizione 30 (2 emblemi)",
    "coa_designer_layout_31": "Disposizione 31 (7 emblemi)",
    "coa_designer_layout_32": "Disposizione 32 (34 emblemi)",
    "coa_designer_layout_33": "Disposizione 33 (3 emblemi)",
    "coa_designer_layout_34": "Disposizione 34 (2 emblemi)",
}

_COA_EMBLEM_PHRASES_IT: tuple[tuple[str, str], ...] = (
    ("eagle_double", "aquila bicipite"),
    ("double_eagle", "aquila bicipite"),
    ("lion_rampant", "leone rampante"),
    ("lion_passant", "leone passante"),
    ("fleur_de_lis", "giglio araldico"),
    ("fleur_delis", "giglio araldico"),
    ("rubh_el_hizb", "stella islamica a otto punte"),
    ("endless_knot", "nodo infinito"),
    ("chinese_seal", "sigillo cinese"),
    ("tribal_seal", "sigillo tribale"),
    ("name_seal", "sigillo nominale"),
    ("star_david", "stella di Davide"),
    ("crescent_star", "mezzaluna e stella"),
    ("cross_pattee", "croce patente"),
    ("cross_maltese", "croce di Malta"),
    ("cross_bottony", "croce trifogliata"),
    ("cross_potent", "croce potenziata"),
    ("cross_lorraine", "croce di Lorena"),
    ("cross_patriarchal", "croce patriarcale"),
    ("christian_cross", "croce cristiana"),
)

_COA_EMBLEM_TOKEN_IT: dict[str, str] = {
    "abstract": "astratto",
    "african": "africano",
    "anchor": "ancora",
    "angel": "angelo",
    "animal": "animale",
    "animals": "animali",
    "antler": "corna di cervo",
    "antlers": "corna di cervo",
    "arabic": "arabo",
    "arm": "braccio",
    "arrow": "freccia",
    "arrows": "frecce",
    "axe": "ascia",
    "axes": "asce",
    "bar": "fascia",
    "bars": "fasce",
    "barry": "fasciato",
    "bear": "orso",
    "bell": "campana",
    "bend": "banda",
    "bends": "bande",
    "bendy": "bandato",
    "bg": "sfondo",
    "bird": "uccello",
    "birds": "uccelli",
    "block": "blocco",
    "boar": "cinghiale",
    "boat": "barca",
    "border": "bordura",
    "borre": "stile Borre",
    "bow": "arco",
    "branch": "ramo",
    "bridge": "ponte",
    "bull": "toro",
    "butterfly": "farfalla",
    "castle": "castello",
    "cat": "gatto",
    "central": "centrale",
    "chalice": "calice",
    "checkered": "scaccato",
    "checkers": "scaccato",
    "checky": "scaccato",
    "chevron": "scaglione",
    "chief": "capo",
    "chinese": "cinese",
    "christian": "cristiano",
    "christianity": "cristianesimo",
    "circle": "cerchio",
    "circles": "cerchi",
    "clover": "trifoglio",
    "comb": "pettine",
    "crane": "gru",
    "crescent": "mezzaluna",
    "cross": "croce",
    "crosses": "croci",
    "crow": "corvo",
    "crown": "corona",
    "crowned": "coronato",
    "custom": "personalizzato",
    "dagger": "pugnale",
    "dancetty": "increspato",
    "deer": "cervo",
    "diamond": "losanga",
    "diamonds": "losanghe",
    "dog": "cane",
    "doted": "puntinato",
    "dotted": "puntinato",
    "double": "doppio",
    "dove": "colomba",
    "dragon": "drago",
    "duck": "anatra",
    "eagle": "aquila",
    "elephant": "elefante",
    "emblem": "emblema",
    "empty": "vuoto",
    "endless": "infinito",
    "engrailed": "spinato",
    "ermine": "ermellino",
    "eye": "occhio",
    "faith": "fede",
    "faiths": "fedi",
    "falcon": "falco",
    "feather": "piuma",
    "feathers": "piume",
    "fess": "fascia",
    "figure": "figura",
    "figures": "figure",
    "fish": "pesce",
    "fleur": "giglio araldico",
    "flower": "fiore",
    "flowers": "fiori",
    "fork": "forcone",
    "fountain": "fontana",
    "fox": "volpe",
    "frame": "cornice",
    "full": "pieno",
    "futhark": "runa Futhark",
    "gammate": "croce gammata",
    "generic": "generico",
    "gironny": "grembiato",
    "goat": "capra",
    "gotland": "di Gotland",
    "grain": "spiga",
    "griffin": "grifone",
    "hammer": "martello",
    "hand": "mano",
    "hare": "lepre",
    "harp": "arpa",
    "hawk": "falco",
    "head": "testa",
    "heart": "cuore",
    "helmet": "elmo",
    "heron": "airone",
    "horizontal": "orizzontale",
    "horn": "corno",
    "horns": "corna",
    "horse": "cavallo",
    "horseshoe": "ferro di cavallo",
    "hound": "segugio",
    "indented": "dentato",
    "india": "indiano",
    "indian": "indiano",
    "inverted": "rovesciato",
    "iranian": "iraniano",
    "islam": "islamico",
    "islamic": "islamico",
    "key": "chiave",
    "keys": "chiavi",
    "khmer": "khmer",
    "king": "re",
    "knight": "cavaliere",
    "knot": "nodo",
    "knots": "nodi",
    "label": "lambello",
    "lamb": "agnello",
    "lance": "lancia",
    "laurel": "alloro",
    "leaf": "foglia",
    "leaves": "foglie",
    "leopard": "leopardo",
    "letter": "lettera",
    "lily": "giglio",
    "line": "linea",
    "lines": "linee",
    "lion": "leone",
    "longship": "drakkar",
    "lotus": "loto",
    "lozenge": "losanga",
    "lozengy": "losangato",
    "mace": "mazza",
    "manmade": "manufatto",
    "mask": "maschera",
    "mena": "mediorientale",
    "mirror": "specchiato",
    "mjolnir": "martello di Thor",
    "mongol": "mongolo",
    "moon": "luna",
    "mountain": "montagna",
    "mount": "monte",
    "mullet": "spronella",
    "nature": "natura",
    "nestorian": "nestoriano",
    "nordic": "nordico",
    "norse": "norreno",
    "oak": "quercia",
    "oghuz": "Oghuz",
    "orb": "globo",
    "ordinary": "pezzo araldico",
    "owl": "gufo",
    "ox": "bue",
    "pagan": "pagano",
    "pale": "palo",
    "pales": "pali",
    "palm": "palma",
    "paly": "palato",
    "panther": "pantera",
    "passant": "passante",
    "pattern": "motivo",
    "patterns": "motivi",
    "peacock": "pavone",
    "pearl": "perla",
    "pegasus": "pegaso",
    "pelican": "pellicano",
    "penbox": "astuccio da scriba",
    "per": "partito",
    "perforated": "forato",
    "persian": "persiano",
    "phoenix": "fenice",
    "pictorial": "figurativo",
    "pile": "pila",
    "pine": "pino",
    "planet": "pianeta",
    "plant": "pianta",
    "polish": "polacco",
    "polylobe": "polilobato",
    "pomegranate": "melograno",
    "ram": "ariete",
    "rampant": "rampante",
    "random": "casuale",
    "raven": "corvo",
    "ray": "raggio",
    "religion": "religioso",
    "ring": "anello",
    "rings": "anelli",
    "river": "fiume",
    "rock": "roccia",
    "rooster": "gallo",
    "rose": "rosa",
    "round": "rotondo",
    "roundel": "bisante",
    "rune": "runa",
    "runes": "rune",
    "rurikid": "rurikide",
    "saltire": "croce di Sant'Andrea",
    "sarkel": "di Sarkel",
    "scale": "squama",
    "scepter": "scettro",
    "sceptre": "scettro",
    "scissors": "forbici",
    "scroll": "cartiglio",
    "sea": "mare",
    "seal": "sigillo",
    "serpent": "serpente",
    "shell": "conchiglia",
    "shield": "scudo",
    "ship": "nave",
    "sickle": "falce",
    "simple": "semplice",
    "single": "singolo",
    "sixth": "sesto",
    "skull": "teschio",
    "small": "piccolo",
    "snake": "serpente",
    "spear": "lancia",
    "spiral": "spirale",
    "spirals": "spirali",
    "split": "diviso",
    "square": "quadrato",
    "stag": "cervo",
    "star": "stella",
    "stars": "stelle",
    "stepped": "a gradoni",
    "stone": "pietra",
    "stripes": "strisce",
    "sun": "sole",
    "sunburst": "sole raggiante",
    "suomenusko": "Suomenusko",
    "swan": "cigno",
    "sword": "spada",
    "swords": "spade",
    "tamga": "tamgha",
    "tamgha": "tamgha",
    "tent": "tenda",
    "thin": "sottile",
    "three": "tre",
    "throne": "trono",
    "tiger": "tigre",
    "tower": "torre",
    "tree": "albero",
    "triangle": "triangolo",
    "trefoil": "trifoglio",
    "tribal": "tribale",
    "tricolor": "tricolore",
    "trident": "tridente",
    "triquetra": "triquetra",
    "triskel": "triscele",
    "triskele": "triscele",
    "turkic": "turco",
    "turtle": "tartaruga",
    "two": "due",
    "undy": "ondato",
    "unicorn": "unicorno",
    "urnes": "stile Urnes",
    "vair": "vaio",
    "vertical": "verticale",
    "viking": "vichingo",
    "vine": "vite",
    "waves": "onde",
    "wavy": "ondato",
    "wheel": "ruota",
    "wing": "ala",
    "wings": "ali",
    "wisteria": "glicine",
    "wolf": "lupo",
    "writing": "scrittura",
    "wyvern": "viverna",
    "yin": "yin",
    "yoruba": "yoruba",
    "zoroastrian": "zoroastriano",
}

_RE_COA_EXT = re.compile(r"\.dds$", re.IGNORECASE)


def describe_bgra_color_it(b: int, g: int, r: int) -> str:
    """Describe an arbitrary BGRA/RGB color in Italian for custom/modded palette entries."""
    rf, gf, bf = max(0, min(255, int(r))) / 255.0, max(0, min(255, int(g))) / 255.0, max(0, min(255, int(b))) / 255.0
    h, l, s = colorsys.rgb_to_hls(rf, gf, bf)
    if l <= 0.12:
        return "Nero"
    if l >= 0.92 and s <= 0.20:
        return "Bianco"
    if s <= 0.14:
        if l < 0.38:
            return "Grigio scuro"
        if l > 0.70:
            return "Grigio chiaro"
        return "Grigio"

    deg = (h * 360.0) % 360.0
    if deg < 15.0 or deg >= 340.0:
        base = "Rosso"
    elif deg < 38.0:
        base = "Marrone" if l < 0.38 else "Arancione"
    elif deg < 68.0:
        base = "Ocra" if l < 0.42 else "Giallo"
    elif deg < 160.0:
        base = "Verde"
    elif deg < 200.0:
        base = "Turchese"
    elif deg < 252.0:
        base = "Azzurro" if l >= 0.56 else "Blu"
    elif deg < 292.0:
        base = "Indaco"
    else:
        base = "Viola"

    if l < 0.30 and base not in ("Marrone", "Ocra"):
        return f"{base} scuro"
    if l > 0.72 and base not in ("Azzurro",):
        return f"{base} chiaro"
    return base


def format_coa_palette_color(
    raw_name: str,
    bgra: tuple[int, int, int, int] | None = None,
) -> str:
    """Translate palette color identifier or BGRA bytes to clean Italian name."""
    key = (raw_name or "").strip().lower()
    if key.startswith("coa_"):
        key = key[4:]
    mapped = COA_PALETTE_COLORS_IT.get(key)
    if mapped:
        return mapped
    if bgra is not None and len(bgra) >= 3:
        b, g, r = int(bgra[0]), int(bgra[1]), int(bgra[2])
        if key:
            human_key = key.replace("_", " ").strip().title()
            return f"{describe_bgra_color_it(b, g, r)} ({human_key})"
        return describe_bgra_color_it(b, g, r)
    if key:
        return key.replace("_", " ").strip().capitalize()
    return ""


def _humanize_tokens(stem: str, token_map: dict[str, str]) -> str:
    cleaned = stem.strip("_")
    if not cleaned:
        return ""
    for src, dst in _COA_EMBLEM_PHRASES_IT:
        if src in cleaned:
            cleaned = cleaned.replace(src, f" __{dst.replace(' ', '__')}__ ")
    parts = [p for p in re.split(r"[_\s]+", cleaned) if p]
    out: list[str] = []
    nums: list[str] = []
    for p in parts:
        if p.startswith("__") and p.endswith("__") and len(p) > 4:
            out.append(p[2:-2].replace("__", " "))
            continue
        if p.isdigit():
            nums.append(str(int(p)))
            continue
        low = p.lower()
        out.append(token_map.get(low, low))
    if not out:
        return ""
    head = " ".join(out).strip()
    head = head[0].upper() + head[1:]
    if nums:
        return f"{head} {' '.join(nums)}"
    return head


def format_coa_pattern(raw_name: str) -> str:
    """Translate CoatOfArmsDesignerPattern filename into Italian heraldic description."""
    key = (raw_name or "").strip().lower()
    if not key:
        return ""
    if not key.endswith(".dds") and f"{key}.dds" in COA_PATTERNS_IT:
        key = f"{key}.dds"
    mapped = COA_PATTERNS_IT.get(key)
    if mapped:
        return mapped
    stem = _RE_COA_EXT.sub("", key)
    for pref in ("temp_pattern_", "pattern_"):
        if stem.startswith(pref):
            stem = stem[len(pref) :]
            break
    hum = _humanize_tokens(stem, _COA_EMBLEM_TOKEN_IT)
    return hum or key


def format_coa_layout(raw_name: str) -> str:
    """Translate CoatOfArmsDesignerEmblemLayout key into Italian layout description."""
    key = (raw_name or "").strip().lower()
    if not key:
        return ""
    mapped = COA_LAYOUTS_IT.get(key)
    if mapped:
        return mapped
    stem = key
    if stem.startswith("coa_designer_"):
        stem = stem[len("coa_designer_") :]
    m = re.match(r"^layout_(\d+)$", stem)
    if m:
        return f"Disposizione {int(m.group(1))}"
    hum = _humanize_tokens(stem, _COA_EMBLEM_TOKEN_IT)
    return hum or key


def format_coa_emblem_texture(raw_name: str) -> str:
    """Translate CoatOfArmsDesignerEmblemTexture filename into readable Italian symbol name."""
    key = (raw_name or "").strip().lower()
    if not key:
        return ""
    if key in ("ce__empty_designer.dds", "ce__empty_designer"):
        return "Nessun emblema (vuoto)"
    if key in ("ce_empty.dds", "ce_blank.dds", "ce_empty", "ce_blank"):
        return "Vuoto"
    stem = _RE_COA_EXT.sub("", key)
    if stem.startswith("ce_"):
        stem = stem[3:]
    elif stem.startswith("te_"):
        stem = stem[3:]
    hum = _humanize_tokens(stem, _COA_EMBLEM_TOKEN_IT)
    return hum or stem.replace("_", " ").strip().capitalize()


_RE_PATTERN_COLOR_HINT = re.compile(r"\s*\(\d+\s+color[ei]\)$", re.IGNORECASE)


def _normalize_heraldic_color_it(raw: str) -> str:
    txt = (raw or "").strip()
    if not txt:
        return ""
    low = txt.lower()
    if low.startswith("coa_"):
        low = low[4:]
    if low in COA_PALETTE_COLORS_IT:
        return COA_PALETTE_COLORS_IT[low]
    if " " not in txt and "_" in txt:
        return format_coa_palette_color(txt)
    if txt.islower():
        return txt.capitalize()
    return txt


def format_coa_heraldic_description(
    pattern: str,
    colors: tuple[str, ...] = (),
    colored_emblems: tuple[tuple[str, tuple[str, ...], int], ...] = (),
    textured_emblems: tuple[tuple[str, int], ...] = (),
    sub_count: int = 0,
    sub_descriptions: tuple[str, ...] = (),
) -> str:
    """Format Coat of Arms pattern, colors, emblems and sub-entries into concise Italian heraldry."""
    pat_it = format_coa_pattern(pattern) if (pattern or "").strip() else ""
    norm_cols: list[str] = []
    seen_cols: set[str] = set()
    for c in colors:
        nc = _normalize_heraldic_color_it(c)
        if nc and nc.lower() not in seen_cols:
            seen_cols.add(nc.lower())
            norm_cols.append(nc)
        if len(norm_cols) >= 3:
            break

    if pat_it and norm_cols:
        pat_it = _RE_PATTERN_COLOR_HINT.sub("", pat_it).strip()

    grouped: dict[tuple[str, tuple[str, ...]], int] = {}
    group_order: list[tuple[str, tuple[str, ...]]] = []

    def _add_emblem(raw_tex: str, raw_cols: tuple[str, ...], count: int) -> None:
        tex_it = format_coa_emblem_texture(raw_tex)
        if not tex_it or tex_it.lower() in ("nessun emblema (vuoto)", "vuoto"):
            return
        ecols: list[str] = []
        seen_ec: set[str] = set()
        for rc in raw_cols:
            nec = _normalize_heraldic_color_it(rc)
            if nec and nec.lower() not in seen_ec:
                seen_ec.add(nec.lower())
                ecols.append(nec)
            if len(ecols) >= 2:
                break
        key = (tex_it, tuple(ecols))
        if key not in grouped:
            grouped[key] = 0
            group_order.append(key)
        grouped[key] += max(1, min(64, int(count) if count else 1))

    for tex, ecols, cnt in colored_emblems:
        _add_emblem(tex, ecols, cnt)
    for tex, cnt in textured_emblems:
        _add_emblem(tex, (), cnt)

    clean_subs: list[str] = []
    local_prefix = f"{t('coa.prefix').lower()}:"
    for raw_sub in sub_descriptions:
        stxt = (raw_sub or "").strip()
        low_s = stxt.lower()
        if low_s.startswith("stemma:"):
            stxt = stxt[7:].strip()
        elif local_prefix != "stemma:" and low_s.startswith(local_prefix):
            stxt = stxt[len(local_prefix):].strip()
        if stxt:
            clean_subs.append(stxt)

    if not pat_it and not group_order and not clean_subs:
        return ""

    head_parts: list[str] = []
    if pat_it:
        head_parts.append(pat_it)
    if norm_cols:
        and_word = t("coa.and")
        if len(norm_cols) == 1:
            col_phrase = norm_cols[0]
        elif len(norm_cols) == 2:
            col_phrase = f"{norm_cols[0]}{and_word}{norm_cols[1]}"
        else:
            col_phrase = f"{', '.join(norm_cols[:-1])}{and_word}{norm_cols[-1]}"
        head_parts.append(t("coa.colors", colors=col_phrase))
    if sub_count > 1:
        head_parts.append(t("coa.quartered", count=int(sub_count)))

    head = ", ".join(head_parts) if head_parts else t("coa.composition")
    if group_order:
        phrases: list[str] = []
        for tex_it, ecols in group_order[:4]:
            tot = grouped[(tex_it, ecols)]
            pref = f"{tot} " if tot > 1 else ""
            if ecols:
                phrases.append(f"{pref}{tex_it} ({', '.join(ecols)})")
            else:
                phrases.append(f"{pref}{tex_it}")
        extra = len(group_order) - 4
        if extra > 0:
            phrases.append(t("coa.more_one_emblem") if extra == 1 else t("coa.more_n_emblems", n=extra))
        tail = f"; {t('coa.emblems', emblems=', '.join(phrases))}"
    elif clean_subs and not pat_it:
        tail = ""
    else:
        tail = f"; {t('coa.no_emblem')}"

    if clean_subs:
        sub_phrases = [f"Q{idx}: {st}" for idx, st in enumerate(clean_subs[:4], 1)]
        extra_subs = max(len(clean_subs) - 4, (int(sub_count) - 5) if int(sub_count) > 5 else 0)
        if extra_subs > 0:
            sub_phrases.append(t("coa.more_one_section") if extra_subs == 1 else t("coa.more_n_sections", n=extra_subs))
        tail = f"{tail}; {t('coa.sections', sections=', '.join(sub_phrases))}"
    return f"{t('coa.prefix')}: {head}{tail}"
