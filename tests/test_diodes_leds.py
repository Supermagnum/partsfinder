import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from partsfinder.models import DiodeQuery, LedQuery
from partsfinder.packages import diode_search_packages, normalize_diode_package
from partsfinder.part_type import PartKind
from partsfinder.ranking import filter_diodes, filter_leds, rank_parts
from partsfinder.search import PartSearch
from partsfinder.sources.digikey import DigiKeyClient, _parse_voltage
from partsfinder.sources.jlcsearch import JlcSearchClient, diode_from_row, led_from_row
from partsfinder.sources.mouser import MouserClient

FIXTURES = Path(__file__).parent / "fixtures"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_normalize_diode_package_cases():
    assert normalize_diode_package("SMA(DO-214AC)") == "SMA"
    assert normalize_diode_package("sod-123") == "SOD-123"
    assert normalize_diode_package("0603") == "0603"
    assert normalize_diode_package("DO-214AC, SMA") == "SMA"
    assert normalize_diode_package("DO-214AA, SMB") == "SMB"
    assert normalize_diode_package("DO-214AA (SMBJ)") == "SMB"
    assert normalize_diode_package("DO-214AB, SMC") == "SMC"
    assert normalize_diode_package("SC-76, SOD-323") == "SOD-323"
    assert normalize_diode_package("SC-79, SOD-523") == "SOD-523"
    assert normalize_diode_package("SOD-123F") == "SOD-123F"
    assert normalize_diode_package("0402 (1006 Metric)") == "0402"
    assert normalize_diode_package("TO-236-3, SC-59, SOT-23-3") is None
    assert diode_search_packages("SMA") == ["SMA"]
    assert "0603" in diode_search_packages("0603")


def test_diode_from_row_parses_sma_description():
    row = _fixture("jlc_diodes_sma.json")["diodes"][0]
    part = diode_from_row(row)
    assert part.kind == PartKind.DIODE
    assert part.package == "SMA"
    assert part.voltage == pytest.approx(1000)
    assert part.current_a == pytest.approx(1.0)
    assert part.forward_voltage == pytest.approx(1.65)
    assert part.distributor_pn == f"C{row['lcsc']}"


def test_jlc_diode_search_and_voltage_filter():
    fixture = _fixture("jlc_diodes_sma.json")

    def getter(url: str) -> dict:
        qs = parse_qs(urlparse(url).query)
        assert qs["package"][0] == "SMA"
        return fixture

    client = JlcSearchClient(getter=getter)
    query = DiodeQuery(
        package="SMA",
        min_reverse_voltage=600,
        min_forward_current=1.0,
        hide_out_of_stock=False,
    )
    parts = client.search_diodes(query)
    filtered = filter_diodes(parts, query)
    assert filtered
    assert all(p.voltage is not None and p.voltage >= 600 for p in filtered)
    assert all(p.current_a is not None and p.current_a >= 1.0 for p in filtered)


def test_digikey_v4_diode_search_maps_fields():
    payload = _fixture("digikey_v4_diode_search.json")

    def poster(url, body, headers):
        return payload

    dk = DigiKeyClient("id", "secret", poster=poster)
    parts = {p.mpn: p for p in dk.search_diodes(DiodeQuery(package="SMA"))}
    ss14 = parts["SS14"]
    assert ss14.package == "SMA"
    assert ss14.voltage == pytest.approx(40)
    assert ss14.current_a == pytest.approx(1.0)
    assert ss14.forward_voltage == pytest.approx(0.5)
    assert ss14.is_schottky
    assert ss14.distributor_pn == "SS14CT-ND"
    zener = parts["BZX384-C5V1,115"]
    assert zener.package == "SOD-323"
    assert zener.voltage == pytest.approx(5.1)
    assert zener.is_zener
    # Reverse leakage is not a forward current rating.
    assert zener.current_a is None
    assert zener.forward_voltage == pytest.approx(1.1)
    assert zener.stock is None
    smc = parts["MBRS340T3G"]
    assert smc.package == "SMC"
    assert smc.current_a == pytest.approx(3.0)

    query = DiodeQuery(
        package="SMA", min_forward_current=1.0, schottky_only=True, hide_out_of_stock=False
    )
    assert [p.mpn for p in filter_diodes(list(parts.values()), query)] == ["SS14"]


def test_digikey_parse_voltage_units():
    assert _parse_voltage("500 mV @ 1 A") == pytest.approx(0.5)
    assert _parse_voltage("1.25 V @ 150 mA") == pytest.approx(1.25)
    assert _parse_voltage("40 V") == pytest.approx(40)
    assert _parse_voltage("50V") == pytest.approx(50)
    assert _parse_voltage("1kV") == pytest.approx(1000)
    assert _parse_voltage("-") is None


def test_diode_keyword_filter():
    rows = _fixture("jlc_diodes_sma.json")["diodes"]
    parts = [diode_from_row(r) for r in rows]
    query = DiodeQuery(package="SMA", keyword="1N4007", hide_out_of_stock=False)
    filtered = filter_diodes(parts, query)
    assert filtered
    assert all("1n4007" in p.mpn.lower() for p in filtered)


def test_led_from_row_parses_color_and_wavelength():
    row = next(
        r
        for r in _fixture("jlc_leds_0603.json")["leds"]
        if r.get("color") == "blue"
    )
    part = led_from_row(row)
    assert part.kind == PartKind.LED
    assert part.package == "0603"
    assert part.color == "blue"
    assert part.wavelength_nm == pytest.approx(465)


def test_jlc_led_search_color_filter():
    fixture = _fixture("jlc_leds_0603.json")

    def getter(url: str) -> dict:
        qs = parse_qs(urlparse(url).query)
        assert qs["package"][0] in {"0603", "0805", "1206"}
        if qs["package"][0] != "0603":
            return {"leds": []}
        return fixture

    client = JlcSearchClient(getter=getter)
    query = LedQuery(package_min="0603", color="red", hide_out_of_stock=False)
    parts = client.search_leds(query)
    filtered = filter_leds(parts, query)
    assert filtered
    assert all(p.color and "red" in p.color.split("-") for p in filtered)


def test_aggregate_diode_search_jlc_only():
    fixture = _fixture("jlc_diodes_sma.json")

    def getter(url: str) -> dict:
        return fixture

    search = PartSearch(
        jlc=JlcSearchClient(getter=getter),
        digikey=DigiKeyClient(None, None),
        mouser=MouserClient(None),
    )
    results = search.search_diodes(
        DiodeQuery(package="SMA", hide_out_of_stock=False)
    )
    assert results
    assert all(r.source == "jlcsearch" for r in results)
    ranked = rank_parts(results, package_min="SMA")
    assert ranked[0].stock is None or ranked[0].stock >= 0
