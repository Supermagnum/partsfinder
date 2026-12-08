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
class PartMatch:
    mpn: str
    manufacturer: str
    value: float
    """Capacitance in farads, or resistance in ohms."""
    kind: PartKind
    voltage: float | None = None
    """Rated voltage (capacitors) or overload/working voltage (resistors)."""
    dielectric: str | None = None
    """Temperature coefficient / dielectric for capacitors; TCR text for resistors."""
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
    is_rf_high_q: bool = False
    is_ceramic: bool = False
    is_thin_film: bool = False
    description: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def display_value(self) -> str:
        from partsfinder.values import format_capacitance, format_resistance

        if self.kind == PartKind.CAPACITOR:
            return format_capacitance(self.value)
        if self.kind == PartKind.RESISTOR:
            return format_resistance(self.value)
        return str(self.value)
