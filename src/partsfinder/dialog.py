"""Tkinter dialog for capacitor / resistor / inductor / diode / LED selection."""

from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Callable

from partsfinder.clipboard import (
    ClipboardSymbol,
    parse_clipboard_symbols,
    read_clipboard_text,
    select_passive_symbol,
)
from partsfinder.config import (
    ApiConfig,
    load_config,
    preferred_config_path,
    save_config,
)
from partsfinder.footprints import find_smd_footprint
from partsfinder.fp_lib_table import (
    find_project_dir,
    is_configured_footprint,
    list_configured_footprints,
    resolve_mod_file_to_lib_id,
)
from partsfinder.models import (
    CapacitorQuery,
    DiodeQuery,
    InductorQuery,
    LedQuery,
    PartMatch,
    ResistorQuery,
)
from partsfinder.part_type import PartKind
from partsfinder.search import PartSearch
from partsfinder.values import (
    parse_capacitance_farads,
    parse_inductance_henries,
    parse_resistance_ohms,
)


@dataclass
class AcceptResult:
    symbol: ClipboardSymbol
    part: PartMatch
    footprint: str
    """KiCad footprint lib_id chosen for write-back."""


OnAccept = Callable[[AcceptResult], None]


class PartsFinderDialog(tk.Tk):
    def __init__(
        self,
        *,
        searcher: PartSearch | None = None,
        initial_clipboard: str | None = None,
        on_accept: OnAccept | None = None,
        project_dir: Path | None = None,
        enable_writeback: bool = True,
    ) -> None:
        super().__init__()
        self.title("Partsfinder")
        self.geometry("1100x640")
        self.searcher = searcher or PartSearch()
        self.on_accept = on_accept
        self.enable_writeback = enable_writeback
        self.symbol: ClipboardSymbol | None = None
        self.matches: list[PartMatch] = []
        self.project_dir: Path | None = project_dir
        self._file_snapshot = None
        self._footprint_override = tk.StringVar(value="")
        self._status = tk.StringVar(value="")
        self._build()
        if initial_clipboard is not None:
            self._load_clipboard_text(initial_clipboard)
        else:
            self.reload_clipboard()

    def _build(self) -> None:
        top = ttk.Frame(self, padding=8)
        top.pack(fill=tk.X)

        ttk.Button(top, text="Reload clipboard", command=self.reload_clipboard).pack(
            side=tk.LEFT
        )
        ttk.Button(top, text="API keys…", command=self.open_api_settings).pack(
            side=tk.LEFT, padx=(8, 0)
        )
        self.sym_label = ttk.Label(top, text="No symbol loaded")
        self.sym_label.pack(side=tk.LEFT, padx=12)
        self._api_status = ttk.Label(top, text="")
        self._api_status.pack(side=tk.RIGHT)
        self._refresh_api_status()

        form = ttk.LabelFrame(self, text="Search", padding=8)
        form.pack(fill=tk.X, padx=8, pady=4)

        self.value_var = tk.StringVar()
        self.package_var = tk.StringVar(value="0402")
        self.min_voltage_var = tk.StringVar(value="50")
        self.min_power_var = tk.StringVar(value="0.063")
        self.max_tol_var = tk.StringVar(value="1")
        self.res_min_voltage_var = tk.StringVar(value="")
        self.max_tcr_var = tk.StringVar(value="")
        self.ceramic_var = tk.BooleanVar(value=True)
        self.rf_var = tk.BooleanVar(value=False)
        self.thin_film_var = tk.BooleanVar(value=False)
        self.smd_only_var = tk.BooleanVar(value=True)
        self.ind_min_current_var = tk.StringVar(value="0")
        self.ind_max_dcr_var = tk.StringVar(value="")
        self.ind_max_tol_var = tk.StringVar(value="20")
        self.ind_smd_only_var = tk.BooleanVar(value=True)
        self.diode_min_vr_var = tk.StringVar(value="0")
        self.diode_min_if_var = tk.StringVar(value="0")
        self.diode_schottky_var = tk.BooleanVar(value=False)
        self.diode_zener_var = tk.BooleanVar(value=False)
        self.led_color_var = tk.StringVar(value="")
        self.hide_oos_var = tk.BooleanVar(value=True)

        row0 = ttk.Frame(form)
        row0.pack(fill=tk.X, pady=2)
        ttk.Label(row0, text="Value").pack(side=tk.LEFT)
        ttk.Entry(row0, textvariable=self.value_var, width=12).pack(side=tk.LEFT, padx=4)
        ttk.Label(row0, text="Min package").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(row0, textvariable=self.package_var, width=8).pack(side=tk.LEFT, padx=4)
        ttk.Checkbutton(
            row0, text="Hide out-of-stock", variable=self.hide_oos_var
        ).pack(side=tk.LEFT, padx=12)

        self.cap_frame = ttk.Frame(form)
        ttk.Label(self.cap_frame, text="Min voltage (V)").pack(side=tk.LEFT)
        ttk.Entry(self.cap_frame, textvariable=self.min_voltage_var, width=8).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Checkbutton(self.cap_frame, text="Ceramic only", variable=self.ceramic_var).pack(
            side=tk.LEFT, padx=8
        )
        ttk.Checkbutton(self.cap_frame, text="RF / high-Q (C0G/NP0)", variable=self.rf_var).pack(
            side=tk.LEFT, padx=8
        )

        self.res_frame = ttk.Frame(form)
        res_row1 = ttk.Frame(self.res_frame)
        res_row1.pack(fill=tk.X)
        ttk.Label(res_row1, text="Min power (W)").pack(side=tk.LEFT)
        ttk.Entry(res_row1, textvariable=self.min_power_var, width=8).pack(side=tk.LEFT, padx=4)
        ttk.Label(res_row1, text="Max tolerance (%)").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(res_row1, textvariable=self.max_tol_var, width=6).pack(side=tk.LEFT, padx=4)
        ttk.Label(res_row1, text="Min voltage (V, opt)").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(res_row1, textvariable=self.res_min_voltage_var, width=6).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Label(res_row1, text="Max TCR (ppm/°C, opt)").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(res_row1, textvariable=self.max_tcr_var, width=6).pack(side=tk.LEFT, padx=4)
        res_row2 = ttk.Frame(self.res_frame)
        res_row2.pack(fill=tk.X, pady=2)
        ttk.Checkbutton(res_row2, text="Thin film only", variable=self.thin_film_var).pack(
            side=tk.LEFT, padx=8
        )
        ttk.Checkbutton(res_row2, text="SMD chip only", variable=self.smd_only_var).pack(
            side=tk.LEFT, padx=8
        )

        self.ind_frame = ttk.Frame(form)
        ind_row1 = ttk.Frame(self.ind_frame)
        ind_row1.pack(fill=tk.X)
        ttk.Label(ind_row1, text="Min current (A)").pack(side=tk.LEFT)
        ttk.Entry(ind_row1, textvariable=self.ind_min_current_var, width=8).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Label(ind_row1, text="Max DCR (Ω, opt)").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(ind_row1, textvariable=self.ind_max_dcr_var, width=8).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Label(ind_row1, text="Max tolerance (%)").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(ind_row1, textvariable=self.ind_max_tol_var, width=6).pack(
            side=tk.LEFT, padx=4
        )
        ind_row2 = ttk.Frame(self.ind_frame)
        ind_row2.pack(fill=tk.X, pady=2)
        ttk.Checkbutton(ind_row2, text="SMD only", variable=self.ind_smd_only_var).pack(
            side=tk.LEFT, padx=8
        )

        self.diode_frame = ttk.Frame(form)
        diode_row1 = ttk.Frame(self.diode_frame)
        diode_row1.pack(fill=tk.X)
        ttk.Label(diode_row1, text="Min Vr (V)").pack(side=tk.LEFT)
        ttk.Entry(diode_row1, textvariable=self.diode_min_vr_var, width=8).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Label(diode_row1, text="Min If (A)").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(diode_row1, textvariable=self.diode_min_if_var, width=8).pack(
            side=tk.LEFT, padx=4
        )
        diode_row2 = ttk.Frame(self.diode_frame)
        diode_row2.pack(fill=tk.X, pady=2)
        ttk.Checkbutton(diode_row2, text="Schottky only", variable=self.diode_schottky_var).pack(
            side=tk.LEFT, padx=8
        )
        ttk.Checkbutton(diode_row2, text="Zener only", variable=self.diode_zener_var).pack(
            side=tk.LEFT, padx=8
        )

        self.led_frame = ttk.Frame(form)
        ttk.Label(self.led_frame, text="Color (opt)").pack(side=tk.LEFT)
        ttk.Entry(self.led_frame, textvariable=self.led_color_var, width=12).pack(
            side=tk.LEFT, padx=4
        )

        self.search_btn = ttk.Button(form, text="Search", command=self.start_search)
        self.search_btn.pack(anchor=tk.W, pady=6)

        fp = ttk.LabelFrame(self, text="Footprint", padding=8)
        fp.pack(fill=tk.X, padx=8, pady=4)
        self.fp_status = ttk.Label(fp, text="Select a package / row to resolve footprint.")
        self.fp_status.pack(anchor=tk.W)
        fp_row = ttk.Frame(fp)
        fp_row.pack(fill=tk.X, pady=4)
        ttk.Label(fp_row, text="Override").pack(side=tk.LEFT)
        ttk.Entry(fp_row, textvariable=self._footprint_override, width=48).pack(
            side=tk.LEFT, padx=4
        )
        ttk.Button(fp_row, text="Choose from libraries…", command=self._browse_footprint).pack(
            side=tk.LEFT
        )

        table_frame = ttk.Frame(self, padding=8)
        table_frame.pack(fill=tk.BOTH, expand=True)
        cols = (
            "mpn",
            "mfr",
            "value",
            "voltage",
            "dielectric",
            "package",
            "stock",
            "price",
            "source",
            "datasheet",
        )
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", height=16)
        headings = {
            "mpn": "MPN",
            "mfr": "Manufacturer",
            "value": "Value",
            "voltage": "Voltage/Current",
            "dielectric": "Dielectric/TCR/DCR",
            "package": "Package",
            "stock": "Stock",
            "price": "Price",
            "source": "Source",
            "datasheet": "Datasheet",
        }
        widths = {
            "mpn": 160,
            "mfr": 120,
            "value": 70,
            "voltage": 70,
            "dielectric": 100,
            "package": 70,
            "stock": 70,
            "price": 70,
            "source": 80,
            "datasheet": 160,
        }
        for c in cols:
            self.tree.heading(c, text=headings[c])
            self.tree.column(c, width=widths[c], stretch=True)
        scroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self._on_select_row)
        self.tree.bind("<Double-1>", self._open_datasheet)
        self.tree.tag_configure("oos", foreground="#888888")


        bottom = ttk.Frame(self, padding=8)
        bottom.pack(fill=tk.X)
        ttk.Label(bottom, textvariable=self._status).pack(side=tk.LEFT)
        ttk.Button(bottom, text="Accept selected", command=self.accept_selected).pack(
            side=tk.RIGHT
        )
        ttk.Label(
            bottom,
            text="Nothing is written until you Accept. Save the schematic first; File > Revert after write-back.",
        ).pack(side=tk.RIGHT, padx=12)

        self.cap_frame.pack_forget()
        self.res_frame.pack_forget()

    def _refresh_api_status(self) -> None:
        cfg = getattr(self.searcher, "config", None) or load_config()
        parts: list[str] = ["jlcsearch"]
        if cfg.digikey_enabled:
            parts.append("DigiKey")
        if cfg.mouser_enabled:
            parts.append("Mouser")
        self._api_status.configure(text="Sources: " + ", ".join(parts))

    def open_api_settings(self) -> None:
        """Modal dialog to edit DigiKey / Mouser keys (saved outside the repo)."""
        cfg = getattr(self.searcher, "config", None) or load_config()
        win = tk.Toplevel(self)
        win.title("Partsfinder API keys")
        win.transient(self)
        win.grab_set()
        body = ttk.Frame(win, padding=12)
        body.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            body,
            text=(
                "Keys are stored in "
                f"{preferred_config_path()} "
                "(outside the repo). jlcsearch needs no key."
            ),
            wraplength=420,
        ).pack(anchor=tk.W, pady=(0, 8))

        digikey_id = tk.StringVar(value=cfg.digikey_client_id or "")
        digikey_secret = tk.StringVar(value=cfg.digikey_client_secret or "")
        digikey_sandbox = tk.BooleanVar(value=cfg.digikey_sandbox)
        mouser_key = tk.StringVar(value=cfg.mouser_api_key or "")

        grid = ttk.Frame(body)
        grid.pack(fill=tk.X)
        ttk.Label(grid, text="DigiKey client ID").grid(row=0, column=0, sticky=tk.W, pady=2)
        ttk.Entry(grid, textvariable=digikey_id, width=48).grid(
            row=0, column=1, sticky=tk.EW, padx=6, pady=2
        )
        ttk.Label(grid, text="DigiKey client secret").grid(
            row=1, column=0, sticky=tk.W, pady=2
        )
        ttk.Entry(grid, textvariable=digikey_secret, width=48, show="*").grid(
            row=1, column=1, sticky=tk.EW, padx=6, pady=2
        )
        ttk.Checkbutton(
            grid, text="DigiKey sandbox API", variable=digikey_sandbox
        ).grid(row=2, column=1, sticky=tk.W, pady=2)
        ttk.Label(grid, text="Mouser API key").grid(row=3, column=0, sticky=tk.W, pady=2)
        ttk.Entry(grid, textvariable=mouser_key, width=48, show="*").grid(
            row=3, column=1, sticky=tk.EW, padx=6, pady=2
        )
        grid.columnconfigure(1, weight=1)

        btns = ttk.Frame(body)
        btns.pack(fill=tk.X, pady=(12, 0))

        def on_save() -> None:
            updated = ApiConfig(
                digikey_client_id=digikey_id.get().strip() or None,
                digikey_client_secret=digikey_secret.get().strip() or None,
                digikey_sandbox=bool(digikey_sandbox.get()),
                mouser_api_key=mouser_key.get().strip() or None,
                cache_dir=cfg.cache_dir,
            )
            path = save_config(updated)
            self.searcher = PartSearch(config=updated)
            self._refresh_api_status()
            self._status.set(f"API keys saved to {path}")
            win.destroy()

        def on_clear() -> None:
            if not messagebox.askyesno(
                "Clear API keys",
                "Remove DigiKey and Mouser keys from the config file?",
                parent=win,
            ):
                return
            updated = ApiConfig(cache_dir=cfg.cache_dir)
            path = save_config(updated)
            self.searcher = PartSearch(config=updated)
            self._refresh_api_status()
            self._status.set(f"API keys cleared in {path}")
            win.destroy()

        ttk.Button(btns, text="Save", command=on_save).pack(side=tk.RIGHT)
        ttk.Button(btns, text="Cancel", command=win.destroy).pack(side=tk.RIGHT, padx=6)
        ttk.Button(btns, text="Clear keys", command=on_clear).pack(side=tk.LEFT)

        win.wait_window()

    def reload_clipboard(self) -> None:
        try:
            text = read_clipboard_text()
        except tk.TclError:
            messagebox.showerror("Clipboard", "Could not read the clipboard.")
            return
        self._load_clipboard_text(text)

    def _load_clipboard_text(self, text: str) -> None:
        symbols = parse_clipboard_symbols(text)
        symbol, err = select_passive_symbol(symbols)
        if err or symbol is None:
            self.symbol = None
            self.sym_label.configure(text=err or "No symbol")
            self._status.set(err or "")
            return
        self.symbol = symbol
        if self.project_dir is None:
            self.project_dir = find_project_dir(project_name=symbol.project or None)
        self._file_snapshot = None
        if self.project_dir is not None:
            from partsfinder.writeback import snapshot_for_symbol

            self._file_snapshot = snapshot_for_symbol(self.project_dir, symbol)
        self.value_var.set(symbol.value)
        self.sym_label.configure(
            text=f"{symbol.reference}  {symbol.value}  [{symbol.lib_id}]  uuid={symbol.uuid[:8]}…"
        )
        self._show_kind_fields(symbol.kind)
        self._status.set(f"Loaded {symbol.reference} from clipboard ({len(symbols)} symbol(s) on clipboard).")
        self._refresh_footprint_status(self.package_var.get().strip())

    def _show_kind_fields(self, kind: PartKind) -> None:
        self.cap_frame.pack_forget()
        self.res_frame.pack_forget()
        self.ind_frame.pack_forget()
        self.diode_frame.pack_forget()
        self.led_frame.pack_forget()
        self.search_btn.pack_forget()
        if kind == PartKind.CAPACITOR:
            self.cap_frame.pack(fill=tk.X, pady=2)
        elif kind == PartKind.RESISTOR:
            self.res_frame.pack(fill=tk.X, pady=2)
        elif kind == PartKind.INDUCTOR:
            self.ind_frame.pack(fill=tk.X, pady=2)
        elif kind == PartKind.DIODE:
            self.diode_frame.pack(fill=tk.X, pady=2)
        elif kind == PartKind.LED:
            self.led_frame.pack(fill=tk.X, pady=2)
        self.search_btn.pack(anchor=tk.W, pady=6)

    def start_search(self) -> None:
        if self.symbol is None:
            messagebox.showwarning(
                "Search",
                "Load a capacitor, resistor, inductor, diode, or LED from the clipboard first.",
            )
            return
        self._status.set("Searching…")
        self.tree.delete(*self.tree.get_children())
        self.matches = []
        args = self._build_query()
        if args is None:
            return

        def worker() -> None:
            try:
                kind = self.symbol.kind if self.symbol else None
                if kind == PartKind.CAPACITOR:
                    results = self.searcher.search_capacitors(args)  # type: ignore[arg-type]
                elif kind == PartKind.INDUCTOR:
                    results = self.searcher.search_inductors(args)  # type: ignore[arg-type]
                elif kind == PartKind.DIODE:
                    results = self.searcher.search_diodes(args)  # type: ignore[arg-type]
                elif kind == PartKind.LED:
                    results = self.searcher.search_leds(args)  # type: ignore[arg-type]
                else:
                    results = self.searcher.search_resistors(args)  # type: ignore[arg-type]
                self.after(0, lambda: self._show_results(results))
            except Exception as exc:  # noqa: BLE001 - surface to UI
                self.after(0, lambda: self._search_failed(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _build_query(
        self,
    ) -> CapacitorQuery | ResistorQuery | InductorQuery | DiodeQuery | LedQuery | None:
        assert self.symbol is not None
        package = self.package_var.get().strip()
        if not package:
            messagebox.showerror(
                "Search",
                "Enter a package (e.g. 0402, SOD-123, SMA).",
            )
            return None
        try:
            if self.symbol.kind == PartKind.CAPACITOR:
                cap = parse_capacitance_farads(self.value_var.get())
                return CapacitorQuery(
                    capacitance_farads=cap,
                    min_voltage=float(self.min_voltage_var.get()),
                    package_min=package,
                    ceramic_only=self.ceramic_var.get(),
                    rf_high_q=self.rf_var.get(),
                    hide_out_of_stock=self.hide_oos_var.get(),
                )
            if self.symbol.kind == PartKind.INDUCTOR:
                henries = parse_inductance_henries(self.value_var.get())
                max_dcr_raw = self.ind_max_dcr_var.get().strip()
                return InductorQuery(
                    inductance_henries=henries,
                    package_min=package,
                    min_current_a=float(self.ind_min_current_var.get() or "0"),
                    max_dcr_ohms=float(max_dcr_raw) if max_dcr_raw else None,
                    max_tolerance_percent=float(self.ind_max_tol_var.get()),
                    smd_only=self.ind_smd_only_var.get(),
                    hide_out_of_stock=self.hide_oos_var.get(),
                )
            if self.symbol.kind == PartKind.DIODE:
                return DiodeQuery(
                    package=package,
                    keyword=self.value_var.get().strip(),
                    min_reverse_voltage=float(self.diode_min_vr_var.get() or "0"),
                    min_forward_current=float(self.diode_min_if_var.get() or "0"),
                    schottky_only=self.diode_schottky_var.get(),
                    zener_only=self.diode_zener_var.get(),
                    hide_out_of_stock=self.hide_oos_var.get(),
                )
            if self.symbol.kind == PartKind.LED:
                return LedQuery(
                    package_min=package,
                    keyword=self.value_var.get().strip(),
                    color=self.led_color_var.get().strip(),
                    hide_out_of_stock=self.hide_oos_var.get(),
                )
            ohms = parse_resistance_ohms(self.value_var.get())
            min_v_raw = self.res_min_voltage_var.get().strip()
            max_tcr_raw = self.max_tcr_var.get().strip()
            return ResistorQuery(
                resistance_ohms=ohms,
                min_power_w=float(self.min_power_var.get()),
                package_min=package,
                max_tolerance_percent=float(self.max_tol_var.get()),
                min_voltage=float(min_v_raw) if min_v_raw else None,
                max_tcr_ppm=float(max_tcr_raw) if max_tcr_raw else None,
                thin_film=self.thin_film_var.get(),
                smd_chip_only=self.smd_only_var.get(),
                hide_out_of_stock=self.hide_oos_var.get(),
            )
        except ValueError as exc:
            messagebox.showerror("Search", str(exc))
            return None

    def _search_failed(self, exc: Exception) -> None:
        self._status.set("Search failed")
        messagebox.showerror("Search", str(exc))

    def _show_results(self, results: list[PartMatch]) -> None:
        self.matches = results
        for i, p in enumerate(results):
            ds = p.datasheet_url or ""
            if p.kind == PartKind.RESISTOR:
                voltage = "unknown" if p.voltage is None else f"{p.voltage:g}"
                dielectric = (
                    "unknown"
                    if p.tcr_ppm is None and not p.dielectric
                    else (f"±{p.tcr_ppm:g} ppm" if p.tcr_ppm is not None else (p.dielectric or ""))
                )
            elif p.kind == PartKind.INDUCTOR:
                voltage = "unknown" if p.current_a is None else f"{p.current_a:g}A"
                if p.dcr_ohms is None and p.tolerance_percent is None:
                    dielectric = "unknown"
                else:
                    bits = []
                    if p.dcr_ohms is not None:
                        bits.append(f"{p.dcr_ohms:g}Ω")
                    if p.tolerance_percent is not None:
                        bits.append(f"±{p.tolerance_percent:g}%")
                    dielectric = " ".join(bits)
            elif p.kind == PartKind.DIODE:
                voltage = "unknown" if p.voltage is None else f"{p.voltage:g}V"
                bits = []
                if p.current_a is not None:
                    bits.append(f"{p.current_a:g}A")
                if p.is_schottky:
                    bits.append("Schottky")
                elif p.is_zener:
                    bits.append("Zener")
                elif p.dielectric:
                    bits.append(p.dielectric)
                dielectric = " ".join(bits) if bits else "unknown"
            elif p.kind == PartKind.LED:
                voltage = (
                    "unknown"
                    if p.forward_voltage is None
                    else f"{p.forward_voltage:g}V"
                )
                bits = []
                if p.color:
                    bits.append(p.color)
                if p.wavelength_nm is not None:
                    bits.append(f"{p.wavelength_nm:g}nm")
                dielectric = " ".join(bits) if bits else "unknown"
            else:
                voltage = "unknown" if p.voltage is None else f"{p.voltage:g}"
                dielectric = p.dielectric or "unknown"
            tags = ()
            if (p.stock or 0) <= 0:
                tags = ("oos",)
            self.tree.insert(
                "",
                tk.END,
                iid=str(i),
                values=(
                    p.mpn,
                    p.manufacturer,
                    p.display_value(),
                    voltage,
                    dielectric,
                    p.package or "",
                    "" if p.stock is None else str(p.stock),
                    "" if p.price is None else f"{p.price:.4g}",
                    p.source,
                    ds,
                ),
                tags=tags,
            )
        self._status.set(f"{len(results)} match(es)")
        self._refresh_footprint_status(self.package_var.get().strip())

    def _selected_part(self) -> PartMatch | None:
        sel = self.tree.selection()
        if not sel:
            return None
        idx = int(sel[0])
        if 0 <= idx < len(self.matches):
            return self.matches[idx]
        return None

    def _on_select_row(self, _event: object = None) -> None:
        part = self._selected_part()
        if part and part.package:
            self._refresh_footprint_status(part.package)

    def _refresh_footprint_status(self, package: str) -> None:
        if self.symbol is None:
            return
        from partsfinder.packages import normalize_package_code

        code = normalize_package_code(package) or package
        mapping = find_smd_footprint(
            self.symbol.kind,
            code,
            project_dir=self.project_dir,
            project_name=self.symbol.project or None,
        )
        if mapping.lib_id:
            self.fp_status.configure(text=f"Configured library footprint: {mapping.lib_id}")
            if not self._footprint_override.get().strip():
                self._footprint_override.set(mapping.lib_id)
        else:
            self.fp_status.configure(
                text=(
                    f"No standard footprint for {code} in configured fp-lib-table libraries "
                    f"(looked for: {', '.join(mapping.searched_names)}). "
                    "Choose one from configured libraries."
                )
            )

    def _browse_footprint(self) -> None:
        """Searchable list of LibNickname:FootprintName from global + project fp-lib-table."""
        win = tk.Toplevel(self)
        win.title("Choose footprint")
        win.geometry("640x480")
        filter_var = tk.StringVar()
        ttk.Label(win, text="Filter").pack(anchor=tk.W, padx=8, pady=(8, 0))
        entry = ttk.Entry(win, textvariable=filter_var)
        entry.pack(fill=tk.X, padx=8, pady=4)
        list_frame = ttk.Frame(win)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        scroll = ttk.Scrollbar(list_frame)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        lb = tk.Listbox(list_frame, yscrollcommand=scroll.set)
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.configure(command=lb.yview)
        status = ttk.Label(win, text="Loading…")
        status.pack(anchor=tk.W, padx=8)

        def refresh(_event: object = None) -> None:
            needle = filter_var.get().strip()
            items = list_configured_footprints(
                project_dir=self.project_dir,
                filter_text=needle,
                limit=5000,
            )
            lb.delete(0, tk.END)
            for item in items:
                lb.insert(tk.END, item)
            status.configure(text=f"{len(items)} footprint(s) (configured libraries)")

        def choose(_event: object = None) -> None:
            sel = lb.curselection()
            if not sel:
                return
            lib_id = lb.get(sel[0])
            if not is_configured_footprint(lib_id, project_dir=self.project_dir):
                messagebox.showerror(
                    "Footprint",
                    f"{lib_id} is not in the configured fp-lib-table libraries.",
                    parent=win,
                )
                return
            self._footprint_override.set(lib_id)
            self.fp_status.configure(text=f"Selected: {lib_id}")
            win.destroy()

        entry.bind("<KeyRelease>", refresh)
        lb.bind("<Double-1>", choose)
        ttk.Button(win, text="Use selected", command=choose).pack(pady=8)
        refresh()
        entry.focus_set()

    def _open_datasheet(self, _event: object = None) -> None:
        part = self._selected_part()
        if part and part.datasheet_url:
            webbrowser.open(part.datasheet_url)

    def accept_selected(self) -> None:
        if self.symbol is None:
            messagebox.showwarning("Accept", "No symbol loaded.")
            return
        part = self._selected_part()
        if part is None:
            messagebox.showwarning("Accept", "Select a row first.")
            return
        footprint = self._footprint_override.get().strip()
        if not footprint:
            from partsfinder.packages import normalize_package_code

            code = normalize_package_code(part.package) or (part.package or "")
            mapping = find_smd_footprint(
                self.symbol.kind,
                code,
                project_dir=self.project_dir,
                project_name=self.symbol.project or None,
            )
            footprint = mapping.lib_id or ""
        if not footprint:
            messagebox.showerror(
                "Accept",
                "No footprint selected. This package is not in a configured library; "
                "choose one from configured libraries first.",
            )
            return
        if ":" not in footprint:
            messagebox.showerror(
                "Accept",
                "Footprint must be LibNickname:FootprintName (from fp-lib-table).",
            )
            return
        if not is_configured_footprint(footprint, project_dir=self.project_dir):
            # Allow resolving a pasted path accidentally — only if it maps via tables.
            mapped = resolve_mod_file_to_lib_id(Path(footprint), project_dir=self.project_dir)
            if mapped:
                footprint = mapped
            else:
                messagebox.showerror(
                    "Accept",
                    f"{footprint} is not in the global or project fp-lib-table. "
                    "Add the library in KiCad or choose a configured footprint.",
                )
                return
        if not messagebox.askokcancel(
            "Accept part",
            "Save the schematic in KiCad before write-back.\n"
            "After write-back, use File > Revert to reload (unsaved edits will be lost).\n\n"
            f"{self.symbol.reference}: {part.mpn} / {footprint}\n\n"
            "Continue?",
        ):
            return
        result = AcceptResult(symbol=self.symbol, part=part, footprint=footprint)
        if self.on_accept is not None:
            self.on_accept(result)

        if not self.enable_writeback:
            self._status.set(f"Accepted {part.mpn} (write-back disabled)")
            return

        if self.project_dir is None:
            messagebox.showerror(
                "Write-back",
                "Could not locate the project folder for this symbol. "
                "Pass --project-dir or open from a known project.",
            )
            return

        from partsfinder.sch_edit import SchEditAborted, SchEditError
        from partsfinder.writeback import write_part_to_symbol

        def confirm(hits, n_paths: int) -> bool:
            msg = []
            if len(hits) > 1:
                msg.append(
                    "UUID found in multiple schematic files:\n"
                    + "\n".join(str(p) for p in hits)
                )
            if n_paths > 1:
                msg.append(
                    f"This symbol has {n_paths} sheet instance paths "
                    "(the sheet may be used more than once)."
                )
            msg.append("Write to every affected instance?")
            return bool(messagebox.askyesno("Confirm multi-instance write", "\n\n".join(msg)))

        try:
            wr = write_part_to_symbol(
                project_dir=self.project_dir,
                symbol=self.symbol,
                part=part,
                footprint=footprint,
                snapshot=self._file_snapshot,
                confirm_callback=confirm,
            )
        except SchEditAborted as exc:
            messagebox.showwarning("Write-back cancelled", str(exc))
            return
        except SchEditError as exc:
            messagebox.showerror("Write-back failed", str(exc))
            self._status.set("Write-back failed (backup restored if needed)")
            return

        lines = [f"{c.action}: {c.name}: {c.old_value!r} → {c.new_value!r}" for c in wr.changes]
        warn = "\n".join(wr.warnings)
        messagebox.showinfo(
            "Write-back complete",
            f"Updated {wr.path.name}\nBackup: {wr.backup_path.name}\n\n"
            + "\n".join(lines)
            + ("\n\n" + warn if warn else "")
            + "\n\nIn KiCad: File → Revert to reload from disk "
            "(unsaved editor changes will be discarded).",
        )
        # Refresh snapshot after successful write.
        from partsfinder.writeback import snapshot_for_symbol

        self._file_snapshot = snapshot_for_symbol(self.project_dir, self.symbol)
        self._status.set(f"Wrote {part.mpn} to {wr.path.name}")


def run_dialog(**kwargs: object) -> None:
    app = PartsFinderDialog(**kwargs)  # type: ignore[arg-type]
    app.mainloop()
