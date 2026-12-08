from partsfinder.models import CapacitorQuery, PartMatch
from partsfinder.part_type import PartKind
from partsfinder.ranking import (
    RF_SERIES_PREFIXES,
    _looks_rf,
    filter_capacitors,
    is_johanson_s_mpn,
    is_walsin_rf_mpn,
    mark_rf_flags,
    rank_parts,
)


def _cap(**kwargs) -> PartMatch:
    base = dict(
        mpn="X",
        manufacturer="",
        value=33e-12,
        kind=PartKind.CAPACITOR,
        package="0402",
        voltage=50,
        dielectric="C0G",
        is_ceramic=True,
        stock=0,
        price=0.01,
        source="test",
    )
    base.update(kwargs)
    return PartMatch(**base)


def test_walsin_rf15n_is_high_q_series_not_random_rf():
    # Datasheet: Walsin Microwave Series (RF), Ultra High Q & Low ESR.
    assert is_walsin_rf_mpn("RF15N330J500CT")
    assert _looks_rf("RF15N330J500CT")
    # Must not treat arbitrary "RF…" tokens as the Walsin series.
    assert not is_walsin_rf_mpn("RFONLY")
    assert not is_walsin_rf_mpn("RFA330")
    assert not is_walsin_rf_mpn("XRF15N330J500CT")
    # Substring "rf" inside unrelated words is not enough by itself.
    assert not _looks_rf("surface mount prefabricated")


def test_johanson_s_series_voltage_codes():
    # Datasheet: WVDC + R## case + S (ultra high-Q NP0). Covers every voltage code.
    assert is_johanson_s_mpn("500R07S1R4AV4T")  # 50 V, 0402
    assert is_johanson_s_mpn("251R14S0R7BV4T")  # 250 V, 0603
    assert is_johanson_s_mpn("201R14S100JV4T")  # 200 V, 0603
    assert _looks_rf("500R07S")
    assert _looks_rf("251R14S")
    assert _looks_rf("201R14S")
    # Not the old fixed "251R" prefix alone — needs case + S dielectric.
    assert not is_johanson_s_mpn("251R")
    assert not is_johanson_s_mpn("251RXX")
    assert not is_johanson_s_mpn("GRM1555C1H330FA01D")


def test_known_series_prefixes_match():
    assert _looks_rf("GJM1555C1H330GB01D")
    assert _looks_rf("GQM1875C2E100JB12D")
    assert _looks_rf("CBR04C330F2GAC")
    assert _looks_rf("550L104KAT2A")  # ATC ultra-broadband
    assert _looks_rf("600S0R2BT250XT")
    assert _looks_rf("600L100JT200T")
    assert _looks_rf("600F100JT250XT")
    assert not _looks_rf("GRM1555C1H330FA01D")
    assert "GJM" in RF_SERIES_PREFIXES
    assert "CBR" in RF_SERIES_PREFIXES
    assert "251R" not in RF_SERIES_PREFIXES
    assert RF_SERIES_PREFIXES["550L"].startswith("ATC")
    assert "600S" in RF_SERIES_PREFIXES
    assert "600L" in RF_SERIES_PREFIXES
    assert "600F" in RF_SERIES_PREFIXES


def test_in_stock_ranks_before_rf_and_before_oos():
    oos_rf = _cap(mpn="RF15N330J500CT", stock=0, price=0.02, is_rf_high_q=True)
    in_stock_plain = _cap(mpn="HGC0402G0330J500NTEJ", stock=90, price=0.0014, is_rf_high_q=False)
    in_stock_rf = _cap(mpn="GJM1555C1H330GB01D", stock=10, price=0.05, is_rf_high_q=True)
    mark_rf_flags([oos_rf, in_stock_plain, in_stock_rf])
    ranked = rank_parts(
        [oos_rf, in_stock_plain, in_stock_rf],
        package_min="0402",
        rf_high_q=True,
    )
    assert [p.mpn for p in ranked] == [
        "GJM1555C1H330GB01D",  # in stock + RF
        "HGC0402G0330J500NTEJ",  # in stock, not RF
        "RF15N330J500CT",  # RF but out of stock — after all in-stock
    ]


def test_hide_out_of_stock_default_filters():
    parts = [
        _cap(mpn="IN", stock=5),
        _cap(mpn="OUT", stock=0),
    ]
    q = CapacitorQuery(
        capacitance_farads=33e-12,
        min_voltage=50,
        package_min="0402",
        hide_out_of_stock=True,
    )
    filtered = filter_capacitors(parts, q)
    assert [p.mpn for p in filtered] == ["IN"]

    q2 = CapacitorQuery(
        capacitance_farads=33e-12,
        min_voltage=50,
        package_min="0402",
        hide_out_of_stock=False,
    )
    filtered2 = filter_capacitors(parts, q2)
    assert {p.mpn for p in filtered2} == {"IN", "OUT"}
