"""High-level schematic write-back from an accepted part."""

from __future__ import annotations

from pathlib import Path

from partsfinder.clipboard import ClipboardSymbol
from partsfinder.models import PartMatch
from partsfinder.sch_edit import (
    FileSnapshot,
    WriteResult,
    find_uuid_in_project,
    snapshot_file,
    write_symbol_fields,
)


def distributor_field_name(source: str) -> str:
    src = source.lower()
    if src in {"jlcsearch", "lcsc", "jlc"}:
        return "LCSC"
    if src == "digikey":
        return "DigiKey"
    if src == "mouser":
        return "Mouser"
    return "Distributor"


def fields_from_part(*, footprint: str, part: PartMatch) -> dict[str, str]:
    fields: dict[str, str] = {
        "Footprint": footprint,
        "MPN": part.mpn,
    }
    if part.manufacturer.strip():
        fields["Manufacturer"] = part.manufacturer.strip()
    if part.distributor_pn:
        fields[distributor_field_name(part.source)] = part.distributor_pn
    return fields


def write_part_to_symbol(
    *,
    project_dir: Path,
    symbol: ClipboardSymbol,
    part: PartMatch,
    footprint: str,
    snapshot: FileSnapshot | None = None,
    allow_multi: bool = False,
    confirm_callback=None,
) -> WriteResult:
    fields = fields_from_part(footprint=footprint, part=part)
    return write_symbol_fields(
        project_dir=project_dir,
        uuid=symbol.uuid,
        fields=fields,
        snapshot=snapshot,
        allow_multi=allow_multi,
        confirm_callback=confirm_callback,
    )


def snapshot_for_symbol(project_dir: Path, symbol: ClipboardSymbol) -> FileSnapshot | None:
    hits = find_uuid_in_project(project_dir, symbol.uuid)
    if len(hits) != 1:
        return None
    return snapshot_file(hits[0])
