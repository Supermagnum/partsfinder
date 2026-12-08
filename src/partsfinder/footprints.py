"""Map EIA package codes to configured KiCad footprint library names."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from partsfinder.fp_lib_table import (
    find_project_dir,
    is_configured_footprint,
    load_configured_libraries,
)
from partsfinder.part_type import PartKind

# Imperial code -> metric digits used in KiCad standard names (when present).
_METRIC_SUFFIX = {
    "01005": "0402",
    "0201": "0603",
    "0402": "1005",
    "0603": "1608",
    "0805": "2012",
    "1206": "3216",
    "1210": "3225",
    "1812": "4532",
    "2220": "5750",
    # 1111 has no standard Capacitor_SMD / Resistor_SMD footprint.
}


@dataclass(frozen=True)
class FootprintMapping:
    package: str
    lib_id: str | None
    """Full 'Lib:Footprint' id if found in a configured library; None if missing."""
    searched_names: tuple[str, ...]


def _expected_lib_id(kind: PartKind, package: str) -> str | None:
    metric = _METRIC_SUFFIX.get(package)
    if metric is None:
        return None
    if kind == PartKind.CAPACITOR:
        return f"Capacitor_SMD:C_{package}_{metric}Metric"
    if kind == PartKind.RESISTOR:
        return f"Resistor_SMD:R_{package}_{metric}Metric"
    return None


def find_smd_footprint(
    kind: PartKind,
    package: str,
    *,
    project_dir: Path | None = None,
    project_name: str | None = None,
) -> FootprintMapping:
    """Look up the standard SMD footprint via configured fp-lib-table. Never invent."""
    if project_dir is None and project_name:
        project_dir = find_project_dir(project_name=project_name)
    expected = _expected_lib_id(kind, package)
    if expected is None:
        return FootprintMapping(
            package=package,
            lib_id=None,
            searched_names=(f"(no standard mapping for {package})",),
        )
    if is_configured_footprint(expected, project_dir=project_dir):
        return FootprintMapping(package=package, lib_id=expected, searched_names=(expected,))
    # Also accept if the .kicad_mod exists under the Capacitor_SMD / Resistor_SMD URI.
    nick, name = expected.split(":", 1)
    for lib in load_configured_libraries(project_dir=project_dir):
        if lib.name == nick and lib.path is not None and (lib.path / f"{name}.kicad_mod").is_file():
            return FootprintMapping(package=package, lib_id=expected, searched_names=(expected,))
    return FootprintMapping(package=package, lib_id=None, searched_names=(expected,))
