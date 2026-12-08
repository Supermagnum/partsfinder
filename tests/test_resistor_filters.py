from partsfinder.models import PartMatch, ResistorQuery
from partsfinder.part_type import PartKind
from partsfinder.ranking import filter_resistors
from partsfinder.sources.jlcsearch import resistor_from_row


def _part(**kwargs) -> PartMatch:
    base = dict(
        mpn="X",
        manufacturer="",
        value=10000.0,
        kind=PartKind.RESISTOR,
        package="0402",
        power_w=0.1,
        tolerance_percent=1.0,
        voltage=50.0,
        tcr_ppm=100.0,
        stock=100,
        source="test",
    )
    base.update(kwargs)
    return PartMatch(**base)


def test_min_voltage_rejects_unknown():
    q = ResistorQuery(resistance_ohms=10000, min_power_w=0.05, package_min="0402", min_voltage=25)
    parts = [_part(voltage=None), _part(voltage=50, mpn="OK")]
    out = filter_resistors(parts, q)
    assert [p.mpn for p in out] == ["OK"]


def test_max_tcr_rejects_unknown_and_too_high():
    q = ResistorQuery(resistance_ohms=10000, min_power_w=0.05, package_min="0402", max_tcr_ppm=50)
    parts = [
        _part(tcr_ppm=None, mpn="unk"),
        _part(tcr_ppm=100, mpn="hi"),
        _part(tcr_ppm=25, mpn="ok"),
    ]
    out = filter_resistors(parts, q)
    assert [p.mpn for p in out] == ["ok"]


def test_jlc_row_parses_tcr_and_voltage_from_attributes():
    row = {
        "lcsc": 1,
        "mfr": "0402WAF1002T5E",
        "description": "100mW Thick Film ±100ppm/℃ ±1% 10kΩ 0402",
        "stock": 10,
        "price1": 0.01,
        "resistance": 10000,
        "tolerance_fraction": 0.01,
        "power_watts": 100,
        "package": "0402",
        "max_overload_voltage": None,
        "attributes": (
            '{"Power(Watts)":"100mW","Resistance":"10kΩ","Temperature Coefficient":"±100ppm/℃",'
            '"Tolerance":"±1%","Overload Voltage (Max)":"75V"}'
        ),
    }
    part = resistor_from_row(row)
    assert part.tcr_ppm == 100
    assert part.voltage == 75
    assert part.power_w == 0.1
