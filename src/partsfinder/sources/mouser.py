"""Mouser Search API (optional). Keyword search; parse fields from Description."""

from __future__ import annotations

import re
import time
from typing import Any, Callable

import requests

from partsfinder.cache import ResponseCache
from partsfinder.models import (
    CapacitorQuery,
    DiodeQuery,
    InductorQuery,
    LedQuery,
    PartMatch,
    ResistorQuery,
)
from partsfinder.packages import normalize_diode_package, normalize_package_code
from partsfinder.part_type import PartKind
from partsfinder.values import (
    format_capacitance,
    format_inductance,
    format_resistance,
    parse_capacitance_farads,
    parse_inductance_henries,
    parse_resistance_ohms,
)

JsonPoster = Callable[[str, dict[str, Any]], dict[str, Any]]

# Mouser allows under 1000 requests/day and asks for under ~30/min.
MIN_REQUEST_INTERVAL_S = 2.1


def _parse_voltage(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*V\b", text, re.I)
    return float(m.group(1)) if m else None


def _parse_dielectric(text: str) -> str | None:
    for name in ("C0G", "NP0", "X7R", "X5R", "Y5V", "X6S", "C0G/NP0"):
        if re.search(rf"\b{re.escape(name)}\b", text, re.I):
            return name
    return None


def _parse_package(text: str) -> str | None:
    m = re.search(
        r"\b(01005|0201|0402|0603|0805|1206|1111|1210|1812|2220)\b",
        text,
    )
    return m.group(1) if m else None


def _parse_tolerance_percent(text: str) -> float | None:
    m = re.search(r"±\s*(\d+(?:\.\d+)?)\s*%", text)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    return float(m.group(1)) if m else None


def _parse_power_w(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(m)?W\b", text, re.I)
    if not m:
        return None
    val = float(m.group(1))
    return val * 1e-3 if m.group(2) else val


def _parse_tcr_ppm(text: str) -> float | None:
    m = re.search(r"±\s*(\d+(?:\.\d+)?)\s*ppm", text, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d+(?:\.\d+)?)\s*ppm", text, re.I)
    return float(m.group(1)) if m else None


def _extract_capacitance(text: str) -> float | None:
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*([pnuµμmk])F\b",
        text,
        re.I,
    )
    if not m:
        return None
    try:
        return parse_capacitance_farads(f"{m.group(1)}{m.group(2)}F")
    except ValueError:
        return None


def _extract_resistance(text: str) -> float | None:
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*([kKmM])?(?:Ohm|Ohms|Ω)\b",
        text,
    )
    if m:
        try:
            return parse_resistance_ohms(f"{m.group(1)}{m.group(2) or ''}")
        except ValueError:
            return None
    m = re.search(r"\b(\d+(?:\.\d+)?[kKmM])\b", text)
    if m:
        try:
            return parse_resistance_ohms(m.group(1))
        except ValueError:
            return None
    return None


def part_to_capacitor(part: dict[str, Any]) -> PartMatch | None:
    desc = str(part.get("Description") or "")
    cap = _extract_capacitance(desc)
    if cap is None:
        return None
    pkg = normalize_package_code(_parse_package(desc) or part.get("Package") or "")
    return PartMatch(
        mpn=str(part.get("ManufacturerPartNumber") or ""),
        manufacturer=str(part.get("Manufacturer") or ""),
        value=cap,
        kind=PartKind.CAPACITOR,
        voltage=_parse_voltage(desc),
        dielectric=_parse_dielectric(desc),
        package=pkg,
        stock=int(part["AvailabilityInStock"])
        if str(part.get("AvailabilityInStock", "")).isdigit()
        else None,
        price=_price(part),
        source="mouser",
        datasheet_url=part.get("DataSheetUrl") or part.get("ProductDetailUrl"),
        distributor_pn=str(part.get("MouserPartNumber") or "") or None,
        is_rf_high_q=any(k in desc.lower() for k in ("rf", "high-q", "high q", "microwave")),
        is_ceramic="ceramic" in desc.lower() or "mlcc" in desc.lower(),
        description=desc,
        raw=part,
    )


def part_to_resistor(part: dict[str, Any]) -> PartMatch | None:
    desc = str(part.get("Description") or "")
    ohms = _extract_resistance(desc)
    if ohms is None:
        return None
    pkg = normalize_package_code(_parse_package(desc) or part.get("Package") or "")
    return PartMatch(
        mpn=str(part.get("ManufacturerPartNumber") or ""),
        manufacturer=str(part.get("Manufacturer") or ""),
        value=ohms,
        kind=PartKind.RESISTOR,
        voltage=_parse_voltage(desc),
        dielectric=None,
        package=pkg,
        stock=int(part["AvailabilityInStock"])
        if str(part.get("AvailabilityInStock", "")).isdigit()
        else None,
        price=_price(part),
        source="mouser",
        datasheet_url=part.get("DataSheetUrl") or part.get("ProductDetailUrl"),
        distributor_pn=str(part.get("MouserPartNumber") or "") or None,
        power_w=_parse_power_w(desc),
        tolerance_percent=_parse_tolerance_percent(desc),
        tcr_ppm=_parse_tcr_ppm(desc),
        is_thin_film="thin film" in desc.lower(),
        description=desc,
        raw=part,
    )


