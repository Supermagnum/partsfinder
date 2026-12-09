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


def project_dir_from_board_project_path(project_path: str | Path | None) -> Path | None:
    """Project directory derived from board.get_project().path."""
    return normalize_project_path(project_path)


def resolve_project_dir_from_ipc() -> Path | None:
    """
    Best-effort project directory from the open PCB via KiCad IPC.

    Returns None if kicad-python is missing, the API is unreachable, or no board
    is open. Does not raise.
    """
    try:
        from kipy import KiCad
    except ImportError:
        return None

    try:
        kicad = KiCad()
        board = kicad.get_board()
        project = board.get_project()
        return project_dir_from_board_project_path(getattr(project, "path", None))
    except Exception:
        return None
