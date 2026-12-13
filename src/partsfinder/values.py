"""Parse KiCad Value strings for capacitance, resistance, and inductance."""

from __future__ import annotations

import re

_SI_PREFIX = {
    "f": 1e-15,
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "µ": 1e-6,
    "μ": 1e-6,
    "m": 1e-3,
    "k": 1e3,
    "K": 1e3,
    "M": 1e6,
    "G": 1e9,
}

_CAP_RE = re.compile(
    r"^(?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(?P<prefix>[fpnuµμmkMG]?)\s*$"
)

# 4k7 / 2R2 style; also 10k, 10R, 100m, 100
_RES_RE = re.compile(
    r"""
    ^\s*
    (?:
        (?P<a>\d+)(?P<mid>[rRkKmMuUµμ])(?P<b>\d+)
      | (?P<num>\d+(?:\.\d+)?)(?P<prefix>[rRkKmMuUµμ]?)
    )
    \s*(?:ohm|ohms|Ω)?\s*$
    """,
    re.VERBOSE | re.IGNORECASE,
)

# 10uH, 4.7uH, 100nH, 1mH, 4u7H
_IND_RE = re.compile(
    r"""
    ^\s*
    (?:
        (?P<a>\d+)(?P<mid>[fpnuµμmk])(?P<b>\d+)\s*[Hh]
      | (?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(?P<prefix>[fpnuµμmk]?)\s*[Hh]?
    )
    \s*$
    """,
    re.VERBOSE | re.IGNORECASE,
)


def parse_capacitance_farads(value: str) -> float:
    """Parse '10pF', '100n', '0.1uF', '1e-7' into farads."""
    text = value.strip()
    if not text:
        raise ValueError("Empty capacitance value")

    try:
        bare = float(text)
        if "e" in text.lower() or bare < 1e-3:
            return bare
    except ValueError:
        pass

    cleaned = re.sub(r"[Ff]\s*$", "", text).strip()
    m = _CAP_RE.match(cleaned)
    if not m:
        raise ValueError(f"Cannot parse capacitance: {value!r}")
    num = float(m.group("num"))
    prefix = m.group("prefix") or ""
    if prefix:
        scale = _SI_PREFIX.get(prefix) or _SI_PREFIX.get(prefix.lower())
        if scale is None:
            raise ValueError(f"Unknown SI prefix in capacitance: {value!r}")
        return num * scale
    if "e" in m.group("num").lower():
        return num
    raise ValueError(f"Capacitance needs a unit prefix (p/n/u/…): {value!r}")


def parse_resistance_ohms(value: str) -> float:
    """Parse '10k', '4k7', '2R2', '100', '100m' into ohms."""
    text = value.strip()
    if not text:
        raise ValueError("Empty resistance value")
    m = _RES_RE.match(text)
    if not m:
        raise ValueError(f"Cannot parse resistance: {value!r}")

    if m.group("a") is not None:
        a = m.group("a")
        b = m.group("b")
        mid = m.group("mid")
        num = float(f"{a}.{b}")
        if mid in "rR":
            return num
        scale = _SI_PREFIX.get(mid) or _SI_PREFIX.get(mid.lower())
        if scale is None:
            raise ValueError(f"Cannot parse resistance: {value!r}")
        return num * scale

    num = float(m.group("num"))
    prefix = m.group("prefix") or ""
    if not prefix or prefix in "rR":
        return num
    scale = _SI_PREFIX.get(prefix) or _SI_PREFIX.get(prefix.lower())
    if scale is None:
        raise ValueError(f"Cannot parse resistance: {value!r}")
    return num * scale


def format_capacitance(farads: float) -> str:
    if farads >= 1e-3:
        return f"{farads * 1e3:g}mF"
    if farads >= 1e-6:
        return f"{farads * 1e6:g}uF"
    if farads >= 1e-9:
        return f"{farads * 1e9:g}nF"
    return f"{farads * 1e12:g}pF"


def format_resistance(ohms: float) -> str:
    if ohms >= 1e6:
        return f"{ohms / 1e6:g}M"
    if ohms >= 1e3:
        return f"{ohms / 1e3:g}k"
    if ohms >= 1:
        return f"{ohms:g}"
    if ohms >= 1e-3:
        return f"{ohms * 1e3:g}m"
    return f"{ohms:g}"


def parse_inductance_henries(value: str) -> float:
    """Parse '10uH', '4.7uH', '100nH', '1mH', '4u7H', '1e-5' into henries."""
    text = value.strip()
    if not text:
        raise ValueError("Empty inductance value")

    try:
        bare = float(text)
        if "e" in text.lower() or bare < 1e-3:
            return bare
    except ValueError:
        pass

    m = _IND_RE.match(text)
    if not m:
        raise ValueError(f"Cannot parse inductance: {value!r}")

    if m.group("a") is not None:
        num = float(f"{m.group('a')}.{m.group('b')}")
        mid = m.group("mid")
        scale = _SI_PREFIX.get(mid) or _SI_PREFIX.get(mid.lower())
        if scale is None:
            raise ValueError(f"Cannot parse inductance: {value!r}")
        return num * scale

    num = float(m.group("num"))
    prefix = m.group("prefix") or ""
    if prefix:
        scale = _SI_PREFIX.get(prefix) or _SI_PREFIX.get(prefix.lower())
        if scale is None:
            raise ValueError(f"Unknown SI prefix in inductance: {value!r}")
        return num * scale
    if "e" in m.group("num").lower():
        return num
    # Bare number with trailing H (e.g. 1H) is henries.
    if text.rstrip().lower().endswith("h"):
        return num
    raise ValueError(f"Inductance needs a unit prefix (n/u/m) or H: {value!r}")


def format_inductance(henries: float) -> str:
    if henries >= 1:
        return f"{henries:g}H"
    if henries >= 1e-3:
        return f"{henries * 1e3:g}mH"
    if henries >= 1e-6:
        return f"{henries * 1e6:g}uH"
    if henries >= 1e-9:
        return f"{henries * 1e9:g}nH"
    return f"{henries * 1e12:g}pH"
