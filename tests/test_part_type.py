from partsfinder.part_type import PartKind, detect_part_kind


def test_detect_from_lib_id():
    assert detect_part_kind(lib_id="Device:C") == PartKind.CAPACITOR
    assert detect_part_kind(lib_id="Device:C_Small") == PartKind.CAPACITOR
    assert detect_part_kind(lib_id="Device:R") == PartKind.RESISTOR
    assert detect_part_kind(lib_id="Device:R_Small") == PartKind.RESISTOR


def test_detect_from_reference():
    assert detect_part_kind(reference="C12") == PartKind.CAPACITOR
    assert detect_part_kind(reference="R3") == PartKind.RESISTOR
    assert detect_part_kind(reference="U1") == PartKind.UNKNOWN
