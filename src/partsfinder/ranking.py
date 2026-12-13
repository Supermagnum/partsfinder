"""Filter and rank part matches."""

from __future__ import annotations

import re

from partsfinder.models import (
    CapacitorQuery,
    DiodeQuery,
    InductorQuery,
    LedQuery,
    PartMatch,
    ResistorQuery,
)
from partsfinder.packages import (
    allowed_packages,
    diode_search_packages,
    normalize_diode_package,
    normalize_package_code,
    package_rank,
)
from partsfinder.part_type import PartKind

_COG_ALIASES = {"C0G", "NP0", "C0G/NP0", "NP0/C0G", "CG", "C0G(NP0)"}


def _is_cog(dielectric: str | None) -> bool:
    if not dielectric:
        return False
    text = dielectric.upper().replace(" ", "")
    if text in {a.replace(" ", "") for a in _COG_ALIASES}:
        return True
    return "C0G" in text or "NP0" in text


# MPN series prefixes used for RF / high-Q ranking (not free-text "RF" alone).
# Each entry: prefix -> manufacturer / series note (verified against datasheets).
RF_SERIES_PREFIXES: dict[str, str] = {
    "GJM": "Murata GJM high-Q MLCC",
    "GQM": "Murata GQM high-Q / microwave MLCC",
    "ATC": "ATC (American Technical Ceramics) RF porcelain / MLCC",
    "100A": "ATC 100A porcelain RF capacitor series",
    "100B": "ATC 100B porcelain RF capacitor series",
    "700A": "ATC 700A porcelain RF capacitor series",
    "700B": "ATC 700B porcelain RF capacitor series",
    "550L": "ATC 550L ultra-broadband capacitor",
    "600S": "ATC 600S ultra-low ESR high-Q NPO (0603)",
    "600L": "ATC 600L ultra-low ESR high-Q NPO (0402)",
    "600F": "ATC 600F ultra-low ESR high-Q NPO (0805)",
    "CBR": "KEMET CBR HiQ RF MLCC",
    "SQCS": "AVX / Kyocera SQCS RF / microwave MLCC",
    "SQCF": "AVX / Kyocera SQCF RF / microwave MLCC",
}

# Johanson Technology Multi-Layer High-Q S-Series (datasheet HOW TO ORDER):
# WVDC (3 digits) + case (R07/R14/…) + dielectric S (ultra high-Q NP0).
# Examples: 500R07S… (50 V 0402), 251R14S… (250 V 0603), 201R14S… (200 V 0603).
_JOHANSON_S_MPN = re.compile(r"^\d{3}R\d{2}S", re.IGNORECASE)

# Walsin Ultra High Q & Low ESR Microwave Series (datasheet series code "RF").
# Ordering: RF + size (02/03/15/18/11/21/22) + dielectric letter + …
# Example: RF15N330J500CT is a real high-Q part, not a coincidental "RF" substring.
_WALSIN_RF_MPN = re.compile(
    r"^RF(02|03|15|18|11|21|22)[A-Z]",
    re.IGNORECASE,
)

_RF_KEYWORDS = (
    "high-q",
    "high q",
    "hi-q",
    "microwave",
    "ultra low esr",
    "ultra-high q",
    "johanson",
    "passive plus",
    "high frequency",
)

# Whole-word "RF" in descriptions (avoids matching random letters inside other words).
_RF_WORD = re.compile(r"(?<![A-Za-z0-9])RF(?![A-Za-z0-9])", re.IGNORECASE)


def _mpn_token(text: str) -> str:
    """First whitespace-delimited token (typical MPN)."""
    return text.strip().split()[0] if text.strip() else ""


def is_walsin_rf_mpn(mpn: str) -> bool:
    """True for Walsin RF-series MPNs such as RF15N330J500CT."""
    return bool(_WALSIN_RF_MPN.match(mpn.strip()))


def is_johanson_s_mpn(mpn: str) -> bool:
    """True for Johanson S-series high-Q MPNs such as 500R07S1R4AV4T."""
    compact = "".join(ch for ch in mpn.strip().upper() if ch.isalnum())
    return bool(_JOHANSON_S_MPN.match(compact))


def _looks_rf(text: str) -> bool:
    """Detect RF / high-Q marketing or known series codes in MPN/description text."""
    if not text or not text.strip():
        return False
    t = text.lower()
    if any(k in t for k in _RF_KEYWORDS):
        return True
    if _RF_WORD.search(text):
        return True

    mpn = _mpn_token(text)
    if is_walsin_rf_mpn(mpn) or is_johanson_s_mpn(mpn):
        return True

    compact = "".join(ch for ch in mpn.upper() if ch.isalnum())
    for prefix in RF_SERIES_PREFIXES:
        if compact.startswith(prefix):
            return True
    return False


def in_stock(part: PartMatch) -> bool:
    return (part.stock or 0) > 0


def filter_capacitors(parts: list[PartMatch], query: CapacitorQuery) -> list[PartMatch]:
    allowed = set(allowed_packages(query.package_min))
    out: list[PartMatch] = []
    for p in parts:
        pkg = normalize_package_code(p.package)
        if pkg is None or pkg not in allowed:
            continue
        if p.voltage is None or p.voltage < query.min_voltage:
            continue
        if query.ceramic_only and not p.is_ceramic:
            continue
        if query.rf_high_q and not _is_cog(p.dielectric):
            continue
        if abs(p.value - query.capacitance_farads) > query.capacitance_farads * 0.0001 + 1e-24:
            continue
        if query.hide_out_of_stock and not in_stock(p):
            continue
        out.append(p)
    return out


