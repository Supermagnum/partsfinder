"""KiCad IPC action entrypoint: launch Partsfinder from the schematic editor toolbar."""

from __future__ import annotations

import sys
from pathlib import Path


def _ensure_package_on_path() -> None:
    """Allow `import partsfinder` when this plugin dir contains the package tree."""
    plugin_dir = Path(__file__).resolve().parent
    if str(plugin_dir) not in sys.path:
        sys.path.insert(0, str(plugin_dir))


def main() -> None:
    _ensure_package_on_path()
    from partsfinder.dialog import run_dialog
    from partsfinder.kicad_ipc import resolve_project_dir_from_ipc

    project_dir = resolve_project_dir_from_ipc()
    run_dialog(project_dir=project_dir, enable_writeback=True)


if __name__ == "__main__":
    main()
