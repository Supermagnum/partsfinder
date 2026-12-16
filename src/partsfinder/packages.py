"""SMD package size table and ranking helpers.

The size the user enters is the smallest allowed. Candidates may be that size
or larger (by area). At most the entered size plus the next two larger sizes
are returned, ordered by closeness of area to the entered size.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Imperial size code -> (length_mm, width_mm). Areas are derived from these.
PACKAGE_DIMS_MM: dict[str, tuple[float, float]] = {
    "01005": (0.4, 0.2),
    "0201": (0.6, 0.3),
    "0402": (1.0, 0.5),
    "0603": (1.6, 0.8),
    "0805": (2.0, 1.25),
    "1206": (3.2, 1.6),
    "1111": (2.8, 2.8),
    "1210": (3.2, 2.5),
    "1812": (4.5, 3.2),
    "2220": (5.7, 5.0),
}


@dataclass(frozen=True)
class PackageSize:
    code: str
    length_mm: float
    width_mm: float

    @property
    def area_mm2(self) -> float:
        return self.length_mm * self.width_mm


def normalize_package_code(raw: str | None) -> str | None:
    """Normalize package strings like '0402', 'C0402', '0603 Metric' to a code."""
    if not raw:
        return None
    text = raw.strip().upper().replace(" ", "")
    # Common prefixes / suffixes from distributors.
    for junk in ("METRIC", "SMD", "CHIP", "CASE"):
        text = text.replace(junk, "")
    # Keep leading digits/letters that look like EIA codes.
    # Prefer longest known code match inside the string.
    known = sorted(PACKAGE_DIMS_MM.keys(), key=len, reverse=True)
    for code in known:
        if code in text:
            return code
    # Patterns like 0603x4 arrays: take the base size only if exact prefix.
    for code in known:
        if text.startswith(code) and (
            len(text) == len(code) or not text[len(code)].isdigit()
        ):
            return code
    return None


def package_area(code: str) -> float:
    dims = PACKAGE_DIMS_MM[code]
    return dims[0] * dims[1]


def allowed_packages(min_size: str, *, max_extra: int = 2) -> list[str]:
    """Return [min_size] plus up to max_extra larger sizes by area closeness.

    Never includes anything smaller (by area) than min_size.
    """
    code = normalize_package_code(min_size)
    if code is None or code not in PACKAGE_DIMS_MM:
        raise ValueError(f"Unknown package size: {min_size!r}")

    min_area = package_area(code)
    larger_or_equal = [
        (c, package_area(c))
        for c in PACKAGE_DIMS_MM
        if package_area(c) >= min_area - 1e-12
    ]
    # Sort: exact size first, then by absolute area distance ascending.
    larger_or_equal.sort(
        key=lambda item: (0 if item[0] == code else 1, abs(item[1] - min_area), item[1])
    )
    # Keep entered size + next max_extra distinct sizes.
    result: list[str] = []
    for c, _ in larger_or_equal:
        if c not in result:
            result.append(c)
        if len(result) > max_extra:
            break
    return result


def package_rank(code: str | None, preferred: str) -> tuple[int, float]:
    """Sort key: (index in allowed list, area delta). Unknown packages sort last."""
    try:
        allowed = allowed_packages(preferred)
    except ValueError:
        return (999, 1e9)
    norm = normalize_package_code(code)
    if norm is None or norm not in allowed:
        return (999, 1e9)
    pref_area = package_area(normalize_package_code(preferred) or preferred)
    return (allowed.index(norm), abs(package_area(norm) - pref_area))


# Common SMD diode case codes (not EIA chip sizes).
DIODE_CASE_CODES: tuple[str, ...] = (
    "SOD-123FL",
    "SOD-123F",
    "SOD-123",
    "SOD-323F",
    "SOD-323",
    "SOD-523",
    "SOD-882",
    "SOD-923",
    "SMA",
    "SMB",
    "SMC",
)

# JEDEC outlines that distributors list instead of (or next to) the case code.
DIODE_CASE_ALIASES: dict[str, str] = {
    "DO-214AC": "SMA",
    "DO-214AA": "SMB",
    "DO-214AB": "SMC",
}


def normalize_diode_package(raw: str | None) -> str | None:
    """Normalize diode package strings like 'SMA(DO-214AC)', 'sod-123', or
    DigiKey's 'DO-214AC, SMA' / 'SC-76, SOD-323' / 'DO-214AA (SMBJ)'.

    Comma and parenthesis separated names are tried in order; the first one
    that is a diode case code, a JEDEC alias, or an EIA chip code wins.
    """
    if not raw:
        return None
    for token in re.split(r"[,()]", raw.upper()):
        text = token.strip().replace(" ", "")
        if not text:
            continue
        for code in DIODE_CASE_CODES:
            if text.startswith(code):
                return code
        for alias, code in DIODE_CASE_ALIASES.items():
            if text.startswith(alias):
                return code
        # EIA chip codes (0402 diode, ...).
        eia = normalize_package_code(text)
        if eia:
            return eia
    return None


def diode_search_packages(package: str) -> list[str]:
    """Packages to query for a diode search.

    EIA chip sizes expand to the usual larger-or-equal ladder. Named diode cases
    (SOD-123, SMA, …) are exact-match only.
    """
    raw = package.strip()
    if not raw:
        raise ValueError("Empty diode package")
    eia = normalize_package_code(raw)
    # Treat pure EIA entries as chip sizes; otherwise exact diode case.
    if eia and raw.upper().replace(" ", "") in {eia, f"D{eia}", f"C{eia}"}:
        return allowed_packages(eia)
    case = normalize_diode_package(raw)
    if case is None:
        raise ValueError(f"Unknown diode package: {package!r}")
    return [case]
