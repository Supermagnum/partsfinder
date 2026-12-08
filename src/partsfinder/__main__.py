"""python -m partsfinder"""

from __future__ import annotations

import argparse
from pathlib import Path

from partsfinder.dialog import run_dialog


def main() -> None:
    parser = argparse.ArgumentParser(description="Partsfinder — KiCad capacitor/resistor chooser")
    parser.add_argument(
        "--clipboard-file",
        help="Load clipboard s-expression from a file instead of the system clipboard",
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        help="Project folder containing .kicad_sch files (for write-back)",
    )
    parser.add_argument(
        "--no-writeback",
        action="store_true",
        help="Disable schematic write-back (search/UI only)",
    )
    args = parser.parse_args()
    initial = None
    if args.clipboard_file:
        with open(args.clipboard_file, encoding="utf-8") as fh:
            initial = fh.read()
    run_dialog(
        initial_clipboard=initial,
        project_dir=args.project_dir,
        enable_writeback=not args.no_writeback,
    )


if __name__ == "__main__":
    main()
