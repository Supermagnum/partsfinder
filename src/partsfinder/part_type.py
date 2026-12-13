"""Detect capacitor / resistor / inductor / diode / LED from KiCad lib_id / reference."""

from __future__ import annotations

from enum import Enum


class PartKind(str, Enum):
    CAPACITOR = "capacitor"
    RESISTOR = "resistor"
    INDUCTOR = "inductor"
    DIODE = "diode"
    LED = "led"
    UNKNOWN = "unknown"


def detect_part_kind(
    *,
    lib_id: str | None = None,
    reference: str | None = None,
) -> PartKind:
    """Infer part kind from symbol library id and/or reference designator."""
    lib = (lib_id or "").strip()
    ref = (reference or "").strip().upper()

    # lib_id forms: Device:C, Device:R, Device:L, Device:D, Device:LED, …
    symbol = lib.split(":", 1)[-1] if lib else ""
    symbol_u = symbol.upper()

    # LED before L / D checks (LED*, Device:LED_Small, …).
    if symbol_u == "LED" or symbol_u.startswith("LED_") or symbol_u.startswith("LED"):
        return PartKind.LED

    if symbol_u.startswith("C") and not symbol_u.startswith("CONNECTOR"):
        # C, C_Small, C_Polarized, C_Variable, …
        if symbol_u == "C" or symbol_u.startswith("C_") or symbol_u.startswith("CAP"):
            return PartKind.CAPACITOR
    if symbol_u.startswith("R") and not symbol_u.startswith("RELAY"):
        if symbol_u == "R" or symbol_u.startswith("R_") or symbol_u.startswith("RES"):
            return PartKind.RESISTOR
    if symbol_u.startswith("L"):
        if symbol_u == "L" or symbol_u.startswith("L_") or symbol_u.startswith("IND"):
            return PartKind.INDUCTOR
    if symbol_u.startswith("D") and not symbol_u.startswith("DC"):
        if (
            symbol_u == "D"
            or symbol_u.startswith("D_")
            or symbol_u.startswith("DIODE")
        ):
            return PartKind.DIODE

    # Reference prefix: LED1 before L1; D12, C12, R3, L1, …
    if ref.startswith("LED"):
        rest = ref[3:]
        if not rest or rest[0].isdigit():
            return PartKind.LED
    if ref.startswith("C") and not ref.startswith("CN"):
        rest = ref[1:]
        if not rest or rest[0].isdigit():
            return PartKind.CAPACITOR
    if ref.startswith("R"):
        rest = ref[1:]
        if not rest or rest[0].isdigit():
            return PartKind.RESISTOR
    if ref.startswith("L"):
        rest = ref[1:]
        if not rest or rest[0].isdigit():
            return PartKind.INDUCTOR
    if ref.startswith("D"):
        rest = ref[1:]
        if not rest or rest[0].isdigit():
            return PartKind.DIODE

    return PartKind.UNKNOWN
