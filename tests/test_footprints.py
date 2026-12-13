from partsfinder.footprints import find_smd_footprint
from partsfinder.fp_lib_table import (
    expand_uri,
    is_configured_footprint,
    list_configured_footprints,
    load_configured_libraries,
    parse_fp_lib_table,
)
from partsfinder.part_type import PartKind
from pathlib import Path


def test_standard_capacitor_0402_via_fp_lib_table():
    m = find_smd_footprint(PartKind.CAPACITOR, "0402")
    assert m.lib_id == "Capacitor_SMD:C_0402_1005Metric"
    assert is_configured_footprint(m.lib_id)


def test_standard_resistor_0603_via_fp_lib_table():
    m = find_smd_footprint(PartKind.RESISTOR, "0603")
    assert m.lib_id == "Resistor_SMD:R_0603_1608Metric"


def test_standard_inductor_0805_via_fp_lib_table():
    m = find_smd_footprint(PartKind.INDUCTOR, "0805")
    assert m.lib_id == "Inductor_SMD:L_0805_2012Metric"


def test_standard_diode_sma_via_fp_lib_table():
    m = find_smd_footprint(PartKind.DIODE, "SMA")
    assert m.lib_id == "Diode_SMD:D_SMA"


def test_standard_diode_sod123_via_fp_lib_table():
    m = find_smd_footprint(PartKind.DIODE, "SOD-123")
    assert m.lib_id == "Diode_SMD:D_SOD-123"


def test_standard_led_0603_via_fp_lib_table():
    m = find_smd_footprint(PartKind.LED, "0603")
    assert m.lib_id == "LED_SMD:LED_0603_1608Metric"


def test_1111_not_invented():
    m = find_smd_footprint(PartKind.CAPACITOR, "1111")
    assert m.lib_id is None


def test_expand_kicad10_footprint_dir():
    path = expand_uri("${KICAD10_FOOTPRINT_DIR}/Capacitor_SMD.pretty")
    assert path.name == "Capacitor_SMD.pretty"
    assert path.is_dir()


def test_nested_table_loads_capacitor_smd():
    libs = load_configured_libraries()
    names = {lib.name for lib in libs}
    assert "Capacitor_SMD" in names
    assert "Resistor_SMD" in names


def test_list_configured_includes_0402():
    items = list_configured_footprints(filter_text="C_0402_1005Metric", limit=50)
    assert "Capacitor_SMD:C_0402_1005Metric" in items


def test_unconfigured_nickname_rejected(tmp_path: Path):
    # A random path is not accepted as a lib id.
    assert not is_configured_footprint("NotARealLib:SomeFootprint")
