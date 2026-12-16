import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from partsfinder.models import CapacitorQuery, ResistorQuery
from partsfinder.ranking import filter_capacitors, filter_resistors, rank_parts
from partsfinder.search import PartSearch
from partsfinder.sources.digikey import DigiKeyClient
from partsfinder.sources.jlcsearch import JlcSearchClient, capacitor_from_row
from partsfinder.sources.mouser import MouserClient

FIXTURES = Path(__file__).parent / "fixtures"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_jlc_capacitor_search_and_rf_filter():
    fixture = _fixture("jlc_caps_10p_0402.json")

    def getter(url: str) -> dict:
        qs = parse_qs(urlparse(url).query)
        assert qs["capacitance"][0] in {"1e-11", "1e-11"}
        assert qs["package"][0] in {"0402", "0603", "0805"}
        if qs["package"][0] == "0402":
            return fixture
        return {"capacitors": []}

    client = JlcSearchClient(getter=getter)
    query = CapacitorQuery(
        capacitance_farads=1e-11,
        min_voltage=50,
        package_min="0402",
        ceramic_only=True,
        rf_high_q=True,
        hide_out_of_stock=False,
    )
    parts = client.search_capacitors(query)
    filtered = filter_capacitors(parts, query)
    assert filtered
    assert all(p.voltage and p.voltage >= 50 for p in filtered)
    assert all(p.is_ceramic for p in filtered)
    dielectrics = " ".join((p.dielectric or "").upper() for p in filtered)
    assert "C0G" in dielectrics or "NP0" in dielectrics


def test_jlc_capacitor_ranking_prefers_closer_package_and_stock():
    rows = _fixture("jlc_caps_10p_0402.json")["capacitors"]
    parts = [capacitor_from_row(r) for r in rows]
    # Inject a fake larger package with better price to ensure package rank wins.
    bigger = capacitor_from_row(rows[0])
    bigger.package = "0603"
    bigger.price = 0.0001
    bigger.stock = 10_000_000
    parts.append(bigger)
    query = CapacitorQuery(
        capacitance_farads=1e-11,
        min_voltage=25,
        package_min="0402",
        hide_out_of_stock=False,
    )
    ranked = rank_parts(filter_capacitors(parts, query), package_min="0402")
    assert ranked
    assert ranked[0].package == "0402"


def test_jlc_resistor_search_filters_power_and_tolerance():
    fixture = _fixture("jlc_resistors_10k_0402.json")

    def getter(url: str) -> dict:
        qs = parse_qs(urlparse(url).query)
        assert float(qs["resistance"][0]) == 10000
        if qs["package"][0] == "0402":
            return fixture
        return {"resistors": []}

    client = JlcSearchClient(getter=getter)
    query = ResistorQuery(
        resistance_ohms=10000,
        min_power_w=0.0625,
        package_min="0402",
        max_tolerance_percent=1.0,
    )
    parts = client.search_resistors(query)
    filtered = filter_resistors(parts, query)
    assert filtered
    assert all(p.power_w is not None and p.power_w >= 0.0625 for p in filtered)
    assert all(
        p.tolerance_percent is None or p.tolerance_percent <= 1.0 + 1e-9 for p in filtered
    )


def test_digikey_fixture_maps_and_filters():
    payload = _fixture("digikey_cap_search.json")

    def poster(url, body, headers):
        return payload

    dk = DigiKeyClient("id", "secret", poster=poster)
    query = CapacitorQuery(
        capacitance_farads=1e-11,
        min_voltage=50,
        package_min="0402",
        ceramic_only=True,
        rf_high_q=True,
    )
    parts = dk.search_capacitors(query)
    assert all(p.is_ceramic for p in parts)
    grm = next(p for p in parts if p.mpn == "GRM1555C1H100JA01D")
    assert grm.manufacturer == "Murata Electronics"
    assert grm.description == "CAP CER 10PF 50V C0G/NP0 0402"
    assert grm.distributor_pn == "490-3261-1-ND"
    assert grm.datasheet_url == "https://www.digikey.com/example/grm.pdf"
    assert grm.voltage == 50
    assert grm.dielectric == "C0G, NP0"
    assert grm.package == "0402"
    filtered = filter_capacitors(parts, query)
    ranked = rank_parts(filtered, package_min="0402", rf_high_q=True)
    assert ranked
    assert ranked[0].is_rf_high_q
    assert ranked[0].mpn.startswith("ATC")
    assert ranked[0].datasheet_url == "https://www.digikey.com/example/atc"


def test_mouser_fixture_maps_resistors():
    payload = _fixture("mouser_res_search.json")

    def poster(url, body):
        return payload

    mouser = MouserClient("key", poster=poster, min_interval_s=0)
    query = ResistorQuery(
        resistance_ohms=10000,
        min_power_w=0.06,
        package_min="0402",
        max_tolerance_percent=1.0,
        thin_film=True,
    )
    parts = mouser.search_resistors(query)
    filtered = filter_resistors(parts, query)
    assert filtered
    assert all(p.is_thin_film for p in filtered)
    assert all(p.package == "0402" for p in filtered)


def test_aggregate_skips_disabled_optional_sources():
    fixture = _fixture("jlc_caps_10p_0402.json")

    def getter(url: str) -> dict:
        qs = parse_qs(urlparse(url).query)
        return fixture if qs["package"][0] == "0402" else {"capacitors": []}

    search = PartSearch(
        jlc=JlcSearchClient(getter=getter),
        digikey=DigiKeyClient(None, None),
        mouser=MouserClient(None),
    )
    results = search.search_capacitors(
        CapacitorQuery(
            capacitance_farads=1e-11,
            min_voltage=25,
            package_min="0402",
            hide_out_of_stock=False,
        )
    )
    assert results
    assert all(r.source == "jlcsearch" for r in results)
