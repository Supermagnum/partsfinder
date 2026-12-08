"""Detect capacitor vs resistor from KiCad lib_id / reference."""

from __future__ import annotations

from enum import Enum


class PartKind(str, Enum):
    CAPACITOR = "capacitor"
    RESISTOR = "resistor"
    UNKNOWN = "unknown"


def detect_part_kind(
    *,
    lib_id: str | None = None,
    reference: str | None = None,
) -> PartKind:
    """Infer part kind from symbol library id and/or reference designator."""
    lib = (lib_id or "").strip()
    ref = (reference or "").strip().upper()

    # lib_id forms: Device:C, Device:R, Device:R_Small, Device:C_Polarized, …
    symbol = lib.split(":", 1)[-1] if lib else ""
    symbol_u = symbol.upper()

    if symbol_u.startswith("C") and not symbol_u.startswith("CONNECTOR"):
        # C, C_Small, C_Polarized, C_Variable, …
        if symbol_u == "C" or symbol_u.startswith("C_") or symbol_u.startswith("CAP"):
            return PartKind.CAPACITOR
    if symbol_u.startswith("R") and not symbol_u.startswith("RELAY"):
        if symbol_u == "R" or symbol_u.startswith("R_") or symbol_u.startswith("RES"):
            return PartKind.RESISTOR

    # Reference prefix: C12, R3, …
    if ref.startswith("C") and not ref.startswith("CN"):
        rest = ref[1:]
        if not rest or rest[0].isdigit():
            return PartKind.CAPACITOR
    if ref.startswith("R"):
        rest = ref[1:]
        if not rest or rest[0].isdigit():
            return PartKind.RESISTOR

    return PartKind.UNKNOWN
