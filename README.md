Build a KiCad schematic tool for choosing capacitors. Work in steps and stop after each one so I can approve it before you go on.

## What it does
1. I select a capacitor symbol in the KiCad schematic editor.
2. A dialog opens with the capacitance already filled in from the symbol's Value field (I can edit it). I enter:
   - Minimum voltage rating (V)
   - RF / high-Q (checkbox): only accept C0G/NP0 dielectric, and rank parts sold as RF/high-Q/microwave first
   - Ceramic only (checkbox, on by default)
   - Footprint size (e.g. 0402, 0603, 1111)
3. The tool searches free part APIs and shows matches in a table: MPN, manufacturer, capacitance, voltage, dielectric, package, stock, price, source, and a datasheet link.
4. When I accept a row, the tool writes these into that symbol: the Footprint field, plus fields for MPN, Manufacturer, and the distributor part number (LCSC / DigiKey / Mouser). Nothing changes until I accept a row.

## Footprint size rule (important)
The size I enter is the SMALLEST allowed. Show parts in that size first, then sizes that are about the same or slightly bigger, ranked by how close their area is. Never show anything smaller. Example: I enter 1111, so I see 1111 first, then the nearest sizes above it (1210, then 1812), and never 0805 or 0603.
Use a table of real dimensions in mm, not the size code, to sort: 01005=0.4x0.2, 0201=0.6x0.3, 0402=1.0x0.5, 0603=1.6x0.8, 0805=2.0x1.25, 1206=3.2x1.6, 1111=2.8x2.8, 1210=3.2x2.5, 1812=4.5x3.2, 2220=5.7x5.0. Show at most the entered size plus the next 2 larger sizes.

## Footprint mapping
Map package to KiCad's standard library: 0402 -> Capacitor_SMD:C_0402_1005Metric, 0603 -> Capacitor_SMD:C_0603_1608Metric, and so on. Check every name against the installed KiCad library; don't guess. 1111 (ATC / Passive Plus RF style) is NOT in the standard library. If no matching footprint exists, say so in the dialog and let me choose one from my own library. Never invent a footprint name.

## KiCad constraints (verify these first, before writing code)
- Target KiCad 10 on Linux Mint. Python packages must be installed in a venv (not conda).
- KiCad 10's IPC API (kicad-python / kipy) can read schematic data but, as far as I know, cannot edit an open schematic, and the old SWIG action plugins only run in the PCB editor. Check the current KiCad 10 IPC docs (dev-docs.kicad.org) and tell me what's actually possible before choosing an approach.
- If live schematic editing isn't possible, use this fallback:
  - Selection: I select the symbol and press Ctrl+C. KiCad puts the symbol's s-expression on the clipboard. Read the reference, value, footprint and symbol UUID from it.
  - Writing: find that UUID in the project's .kicad_sch files and edit only that symbol's fields. Make a .bak backup first. Preserve formatting and every other byte of the file. Use kiutils or careful s-expression editing; no regex rewrites of the whole file.
  - Warn me to save the schematic before accepting a part, and tell me to use File > Revert afterwards so KiCad reloads the file.

## Part sources
1. jlcsearch (free, no key, community index of in-stock JLCPCB/LCSC parts). Read the source at github.com/tscircuit/jlcsearch to confirm these details:
   - GET https://jlcsearch.tscircuit.com/capacitors/list.json?capacitance=<farads>&package=<code>
   - Capacitance is in farads (e.g. 1e-11 for 10 pF) and matches within ±0.01%. The response key is "capacitors". It returns at most 100 rows, sorted by stock.
   - Row fields include lcsc, mfr, description, stock, price1, voltage_rating, package, temperature_coefficient, capacitor_type, is_basic, attributes.
   - There is no voltage filter on the server, so filter voltage, dielectric and ceramic type locally. Make one request per allowed package size.
2. DigiKey Product Information API v4 (optional; free client ID and secret, OAuth client-credentials flow). Do a keyword search and filter locally on the returned parameters (Capacitance, Voltage - Rated, Temperature Coefficient, Package / Case, Applications).
3. Mouser Search API (optional; free key). Keyword search only, so parse voltage, dielectric and package out of the Description field and filter locally.
Keys go in a config file outside the repo, never hard-coded. Skip any source whose key is missing. Cache responses and respect rate limits (Mouser allows under 30 requests per minute).

## Ranking
Must match: exact capacitance, voltage >= minimum, ceramic, C0G/NP0 when RF is checked, package within the size rule.
Then sort by: closest package size, RF/high-Q series first (if RF is checked), in stock, lowest price.

## Steps
1. Check the KiCad 10 API facts above and propose the selection and writing method. Stop for my approval.
2. Write the search module with unit tests against saved API responses. Stop.
3. Build the dialog. Stop.
4. Add the schematic write-back, tested on a copy of a real project. Stop.
5. Write a README covering install, API key setup, and the workflow.

