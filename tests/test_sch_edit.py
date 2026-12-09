from pathlib import Path

import pytest

from partsfinder.clipboard import parse_clipboard_symbols
from partsfinder.models import PartMatch
from partsfinder.part_type import PartKind
from partsfinder.sch_edit import (
    SchEditError,
    apply_property_updates,
    find_symbol_span,
    snapshot_file,
    write_symbol_fields,
)
from partsfinder.writeback import fields_from_part, write_part_to_symbol

ROOT = Path(__file__).resolve().parents[1]
# Read-only source; every test copies into tmp_path and never writes back here.
REAL_SCH = Path(
    "/mnt/2e9a1e9f-2097-408c-ab9a-a01b32f11d28/github-projects/SDR-repeater"
    "/PCB/sdr-repeater/sdr-repeater.kicad_sch"
)
UUID = "8dcac252-27dc-46ce-b90a-9ebb8e21d658"
FIXTURE = ROOT / "tests" / "fixtures" / "clipboard_c7_33pf.sexpr"


@pytest.fixture
def project_copy(tmp_path: Path) -> Path:
    """Fresh copy of a pristine schematic for each test (never the live project)."""
    if not REAL_SCH.is_file():
        pytest.skip("pristine schematic source not available")
    dest_dir = tmp_path / "proj"
    dest_dir.mkdir()
    sch = dest_dir / "sdr-repeater.kicad_sch"
    sch.write_bytes(REAL_SCH.read_bytes())
    (dest_dir / "sdr-repeater.kicad_pro").write_text("{}\n", encoding="utf-8")
    return dest_dir


def test_apply_updates_footprint_and_insert_mpn(project_copy: Path):
    sch = project_copy / "sdr-repeater.kicad_sch"
    original = sch.read_text(encoding="utf-8")
    new_text, changes = apply_property_updates(
        original,
        UUID,
        {
            "Footprint": "Capacitor_SMD:C_0402_1005Metric",
            "MPN": "GRM1555C1H330JA01D",
            "LCSC": "C12345",
        },
    )
    assert original[: find_symbol_span(original, UUID)[0]] == new_text[: find_symbol_span(new_text, UUID)[0]]
    assert original[find_symbol_span(original, UUID)[1] :] == new_text[find_symbol_span(new_text, UUID)[1] :]
    names = {c.name: c for c in changes}
    assert names["Footprint"].action == "updated"
    assert names["Footprint"].new_value == "Capacitor_SMD:C_0402_1005Metric"
    assert names["MPN"].action == "inserted"
    assert names["LCSC"].action == "inserted"
    assert 'property "Footprint" "Capacitor_SMD:C_0402_1005Metric"' in new_text
    assert 'property "MPN" "GRM1555C1H330JA01D"' in new_text
    # Hidden template cloned
    mpn_idx = new_text.index('property "MPN"')
    assert "(hide yes)" in new_text[mpn_idx : mpn_idx + 400]


def test_write_symbol_fields_roundtrip(project_copy: Path):
    sch = project_copy / "sdr-repeater.kicad_sch"
    snap = snapshot_file(sch)
    result = write_symbol_fields(
        project_dir=project_copy,
        uuid=UUID,
        fields={
            "Footprint": "Capacitor_SMD:C_0402_1005Metric",
            "MPN": "TESTMPN33P",
            "Manufacturer": "Murata",
            "LCSC": "C999",
        },
        snapshot=snap,
    )
    assert result.backup_path.is_file()
    text = sch.read_text(encoding="utf-8")
    assert 'property "MPN" "TESTMPN33P"' in text
    assert 'property "Manufacturer" "Murata"' in text
    assert 'property "LCSC" "C999"' in text
    # Second accept updates in place, new timestamped backup
    snap2 = snapshot_file(sch)
    result2 = write_symbol_fields(
        project_dir=project_copy,
        uuid=UUID,
        fields={"MPN": "TESTMPN33P-B", "Footprint": "Capacitor_SMD:C_0402_1005Metric"},
        snapshot=snap2,
    )
    assert result2.backup_path != result.backup_path
    assert result2.backup_path.is_file()
    text2 = sch.read_text(encoding="utf-8")
    assert 'property "MPN" "TESTMPN33P-B"' in text2
    s, e = find_symbol_span(text2, UUID)
    assert text2[s:e].count('property "MPN"') == 1
    assert "TESTMPN33P\"" not in text2[s:e]  # old value replaced


def test_mtime_guard_blocks_stale_snapshot(project_copy: Path):
    sch = project_copy / "sdr-repeater.kicad_sch"
    snap = snapshot_file(sch)
    # Simulate external change
    sch.write_text(sch.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(SchEditError, match="mtime/hash"):
        write_symbol_fields(
            project_dir=project_copy,
            uuid=UUID,
            fields={"MPN": "X"},
            snapshot=snap,
        )


def test_write_part_to_symbol_from_clipboard_fixture(project_copy: Path):
    symbols = parse_clipboard_symbols(FIXTURE.read_text(encoding="utf-8"))
    symbol = symbols[0]
    part = PartMatch(
        mpn="GRM1555C1H330JA01D",
        manufacturer="Murata Electronics",
        value=33e-12,
        kind=PartKind.CAPACITOR,
        source="jlcsearch",
        distributor_pn="C1546",
        package="0402",
    )
    snap = snapshot_file(project_copy / "sdr-repeater.kicad_sch")
    wr = write_part_to_symbol(
        project_dir=project_copy,
        symbol=symbol,
        part=part,
        footprint="Capacitor_SMD:C_0402_1005Metric",
        snapshot=snap,
    )
    assert any(c.name == "LCSC" and c.new_value == "C1546" for c in wr.changes)
    assert fields_from_part(footprint="Capacitor_SMD:C_0402_1005Metric", part=part)["LCSC"] == "C1546"
