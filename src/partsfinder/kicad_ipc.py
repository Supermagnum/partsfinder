"""Optional KiCad IPC helpers (kicad-python / kipy). Soft-fail when unavailable."""

from __future__ import annotations

from pathlib import Path


def normalize_project_path(path: str | Path | None) -> Path | None:
    """Turn a KiCad project.path (dir or .kicad_pro file) into a project directory."""
    if path is None:
        return None
    text = str(path).strip()
    if not text:
        return None
    p = Path(text)
    if p.suffix.lower() == ".kicad_pro" or p.is_file():
        return p.parent
    return p


def project_dir_from_document_project_path(project_path: str | Path | None) -> Path | None:
    """Project directory derived from schematic/board get_project().path."""
    return normalize_project_path(project_path)


# Back-compat alias used by older tests / callers.
project_dir_from_board_project_path = project_dir_from_document_project_path


def _project_dir_from_getter(kicad: object, method_name: str) -> Path | None:
    getter = getattr(kicad, method_name, None)
    if getter is None:
        return None
    try:
        doc = getter()
        project = doc.get_project()
        return project_dir_from_document_project_path(getattr(project, "path", None))
    except Exception:
        return None


def resolve_project_dir_from_ipc() -> Path | None:
    """
    Best-effort project directory from the open schematic via KiCad IPC.

    Prefers get_schematic() (KiCad 11+ schematic editor). Falls back to
    get_board() only if schematic IPC is unavailable. Returns None if
    kicad-python is missing or nothing is open. Does not raise.
    """
    try:
        from kipy import KiCad
    except ImportError:
        return None

    try:
        kicad = KiCad()
    except Exception:
        return None

    for method in ("get_schematic", "get_board"):
        found = _project_dir_from_getter(kicad, method)
        if found is not None:
            return found
    return None