def filter_resistors(parts: list[PartMatch], query: ResistorQuery) -> list[PartMatch]:
    allowed = set(allowed_packages(query.package_min))
    out: list[PartMatch] = []
    for p in parts:
        pkg = normalize_package_code(p.package)
        if pkg is None or pkg not in allowed:
            continue
        if abs(p.value - query.resistance_ohms) > query.resistance_ohms * 0.0001 + 1e-12:
            continue
        power = p.power_w
        if power is None or power < query.min_power_w - 1e-12:
            continue
        if p.tolerance_percent is not None and p.tolerance_percent > query.max_tolerance_percent + 1e-12:
            continue
        if query.min_voltage is not None:
            if p.voltage is None or p.voltage < query.min_voltage - 1e-12:
                continue
        if query.max_tcr_ppm is not None:
            if p.tcr_ppm is None or p.tcr_ppm > query.max_tcr_ppm + 1e-12:
                continue
        if query.thin_film and not p.is_thin_film:
            continue
        if query.smd_chip_only:
            desc = (p.description + " " + (p.package or "")).lower()
            if p.raw.get("is_multi_resistor_chip") or p.raw.get("is_potentiometer"):
                continue
            if "array" in desc or "network" in desc or "potentiometer" in desc:
                continue
            pkg_raw = (p.package or "").lower()
            if "x" in pkg_raw:
                continue
        if query.hide_out_of_stock and not in_stock(p):
            continue
        out.append(p)
    return out


def filter_inductors(parts: list[PartMatch], query: InductorQuery) -> list[PartMatch]:
    allowed = set(allowed_packages(query.package_min))
    out: list[PartMatch] = []
    for p in parts:
        pkg = normalize_package_code(p.package)
        if pkg is None or pkg not in allowed:
            continue
        if abs(p.value - query.inductance_henries) > query.inductance_henries * 0.0001 + 1e-24:
            continue
        if query.min_current_a > 0:
            if p.current_a is None or p.current_a < query.min_current_a - 1e-12:
                continue
        if query.max_dcr_ohms is not None:
            if p.dcr_ohms is None or p.dcr_ohms > query.max_dcr_ohms + 1e-12:
                continue
        if p.tolerance_percent is not None and p.tolerance_percent > query.max_tolerance_percent + 1e-12:
            continue
        if query.smd_only:
            desc = (p.description + " " + (p.package or "")).lower()
            if "transformer" in desc or "through hole" in desc or "radial" in desc:
                continue
        if query.hide_out_of_stock and not in_stock(p):
            continue
        out.append(p)
    return out


def _keyword_matches(part: PartMatch, keyword: str) -> bool:
    kw = keyword.strip().lower()
    if not kw:
        return True
    blob = " ".join([part.mpn, part.manufacturer, part.description, part.distributor_pn or ""]).lower()
    return kw in blob


def filter_diodes(parts: list[PartMatch], query: DiodeQuery) -> list[PartMatch]:
    try:
        allowed = {normalize_diode_package(p) or p for p in diode_search_packages(query.package)}
    except ValueError:
        allowed = {normalize_diode_package(query.package) or query.package.strip().upper()}
    out: list[PartMatch] = []
    for p in parts:
        pkg = normalize_diode_package(p.package)
        if pkg is None or pkg not in allowed:
            continue
        if not _keyword_matches(p, query.keyword):
            continue
        if query.schottky_only and not p.is_schottky:
            continue
        if query.zener_only and not p.is_zener:
            continue
        if query.min_reverse_voltage > 0:
            if p.voltage is None or p.voltage < query.min_reverse_voltage - 1e-12:
                continue
        if query.min_forward_current > 0:
            if p.current_a is None or p.current_a < query.min_forward_current - 1e-12:
                continue
        if query.hide_out_of_stock and not in_stock(p):
            continue
        out.append(p)
    return out


def filter_leds(parts: list[PartMatch], query: LedQuery) -> list[PartMatch]:
    allowed = set(allowed_packages(query.package_min))
    color_kw = query.color.strip().lower()
    out: list[PartMatch] = []
    for p in parts:
        pkg = normalize_package_code(p.package)
        if pkg is None or pkg not in allowed:
            continue
        if not _keyword_matches(p, query.keyword):
            continue
        if color_kw:
            # Prefer structured color; fall back to whole-word match in text
            # (avoids "red" matching inside "infrared").
            color_field = (p.color or "").lower()
            if color_field:
                if color_kw not in color_field.split("-") and color_kw != color_field:
                    continue
            else:
                blob = f"{p.description} {p.mpn}".lower()
                if not re.search(rf"(?<![a-z]){re.escape(color_kw)}(?![a-z])", blob):
                    continue
        if query.hide_out_of_stock and not in_stock(p):
            continue
        out.append(p)
    return out


def rank_parts(
    parts: list[PartMatch],
    *,
    package_min: str,
    rf_high_q: bool = False,
) -> list[PartMatch]:
    """Sort: closest package, then in-stock, then RF/high-Q, then price."""

    def key(p: PartMatch) -> tuple:
        pkg_rank = package_rank(p.package, package_min)
        out_of_stock = 0 if in_stock(p) else 1
        rf_penalty = 0 if (not rf_high_q or p.is_rf_high_q) else 1
        thin_penalty = 0
        if p.kind == PartKind.RESISTOR and rf_high_q:
            thin_penalty = 0 if p.is_thin_film else 1
        price = p.price if p.price is not None else 1e9
        return (pkg_rank[0], pkg_rank[1], out_of_stock, rf_penalty, thin_penalty, price, p.mpn)

    return sorted(parts, key=key)


def mark_rf_flags(parts: list[PartMatch]) -> None:
    for p in parts:
        blob = " ".join(
            [
                p.mpn,
                p.manufacturer,
                p.description,
                p.dielectric or "",
            ]
        )
        if _looks_rf(p.mpn) or _looks_rf(blob):
            p.is_rf_high_q = True
