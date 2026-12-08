"""jlcsearch (JLCPCB / LCSC community index) client."""

from __future__ import annotations

import json
import re
from typing import Any, Callable

import requests

from partsfinder.cache import ResponseCache
from partsfinder.models import CapacitorQuery, PartMatch, ResistorQuery
from partsfinder.packages import allowed_packages, normalize_package_code
from partsfinder.part_type import PartKind

BASE_URL = "https://jlcsearch.tscircuit.com"

HttpGetter = Callable[[str], dict[str, Any]]


def _parse_attributes(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _parse_power_watts(row: dict[str, Any]) -> float | None:
    """Prefer attributes['Power(Watts)']; jlcsearch power_watts is often mW mis-scaled."""
    attrs = _parse_attributes(row.get("attributes"))
    raw = attrs.get("Power(Watts)") or attrs.get("Power")
    if isinstance(raw, str):
        m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(m|u)?\s*W", raw, re.I)
        if m:
            val = float(m.group(1))
            prefix = (m.group(2) or "").lower()
            if prefix == "m":
                return val * 1e-3
            if prefix == "u":
                return val * 1e-6
            return val
    # Fallback: if power_watts looks like milliwatts for chip parts (e.g. 100 for 100mW).
    pw = row.get("power_watts")
    if isinstance(pw, (int, float)) and pw > 0:
        if pw >= 1:  # likely milliwatts stored as integer
            return float(pw) * 1e-3
        return float(pw)
    return None


def _tolerance_percent(row: dict[str, Any]) -> float | None:
    frac = row.get("tolerance_fraction")
    if isinstance(frac, (int, float)):
        # jlcsearch stores ±1% as 0.01
        if frac <= 1:
            return float(frac) * 100.0
        return float(frac)
    attrs = _parse_attributes(row.get("attributes"))
    raw = attrs.get("Tolerance")
    if isinstance(raw, str):
        m = re.search(r"(\d+(?:\.\d+)?)\s*%", raw)
        if m:
            return float(m.group(1))
    return None


def _parse_tcr_ppm(row: dict[str, Any]) -> float | None:
    """Parse absolute TCR in ppm/°C from attributes or description."""
    attrs = _parse_attributes(row.get("attributes"))
    raw = attrs.get("Temperature Coefficient")
    texts = [str(raw)] if raw else []
    texts.append(str(row.get("description") or ""))
    for text in texts:
        m = re.search(r"±\s*(\d+(?:\.\d+)?)\s*ppm", text, re.I)
        if m:
            return float(m.group(1))
        m = re.search(r"(\d+(?:\.\d+)?)\s*ppm", text, re.I)
        if m:
            return float(m.group(1))
    return None


def _is_thin_film(row: dict[str, Any]) -> bool:
    blob = " ".join(
        [
            str(row.get("description") or ""),
            str(row.get("mfr") or ""),
            json.dumps(_parse_attributes(row.get("attributes"))),
        ]
    ).lower()
    return "thin film" in blob or "thin-film" in blob


def _is_rf(row: dict[str, Any]) -> bool:
    from partsfinder.ranking import _looks_rf

    blob = " ".join(
        [
            str(row.get("mfr") or ""),
            str(row.get("description") or ""),
            str(row.get("temperature_coefficient") or ""),
        ]
    )
    return _looks_rf(blob)


def capacitor_from_row(row: dict[str, Any]) -> PartMatch:
    attrs = _parse_attributes(row.get("attributes"))
    dielectric = row.get("temperature_coefficient") or attrs.get("Temperature Coefficient")
    cap_type = (row.get("capacitor_type") or "").lower()
    desc = str(row.get("description") or "")
    is_ceramic = cap_type == "ceramic" or "ceramic" in desc.lower() or "mlcc" in desc.lower()
    lcsc = row.get("lcsc")
    dist = f"C{lcsc}" if lcsc is not None else None
    return PartMatch(
        mpn=str(row.get("mfr") or ""),
        manufacturer="",  # jlcsearch category rows do not expose a separate manufacturer field
        value=float(row.get("capacitance_farads") or 0.0),
        kind=PartKind.CAPACITOR,
        voltage=float(row["voltage_rating"]) if row.get("voltage_rating") is not None else None,
        dielectric=str(dielectric) if dielectric else None,
        package=normalize_package_code(str(row.get("package") or "")) or str(row.get("package") or ""),
        stock=int(row["stock"]) if row.get("stock") is not None else (1 if row.get("in_stock") else 0),
        price=float(row["price1"]) if row.get("price1") is not None else None,
        source="jlcsearch",
        datasheet_url=None,
        distributor_pn=dist,
        is_rf_high_q=_is_rf(row),
        is_ceramic=is_ceramic,
        description=desc,
        raw=row,
    )


def resistor_from_row(row: dict[str, Any]) -> PartMatch:
    attrs = _parse_attributes(row.get("attributes"))
    lcsc = row.get("lcsc")
    dist = f"C{lcsc}" if lcsc is not None else None
    tcr = attrs.get("Temperature Coefficient")
    pkg_raw = str(row.get("package") or "")
    # Keep raw package when it is an array/network form (e.g. 0603x4).
    if "x" in pkg_raw.lower():
        package = pkg_raw
    else:
        package = normalize_package_code(pkg_raw) or pkg_raw
    voltage = None
    if row.get("max_overload_voltage") is not None:
        voltage = float(row["max_overload_voltage"])
    else:
        # Prefer attributes overload / max voltage when column is null.
        for key in ("Overload Voltage (Max)", "Voltage-Supply(Max)", "Voltage Rating"):
            raw_v = attrs.get(key)
            if isinstance(raw_v, str):
                m = re.search(r"(\d+(?:\.\d+)?)\s*V?", raw_v)
                if m:
                    voltage = float(m.group(1))
                    break
    return PartMatch(
        mpn=str(row.get("mfr") or ""),
        manufacturer="",
        value=float(row.get("resistance") or 0.0),
        kind=PartKind.RESISTOR,
        voltage=voltage,
        dielectric=str(tcr) if tcr else None,
        tcr_ppm=_parse_tcr_ppm(row),
        package=package,
        stock=int(row["stock"]) if row.get("stock") is not None else (1 if row.get("in_stock") else 0),
        price=float(row["price1"]) if row.get("price1") is not None else None,
        source="jlcsearch",
        datasheet_url=None,
        distributor_pn=dist,
        power_w=_parse_power_watts(row),
        tolerance_percent=_tolerance_percent(row),
        is_thin_film=_is_thin_film(row),
        is_rf_high_q=_is_rf(row),
        description=str(row.get("description") or ""),
        raw=row,
    )


class JlcSearchClient:
    def __init__(
        self,
        *,
        cache: ResponseCache | None = None,
        session: requests.Session | None = None,
        getter: HttpGetter | None = None,
    ) -> None:
        self.cache = cache
        self.session = session or requests.Session()
        self._getter = getter

    def _get_json(self, url: str) -> dict[str, Any]:
        if self._getter is not None:
            return self._getter(url)
        if self.cache is not None:
            cached = self.cache.get(url)
            if cached is not None:
                return cached
        resp = self.session.get(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        if self.cache is not None:
            self.cache.set(url, data)
        return data

    def search_capacitors(self, query: CapacitorQuery) -> list[PartMatch]:
        packages = allowed_packages(query.package_min)
        matches: list[PartMatch] = []
        for pkg in packages:
            url = (
                f"{BASE_URL}/capacitors/list.json"
                f"?capacitance={query.capacitance_farads:g}&package={pkg}"
            )
            data = self._get_json(url)
            for row in data.get("capacitors", []):
                matches.append(capacitor_from_row(row))
        return matches

    def search_resistors(self, query: ResistorQuery) -> list[PartMatch]:
        packages = allowed_packages(query.package_min)
        matches: list[PartMatch] = []
        for pkg in packages:
            url = (
                f"{BASE_URL}/resistors/list.json"
                f"?resistance={query.resistance_ohms:g}&package={pkg}"
            )
            data = self._get_json(url)
            for row in data.get("resistors", []):
                matches.append(resistor_from_row(row))
        return matches
