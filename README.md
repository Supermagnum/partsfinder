# Partsfinder

IPC plugin for choosing **capacitors** and **resistors** for KiCad schematics. Select a symbol, search free part APIs, accept a row, and the tool writes Footprint / MPN / Manufacturer / distributor PN into the `.kicad_sch` file (clipboard + on-disk edit).

**Compatible with KiCad 10.0+.**

- **KiCad 10**: **PCB editor** → **Tools → External Plugins → Partsfinder** (and toolbar). KiCad 10 has no schematic IPC actions.
- **KiCad 11+**: also registers a schematic-scoped action.

IPC plugins do **not** appear on component right-click, and on KiCad 10 they do **not** appear under the schematic Tools menu.

## Requirements

- Linux Mint (or similar), **KiCad 10.0+**
- Python **3.11+** (used by KiCad’s managed plugin venv and by optional CLI install)
- System packages (APT):

```bash
sudo apt install python3 python3-venv python3-tk xclip
```

`python3-tk` is required for the dialog and for reading the KiCad clipboard. `xclip` is optional but useful for clipboard debugging; the app itself uses Tk’s clipboard API.

## Install (Plugin and Content Manager)

### Add as a KiCad repository

Same flow as the official repo (`https://repository.kicad.org/repository.json`), but pointing at this GitHub project:

1. Open **Plugin and Content Manager** → **Manage…** → **+** (Add)
2. Name: `Partsfinder repository`
3. URL:

```text
https://raw.githubusercontent.com/Supermagnum/partsfinder/main/repository.json
```

4. Install **Partsfinder** from the package list
5. **Preferences → Plugins** — enable the **KiCad API**
6. Open the **PCB editor**, then **Tools → External Plugins → Refresh Plugins**. Wait for the plugin venv, then open **Partsfinder** from that menu (or the toolbar). On KiCad 11+ a schematic toolbar action is also registered.

Index files: [`repository.json`](repository.json), [`packages.json`](packages.json). Package source metadata: [`pcm/metadata.json`](pcm/metadata.json).

### Build / refresh the repository index

After changing the plugin, regenerate the zip and update hashes:

```bash
cd /path/to/partsfinder
./scripts/build_pcm_package.sh
```

This writes:

- `pcm/packages/partsfinder-*-pcm.zip` (downloaded by PCM via the GitHub raw URL)
- `packages.json` and `repository.json` (sha256 + timestamps)
- `dist/partsfinder-*-pcm.zip` (local copy)

Commit and push those files so the repository URL stays valid.

### Install from file

**Plugin and Content Manager** → **Install from File…** → choose `dist/partsfinder-*-pcm.zip` (or the copy under `pcm/packages/`).

### Dev / manual plugin-dir install

```bash
./scripts/install_kicad_plugin.sh
# or: ./scripts/install_kicad_plugin.sh --editable
# KiCad 11 plugins dir:
# KICAD_VERSION=11.0 ./scripts/install_kicad_plugin.sh
```

Default path: `~/.local/share/KiCad/10.0/plugins/com.github.Supermagnum.partsfinder/`.

Override with `KICAD_PLUGINS_DIR` or `KICAD_VERSION` if needed.

## Workflow

1. In the schematic editor, **select exactly one** capacitor, resistor, inductor, diode, or LED (or one passive plus non-passives — the tool picks the single C/R/L/D/LED).
2. Press **Ctrl+C**. KiCad puts the symbol s-expression on the clipboard (original UUID included).
3. Run **Partsfinder** from the toolbar (PCB editor on KiCad 10; schematic editor on KiCad 11+), or `python -m partsfinder`.
4. Confirm Value (electrical value, or MPN keyword for diodes/LEDs), set filters (voltage, RF/high-Q, current/DCR, package, color, hide out-of-stock, etc.), click **Search**.
5. Select a row. Resolve the footprint if needed (**Choose from libraries…** uses your `fp-lib-table`).
6. **Save the schematic in KiCad** before accepting.
7. Click **Accept selected**. The tool writes only that symbol’s properties on disk.
8. In the schematic editor: **File → Revert** so the editor reloads the file. Unsaved editor changes will be discarded — that is why you must save first.

Nothing is written until you Accept. When launched from KiCad, the plugin tries to take the project directory via IPC (`get_schematic` on 11+, else open board); write-back still matches the clipboard symbol UUID in `.kicad_sch`.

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

In the Partsfinder window, click **API keys…** to set DigiKey client ID/secret and Mouser API key. Values are written to `~/.config/partsfinder/config.json` (mode `0600` when possible). Never commit keys into this repo.

You can also create the file by hand (`~/.config/partsfinder/config.json` or `~/.partsfinder.json`):

```json
{
  "digikey_client_id": "YOUR_CLIENT_ID",
  "digikey_client_secret": "YOUR_CLIENT_SECRET",
  "digikey_sandbox": false,
  "mouser_api_key": "YOUR_MOUSER_KEY",
  "cache_dir": "~/.cache/partsfinder"
}
```

Nested form is also accepted (`digikey.client_id`, `mouser.api_key`).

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
- **KiCad 10 has no schematic IPC toolbar / context menu.** Look under **PCB editor → Tools → External Plugins** (not schematic Tools, not component right-click). Selection still uses Ctrl+C in the schematic; write-back edits `.kicad_sch` on disk.
- **Non-standard packages** (1111, custom RF land patterns) need a footprint you provide — generate one or import from SnapEDA / manufacturer data.
- Multi-unit / multi-select: select a single C or R (or clear extras) before Ctrl+C if more than one passive is on the clipboard.

## Development

```bash
source .venv/bin/activate
pytest -q
./scripts/install_kicad_plugin.sh --editable
./scripts/build_pcm_package.sh
```

Write-back tests copy a real schematic into a temporary directory; they never modify your live project. Manual demos use `tests/tmp/` (gitignored).
