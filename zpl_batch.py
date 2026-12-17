"""
Batch print GUI: choose a folder and a printer, send every label
file in the folder to that printer as a RAW job.

Run with:  pythonw zpl_batch.py
"""
import ctypes
import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog

import zpl_core

PROCESS_PER_MONITOR_DPI_AWARE = 2     # PROCESS_DPI_AWARENESS value for shcore
START_GEOMETRY = "640x470"            # first-open size, as before the grid
OUTER_PAD = 10                        # margin around the whole window body
CELL_PAD = {"padx": 4, "pady": 4}     # spacing between grid cells


def enable_high_dpi_awareness():
    """Opt this process into per-monitor DPI awareness on Windows.

    Without it Windows bitmap-stretches the Tk window on scaled displays.
    Does nothing off Windows. Returns False when the API is unavailable
    (for example Windows older than 8.1) instead of raising. Must run
    before the Tk root is created.
    """
    if sys.platform != "win32":
        return False
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(
            PROCESS_PER_MONITOR_DPI_AWARE)
    except (AttributeError, OSError):
        return False
    return True


def parse_extensions(text):
    """'zpl EPL2 .prn' -> ('.zpl', '.epl2', '.prn'), lower-cased."""
    return tuple(
        e if e.startswith(".") else "." + e
        for e in text.lower().split()
    )


def collect_files(folder, exts, recurse):
    """Sorted paths in folder whose lower-cased extension is in exts."""
    out = []
    if recurse:
        for base, _, files in os.walk(folder):
            for fn in files:
                if os.path.splitext(fn)[1].lower() in exts:
                    out.append(os.path.join(base, fn))
    else:
        for fn in os.listdir(folder):
            p = os.path.join(folder, fn)
            if os.path.isfile(p) and os.path.splitext(fn)[1].lower() in exts:
                out.append(p)
    return sorted(out)


def validate_request(folder, printer):
    """Log line explaining why a job cannot start, or None if it may start."""
    if not folder or not os.path.isdir(folder):
        return "! Choose a valid folder first."
    if not printer:
        return "! Choose a printer first."
    return None


class BatchApp:
    def __init__(self, root):
        self.root = root
        root.title("ZPL Batch Print")
        root.geometry(START_GEOMETRY)  # starting size only; user may resize
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        body = ttk.Frame(root, padding=OUTER_PAD)
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)  # entry column takes spare width
        body.rowconfigure(3, weight=1)     # log row takes spare height

        # --- Printer row ---
        ttk.Label(body, text="Printer:").grid(
            row=0, column=0, sticky="w", **CELL_PAD)
        self.printer_var = tk.StringVar()
        self.printer_cb = ttk.Combobox(
            body, textvariable=self.printer_var, state="readonly")
        self.printer_cb.grid(row=0, column=1, sticky="ew", **CELL_PAD)
        ttk.Button(body, text="Refresh", command=self.refresh_printers).grid(
            row=0, column=2, sticky="e", **CELL_PAD)

        # --- Folder row ---
        ttk.Label(body, text="Folder:").grid(
            row=1, column=0, sticky="w", **CELL_PAD)
        self.folder_var = tk.StringVar()
        ttk.Entry(body, textvariable=self.folder_var).grid(
            row=1, column=1, sticky="ew", **CELL_PAD)
        ttk.Button(body, text="Browse...", command=self.pick_folder).grid(
            row=1, column=2, sticky="e", **CELL_PAD)

        # --- Options row ---
        options = ttk.Frame(body)
        options.grid(row=2, column=0, columnspan=3, sticky="w", **CELL_PAD)
        self.recurse_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(options, text="Include subfolders",
                        variable=self.recurse_var).pack(side="left")
        ttk.Label(options, text="Extensions:").pack(side="left", padx=(16, 6))
        self.exts_var = tk.StringVar(value=".zpl .epl .epl2 .prn")
        ttk.Entry(options, textvariable=self.exts_var,
                  width=26).pack(side="left")

        # --- Log (with scrollbar; grows with the window) ---
        log_frame = ttk.Frame(body)
        log_frame.grid(row=3, column=0, columnspan=3, sticky="nsew",
                       pady=(6, 0))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log = tk.Text(log_frame, height=14, wrap="word", state="disabled")
        self.log.grid(row=0, column=0, sticky="nsew")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical",
                                   command=self.log.yview)
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=log_scroll.set)

        # --- Action row ---
        self.status = ttk.Label(body, text="Ready")
        self.status.grid(row=4, column=0, columnspan=2, sticky="w",
                         **CELL_PAD)
        self.btn = ttk.Button(body, text="Print All", command=self.start)
        self.btn.grid(row=4, column=2, sticky="e", **CELL_PAD)

        self.refresh_printers()
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())

    # ---------- UI helpers (call only on main thread) ----------

    def _log(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_status(self, text):
        self.status.configure(text=text)

    def _enable_button(self):
        self.btn.configure(state="normal")

    def ui(self, fn, *args):
        """Schedule a UI mutation on the Tk main loop (thread-safe)."""
        self.root.after(0, fn, *args)

    # ---------- Actions ----------

    def refresh_printers(self):
        printers = zpl_core.list_printers()
        self.printer_cb["values"] = printers
        current = zpl_core.resolve_printer()
        if current and current in printers:
            self.printer_var.set(current)
        elif printers:
            self.printer_var.set(printers[0])

    def pick_folder(self):
        d = filedialog.askdirectory(title="Choose folder of label files")
        if d:
            self.folder_var.set(d)

    def start(self):
        folder = self.folder_var.get().strip()
        printer = self.printer_var.get().strip()
        error = validate_request(folder, printer)
        if error:
            self._log(error)
            return

        exts = parse_extensions(self.exts_var.get())
        files = collect_files(folder, exts, self.recurse_var.get())
        if not files:
            self._log(f"No matching files in {folder}")
            return

        self.btn.configure(state="disabled")
        self._log(f"--- Printing {len(files)} file(s) to '{printer}' ---")
        threading.Thread(
            target=self.run_jobs, args=(printer, files), daemon=True
        ).start()

    def run_jobs(self, printer, files):
        ok = fail = 0
        n = len(files)
        for i, path in enumerate(files, 1):
            name = os.path.basename(path)
            try:
                zpl_core.print_file(printer, path)
                ok += 1
                self.ui(self._log, f"[{i}/{n}] OK    {name}")
            except Exception as e:
                fail += 1
                self.ui(self._log, f"[{i}/{n}] FAIL  {name}  ({e})")
            self.ui(self._set_status, f"{i}/{n} processed")
        self.ui(self._log, f"--- Done: {ok} printed, {fail} failed ---")
        self.ui(self._set_status, f"Done: {ok} ok, {fail} failed")
        self.ui(self._enable_button)


if __name__ == "__main__":
    enable_high_dpi_awareness()  # before Tk() so the window starts DPI-aware
    root = tk.Tk()
    BatchApp(root)
    root.mainloop()
