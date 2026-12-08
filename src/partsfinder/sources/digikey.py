"""DigiKey Product Information API v4 (optional)."""

from __future__ import annotations

import time
from typing import Any, Callable

import requests

from partsfinder.cache import ResponseCache
from partsfinder.models import CapacitorQuery, PartMatch, ResistorQuery
from partsfinder.packages import normalize_package_code
from partsfinder.part_type import PartKind
from partsfinder.values import parse_capacitance_farads, parse_resistance_ohms

TokenProvider = Callable[[], str]
JsonPoster = Callable[[str, dict[str, Any], dict[str, str]], dict[str, Any]]


def _param_map(product: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in product.get("Parameters") or product.get("parameters") or []:
        name = p.get("Parameter") or p.get("parameter") or p.get("Name") or ""
        value = p.get("Value") or p.get("value") or ""
        if name:
            out[str(name)] = str(value)
    return out


def _parse_voltage(text: str | None) -> float | None:
    if not text:
        return None
    import re

    m = re.search(r"(\d+(?:\.\d+)?)\s*V", text, re.I)
    return float(m.group(1)) if m else None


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
    desc = str(product.get("ProductDescription") or product.get("Description") or "")
    apps = params.get("Applications") or ""
    dielectric = params.get("Temperature Coefficient") or params.get("Dielectric Material")
    mpn = str(product.get("ManufacturerProductNumber") or product.get("ManufacturerPartNumber") or "")
    mfr = ""
    man = product.get("Manufacturer")
    if isinstance(man, dict):
        mfr = str(man.get("Name") or man.get("name") or "")
    elif isinstance(man, str):
        mfr = man
    stock = product.get("QuantityAvailable")
    if stock is None:
        stock = product.get("quantityAvailable")
    unit_price = None
    pricing = product.get("UnitPrice") or product.get("unitPrice")
    if pricing is not None:
        try:
            unit_price = float(pricing)
        except (TypeError, ValueError):
            unit_price = None
    dkpn = str(product.get("DigiKeyPartNumber") or product.get("digiKeyPartNumber") or "") or None
    datasheet = None
    for d in product.get("DatasheetUrl", []) if isinstance(product.get("DatasheetUrl"), list) else []:
        datasheet = d
        break
    if not datasheet:
        datasheet = product.get("DatasheetUrl") if isinstance(product.get("DatasheetUrl"), str) else None
        datasheet = datasheet or product.get("ProductUrl")
    is_ceramic = "ceramic" in desc.lower() or "ceramic" in (params.get("Capacitor Type") or "").lower()
    is_rf = any(k in (apps + " " + desc).lower() for k in ("rf", "high q", "high-q", "microwave"))
    return PartMatch(
        mpn=mpn,
        manufacturer=mfr,
        value=cap,
        kind=PartKind.CAPACITOR,
        voltage=_parse_voltage(params.get("Voltage - Rated")),
        dielectric=dielectric,
        package=pkg,
        stock=int(stock) if stock is not None else None,
        price=unit_price,
        source="digikey",
        datasheet_url=str(datasheet) if datasheet else None,
        distributor_pn=dkpn,
        is_rf_high_q=is_rf,
        is_ceramic=is_ceramic,
        description=desc,
        raw=product,
    )


def product_to_resistor(product: dict[str, Any]) -> PartMatch | None:
    params = _param_map(product)
    res_raw = params.get("Resistance")
    if not res_raw:
        return None
    try:
        ohms = parse_resistance_ohms(res_raw.replace("Ω", "").replace("Ohms", "").strip())
    except ValueError:
        return None
    pkg = normalize_package_code(params.get("Package / Case") or params.get("Case Code (Imperial)"))
    desc = str(product.get("ProductDescription") or product.get("Description") or "")
    mpn = str(product.get("ManufacturerProductNumber") or product.get("ManufacturerPartNumber") or "")
    mfr = ""
    man = product.get("Manufacturer")
    if isinstance(man, dict):
        mfr = str(man.get("Name") or "")
    elif isinstance(man, str):
        mfr = man
    stock = product.get("QuantityAvailable")
    unit_price = None
    pricing = product.get("UnitPrice")
    if pricing is not None:
        try:
            unit_price = float(pricing)
        except (TypeError, ValueError):
            unit_price = None
    dkpn = str(product.get("DigiKeyPartNumber") or "") or None
    composition = (params.get("Composition") or "").lower()
    return PartMatch(
        mpn=mpn,
        manufacturer=mfr,
        value=ohms,
        kind=PartKind.RESISTOR,
        voltage=_parse_voltage(params.get("Voltage Rating") or params.get("Voltage - Rated")),
        dielectric=params.get("Temperature Coefficient"),
        package=pkg,
        stock=int(stock) if stock is not None else None,
        price=unit_price,
        source="digikey",
        datasheet_url=product.get("ProductUrl"),
        distributor_pn=dkpn,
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
        products = data.get("Products") or data.get("products") or []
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
