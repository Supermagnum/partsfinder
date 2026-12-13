from partsfinder.part_type import PartKind, detect_part_kind


def test_detect_from_lib_id():
    assert detect_part_kind(lib_id="Device:C") == PartKind.CAPACITOR
    assert detect_part_kind(lib_id="Device:C_Small") == PartKind.CAPACITOR
    assert detect_part_kind(lib_id="Device:R") == PartKind.RESISTOR
    assert detect_part_kind(lib_id="Device:R_Small") == PartKind.RESISTOR
    assert detect_part_kind(lib_id="Device:L") == PartKind.INDUCTOR
    assert detect_part_kind(lib_id="Device:L_Small") == PartKind.INDUCTOR
    assert detect_part_kind(lib_id="Device:D") == PartKind.DIODE
    assert detect_part_kind(lib_id="Device:D_Schottky") == PartKind.DIODE
    assert detect_part_kind(lib_id="Device:LED") == PartKind.LED
    assert detect_part_kind(lib_id="Device:LED_Small") == PartKind.LED


def test_detect_from_reference():
    assert detect_part_kind(reference="C12") == PartKind.CAPACITOR
    assert detect_part_kind(reference="R3") == PartKind.RESISTOR
    assert detect_part_kind(reference="L4") == PartKind.INDUCTOR
    assert detect_part_kind(reference="D7") == PartKind.DIODE
    assert detect_part_kind(reference="LED2") == PartKind.LED
    assert detect_part_kind(reference="U1") == PartKind.UNKNOWN