def _extract_inductance(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*([fpnuµμmk])H\b", text, re.I)
    if not m:
        return None
    try:
        return parse_inductance_henries(f"{m.group(1)}{m.group(2)}H")
    except ValueError:
        return None


def _parse_current_a(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(m)?A\b", text, re.I)
    if not m:
        return None
    val = float(m.group(1))
    return val * 1e-3 if m.group(2) else val


def _extract_dcr_ohms(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(m)?Ω", text)
    if not m:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(m)?(?:Ohm|Ohms)\b", text, re.I)
    if not m:
        return None
    val = float(m.group(1))
    return val * 1e-3 if m.group(2) else val


def part_to_inductor(part: dict[str, Any]) -> PartMatch | None:
    desc = str(part.get("Description") or "")
    henries = _extract_inductance(desc)
    if henries is None:
        return None
    pkg = normalize_package_code(_parse_package(desc) or part.get("Package") or "")
    return PartMatch(
        mpn=str(part.get("ManufacturerPartNumber") or ""),
        manufacturer=str(part.get("Manufacturer") or ""),
        value=henries,
        kind=PartKind.INDUCTOR,
        package=pkg,
        stock=int(part["AvailabilityInStock"])
        if str(part.get("AvailabilityInStock", "")).isdigit()
        else None,
        price=_price(part),
        source="mouser",
        datasheet_url=part.get("DataSheetUrl") or part.get("ProductDetailUrl"),
        distributor_pn=str(part.get("MouserPartNumber") or "") or None,
        tolerance_percent=_parse_tolerance_percent(desc),
        current_a=_parse_current_a(desc),
        dcr_ohms=_extract_dcr_ohms(desc),
        description=desc,
        raw=part,
    )


def part_to_diode(part: dict[str, Any]) -> PartMatch | None:
    desc = str(part.get("Description") or "")
    low = desc.lower()
    if "led" in low and "diode" not in low:
        return None
    if not any(k in low for k in ("diode", "rectifier", "schottky", "zener", "tvs")):
        # Still accept if package looks like a diode case.
        pkg_hint = str(part.get("Package") or "")
        if normalize_diode_package(pkg_hint) is None and not _parse_package(desc):
            return None
    pkg = normalize_diode_package(_parse_package(desc) or part.get("Package") or "")
    if pkg is None:
        pkg = normalize_package_code(_parse_package(desc) or part.get("Package") or "")
    reverse_v = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*kV\b", desc, re.I)
    if m:
        reverse_v = float(m.group(1)) * 1e3
    else:
        volts = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*V\b", desc)]
        if volts:
            reverse_v = max(volts)
    return PartMatch(
        mpn=str(part.get("ManufacturerPartNumber") or ""),
        manufacturer=str(part.get("Manufacturer") or ""),
        value=reverse_v or 0.0,
        kind=PartKind.DIODE,
        voltage=reverse_v,
        package=pkg,
        stock=int(part["AvailabilityInStock"])
        if str(part.get("AvailabilityInStock", "")).isdigit()
        else None,
        price=_price(part),
        source="mouser",
        datasheet_url=part.get("DataSheetUrl") or part.get("ProductDetailUrl"),
        distributor_pn=str(part.get("MouserPartNumber") or "") or None,
        current_a=_parse_current_a(desc),
        forward_voltage=_parse_voltage(desc),
        is_schottky="schottky" in low,
        is_zener="zener" in low,
        description=desc,
        raw=part,
    )


def part_to_led(part: dict[str, Any]) -> PartMatch | None:
    desc = str(part.get("Description") or "")
    low = desc.lower()
    if "led" not in low and "light emitting" not in low:
        return None
    pkg = normalize_package_code(_parse_package(desc) or part.get("Package") or "")
    color = None
    for name in (
        "red",
        "green",
        "blue",
        "yellow",
        "orange",
        "white",
        "amber",
        "cyan",
        "pink",
        "violet",
        "uv",
        "ir",
    ):
        if re.search(rf"\b{name}\b", low):
            color = name
            break
    wavelength = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*nm\b", desc, re.I)
    if m:
        wavelength = float(m.group(1))
    return PartMatch(
        mpn=str(part.get("ManufacturerPartNumber") or ""),
        manufacturer=str(part.get("Manufacturer") or ""),
        value=wavelength or 0.0,
        kind=PartKind.LED,
        voltage=_parse_voltage(desc),
        package=pkg,
        stock=int(part["AvailabilityInStock"])
        if str(part.get("AvailabilityInStock", "")).isdigit()
        else None,
        price=_price(part),
        source="mouser",
        datasheet_url=part.get("DataSheetUrl") or part.get("ProductDetailUrl"),
        distributor_pn=str(part.get("MouserPartNumber") or "") or None,
        current_a=_parse_current_a(desc),
        forward_voltage=_parse_voltage(desc),
        color=color,
        wavelength_nm=wavelength,
        description=desc,
        raw=part,
    )


def _price(part: dict[str, Any]) -> float | None:
    breaks = part.get("PriceBreaks") or []
    if breaks:
        try:
            return float(str(breaks[0].get("Price", "")).replace("$", "").replace(",", ""))
        except ValueError:
            return None
    return None


class MouserClient:
    SEARCH_URL = "https://api.mouser.com/api/v1/search/keyword"

    def __init__(
        self,
        api_key: str | None,
        *,
        cache: ResponseCache | None = None,
        session: requests.Session | None = None,
        poster: JsonPoster | None = None,
        min_interval_s: float = MIN_REQUEST_INTERVAL_S,
    ) -> None:
        self.api_key = api_key
        self.cache = cache
        self.session = session or requests.Session()
        self._poster = poster
        self.min_interval_s = min_interval_s
        self._last_request = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.api_key) or self._poster is not None

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_request
        if elapsed < self.min_interval_s:
            time.sleep(self.min_interval_s - elapsed)

    def _search(self, keywords: str) -> list[dict[str, Any]]:
        cache_key = f"mouser:{keywords}"
        if self.cache is not None:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached
        body = {
            "SearchByKeywordRequest": {
                "keyword": keywords,
                "records": 50,
                "startingRecord": 0,
            }
        }
        if self._poster is not None:
            data = self._poster(self.SEARCH_URL, body)
        else:
            self._throttle()
            url = f"{self.SEARCH_URL}?apiKey={self.api_key}"
            resp = self.session.post(url, json=body, timeout=30)
            self._last_request = time.time()
            resp.raise_for_status()
            data = resp.json()
        parts = (
            data.get("SearchResults", {}).get("Parts")
            or data.get("Parts")
            or []
        )
        if self.cache is not None:
            self.cache.set(cache_key, parts)
        return parts

    def search_capacitors(self, query: CapacitorQuery) -> list[PartMatch]:
        if not self.enabled:
            return []
        kw = f"{format_capacitance(query.capacitance_farads)} {query.package_min} capacitor"
        if query.rf_high_q:
            kw += " C0G"
        out: list[PartMatch] = []
        for part in self._search(kw):
            m = part_to_capacitor(part)
            if m is not None:
                out.append(m)
        return out

    def search_resistors(self, query: ResistorQuery) -> list[PartMatch]:
        if not self.enabled:
            return []
        kw = f"{format_resistance(query.resistance_ohms)} {query.package_min} resistor"
        if query.thin_film:
            kw += " thin film"
        out: list[PartMatch] = []
        for part in self._search(kw):
            m = part_to_resistor(part)
            if m is not None:
                out.append(m)
        return out

    def search_inductors(self, query: InductorQuery) -> list[PartMatch]:
        if not self.enabled:
            return []
        kw = f"{format_inductance(query.inductance_henries)} {query.package_min} inductor"
        out: list[PartMatch] = []
        for part in self._search(kw):
            m = part_to_inductor(part)
            if m is not None:
                out.append(m)
        return out

    def search_diodes(self, query: DiodeQuery) -> list[PartMatch]:
        if not self.enabled:
            return []
        bits = ["diode", query.package]
        if query.keyword.strip():
            bits.insert(0, query.keyword.strip())
        if query.schottky_only:
            bits.append("schottky")
        if query.zener_only:
            bits.append("zener")
        kw = " ".join(bits)
        out: list[PartMatch] = []
        for part in self._search(kw):
            m = part_to_diode(part)
            if m is not None:
                out.append(m)
        return out

    def search_leds(self, query: LedQuery) -> list[PartMatch]:
        if not self.enabled:
            return []
        bits = ["LED", query.package_min]
        if query.keyword.strip():
            bits.insert(0, query.keyword.strip())
        if query.color.strip():
            bits.append(query.color.strip())
        kw = " ".join(bits)
        out: list[PartMatch] = []
        for part in self._search(kw):
            m = part_to_led(part)
            if m is not None:
                out.append(m)
        return out
