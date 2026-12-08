from pathlib import Path

from partsfinder.clipboard import parse_clipboard_symbols, select_passive_symbol
from partsfinder.part_type import PartKind

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_single_capacitor_clipboard():
    text = (FIXTURES / "clipboard_c7_33pf.sexpr").read_text(encoding="utf-8")
    symbols = parse_clipboard_symbols(text)
    assert len(symbols) == 1
    s = symbols[0]
    assert s.reference == "C7"
    assert s.value == "33pF"
    assert s.lib_id == "Device:C"
    assert s.uuid == "8dcac252-27dc-46ce-b90a-9ebb8e21d658"
    assert s.kind == PartKind.CAPACITOR
    chosen, err = select_passive_symbol(symbols)
    assert err is None
    assert chosen is not None
    assert chosen.reference == "C7"


def test_parse_resistor_and_adc_selects_resistor():
    text = (FIXTURES / "clipboard_r_adc.sexpr").read_text(encoding="utf-8")
    symbols = parse_clipboard_symbols(text)
    assert len(symbols) == 2
    chosen, err = select_passive_symbol(symbols)
    assert err is None
    assert chosen is not None
    assert chosen.reference == "R10"
    assert chosen.kind == PartKind.RESISTOR
    assert chosen.uuid == "255ab10f-d015-478d-b8e7-39a459099b4e"


def test_multiple_passives_rejected():
    text = (FIXTURES / "clipboard_latest.sexpr").read_text(encoding="utf-8")
    symbols = parse_clipboard_symbols(text)
    passives = [s for s in symbols if s.kind in (PartKind.CAPACITOR, PartKind.RESISTOR)]
    assert len(passives) >= 2
    chosen, err = select_passive_symbol(symbols)
    assert chosen is None
    assert err is not None
    assert "Multiple passives" in err
