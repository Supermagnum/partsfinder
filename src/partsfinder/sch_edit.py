"""Byte-preserving edits of symbol properties inside .kicad_sch files."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class FileSnapshot:
    path: Path
    mtime_ns: int
    size: int
    sha256: str


@dataclass
class FieldChange:
    name: str
    old_value: str | None
    new_value: str
    action: str  # "updated" | "inserted"


@dataclass
class WriteResult:
    path: Path
    backup_path: Path
    changes: list[FieldChange]
    warnings: list[str] = field(default_factory=list)


class SchEditError(Exception):
    pass


class SchEditAborted(SchEditError):
    """User must confirm before writing (multi-file / multi-instance)."""

    def __init__(self, message: str, *, paths: list[Path] | None = None) -> None:
        super().__init__(message)
        self.paths = paths or []


def snapshot_file(path: Path) -> FileSnapshot:
    data = path.read_bytes()
    st = path.stat()
    return FileSnapshot(
        path=path,
        mtime_ns=st.st_mtime_ns,
        size=st.st_size,
        sha256=hashlib.sha256(data).hexdigest(),
    )


def snapshot_unchanged(snap: FileSnapshot) -> bool:
    if not snap.path.is_file():
        return False
    st = snap.path.stat()
    if st.st_mtime_ns != snap.mtime_ns or st.st_size != snap.size:
        return False
    return hashlib.sha256(snap.path.read_bytes()).hexdigest() == snap.sha256


def lock_file_for(sch_path: Path) -> Path:
    # KiCad uses ~filename.lck beside the file.
    return sch_path.parent / f"~{sch_path.name}.lck"


def find_uuid_in_project(project_dir: Path, uuid: str) -> list[Path]:
    hits: list[Path] = []
    needle = f'(uuid "{uuid}")'.encode()
    for path in sorted(project_dir.rglob("*.kicad_sch")):
        if path.name.startswith("~"):
            continue
        if needle in path.read_bytes():
            hits.append(path)
    return hits


def _paren_end(text: str, open_idx: int) -> int:
    """Return index just past the matching ')' for the '(' at open_idx."""
    if open_idx < 0 or open_idx >= len(text) or text[open_idx] != "(":
        raise SchEditError("Internal error: expected '('")
    depth = 0
    i = open_idx
    in_str = False
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise SchEditError("Unbalanced parentheses while scanning symbol block")


def find_symbol_span(text: str, uuid: str) -> tuple[int, int]:
    """Return [start, end) of the (symbol ...) whose direct uuid child matches."""
    uuid_token = f'(uuid "{uuid}")'
    # Prefer the instance uuid: search for uuid tokens and verify parent is symbol.
    start_at = 0
    while True:
        idx = text.find(uuid_token, start_at)
        if idx < 0:
            raise SchEditError(f"UUID {uuid} not found in schematic text")
        # Walk back to the previous '(' that starts a top-level token at this nesting.
        # Find enclosing form start by scanning backward with string awareness is hard;
        # instead find the nearest preceding "(symbol" and check depth of uuid relative to it.
        sym_idx = text.rfind("(symbol", 0, idx)
        if sym_idx < 0:
            start_at = idx + 1
            continue
        end = _paren_end(text, sym_idx)
        if end <= idx:
            start_at = idx + 1
            continue
        block = text[sym_idx:end]
        # Direct-child uuid: after stripping nested forms... simpler check:
        # the first (uuid "...") that appears before any nested (symbol or (pin's uuid
        # at the symbol's property level — match uuid that is not inside (pin ...).
        if _symbol_direct_uuid(block) == uuid:
            return sym_idx, end
        start_at = idx + 1


def _symbol_direct_uuid(block: str) -> str | None:
    """Return the uuid that is a direct child of this symbol block."""
    # Skip the opening "(symbol"
    i = len("(symbol")
    depth = 1  # inside symbol
    in_str = False
    n = len(block)
    while i < n:
        ch = block[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            i += 1
            continue
        if ch == "(":
            # Start of a child form at depth 1.
            if depth == 1 and block.startswith("(uuid ", i):
                m = re.match(r'\(uuid\s+"([^"]+)"\)', block[i:])
                if m:
                    return m.group(1)
            depth += 1
            i += 1
            continue
        if ch == ")":
            depth -= 1
            if depth == 0:
                return None
            i += 1
            continue
        i += 1
    return None


def count_instance_paths(symbol_block: str) -> int:
    """Count (path ...) entries under (instances ...) — >1 means sheet reused."""
    inst = re.search(r"\(instances\b", symbol_block)
    if not inst:
        return 0
    start = inst.start()
    end = _paren_end(symbol_block, start)
    section = symbol_block[start:end]
    return len(re.findall(r"\(path\b", section))


_PROP_START_RE = re.compile(r'\(property\s+"([^"]+)"\s+"((?:\\.|[^"\\])*)"')


def _find_property_spans(symbol_block: str) -> list[tuple[str, str, int, int, int, int]]:
    """List (name, value, prop_start, prop_end, value_start, value_end) in symbol block.

    value_start/end are indices into symbol_block of the value string contents
    (inside the quotes).
    """
    out: list[tuple[str, str, int, int, int, int]] = []
    i = 0
    # Only scan direct-child properties of the symbol (depth == 1 when '(' of property seen).
    depth = 0
    in_str = False
    n = len(symbol_block)
    while i < n:
        ch = symbol_block[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            i += 1
            continue
        if ch == "(":
            if depth == 1 and symbol_block.startswith("(property ", i):
                m = _PROP_START_RE.match(symbol_block, i)
                if not m:
                    raise SchEditError("Malformed property node")
                name = m.group(1)
                value = m.group(2)
                # value span inside quotes
                # m.start(2)/end(2) relative to whole string via match
                value_start = m.start(2)
                value_end = m.end(2)
                prop_end = _paren_end(symbol_block, i)
                out.append((name, value, i, prop_end, value_start, value_end))
                i = prop_end
                continue
            depth += 1
            i += 1
            continue
        if ch == ")":
            depth -= 1
            i += 1
            continue
        i += 1
    return out


def _unescape_sexpr_string(value: str) -> str:
    return value.replace('\\"', '"').replace("\\\\", "\\")


def _escape_sexpr_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _find_hidden_template(symbol_block: str) -> str | None:
    """Return a full (property ...) node text to clone (prefer Datasheet)."""
    props = _find_property_spans(symbol_block)
    by_name = {name: symbol_block[start:end] for name, _v, start, end, *_ in props}
    for preferred in ("Datasheet", "Description", "Footprint"):
        if preferred in by_name:
            node = by_name[preferred]
            # Ensure hide yes is present; Footprint usually has it.
            if "(hide yes)" in node or preferred == "Footprint":
                return node
            # Inject hide if missing.
            # Insert after the opening line's value.
            m = _PROP_START_RE.match(node)
            if not m:
                continue
            insert_at = m.end()
            # After the value quote, before newline/rest
            return node[:insert_at] + "\n\t\t\t(hide yes)" + node[insert_at:]
    return None


def apply_property_updates(
    text: str,
    uuid: str,
    updates: dict[str, str],
) -> tuple[str, list[FieldChange]]:
    """Return new file text and list of field changes. Only the symbol block bytes change."""
    sym_start, sym_end = find_symbol_span(text, uuid)
    block = text[sym_start:sym_end]
    props = _find_property_spans(block)
    existing = {name: (value, start, end, vstart, vend) for name, value, start, end, vstart, vend in props}
    changes: list[FieldChange] = []

    # Apply updates to existing properties first (in-place value replace), collect inserts.
    # Work from end to start so indices stay valid for in-place value edits.
    new_block = block
    # Existing updates
    existing_updates = [(name, val) for name, val in updates.items() if name in existing]
    existing_updates.sort(key=lambda item: existing[item[0]][3], reverse=True)
    for name, new_val in existing_updates:
        old_val, _ps, _pe, vstart, vend = existing[name]
        old_plain = _unescape_sexpr_string(old_val)
        if old_plain == new_val:
            continue
        esc = _escape_sexpr_string(new_val)
        new_block = new_block[:vstart] + esc + new_block[vend:]
        # Adjust? since we go reverse by vstart and only change length inside value, OK.
        changes.append(FieldChange(name=name, old_value=old_plain, new_value=new_val, action="updated"))

    # Re-parse after updates for insert positions
    if any(name not in existing for name in updates):
        props = _find_property_spans(new_block)
        existing_names = {name for name, *_ in props}
        template = _find_hidden_template(new_block)
        if template is None:
            raise SchEditError("No hidden property template (Datasheet/Description) to clone")
        # Insert new properties just before the first (pin ...) or (instances ...) at depth 1.
        insert_at = _find_insert_point(new_block)
        chunks: list[str] = []
        for name, new_val in updates.items():
            if name in existing_names:
                continue
            node = _clone_property(template, name, new_val)
            chunks.append(node if node.endswith("\n") else node)
            changes.append(FieldChange(name=name, old_value=None, new_value=new_val, action="inserted"))
        if chunks:
            # Match typical KiCad 10 symbol indentation (two tabs for direct children).
            indent = "\t\t"
            insertion = ""
            for node in chunks:
                node = node.lstrip("\t ")
                insertion += f"{indent}{node}"
                if not insertion.endswith("\n"):
                    insertion += "\n"
            new_block = new_block[:insert_at] + insertion + new_block[insert_at:]

    if new_block == block and not changes:
        return text, []
    return text[:sym_start] + new_block + text[sym_end:], changes


def _find_insert_point(symbol_block: str) -> int:
    """Index where new properties should be inserted (before pins/instances).

    Returns the start of the leading whitespace on that line so existing
    indentation of (pin ...)/(instances ...) is preserved.
    """
    depth = 0
    in_str = False
    i = 0
    n = len(symbol_block)
    while i < n:
        ch = symbol_block[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            i += 1
            continue
        if ch == "(":
            if depth == 1 and (
                symbol_block.startswith("(pin ", i)
                or symbol_block.startswith("(instances", i)
            ):
                # Back up over indentation on this line.
                j = i
                while j > 0 and symbol_block[j - 1] in " \t":
                    j -= 1
                return j
            depth += 1
            i += 1
            continue
        if ch == ")":
            depth -= 1
            i += 1
            continue
        i += 1
    # Before closing paren of symbol
    return symbol_block.rfind(")")

def _clone_property(template: str, name: str, value: str) -> str:
    m = _PROP_START_RE.match(template)
    if not m:
        raise SchEditError("Bad property template")
    # Replace name and value in the opening; keep the rest of the node (at/effects/hide).
    rest = template[m.end() :]
    # Ensure (hide yes) exists in rest
    if "(hide yes)" not in rest:
        rest = "\n\t\t\t(hide yes)" + rest
    return f'(property "{name}" "{_escape_sexpr_string(value)}"{rest}'


def diff_line_changes(old: str, new: str) -> list[tuple[int, str, str]]:
    """Return list of (line_no_1based, old_line, new_line) for changed lines only."""
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    # Use difflib for safety when inserts change line count.
    import difflib

    changes: list[tuple[int, str, str]] = []
    sm = difflib.SequenceMatcher(a=old_lines, b=new_lines)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if tag == "replace":
            for k in range(max(i2 - i1, j2 - j1)):
                o = old_lines[i1 + k] if i1 + k < i2 else ""
                n = new_lines[j1 + k] if j1 + k < j2 else ""
                changes.append((j1 + k + 1 if j1 + k < j2 else i1 + k + 1, o, n))
        elif tag == "delete":
            for k in range(i1, i2):
                changes.append((k + 1, old_lines[k], ""))
        elif tag == "insert":
            for k in range(j1, j2):
                changes.append((k + 1, "", new_lines[k]))
    return changes


def assert_diff_only_in_symbol(
    old: str,
    new: str,
    uuid: str,
    *,
    allowed_property_names: set[str],
) -> None:
    """Ensure every byte outside the matching symbol block is unchanged."""
    del allowed_property_names  # values verified by caller re-parse
    if old == new:
        return
    o_start, o_end = find_symbol_span(old, uuid)
    n_start, n_end = find_symbol_span(new, uuid)
    if old[:o_start] != new[:n_start]:
        raise SchEditError("Write verification failed: bytes before symbol changed")
    if old[o_end:] != new[n_end:]:
        raise SchEditError("Write verification failed: bytes after symbol changed")
    # Non-property direct children (lib_id, at, uuid, pins, instances, …) must match.
    if _non_property_skeleton(old[o_start:o_end]) != _non_property_skeleton(new[n_start:n_end]):
        raise SchEditError(
            "Write verification failed: non-property content inside the symbol changed"
        )


def _non_property_skeleton(symbol_block: str) -> str:
    """Concatenate direct-child forms that are not (property ...), preserving order."""
    parts: list[str] = []
    depth = 0
    in_str = False
    i = 0
    n = len(symbol_block)
    while i < n:
        ch = symbol_block[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            i += 1
            continue
        if ch == "(":
            if depth == 1:
                end = _paren_end(symbol_block, i)
                if not symbol_block.startswith("(property ", i):
                    parts.append(symbol_block[i:end])
                i = end
                continue
            depth += 1
            i += 1
            continue
        if ch == ")":
            depth -= 1
            i += 1
            continue
        i += 1
    return "\n".join(parts)


def run_kicad_netlist(sch_path: Path, out_path: Path | None = None) -> None:
    out = out_path or sch_path.with_suffix(".net")
    cmd = [
        "kicad-cli",
        "sch",
        "export",
        "netlist",
        "--format",
        "kicadsexpr",
        "-o",
        str(out),
        str(sch_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SchEditError(
            "kicad-cli sch export netlist failed:\n"
            + (proc.stderr or proc.stdout or f"exit {proc.returncode}")
        )


def timestamped_backup_path(sch_path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = sch_path.with_name(f"{sch_path.name}.{stamp}.bak")
    # Extremely unlikely collision; still guarantee uniqueness.
    n = 1
    while path.exists():
        path = sch_path.with_name(f"{sch_path.name}.{stamp}-{n}.bak")
        n += 1
    return path


def atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def write_symbol_fields(
    *,
    project_dir: Path,
    uuid: str,
    fields: dict[str, str],
    snapshot: FileSnapshot | None,
    allow_multi: bool = False,
    confirm_callback=None,
) -> WriteResult:
    """Locate UUID, safely write property updates, verify, restore on failure."""
    hits = find_uuid_in_project(project_dir, uuid)
    if not hits:
        raise SchEditError(f"UUID {uuid} not found in any .kicad_sch under {project_dir}")

    warnings: list[str] = []
    # Inspect first hit for multi-instance sheet paths.
    first_text = hits[0].read_text(encoding="utf-8")
    _s0, _e0 = find_symbol_span(first_text, uuid)
    n_paths = count_instance_paths(first_text[_s0:_e0])

    needs_confirm = (len(hits) > 1 or n_paths > 1) and not allow_multi
    if needs_confirm:
        if confirm_callback is not None:
            if not confirm_callback(hits, n_paths):
                raise SchEditAborted("Write cancelled by user", paths=hits)
        else:
            raise SchEditAborted(
                f"UUID {uuid}: {len(hits)} file(s), {n_paths} instance path(s). "
                "Confirm before writing.",
                paths=hits,
            )

    # Write each file that contains the UUID (normally one).
    all_changes: list[FieldChange] = []
    primary_backup: Path | None = None
    for sch_path in hits:
        if snapshot is not None and snapshot.path.resolve() == sch_path.resolve():
            if not snapshot_unchanged(snapshot):
                raise SchEditError(
                    f"{sch_path.name} changed on disk since the symbol was read "
                    "(mtime/hash mismatch). Save/reload in KiCad and try again."
                )
        file_lock = lock_file_for(sch_path)
        if file_lock.exists() and not any(file_lock.name in w for w in warnings):
            warnings.append(
                f"KiCad lock file present ({file_lock.name}). Save the schematic in KiCad first; "
                "File → Revert will discard unsaved editor changes."
            )

        original = sch_path.read_text(encoding="utf-8")
        new_text, changes = apply_property_updates(original, uuid, fields)
        if not changes:
            continue

        backup = timestamped_backup_path(sch_path)
        shutil.copy2(sch_path, backup)
        if primary_backup is None:
            primary_backup = backup
        all_changes.extend(changes)

        try:
            atomic_write(sch_path, new_text)
            written = sch_path.read_text(encoding="utf-8")
            assert_diff_only_in_symbol(
                original,
                written,
                uuid,
                allowed_property_names=set(fields.keys()),
            )
            _s, _e = find_symbol_span(written, uuid)
            props = {
                n: _unescape_sexpr_string(v)
                for n, v, *_ in _find_property_spans(written[_s:_e])
            }
            for name, val in fields.items():
                if props.get(name) != val:
                    raise SchEditError(
                        f"After write, property {name!r} is {props.get(name)!r}, expected {val!r}"
                    )
            net_out = sch_path.with_suffix(".net.verify")
            run_kicad_netlist(sch_path, net_out)
            net_out.unlink(missing_ok=True)
        except Exception as exc:
            shutil.copy2(backup, sch_path)
            raise SchEditError(
                f"Write verification failed; restored backup {backup.name}: {exc}"
            ) from exc

    if not all_changes or primary_backup is None:
        raise SchEditError("No property changes to write")

    return WriteResult(
        path=hits[0],
        backup_path=primary_backup,
        changes=all_changes,
        warnings=warnings,
    )
