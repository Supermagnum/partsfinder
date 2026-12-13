"""Parse KiCad schematic clipboard s-expressions (Ctrl+C)."""

from __future__ import annotations

import re
import tkinter as tk
from dataclasses import dataclass, field

from partsfinder.part_type import PartKind, detect_part_kind


@dataclass
class ClipboardSymbol:
    lib_id: str
    uuid: str
    unit: int
    reference: str
    value: str
    footprint: str
    datasheet: str = ""
    project: str = ""
    kind: PartKind = PartKind.UNKNOWN
    raw: str = field(default="", repr=False)


_INSTANCE_RE = re.compile(r"\(symbol\s*\n\s*\(lib_id\s+", re.M)


def read_clipboard_text() -> str:
    """Read text from the X11/GUI clipboard (Tk)."""
    root = tk.Tk()
    root.withdraw()
    try:
        return root.clipboard_get()
    finally:
        root.destroy()


def _property(chunk: str, name: str) -> str:
    m = re.search(rf'\(property\s+"{re.escape(name)}"\s+"([^"]*)"', chunk)
    return m.group(1) if m else ""


def parse_clipboard_symbols(text: str) -> list[ClipboardSymbol]:
    """Extract placed symbol instances from a KiCad clipboard dump."""
    starts = [m.start() for m in _INSTANCE_RE.finditer(text)]
    symbols: list[ClipboardSymbol] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(text)
        chunk = text[start:end]
        lib_m = re.search(r'\(lib_id\s+"([^"]+)"\)', chunk)
        uuid_m = re.search(r'\(uuid\s+"([^"]+)"\)', chunk)
        unit_m = re.search(r"\(unit\s+(\d+)\)", chunk)
        if not lib_m or not uuid_m:
            continue
        lib_id = lib_m.group(1)
        reference = _property(chunk, "Reference")
        value = _property(chunk, "Value")
        footprint = _property(chunk, "Footprint")
        datasheet = _property(chunk, "Datasheet")
        proj_m = re.search(r'\(project\s+"([^"]*)"', chunk)
        kind = detect_part_kind(lib_id=lib_id, reference=reference)
        symbols.append(
            ClipboardSymbol(
                lib_id=lib_id,
                uuid=uuid_m.group(1),
                unit=int(unit_m.group(1)) if unit_m else 1,
                reference=reference,
                value=value,
                footprint=footprint,
                datasheet=datasheet,
                project=proj_m.group(1) if proj_m else "",
                kind=kind,
                raw=chunk,
            )
        )
    return symbols


def select_passive_symbol(
    symbols: list[ClipboardSymbol],
) -> tuple[ClipboardSymbol | None, str | None]:
    """Pick a single capacitor/resistor/inductor/diode/LED, or return an error."""
    supported = (
        PartKind.CAPACITOR,
        PartKind.RESISTOR,
        PartKind.INDUCTOR,
        PartKind.DIODE,
        PartKind.LED,
    )
    passives = [s for s in symbols if s.kind in supported]
    if not symbols:
        return None, "Clipboard does not contain a KiCad symbol. Select one and press Ctrl+C."
    if not passives:
        refs = ", ".join(s.reference or s.lib_id for s in symbols) or "(unknown)"
        return (
            None,
            f"No capacitor, resistor, inductor, diode, or LED in clipboard selection ({refs}).",
        )
    if len(passives) > 1:
        refs = ", ".join(f"{s.reference}={s.value}" for s in passives)
        return (
            None,
            f"Multiple passives on clipboard ({refs}). Select exactly one C, R, L, D, or LED and Ctrl+C.",
        )
    return passives[0], None
