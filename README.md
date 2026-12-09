# Partsfinder

KiCad 10 **IPC plugin** for choosing **capacitors** and **resistors**. Select a schematic symbol, search free part APIs, accept a row, and the tool writes Footprint / MPN / Manufacturer / distributor PN into the `.kicad_sch` file (clipboard + on-disk edit; no live schematic IPC on KiCad 10).

On KiCad 10 the toolbar action lives in the **PCB editor** (schematic-scoped IPC arrives in KiCad 11). Selection still happens in the schematic via Ctrl+C.

## Requirements

- Linux Mint (or similar), **KiCad 10**
- Python **3.11+** (used by KiCad’s managed plugin venv and by optional CLI install)
- System packages (APT):

```bash
sudo apt install python3 python3-venv python3-tk xclip
```

`python3-tk` is required for the dialog and for reading the KiCad clipboard. `xclip` is optional but useful for clipboard debugging; the app itself uses Tk’s clipboard API.

## Install (KiCad plugin)

From this repo:

```bash
cd /path/to/partsfinder
./scripts/install_kicad_plugin.sh
# development (symlinks into the plugins dir):
# ./scripts/install_kicad_plugin.sh --editable
```

This installs into `~/.local/share/KiCad/10.0/plugins/com.supermagnum.partsfinder/`.

Then in KiCad:

1. **Preferences → Plugins** — enable the **KiCad API**
2. Open the **PCB editor**
3. **Tools → External Plugins → Refresh Plugins**
4. Wait for KiCad to create the plugin venv (first time can take a minute), then use the **Partsfinder** toolbar button

Override install location with `KICAD_PLUGINS_DIR` or `KICAD_VERSION` if needed.

## Workflow

1. In the schematic editor, **select exactly one** capacitor or resistor (or one passive plus non-passives — the tool picks the single C/R).
2. Press **Ctrl+C**. KiCad puts the symbol s-expression on the clipboard (original UUID included).
3. Switch to the **PCB editor** and click the **Partsfinder** toolbar button (or Tools → External Plugins → Partsfinder).
4. Confirm Value, set filters (voltage, RF/high-Q, package size, hide out-of-stock, etc.), click **Search**.
5. Select a row. Resolve the footprint if needed (**Choose from libraries…** uses your `fp-lib-table`).
6. **Save the schematic in KiCad** before accepting.
7. Click **Accept selected**. The tool writes only that symbol’s properties on disk.
8. In the schematic editor: **File → Revert** so the editor reloads the file. Unsaved editor changes will be discarded — that is why you must save first.

Nothing is written until you Accept. When launched from the PCB toolbar, the plugin tries to take the project directory from the open board via IPC; clipboard write-back still targets the matching `.kicad_sch` UUID.

## Optional CLI / venv (tests and terminal use)

```bash
cd /path/to/partsfinder
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Run without the toolbar:

```bash
python -m partsfinder
# or point at a project and a saved clipboard dump:
python -m partsfinder --project-dir /path/to/your/project \
  --clipboard-file tests/fixtures/clipboard_c7_33pf.sexpr
```

## Optional API keys

jlcsearch needs **no key**. DigiKey and Mouser are optional; if keys are missing, those sources are skipped.

Create either:

- `~/.config/partsfinder/config.json`, or
- `~/.partsfinder.json`

Example:

```json
{
  "digikey_client_id": "YOUR_CLIENT_ID",
  "digikey_client_secret": "YOUR_CLIENT_SECRET",
  "digikey_sandbox": false,
  "mouser_api_key": "YOUR_MOUSER_KEY",
  "cache_dir": "~/.cache/partsfinder"
}
```

Nested form is also accepted (`digikey.client_id`, `mouser.api_key`). Never commit keys into this repo.

- DigiKey: Product Information API v4, OAuth client-credentials
- Mouser: Search API (keep under ~30 requests/minute; the client throttles)

Responses are cached under `~/.cache/partsfinder` by default.

## Backups and restore

Before each write, the tool copies:

```text
yoursheet.kicad_sch.<YYYYMMDD-HHMMSS-ffffff>.bak
```

next to the schematic (same folder). A second Accept creates a **new** timestamped backup; earlier backups are kept.

To restore:

```bash
cp -a yoursheet.kicad_sch.20261208-183444-794925.bak yoursheet.kicad_sch
```

Then **File → Revert** in KiCad. If verification fails (`kicad-cli` netlist export or byte checks), the tool restores the backup automatically and reports the error.

## Footprints

Standard EIA sizes are mapped to configured KiCad libraries via `~/.config/kicad/10.0/fp-lib-table` (and the project `fp-lib-table` when present), e.g. `Capacitor_SMD:C_0402_1005Metric`. Names are never invented.

**1111** and other non-standard RF packages are usually **not** in the KiCad standard library. Generate or download a footprint (e.g. from SnapEDA or your own library), add that library to the fp-lib-table, then pick `LibNickname:FootprintName` in the dialog.

## Limitations

- **jlcsearch** is a community index of JLCPCB/LCSC parts. It can be unavailable, incomplete, or out of date; DigiKey/Mouser (with keys) can fill gaps.
- **KiCad 10 IPC plugins are PCB-editor only.** Schematic toolbar actions need KiCad 11. This plugin launches from the PCB editor; symbol selection uses Ctrl+C and write-back edits `.kicad_sch` on disk.
- **Non-standard packages** (1111, custom RF land patterns) need a footprint you provide — generate one or import from SnapEDA / manufacturer data.
- Multi-unit / multi-select: select a single C or R (or clear extras) before Ctrl+C if more than one passive is on the clipboard.

## Development

```bash
source .venv/bin/activate
pytest -q
./scripts/install_kicad_plugin.sh --editable
```

Write-back tests copy a real schematic into a temporary directory; they never modify your live project. Manual demos use `tests/tmp/` (gitignored).
