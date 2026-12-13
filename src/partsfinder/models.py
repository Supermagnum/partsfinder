"""Shared search models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from partsfinder.part_type import PartKind


@dataclass
class CapacitorQuery:
    capacitance_farads: float
    min_voltage: float
    package_min: str
    ceramic_only: bool = True
    rf_high_q: bool = False
    hide_out_of_stock: bool = True


@dataclass
class ResistorQuery:
    resistance_ohms: float
    min_power_w: float
    package_min: str
    max_tolerance_percent: float = 1.0
    """Reject parts with worse (larger) tolerance than this percent."""
    min_voltage: float | None = None
    """Optional minimum voltage rating (V). Unknown voltage fails when set."""
    max_tcr_ppm: float | None = None
    """Optional max |TCR| in ppm/°C. Unknown TCR fails when set."""
    thin_film: bool = False
    """Prefer / require thin-film style parts when True (filter to thin film)."""
    smd_chip_only: bool = True
    """Exclude arrays, networks, and potentiometers."""
    hide_out_of_stock: bool = True


@dataclass
class InductorQuery:
    inductance_henries: float
    package_min: str
    min_current_a: float = 0.0
    """Minimum rated / Isat current in amperes. 0 disables the filter."""
    max_dcr_ohms: float | None = None
    """Optional maximum DC resistance (ohms). Unknown DCR fails when set."""
    max_tolerance_percent: float = 20.0
    """Reject parts with worse (larger) tolerance than this percent."""
    smd_only: bool = True
    """Prefer SMD chip inductors; exclude transformers / through-hole when possible."""
    hide_out_of_stock: bool = True


@dataclass
class DiodeQuery:
    package: str
    """Package code: EIA chip (0402…) or diode case (SOD-123, SMA, …)."""
    keyword: str = ""
    """Optional MPN / text filter from the schematic Value field."""
    min_reverse_voltage: float = 0.0
    """Minimum reverse / Vr rating in volts. 0 disables."""
    min_forward_current: float = 0.0
    """Minimum forward / rectified current in amperes. 0 disables."""
    schottky_only: bool = False
    zener_only: bool = False
    hide_out_of_stock: bool = True


@dataclass
class LedQuery:
    package_min: str
    """Minimum EIA package size (LEDs are typically 0402/0603/0805 chip)."""
    keyword: str = ""
    """Optional MPN / text filter from the schematic Value field."""
    color: str = ""
    """Optional color filter (e.g. red, green, blue). Empty disables."""
    hide_out_of_stock: bool = True


@dataclass
class PartMatch:
    mpn: str
    manufacturer: str
    value: float
    """Capacitance (F), resistance (ohm), inductance (H); unused (0) for diode/LED."""
    kind: PartKind
    voltage: float | None = None
    """Rated / reverse / forward voltage depending on kind."""
    dielectric: str | None = None
    """Dielectric / TCR text / diode type string."""
    tcr_ppm: float | None = None
    """Absolute TCR in ppm/°C for resistors, if known."""
    package: str | None = None
    stock: int | None = None
    price: float | None = None
    source: str = ""
    datasheet_url: str | None = None
    distributor_pn: str | None = None
    """LCSC / DigiKey / Mouser part number for the chosen source."""
    power_w: float | None = None
    tolerance_percent: float | None = None
    current_a: float | None = None
    """Rated / forward / saturation current (amperes)."""
    dcr_ohms: float | None = None
    """DC resistance (ohms) for inductors."""
    forward_voltage: float | None = None
    """Typical Vf for diodes / LEDs."""
    color: str | None = None
    """LED illumination color."""
    wavelength_nm: float | None = None
    """LED peak / dominant wavelength in nm."""
    is_schottky: bool = False
    is_zener: bool = False
    is_rf_high_q: bool = False
    is_ceramic: bool = False
    is_thin_film: bool = False
    description: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def display_value(self) -> str:
        from partsfinder.values import (
            format_capacitance,
            format_inductance,
            format_resistance,
        )

        if self.kind == PartKind.CAPACITOR:
            return format_capacitance(self.value)
        if self.kind == PartKind.RESISTOR:
            return format_resistance(self.value)
        if self.kind == PartKind.INDUCTOR:
            return format_inductance(self.value)
        if self.kind == PartKind.LED:
            if self.color:
                return self.color
            if self.wavelength_nm is not None:
                return f"{self.wavelength_nm:g}nm"
            return self.mpn or "LED"
        if self.kind == PartKind.DIODE:
            return self.mpn or "diode"
        return str(self.value)