Build a KiCad schematic tool for choosing capacitors. Work in steps and stop after each one so I can approve it before you go on.

## What it does
1. I select a capacitor symbol in the KiCad schematic editor.
2. A dialog opens with the capacitance already filled in from the symbol's Value field (I can edit it). I enter:
   - Minimum voltage rating (V)
   - RF / high-Q (checkbox): only accept C0G/NP0 dielectric, and rank parts sold as RF/high-Q/microwave first
   - Ceramic only (checkbox, on by default)
   - Footprint size (e.g. 0402, 0603, 1111)
3. The tool searches free part APIs and shows matches in a table: MPN, manufacturer, capacitance, voltage, dielectric, package, stock, price, source, and a datasheet link.
4. When I accept a row, the tool writes these into that symbol: the Footprint field, plus fields for MPN, Manufacturer, and the distributor part number (LCSC / DigiKey / Mouser). Nothing changes until I accept a row.

## Footprint size rule (important)
The size I enter is the SMALLEST allowed. Show parts in that size first, then sizes that are about the same or slightly bigger, ranked by how close their area is. Never show anything smaller. Example: I enter 1111, so I see 1111 first, then the nearest sizes above it (1210, then 1812), and never 0805 or 0603.
Use a table of real dimensions in mm, not the size code, to sort: 01005=0.4x0.2, 0201=0.6x0.3, 0402=1.0x0.5, 0603=1.6x0.8, 0805=2.0x1.25, 1206=3.2x1.6, 1111=2.8x2.8, 1210=3.2x2.5, 1812=4.5x3.2, 2220=5.7x5.0. Show at most the entered size plus the next 2 larger sizes.

## Footprint mapping
Map package to KiCad's standard library: 0402 -> Capacitor_SMD:C_0402_1005Metric, 0603 -> Capacitor_SMD:C_0603_1608Metric, and so on. Check every name against the installed KiCad library; don't guess. 1111 (ATC / Passive Plus RF style) is NOT in the standard library. If no matching footprint exists, say so in the dialog and let me choose one from my own library. Never invent a footprint name.

## KiCad constraints (verify these first, before writing code)
- Target KiCad 10 on Linux Mint. Python packages must be installed in a venv (not conda).
- KiCad 10's IPC API (kicad-python / kipy) can read schematic data but, as far as I know, cannot edit an open schematic, and the old SWIG action plugins only run in the PCB editor. Check the current KiCad 10 IPC docs (dev-docs.kicad.org) and tell me what's actually possible before choosing an approach.
- If live schematic editing isn't possible, use this fallback:
  - Selection: I select the symbol and press Ctrl+C. KiCad puts the symbol's s-expression on the clipboard. Read the reference, value, footprint and symbol UUID from it.
  - Writing: find that UUID in the project's .kicad_sch files and edit only that symbol's fields. Make a .bak backup first. Preserve formatting and every other byte of the file. Use kiutils or careful s-expression editing; no regex rewrites of the whole file.
  - Warn me to save the schematic before accepting a part, and tell me to use File > Revert afterwards so KiCad reloads the file.

## Part sources
1. jlcsearch (free, no key, community index of in-stock JLCPCB/LCSC parts). Read the source at github.com/tscircuit/jlcsearch to confirm these details:
   - GET https://jlcsearch.tscircuit.com/capacitors/list.json?capacitance=<farads>&package=<code>
   - Capacitance is in farads (e.g. 1e-11 for 10 pF) and matches within ±0.01%. The response key is "capacitors". It returns at most 100 rows, sorted by stock.
   - Row fields include lcsc, mfr, description, stock, price1, voltage_rating, package, temperature_coefficient, capacitor_type, is_basic, attributes.
   - There is no voltage filter on the server, so filter voltage, dielectric and ceramic type locally. Make one request per allowed package size.
2. DigiKey Product Information API v4 (optional; free client ID and secret, OAuth client-credentials flow). Do a keyword search and filter locally on the returned parameters (Capacitance, Voltage - Rated, Temperature Coefficient, Package / Case, Applications).
3. Mouser Search API (optional; free key). Keyword search only, so parse voltage, dielectric and package out of the Description field and filter locally.
Keys go in a config file outside the repo, never hard-coded. Skip any source whose key is missing. Cache responses and respect rate limits (Mouser allows under 30 requests per minute).

## Ranking
Must match: exact capacitance, voltage >= minimum, ceramic, C0G/NP0 when RF is checked, package within the size rule.
Then sort by: closest package size, RF/high-Q series first (if RF is checked), in stock, lowest price.

## Steps
1. Check the KiCad 10 API facts above and propose the selection and writing method. Stop for my approval.
2. Write the search module with unit tests against saved API responses. Stop.
3. Build the dialog. Stop.
4. Add the schematic write-back, tested on a copy of a real project. Stop.
5. Write a README covering install, API key setup, and the workflow.
