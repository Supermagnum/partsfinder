"""jlcsearch (JLCPCB / LCSC community index) client."""

from __future__ import annotations

import json
import re
from typing import Any, Callable
from urllib.parse import quote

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
from partsfinder.packages import (
    allowed_packages,
    diode_search_packages,
    normalize_diode_package,
    normalize_package_code,
)
from partsfinder.part_type import PartKind
from partsfinder.values import (
    format_inductance,
    parse_inductance_henries,
    parse_resistance_ohms,
)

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
    desc = str(row.get("description") or "")
    m = re.search(r"±\s*(\d+(?:\.\d+)?)\s*%", desc)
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


def _parse_current_a(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(m)?A\b", text, re.I)
    if not m:
        return None
    val = float(m.group(1))
    return val * 1e-3 if m.group(2) else val


def _extract_inductance_henries(row: dict[str, Any]) -> float | None:
    if row.get("inductance") is not None:
        try:
            return float(row["inductance"])
        except (TypeError, ValueError):
            pass
    if row.get("inductance_henries") is not None:
        try:
            return float(row["inductance_henries"])
        except (TypeError, ValueError):
            pass
    attrs = _parse_attributes(row.get("attributes"))
    for key in ("Inductance", "L"):
        raw = attrs.get(key)
        if isinstance(raw, str):
            try:
                return parse_inductance_henries(raw.replace(" ", ""))
            except ValueError:
                continue
    desc = str(row.get("description") or "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*([fpnuµμmk])H\b", desc, re.I)
    if m:
        try:
            return parse_inductance_henries(f"{m.group(1)}{m.group(2)}H")
        except ValueError:
            return None
    return None


def _extract_dcr_ohms(text: str) -> float | None:
    # Prefer explicit ohm symbols; avoid bare "R" which collides with MPNs.
    m = re.search(r"(\d+(?:\.\d+)?)\s*(m)?Ω", text)
    if not m:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(m)?(?:Ohm|Ohms)\b", text, re.I)
    if not m:
        return None
    val = float(m.group(1))
    return val * 1e-3 if m.group(2) else val


def inductor_from_row(row: dict[str, Any]) -> PartMatch | None:
    henries = _extract_inductance_henries(row)
    if henries is None or henries <= 0:
        return None
    desc = str(row.get("description") or "")
    attrs = _parse_attributes(row.get("attributes"))
    current = None
    for key in ("Current Rating", "Rated Current", "Saturation Current (Isat)", "Current"):
        raw = attrs.get(key)
        if isinstance(raw, str):
            current = _parse_current_a(raw)
            if current is not None:
                break
    if current is None:
        current = _parse_current_a(desc)
    dcr = None
    for key in ("DC Resistance (DCR)", "DCR", "Resistance"):
        raw = attrs.get(key)
        if isinstance(raw, str):
            try:
                dcr = parse_resistance_ohms(raw.replace("Ω", "").replace(" ", ""))
            except ValueError:
                dcr = _extract_dcr_ohms(raw)
            if dcr is not None:
                break
    if dcr is None:
        dcr = _extract_dcr_ohms(desc)
    lcsc = row.get("lcsc")
    dist = f"C{lcsc}" if lcsc is not None else None
    price = None
    if row.get("price1") is not None:
        try:
            price = float(row["price1"])
        except (TypeError, ValueError):
            price = None
    elif row.get("price") is not None:
        try:
            price = float(row["price"])
        except (TypeError, ValueError):
            price = None
    return PartMatch(
        mpn=str(row.get("mfr") or ""),
        manufacturer="",
        value=henries,
        kind=PartKind.INDUCTOR,
        package=normalize_package_code(str(row.get("package") or ""))
        or str(row.get("package") or ""),
        stock=int(row["stock"]) if row.get("stock") is not None else (1 if row.get("in_stock") else 0),
        price=price,
        source="jlcsearch",
        datasheet_url=None,
        distributor_pn=dist,
        tolerance_percent=_tolerance_percent(row),
        current_a=current,
        dcr_ohms=dcr,
        description=desc,
        raw=row,
    )


def _parse_voltage_volts(text: str | None) -> float | None:
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*([kK])?\s*V\b", text)
    if not m:
        return None
    val = float(m.group(1))
    if m.group(2):
        val *= 1e3
    return val


def _row_price(row: dict[str, Any]) -> float | None:
    for key in ("price1", "price"):
        if row.get(key) is not None:
            try:
                return float(row[key])
            except (TypeError, ValueError):
                continue
    return None


def _row_stock(row: dict[str, Any]) -> int:
    if row.get("stock") is not None:
        try:
            return int(row["stock"])
        except (TypeError, ValueError):
            pass
    return 1 if row.get("in_stock") else 0


def diode_from_row(row: dict[str, Any]) -> PartMatch:
    attrs = _parse_attributes(row.get("attributes"))
    desc = str(row.get("description") or "")
    blob = " ".join([desc, json.dumps(attrs), str(row.get("mfr") or "")])
    reverse_v = None
    if row.get("reverse_voltage") is not None:
        try:
            reverse_v = float(row["reverse_voltage"])
        except (TypeError, ValueError):
            reverse_v = None
    if reverse_v is None:
        for key in (
            "Voltage - DC Reverse(Vr)",
            "Reverse Voltage (Vr)",
            "Reverse Voltage",
            "Zener Voltage(Nom)",
            "Zener Voltage (Nom)",
        ):
            raw = attrs.get(key)
            if isinstance(raw, str):
                reverse_v = _parse_voltage_volts(raw)
                if reverse_v is not None:
                    break
    if reverse_v is None:
        # Prefer kV / large V tokens that look like Vr in descriptions.
        m = re.search(r"(\d+(?:\.\d+)?)\s*kV\b", desc, re.I)
        if m:
            reverse_v = float(m.group(1)) * 1e3
        else:
            volts = re.findall(r"(\d+(?:\.\d+)?)\s*V\b", desc)
            # Heuristic: largest voltage in description is often Vr.
            if volts:
                reverse_v = max(float(v) for v in volts)

    forward_i = None
    if row.get("forward_current") is not None:
        try:
            forward_i = float(row["forward_current"])
        except (TypeError, ValueError):
            forward_i = None
    if forward_i is None:
        for key in ("Current - Rectified", "Rectified Current", "Average Rectified Current"):
            raw = attrs.get(key)
            if isinstance(raw, str):
                forward_i = _parse_current_a(raw)
                if forward_i is not None:
                    break
    if forward_i is None:
        forward_i = _parse_current_a(desc)

    forward_v = None
    if row.get("forward_voltage") is not None:
        try:
            forward_v = float(row["forward_voltage"])
        except (TypeError, ValueError):
            forward_v = None
    if forward_v is None:
        for key in ("Voltage - Forward(Vf@If)", "Forward Voltage (Vf@If)", "Voltage - Forward(Vf)"):
            raw = attrs.get(key)
            if isinstance(raw, str):
                forward_v = _parse_voltage_volts(raw.split("@", 1)[0])
                if forward_v is not None:
                    break

    is_schottky = bool(row.get("is_schottky")) or "schottky" in blob.lower()
    is_zener = (
        bool(row.get("is_zener"))
        or str(row.get("diode_type") or "").lower() == "zener"
        or "zener" in blob.lower()
    )
    diode_type = str(row.get("diode_type") or "")
    if is_schottky and not diode_type:
        diode_type = "schottky"
    elif is_zener and not diode_type:
        diode_type = "zener"

    pkg_raw = str(row.get("package") or "")
    package = normalize_diode_package(pkg_raw) or pkg_raw
    lcsc = row.get("lcsc")
    return PartMatch(
        mpn=str(row.get("mfr") or ""),
        manufacturer="",
        value=reverse_v or 0.0,
        kind=PartKind.DIODE,
        voltage=reverse_v,
        dielectric=diode_type or None,
        package=package,
        stock=_row_stock(row),
        price=_row_price(row),
        source="jlcsearch",
        datasheet_url=None,
        distributor_pn=f"C{lcsc}" if lcsc is not None else None,
        current_a=forward_i,
        forward_voltage=forward_v,
        is_schottky=is_schottky,
        is_zener=is_zener,
        description=desc,
        raw=row,
    )


def led_from_row(row: dict[str, Any]) -> PartMatch:
    attrs = _parse_attributes(row.get("attributes"))
    desc = str(row.get("description") or "")
    color = row.get("color")
    if not color:
        color = attrs.get("Illumination Color")
    color_s = str(color).strip().lower().replace(" ", "-") if color else None

    wavelength = row.get("wavelength_nm")
    if wavelength is not None:
        try:
            wavelength = float(wavelength)
        except (TypeError, ValueError):
            wavelength = None
    if wavelength is None:
        for key in ("Peak Wavelength", "Wavelength - Dominant"):
            raw = attrs.get(key)
            if isinstance(raw, str):
                m = re.search(r"(\d+(?:\.\d+)?)\s*nm", raw, re.I)
                if m:
                    wavelength = float(m.group(1))
                    break
    if wavelength is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*nm", desc, re.I)
        if m:
            wavelength = float(m.group(1))

    forward_v = None
    if row.get("forward_voltage") is not None:
        try:
            forward_v = float(row["forward_voltage"])
        except (TypeError, ValueError):
            forward_v = None
    if forward_v is None:
        raw = attrs.get("Voltage - Forward(Vf)")
        if isinstance(raw, str):
            # Ranges like 2V~2.4V — take the first number.
            forward_v = _parse_voltage_volts(raw.split("~", 1)[0])
    if forward_v is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*V\b", desc)
        if m:
            forward_v = float(m.group(1))

    forward_i = None
    if row.get("forward_current") is not None:
        try:
            forward_i = float(row["forward_current"])
        except (TypeError, ValueError):
            forward_i = None
    if forward_i is None:
        raw = attrs.get("Test Current")
        if isinstance(raw, str):
            forward_i = _parse_current_a(raw)
    if forward_i is None:
        forward_i = _parse_current_a(desc)

    pkg_raw = str(row.get("package") or "")
    package = normalize_package_code(pkg_raw) or pkg_raw
    lcsc = row.get("lcsc")
    return PartMatch(
        mpn=str(row.get("mfr") or ""),
        manufacturer="",
        value=wavelength or 0.0,
        kind=PartKind.LED,
        voltage=forward_v,
        package=package,
        stock=_row_stock(row),
        price=_row_price(row),
        source="jlcsearch",
        datasheet_url=None,
        distributor_pn=f"C{lcsc}" if lcsc is not None else None,
        current_a=forward_i,
        forward_voltage=forward_v,
        color=color_s,
        wavelength_nm=wavelength,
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

    def search_inductors(self, query: InductorQuery) -> list[PartMatch]:
        """Search inductors via category list (when available) or general API search."""
        packages = allowed_packages(query.package_min)
        matches: list[PartMatch] = []
        seen: set[str] = set()
        for pkg in packages:
            # Prefer a dedicated category endpoint when jlcsearch exposes one.
            list_url = (
                f"{BASE_URL}/inductors/list.json"
                f"?inductance={query.inductance_henries:g}&package={pkg}"
            )
            try:
                data = self._get_json(list_url)
            except Exception:
                data = {}
            rows = data.get("inductors") or []
            if not rows and data.get("ok") is False:
                rows = []
            # Fall back to full-text search (category endpoint currently 404s).
            if not rows:
                q = f"{format_inductance(query.inductance_henries)} {pkg} inductor"
                search_url = (
                    f"{BASE_URL}/api/search?q={quote(q)}&package={pkg}&limit=100&full=true"
                )
                try:
                    data = self._get_json(search_url)
                except Exception:
                    continue
                rows = data.get("components") or []
            for row in rows:
                part = inductor_from_row(row)
                if part is None:
                    continue
                key = part.distributor_pn or part.mpn
                if key in seen:
                    continue
                seen.add(key)
                matches.append(part)
        return matches

    def search_diodes(self, query: DiodeQuery) -> list[PartMatch]:
        packages = diode_search_packages(query.package)
        matches: list[PartMatch] = []
        seen: set[str] = set()
        for pkg in packages:
            params = [f"package={quote(pkg)}"]
            if query.schottky_only:
                params.append("is_schottky=true")
            if query.zener_only:
                params.append("is_zener=true")
            url = f"{BASE_URL}/diodes/list.json?" + "&".join(params)
            try:
                data = self._get_json(url)
            except Exception:
                continue
            for row in data.get("diodes") or []:
                part = diode_from_row(row)
                key = part.distributor_pn or part.mpn
                if key in seen:
                    continue
                seen.add(key)
                matches.append(part)
        return matches

    def search_leds(self, query: LedQuery) -> list[PartMatch]:
        packages = allowed_packages(query.package_min)
        matches: list[PartMatch] = []
        seen: set[str] = set()
        for pkg in packages:
            params = [f"package={quote(pkg)}"]
            if query.color.strip():
                params.append(f"color={quote(query.color.strip().lower())}")
            url = f"{BASE_URL}/leds/list.json?" + "&".join(params)
            try:
                data = self._get_json(url)
            except Exception:
                continue
            for row in data.get("leds") or []:
                part = led_from_row(row)
                key = part.distributor_pn or part.mpn
                if key in seen:
                    continue
                seen.add(key)
                matches.append(part)
        return matches
