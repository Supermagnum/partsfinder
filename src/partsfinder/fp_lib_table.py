"""Parse KiCad fp-lib-table files and resolve LibNickname:FootprintName."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FpLib:
    name: str
    type: str
    uri: str
    """URI as stored (may still contain variables)."""
    path: Path | None
    """Expanded filesystem path for KiCad libs; None if unresolved."""


_LIB_RE = re.compile(
    r'\(lib\s+'
    r'\(name\s+"(?P<name>[^"]+)"\)\s*'
    r'\(type\s+"(?P<type>[^"]+)"\)\s*'
    r'\(uri\s+"(?P<uri>[^"]+)"\)',
    re.M,
)


def default_kicad10_footprint_dir() -> Path:
    for candidate in (
        os.environ.get("KICAD10_FOOTPRINT_DIR"),
        os.environ.get("KICAD_FOOTPRINT_DIR"),
        "/usr/share/kicad/footprints",
    ):
        if candidate and Path(candidate).is_dir():
            return Path(candidate)
    return Path("/usr/share/kicad/footprints")


def expand_uri(uri: str, *, project_dir: Path | None = None) -> Path:
    """Expand ${KICAD10_FOOTPRINT_DIR}, ${KIPRJMOD}, and ~ in a library URI."""
    mapping = {
        "KICAD10_FOOTPRINT_DIR": str(default_kicad10_footprint_dir()),
        "KICAD_FOOTPRINT_DIR": str(default_kicad10_footprint_dir()),
        "KIPRJMOD": str(project_dir) if project_dir is not None else "",
    }

    def repl(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in mapping and mapping[key]:
            return mapping[key]
        env = os.environ.get(key)
        return env if env else match.group(0)

    expanded = re.sub(r"\$\{([A-Za-z0-9_]+)\}", repl, uri)
    expanded = os.path.expanduser(expanded)
    return Path(expanded)


def global_fp_lib_table_path() -> Path:
    return Path.home() / ".config/kicad/10.0/fp-lib-table"


def project_fp_lib_table_path(project_dir: Path) -> Path:
    return project_dir / "fp-lib-table"


def parse_fp_lib_table(
    path: Path,
    *,
    project_dir: Path | None = None,
    _seen: set[str] | None = None,
) -> list[FpLib]:
    """Parse an fp-lib-table, recursively following type=Table entries."""
    seen = _seen if _seen is not None else set()
    key = str(path.resolve()) if path.exists() else str(path)
    if key in seen:
        return []
    seen.add(key)
    if not path.is_file():
        return []

    text = path.read_text(encoding="utf-8", errors="replace")
    libs: list[FpLib] = []
    for m in _LIB_RE.finditer(text):
        name = m.group("name")
        typ = m.group("type")
        uri = m.group("uri")
        if typ == "Table":
            nested = expand_uri(uri, project_dir=project_dir)
            libs.extend(parse_fp_lib_table(nested, project_dir=project_dir, _seen=seen))
            continue
        if typ != "KiCad":
            # Skip GitHub/Subversion/etc. for local browsing.
            libs.append(FpLib(name=name, type=typ, uri=uri, path=None))
            continue
        expanded = expand_uri(uri, project_dir=project_dir)
        libs.append(FpLib(name=name, type=typ, uri=uri, path=expanded))
    return libs


def load_configured_libraries(*, project_dir: Path | None = None) -> list[FpLib]:
    """Global (~/.config/kicad/10.0/fp-lib-table) then project fp-lib-table."""
    libs: list[FpLib] = []
    libs.extend(parse_fp_lib_table(global_fp_lib_table_path(), project_dir=project_dir))
    if project_dir is not None:
        libs.extend(
            parse_fp_lib_table(project_fp_lib_table_path(project_dir), project_dir=project_dir)
        )
    # Later entries with the same nickname override earlier ones (project wins).
    by_name: dict[str, FpLib] = {}
    for lib in libs:
        by_name[lib.name] = lib
    return list(by_name.values())


def list_configured_footprints(
    *,
    project_dir: Path | None = None,
    filter_text: str = "",
    limit: int = 20000,
) -> list[str]:
    """Return LibNickname:FootprintName for all .kicad_mod in configured KiCad libs."""
    needle = filter_text.strip().lower()
    out: list[str] = []
    for lib in load_configured_libraries(project_dir=project_dir):
        if lib.path is None:
            continue
        pretty = lib.path
        if pretty.suffix != ".pretty":
            # Some URIs point at a directory that *is* the .pretty folder without suffix,
            # or a parent; accept either a .pretty dir or a dir containing .kicad_mod.
            if pretty.is_dir() and pretty.suffix != ".pretty":
                mods = sorted(pretty.glob("*.kicad_mod"))
                if not mods and (pretty / f"{pretty.name}.pretty").is_dir():
                    pretty = pretty / f"{pretty.name}.pretty"
                elif not mods:
                    # directory of multiple .pretty libs is not a single nickname
                    continue
        if not pretty.is_dir():
            continue
        for mod in sorted(pretty.glob("*.kicad_mod")):
            fp_id = f"{lib.name}:{mod.stem}"
            if needle and needle not in fp_id.lower():
                continue
            out.append(fp_id)
            if len(out) >= limit:
                return out
    return out


def resolve_mod_file_to_lib_id(
    mod_path: Path,
    *,
    project_dir: Path | None = None,
) -> str | None:
    """Map a .kicad_mod path to LibNickname:Name using configured tables, or None."""
    mod_path = mod_path.resolve()
    if mod_path.suffix != ".kicad_mod":
        return None
    parent = mod_path.parent
    for lib in load_configured_libraries(project_dir=project_dir):
        if lib.path is None:
            continue
        try:
            lib_path = lib.path.resolve()
        except OSError:
            continue
        if parent == lib_path or parent.resolve() == lib_path:
            return f"{lib.name}:{mod_path.stem}"
    return None


def is_configured_footprint(
    lib_id: str,
    *,
    project_dir: Path | None = None,
) -> bool:
    if ":" not in lib_id:
        return False
    nick, name = lib_id.split(":", 1)
    for lib in load_configured_libraries(project_dir=project_dir):
        if lib.name != nick or lib.path is None:
            continue
        candidate = lib.path / f"{name}.kicad_mod"
        if candidate.is_file():
            return True
    return False


def find_project_dir(
    *,
    project_name: str | None = None,
    start: Path | None = None,
) -> Path | None:
    """Best-effort locate a .kicad_pro directory for KIPRJMOD expansion."""
    if start is not None:
        cur = start if start.is_dir() else start.parent
        for _ in range(8):
            if list(cur.glob("*.kicad_pro")):
                return cur
            if cur.parent == cur:
                break
            cur = cur.parent
    if project_name:
        # Common local layout used in this workspace.
        roots = [
            Path("/mnt/2e9a1e9f-2097-408c-ab9a-a01b32f11d28/github-projects"),
            Path.home() / "Dokumenter",
            Path.home() / "Documents",
            Path.cwd(),
        ]
        for root in roots:
            if not root.is_dir():
                continue
            matches = list(root.rglob(f"{project_name}.kicad_pro"))
            if matches:
                return matches[0].parent
    return None
