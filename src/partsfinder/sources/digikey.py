"""DigiKey Product Information API v4 (optional)."""

from __future__ import annotations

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
    parse_capacitance_farads,
    parse_inductance_henries,
    parse_resistance_ohms,
)

TokenProvider = Callable[[], str]
JsonPoster = Callable[[str, dict[str, Any], dict[str, str]], dict[str, Any]]


def _param_map(product: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in product.get("Parameters") or []:
        name = p.get("ParameterText") or ""
        if name:
            out[str(name)] = str(p.get("ValueText") or "")
    return out


def _description(product: dict[str, Any]) -> str:
    desc = product.get("Description")
    if isinstance(desc, dict):
        return str(desc.get("ProductDescription") or "")
    return ""


def _category_names(product: dict[str, Any]) -> str:
    """Category path as lower-case text, e.g. 'capacitors ceramic capacitors'."""
    names: list[str] = []
    stack = [product.get("Category") or {}]
    while stack:
        cat = stack.pop()
        if cat.get("Name"):
            names.append(str(cat["Name"]))
        stack.extend(cat.get("ChildCategories") or [])
    return " ".join(names).lower()


def _manufacturer(product: dict[str, Any]) -> str:
    man = product.get("Manufacturer")
    if isinstance(man, dict):
        return str(man.get("Name") or "")
    return ""


def _stock(product: dict[str, Any]) -> int | None:
    stock = product.get("QuantityAvailable")
    return int(stock) if stock is not None else None


def _unit_price(product: dict[str, Any]) -> float | None:
    pricing = product.get("UnitPrice")
    if pricing is None:
        return None
    try:
        return float(pricing)
    except (TypeError, ValueError):
        return None


def _digikey_pn(product: dict[str, Any]) -> str | None:
    """DigiKey part number of the packaging with the lowest minimum order quantity.

    v4 lists one part number per packaging variation; UnitPrice is the quantity-1
    price, so cut tape is preferred over full reels.
    """
    variations = [
        v for v in product.get("ProductVariations") or [] if v.get("DigiKeyProductNumber")
    ]
    if not variations:
        return None
    best = min(variations, key=lambda v: v.get("MinimumOrderQuantity") or float("inf"))
    return str(best["DigiKeyProductNumber"])


def _datasheet_url(product: dict[str, Any]) -> str | None:
    url = str(product.get("DatasheetUrl") or "")
    if url.startswith("//"):
        url = "https:" + url
    return url or product.get("ProductUrl")


def _parse_voltage(text: str | None) -> float | None:
    """Volts from '50V', '40 V', '1kV' or '500 mV @ 1 A' (the '@' condition is ignored)."""
    if not text:
        return None
    import re

    m = re.search(r"(\d+(?:\.\d+)?)\s*([mkK]?)[Vv]", text.split("@", 1)[0])
    if not m:
        return None
    scale = {"m": 1e-3, "k": 1e3, "K": 1e3}.get(m.group(2), 1.0)
    return float(m.group(1)) * scale


def _parse_tolerance_percent(text: str | None) -> float | None:
    if not text:
        return None
    import re

    m = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    return float(m.group(1)) if m else None


def _parse_power_w(text: str | None) -> float | None:
    if not text:
        return None
    import re

    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(m)?W", text.strip(), re.I)
    if not m:
        return None
    val = float(m.group(1))
    return val * 1e-3 if m.group(2) else val


def _parse_tcr_ppm(text: str | None) -> float | None:
    if not text:
        return None
    import re

    m = re.search(r"±\s*(\d+(?:\.\d+)?)\s*ppm", text, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d+(?:\.\d+)?)\s*ppm", text, re.I)
    return float(m.group(1)) if m else None


def product_to_capacitor(product: dict[str, Any]) -> PartMatch | None:
    params = _param_map(product)
    cap_raw = params.get("Capacitance")
    if not cap_raw:
        return None
    try:
        cap = parse_capacitance_farads(cap_raw.replace(" ", ""))
    except ValueError:
        return None
    pkg = normalize_package_code(params.get("Package / Case") or params.get("Case Code (Imperial)"))
    desc = _description(product)
    apps = params.get("Applications") or ""
    dielectric = params.get("Temperature Coefficient") or params.get("Dielectric Material")
    is_ceramic = "ceramic" in desc.lower() or "ceramic" in _category_names(product)
    is_rf = any(k in (apps + " " + desc).lower() for k in ("rf", "high q", "high-q", "microwave"))
    return PartMatch(
        mpn=str(product.get("ManufacturerProductNumber") or ""),
        manufacturer=_manufacturer(product),
        value=cap,
        kind=PartKind.CAPACITOR,
        voltage=_parse_voltage(params.get("Voltage - Rated")),
        dielectric=dielectric,
        package=pkg,
        stock=_stock(product),
        price=_unit_price(product),
        source="digikey",
        datasheet_url=_datasheet_url(product),
        distributor_pn=_digikey_pn(product),
        is_rf_high_q=is_rf,
        is_ceramic=is_ceramic,
        description=desc,
        raw=product,
    )


def _parse_current_a(text: str | None) -> float | None:
    if not text:
        return None
    import re

    m = re.search(r"(\d+(?:\.\d+)?)\s*(m)?A\b", text, re.I)
    if not m:
        return None
    val = float(m.group(1))
    return val * 1e-3 if m.group(2) else val


def product_to_diode(product: dict[str, Any]) -> PartMatch | None:
    params = _param_map(product)
    desc = _description(product)
    blob = " ".join([desc, " ".join(params.values())]).lower()
    if "led" in blob and "diode" not in blob and "rectifier" not in blob:
        return None
    pkg = normalize_diode_package(params.get("Package / Case")) or normalize_diode_package(
        params.get("Supplier Device Package")
    )
    reverse_v = _parse_voltage(
        params.get("Voltage - DC Reverse (Vr) (Max)")
        or params.get("Voltage - Zener (Nom) (Vz)")
        or params.get("Voltage - Rated")
    )
    # Zeners and TVS diodes have no rectified current rating; leave it unknown.
    forward_i = _parse_current_a(
        params.get("Current - Average Rectified (Io)")
        or params.get("Current - Average Rectified (Io) (per Diode)")
    )
    forward_v = _parse_voltage(params.get("Voltage - Forward (Vf) (Max) @ If"))
    is_schottky = "schottky" in blob
    is_zener = "zener" in blob
    return PartMatch(
        mpn=str(product.get("ManufacturerProductNumber") or ""),
        manufacturer=_manufacturer(product),
        value=reverse_v or 0.0,
        kind=PartKind.DIODE,
        voltage=reverse_v,
        package=pkg,
        stock=_stock(product),
        price=_unit_price(product),
        source="digikey",
        datasheet_url=_datasheet_url(product),
        distributor_pn=_digikey_pn(product),
        current_a=forward_i,
        forward_voltage=forward_v,
        is_schottky=is_schottky,
        is_zener=is_zener,
        description=desc,
        raw=product,
    )


def product_to_led(product: dict[str, Any]) -> PartMatch | None:
    params = _param_map(product)
    desc = _description(product)
    blob = (desc + " " + " ".join(params.values())).lower()
    if "led" not in blob and "light emitting" not in blob:
        return None
    pkg = normalize_package_code(params.get("Package / Case") or params.get("Supplier Device Package"))
    color = params.get("Color") or params.get("Millicandela Rating")
    color_s = str(color).strip().lower() if color and "mcd" not in str(color).lower() else None
    wavelength = None
    wl_raw = params.get("Wavelength - Peak") or params.get("Wavelength - Dominant")
    if wl_raw:
        import re

        m = re.search(r"(\d+(?:\.\d+)?)", str(wl_raw))
        if m:
            wavelength = float(m.group(1))
    forward_v = _parse_voltage(params.get("Voltage - Forward (Vf) (Typ)"))
    forward_i = _parse_current_a(params.get("Current - Test") or params.get("Current - Max"))
    return PartMatch(
        mpn=str(product.get("ManufacturerProductNumber") or ""),
        manufacturer=_manufacturer(product),
        value=wavelength or 0.0,
        kind=PartKind.LED,
        voltage=forward_v,
        package=pkg,
        stock=_stock(product),
        price=_unit_price(product),
        source="digikey",
        datasheet_url=_datasheet_url(product),
        distributor_pn=_digikey_pn(product),
        current_a=forward_i,
        forward_voltage=forward_v,
        color=color_s,
        wavelength_nm=wavelength,
        description=desc,
        raw=product,
    )


def product_to_inductor(product: dict[str, Any]) -> PartMatch | None:
    params = _param_map(product)
    ind_raw = params.get("Inductance")
    if not ind_raw:
        return None
    try:
        henries = parse_inductance_henries(ind_raw.replace(" ", ""))
    except ValueError:
        return None
    pkg = normalize_package_code(params.get("Package / Case") or params.get("Case Code (Imperial)"))
    desc = _description(product)
    current = None
    for key in (
        "Current Rating (Amps)",
        "Current Rating",
        "Current Rating - DC",
        "Current - Saturation (Isat)",
        "Current - Saturation",
    ):
        current = _parse_current_a(params.get(key))
        if current is not None:
            break
    dcr = None
    dcr_raw = params.get("DC Resistance (DCR)") or params.get("DC Resistance")
    if dcr_raw:
        try:
            dcr = parse_resistance_ohms(
                dcr_raw.replace("Ω", "").replace("Ohms", "").replace("Ohm", "").strip()
            )
        except ValueError:
            dcr = None
    return PartMatch(
        mpn=str(product.get("ManufacturerProductNumber") or ""),
        manufacturer=_manufacturer(product),
        value=henries,
        kind=PartKind.INDUCTOR,
        package=pkg,
        stock=_stock(product),
        price=_unit_price(product),
        source="digikey",
        datasheet_url=_datasheet_url(product),
        distributor_pn=_digikey_pn(product),
        tolerance_percent=_parse_tolerance_percent(params.get("Tolerance")),
        current_a=current,
        dcr_ohms=dcr,
        description=desc,
        raw=product,
    )


def product_to_resistor(product: dict[str, Any]) -> PartMatch | None:
    params = _param_map(product)
    res_raw = params.get("Resistance")
    if not res_raw:
        return None
    try:
        ohms = parse_resistance_ohms(
            res_raw.replace("Ω", "").replace("Ohms", "").replace(" ", "")
        )
    except ValueError:
        return None
    pkg = normalize_package_code(params.get("Package / Case") or params.get("Case Code (Imperial)"))
    desc = _description(product)
    composition = (params.get("Composition") or "").lower()
    return PartMatch(
        mpn=str(product.get("ManufacturerProductNumber") or ""),
        manufacturer=_manufacturer(product),
        value=ohms,
        kind=PartKind.RESISTOR,
        voltage=_parse_voltage(params.get("Voltage Rating") or params.get("Voltage - Rated")),
        dielectric=params.get("Temperature Coefficient"),
        package=pkg,
        stock=_stock(product),
        price=_unit_price(product),
        source="digikey",
        datasheet_url=_datasheet_url(product),
        distributor_pn=_digikey_pn(product),
        power_w=_parse_power_w(params.get("Power (Watts)")),
        tolerance_percent=_parse_tolerance_percent(params.get("Tolerance")),
        tcr_ppm=_parse_tcr_ppm(params.get("Temperature Coefficient")),
        is_thin_film="thin film" in composition or "thin film" in desc.lower(),
        description=desc,
        raw=product,
    )


class DigiKeyClient:
    """Keyword search via DigiKey Product Search API v4.

    Skipped entirely when client id/secret are missing.
    """

    TOKEN_URL = "https://api.digikey.com/v1/oauth2/token"
    SEARCH_URL = "https://api.digikey.com/products/v4/search/keyword"

    def __init__(
        self,
        client_id: str | None,
        client_secret: str | None,
        *,
        sandbox: bool = False,
        cache: ResponseCache | None = None,
        session: requests.Session | None = None,
        token_provider: TokenProvider | None = None,
        poster: JsonPoster | None = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.sandbox = sandbox
        self.cache = cache
        self.session = session or requests.Session()
        self._token_provider = token_provider
        self._poster = poster
        self._token: str | None = None
        self._token_expiry = 0.0
        if sandbox:
            self.SEARCH_URL = "https://sandbox-api.digikey.com/products/v4/search/keyword"
            self.TOKEN_URL = "https://sandbox-api.digikey.com/v1/oauth2/token"

    @property
    def enabled(self) -> bool:
        return bool(self.client_id and self.client_secret) or self._poster is not None

    def _get_token(self) -> str:
        if self._token_provider:
            return self._token_provider()
        if self._token and time.time() < self._token_expiry - 60:
            return self._token
        resp = self.session.post(
            self.TOKEN_URL,
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials",
            },
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        self._token = data["access_token"]
        self._token_expiry = time.time() + float(data.get("expires_in", 600))
        return self._token

    def _search(self, keywords: str, limit: int = 50) -> list[dict[str, Any]]:
        cache_key = f"digikey:{keywords}:{limit}"
        if self.cache is not None:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached
        body = {
            "Keywords": keywords,
            "Limit": limit,
            "Offset": 0,
        }
        if self._poster is not None:
            headers = {
                "Authorization": "Bearer test-token",
                "X-DIGIKEY-Client-Id": self.client_id or "",
                "Content-Type": "application/json",
            }
            data = self._poster(self.SEARCH_URL, body, headers)
        else:
            headers = {
                "Authorization": f"Bearer {self._get_token()}",
                "X-DIGIKEY-Client-Id": self.client_id or "",
                "Content-Type": "application/json",
            }
            resp = self.session.post(self.SEARCH_URL, json=body, headers=headers, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        products = data.get("Products") or []
        if self.cache is not None:
            self.cache.set(cache_key, products)
        return products

    def search_capacitors(self, query: CapacitorQuery) -> list[PartMatch]:
        if not self.enabled:
            return []
        from partsfinder.values import format_capacitance

        kw = f"{format_capacitance(query.capacitance_farads)} capacitor {query.package_min}"
        if query.rf_high_q:
            kw += " C0G NP0"
        parts: list[PartMatch] = []
        for product in self._search(kw):
            m = product_to_capacitor(product)
            if m is not None:
                parts.append(m)
        return parts

    def search_resistors(self, query: ResistorQuery) -> list[PartMatch]:
        if not self.enabled:
            return []
        from partsfinder.values import format_resistance

        kw = f"{format_resistance(query.resistance_ohms)} resistor {query.package_min}"
        if query.thin_film:
            kw += " thin film"
        parts: list[PartMatch] = []
        for product in self._search(kw):
            m = product_to_resistor(product)
            if m is not None:
                parts.append(m)
        return parts

    def search_inductors(self, query: InductorQuery) -> list[PartMatch]:
        if not self.enabled:
            return []
        from partsfinder.values import format_inductance

        kw = f"{format_inductance(query.inductance_henries)} inductor {query.package_min}"
        parts: list[PartMatch] = []
        for product in self._search(kw):
            m = product_to_inductor(product)
            if m is not None:
                parts.append(m)
        return parts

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
        parts: list[PartMatch] = []
        for product in self._search(kw):
            m = product_to_diode(product)
            if m is not None:
                parts.append(m)
        return parts

    def search_leds(self, query: LedQuery) -> list[PartMatch]:
        if not self.enabled:
            return []
        bits = ["LED", query.package_min]
        if query.keyword.strip():
            bits.insert(0, query.keyword.strip())
        if query.color.strip():
            bits.append(query.color.strip())
        kw = " ".join(bits)
        parts: list[PartMatch] = []
        for product in self._search(kw):
            m = product_to_led(product)
            if m is not None:
                parts.append(m)
        return parts
