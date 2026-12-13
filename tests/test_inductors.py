import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from partsfinder.models import InductorQuery, PartMatch
from partsfinder.part_type import PartKind
from partsfinder.ranking import filter_inductors, rank_parts
from partsfinder.search import PartSearch
from partsfinder.sources.digikey import DigiKeyClient
from partsfinder.sources.jlcsearch import JlcSearchClient, inductor_from_row
from partsfinder.sources.mouser import MouserClient

FIXTURES = Path(__file__).parent / "fixtures"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_inductor_from_row_parses_description():
    row = _fixture("jlc_inductors_10uh_0805.json")["components"][0]
    part = inductor_from_row(row)
    assert part is not None
    assert part.kind == PartKind.INDUCTOR
    assert part.value == pytest.approx(1e-5)
    assert part.package == "0805"
    assert part.current_a == pytest.approx(0.015)
    assert part.dcr_ohms == pytest.approx(1.15)
    assert part.tolerance_percent == pytest.approx(10.0)
    assert part.distributor_pn == "C479906"


def test_jlc_inductor_search_via_api_search_fallback():
    fixture = _fixture("jlc_inductors_10uh_0805.json")

    def getter(url: str) -> dict:
        if "/inductors/list.json" in url:
            raise RuntimeError("404")
        qs = parse_qs(urlparse(url).query)
        assert "q" in qs
        assert qs["package"][0] in {"0805", "1206", "1210", "1812", "2220"}
        if qs["package"][0] == "0805":
            return fixture
        return {"components": []}

    client = JlcSearchClient(getter=getter)
    query = InductorQuery(
        inductance_henries=1e-5,
        package_min="0805",
        min_current_a=0.05,
        max_tolerance_percent=20.0,
        hide_out_of_stock=False,
    )
    parts = client.search_inductors(query)
    filtered = filter_inductors(parts, query)
    assert filtered
    assert all(p.value == pytest.approx(1e-5) for p in filtered)
    assert all(p.package == "0805" for p in filtered)
    assert all(p.current_a is not None and p.current_a >= 0.05 for p in filtered)


def test_inductor_filter_rejects_high_dcr():
    base = inductor_from_row(_fixture("jlc_inductors_10uh_0805.json")["components"][2])
    assert base is not None
    query = InductorQuery(
        inductance_henries=1e-5,
        package_min="0805",
        max_dcr_ohms=0.2,
        hide_out_of_stock=False,
    )
    # Fixture row has 300mΩ DCR — should fail a 0.2Ω max.
    assert filter_inductors([base], query) == []
    query_ok = InductorQuery(
        inductance_henries=1e-5,
        package_min="0805",
        max_dcr_ohms=0.5,
        hide_out_of_stock=False,
    )
    assert filter_inductors([base], query_ok)


def test_inductor_ranking_prefers_closer_package():
    rows = _fixture("jlc_inductors_10uh_0805.json")["components"]
    parts = [p for r in rows if (p := inductor_from_row(r)) is not None]
    bigger = inductor_from_row(rows[2])
    assert bigger is not None
    bigger.package = "1206"
    bigger.price = 0.0001
    bigger.stock = 10_000_000
    parts.append(bigger)
    query = InductorQuery(
        inductance_henries=1e-5,
        package_min="0805",
        hide_out_of_stock=False,
    )
    ranked = rank_parts(filter_inductors(parts, query), package_min="0805")
    assert ranked
    assert ranked[0].package == "0805"


def test_aggregate_inductor_search_jlc_only():
    fixture = _fixture("jlc_inductors_10uh_0805.json")

    def getter(url: str) -> dict:
        if "/inductors/list.json" in url:
            raise RuntimeError("404")
        qs = parse_qs(urlparse(url).query)
        return fixture if qs.get("package", [""])[0] == "0805" else {"components": []}

    search = PartSearch(
        jlc=JlcSearchClient(getter=getter),
        digikey=DigiKeyClient(None, None),
        mouser=MouserClient(None),
    )
    results = search.search_inductors(
        InductorQuery(
            inductance_henries=1e-5,
            package_min="0805",
            hide_out_of_stock=False,
        )
    )
    assert results
    assert all(r.source == "jlcsearch" for r in results)
    assert all(isinstance(r, PartMatch) for r in results)
