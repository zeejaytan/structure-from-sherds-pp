"""Windows front door to Sherd Fit. No mesh parsing or network work on the UI thread."""

from datetime import datetime
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import tray_client as client


PAPER, WHITE, INK, MUTED = "#f6f5f0", "#ffffff", "#203b36", "#54665f"
GREEN, HOVER, WASH = "#175c52", "#0c4b42", "#e3efea"
CLAY, LINE, WARNING = "#b25736", "#d8ddd6", "#913e23"
UNITS = {"Millimetres (mm)": "mm", "Centimetres (cm)": "cm", "Metres (m)": "m", "Inches (in)": "in"}
QUALITY = {"Standard   ·   16 views": "standard", "Fine   ·   24 views": "fine", "Quick   ·   8 views": "quick"}
FONT = "Segoe UI"


def label(parent, text="", size=10, ink=INK, bold=False, face=FONT, **kwargs):
    return tk.Label(parent, text=text, anchor="w", justify="left", bg=parent["bg"], fg=ink,
                    bd=0, padx=0, pady=0, font=(face, size, "bold" if bold else "normal"), **kwargs)


def frame(parent, bg=None, **kwargs):
    return tk.Frame(parent, bg=bg or parent["bg"], **kwargs)


def button(parent, title, command, *, main=False, small=False):
    fg = WHITE if main else GREEN
    bg = GREEN if main else WASH
    hover = HOVER if main else "#d4e6de"
    b = tk.Button(parent, text=title, command=command, cursor="hand2", takefocus=True,
                  font=(FONT, 9 if small else 10, "bold"), bd=0, relief="flat",
                  highlightthickness=1, highlightcolor=CLAY, highlightbackground=parent["bg"],
                  fg=fg, activeforeground=fg, disabledforeground="#94a6a0",
                  bg=bg, activebackground=hover, padx=11, pady=6 if small else 8)
    b.bind("<Enter>", lambda ev: b.configure(bg=hover) if b["state"] != "disabled" else None)
    b.bind("<Leave>", lambda ev: b.configure(bg=bg))
    b.bind("<Return>", lambda ev: b.invoke())
    return b


def entry(parent, var):
    box = frame(parent, WHITE, highlightthickness=1, highlightbackground="#bac6bf")
    field = tk.Entry(box, textvariable=var, width=10, bd=0, fg=INK, bg=WHITE,
                     insertbackground=GREEN, font=(FONT, 11), selectbackground=GREEN)
    field.pack(fill="x", padx=9, pady=7)
    field.bind("<FocusIn>", lambda _: box.configure(highlightbackground=GREEN))
    field.bind("<FocusOut>", lambda _: box.configure(highlightbackground="#bac6bf"))
    box.field = field
    return box


def choice(parent, title, variable, values):
    col = frame(parent)
    col.pack(side="left", expand=True, fill="x", padx=(0, 9))
    label(col, title, 10, bold=True).pack(anchor="w", pady=(0, 5))
    box = ttk.Combobox(col, textvariable=variable, values=list(values), state="readonly",
                       font=(FONT, 10), width=17)
    box.pack(fill="x")
    return box


def mark(parent):
    w = tk.Canvas(parent, width=48, height=40, highlightthickness=0, bg=parent["bg"])
    w.create_polygon(1, 4, 15, 4, 21, 12, 16, 18, 20, 27, 15, 27, 8, 21, 3, 13, fill=CLAY)
    w.create_polygon(18, 4, 43, 4, 41, 14, 36, 22, 27, 27, 23, 27, 19, 19, 25, 12, fill=CLAY)
    w.create_polygon(15, 30, 29, 30, 30, 33, 14, 33, fill=CLAY)
    return w


def app_icon(root):
    icon = tk.PhotoImage(master=root, width=16, height=16)
    for y, (left, split) in enumerate(((0, 5), (0, 6), (1, 7), (1, 8), (2, 7),
                                        (2, 6), (3, 6), (4, 7), (5, 7), (6, 8)), 2):
        icon.put(CLAY, to=(left, y, split, y+1))
        icon.put(CLAY, to=(split+1, y, 16-left, y+1))
    icon.put(CLAY, to=(5, 13, 11, 14))
    root.iconphoto(True, icon, icon.zoom(2))


def _open(path):
    if not path.exists():
        messagebox.showerror("File missing", f"Could not find {path}. Reconnect to collect it again.")
        return
    try:
        os.startfile(path)
    except OSError as exc:
        messagebox.showerror("Cannot open result", str(exc))


def _name(table, value):
    return next((key for key, v in table.items() if v == value), next(iter(table)))


class Window:
    def __init__(self, root):
        self.root = root
        root.title("Sherd Fit")
        app_icon(root)
        root.configure(bg=PAPER)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.busy = False
        self.events = Queue()
        self.comparing = False
        self.local = tk.BooleanVar(value=False)
        self.folder = tk.StringVar()
        self.title = tk.StringVar()
        self.units = tk.StringVar(value=next(iter(UNITS)))
        self.quality = tk.StringVar(value=next(iter(QUALITY)))
        self.profile, self.draws, self.extend = "none", 3, False
        self.preview = tk.BooleanVar()
        self.hide_maps = tk.BooleanVar(value=False)
        self.review = None
        self.active = None
        self.paths = {False: "", True: ""}
        self.card = {}
        self.recent = {}
        self._styles()
        self._layout()
        self._refresh()
        self._source(False)
        self.root.after(120, self._poll)
        self.root.update_idletasks()
        height = min(root.winfo_reqheight(), root.winfo_screenheight()-95)
        width = min(max(910, root.winfo_reqwidth()), root.winfo_screenwidth()-30)
        root.geometry(f"{width}x{height}")
        root.minsize(min(width, 870), min(height, 580))
        self.path.field.focus_set()

    def _styles(self):
        self.root.option_add("*TCombobox*Listbox.font", (FONT, 10))
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("TCombobox", padding=7, arrowsize=14, bordercolor="#bac6bf", arrowcolor=GREEN)
        s.map("TCombobox", fieldbackground=[("readonly", WHITE)],
              foreground=[("readonly", INK)], selectbackground=[("readonly", WHITE)],
              selectforeground=[("readonly", INK)])
        s.configure("Treeview", rowheight=37, font=(FONT, 10), background=WHITE, foreground=INK,
                    fieldbackground=WHITE, borderwidth=0, relief="flat")
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.map("Treeview", background=[("selected", WASH)], foreground=[("selected", GREEN)])
        s.configure("Horizontal.TProgressbar", troughcolor=LINE, borderwidth=0,
                    background=GREEN, lightcolor=GREEN, darkcolor=GREEN, thickness=5)

    def _layout(self):
        header = frame(self.root, WHITE, padx=26, pady=13)
        header.pack(fill="x")
        mark(header).pack(side="left")
        label(header, "Sherd Fit", 19, INK, True, "Georgia").pack(side="left", padx=(7, 0))
        button(header, "Guide", self.guide, small=True).pack(side="right")
        demo = client.ARTIFACTS.parent/"mixed-tray"/"index.html"
        if demo.is_file():
            button(header, "Example trays", lambda: _open(demo), small=True).pack(side="right", padx=9)
        frame(self.root, LINE, height=1).pack(fill="x")
        status = frame(self.root, PAPER, padx=26, pady=14)
        status.pack(side="bottom", fill="x")
        self.status = label(status, "Ready   ·   Processing runs on Spartan. Reviews open offline.", 10, MUTED)
        self.status.pack(side="left", fill="x", expand=True)
        self.bar = ttk.Progressbar(status, mode="indeterminate", length=120)
        body = frame(self.root, padx=24, pady=0)
        body.pack(fill="both", expand=True, pady=(20, 0))
        body.grid_columnconfigure(0, weight=6, uniform="panels")
        body.grid_columnconfigure(1, weight=5, uniform="panels")
        body.grid_rowconfigure(0, weight=1)
        left = frame(body, WHITE, padx=23, pady=18)
        right = frame(body, WHITE, padx=20, pady=18)
        left.grid(column=0, row=0, sticky="nsew", padx=(0, 9))
        right.grid(column=1, row=0, sticky="nsew", padx=(9, 0))
        self._form(left)
        self._library(right)

    def _form(self, card):
        top = frame(card)
        top.pack(fill="x")
        label(top, "New tray", 17, face="Georgia", bold=True).pack(side="left")
        button(top, "Reset", self.reset, small=True).pack(side="right")
        label(card, "Choose a folder with one 3D scan per sherd.", 10, MUTED).pack(anchor="w", pady=(4, 14))
        row = frame(card)
        row.pack(fill="x", pady=(0, 10))
        self.modes = []
        for key, name in [(False, "On Spartan"), (True, "This computer")]:
            b = button(row, name, lambda k=key: self._source(k), small=True)
            b.pack(side="left", fill="x", expand=True, padx=(0, 3))
            b.unbind("<Enter>")
            b.unbind("<Leave>")
            self.modes.append(b)
        row = frame(card)
        row.pack(fill="x")
        self.browse = button(row, "Browse…", self.browse_folder)
        self.path = entry(row, self.folder)
        self.path.pack(side="left", fill="x", expand=True)
        self.hint = label(card, "", 9, MUTED)
        self.hint.pack(anchor="w", pady=(4, 12))
        label(card, "Tray name   ·   optional", 10, bold=True).pack(anchor="w")
        entry(card, self.title).pack(fill="x", pady=(5, 12))
        row = frame(card)
        row.pack(fill="x")
        choice(row, "Scan units", self.units, UNITS)
        choice(row, "Review detail", self.quality, QUALITY)
        row = frame(card)
        row.pack(fill="x", pady=(16, 5))
        self.review_button = button(row, "Use saved review…", self.choose_review, small=True)
        self.review_button.pack(side="left")
        self.review_name = label(row, "Optional", 9, MUTED)
        self.review_name.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.remove = button(row, "Clear", lambda: self._review(None), small=True)
        tk.Checkbutton(card, text="Preview only   ·   keep placements without 3D files",
                       variable=self.preview, font=(FONT, 9), fg=MUTED, bg=WHITE, activebackground=WHITE,
                       activeforeground=GREEN, highlightthickness=0, padx=4, pady=6, anchor="w").pack(fill="x")
        row = frame(card)
        row.pack(side="bottom", fill="x", pady=(11, 0))
        self.flow_button = button(row, "Model checks…", self.model_checks, small=True)
        self.flow_button.pack(side="left", padx=(0, 7))
        self.launch = button(row, "Assemble tray", self.submit, main=True)
        self.launch.pack(side="left", fill="x", expand=True)

    def model_checks(self):
        if self.busy:
            return
        dialog = tk.Toplevel(self.root, bg=WHITE, padx=24, pady=19)
        dialog.title("Model checks")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        label(dialog, "Model checks", 17, bold=True, face="Georgia").pack(anchor="w")
        label(dialog, "Optional · Predictions run on Spartan. The scans stay rigid.",
              10, MUTED).pack(anchor="w", pady=(5, 17))
        keys = list(client.PROFILES)
        label(dialog, "Assembly method", bold=True).pack(anchor="w", pady=(0, 5))
        menu = ttk.Combobox(dialog, state="readonly", font=(FONT, 11), width=47, height=12,
                            values=[client.PROFILES[k].title for k in keys])
        menu.pack(fill="x")
        menu.current(keys.index(self.profile))
        note = label(dialog, ink=MUTED, wraplength=422, height=3)
        note.pack(fill="x", pady=(5, 10))
        row = frame(dialog)
        row.pack(fill="x")
        label(row, "Attempts per model", bold=True).pack(side="left")
        count = ttk.Combobox(row, state="readonly", values=list(range(1, 11)), width=6)
        count.set(str(self.draws))
        count.pack(side="right")
        extend = tk.BooleanVar(dialog, self.extend)
        allow = tk.Checkbutton(dialog, text="Allow new joins that pass the surface checks", variable=extend,
                               bg=WHITE, fg=GREEN, activebackground=WHITE, font=(FONT, 10))
        allow.pack(anchor="w", pady=(12, 6))
        panel = frame(dialog, WASH, padx=12, pady=10)
        panel.pack(fill="x")
        scope = label(panel, wraplength=410, height=3)
        scope.pack(fill="x")

        def explain(_=None):
            profile = client.PROFILES[keys[menu.current()]]
            note.configure(text=profile.help)
            allow.configure(state="normal" if profile.models else "disabled")
            count.configure(state="readonly" if profile.models else "disabled")
            if not profile.models:
                extend.set(False)
                text = "The geometry fit compares break surfaces and leaves missing areas open."
            elif extend.get():
                text = ("The ordinary fit runs first. The models may suggest extra contacts. "
                        "Inspect any additions before using the assembly.")
            else:
                text = ("Review only. Keep the geometry fit unchanged. Compare the movements "
                        "and export separate trials from Model checks in the report.")
            scope.configure(text=text)

        def apply():
            self.profile = keys[menu.current()]
            self.draws = int(count.get())
            self.extend = extend.get()
            self._prediction_label()
            dialog.destroy()

        allow.configure(command=explain)
        menu.bind("<<ComboboxSelected>>", explain)
        explain()
        row = frame(dialog)
        row.pack(fill="x", pady=(17, 0))
        button(row, "Use these settings", apply, main=True).pack(side="right")
        button(row, "Cancel", dialog.destroy, small=True).pack(side="left")
        menu.focus_set()
        dialog.resizable(False, False)

    def _prediction_label(self):
        if self.profile == "none":
            text = "Model checks…"
        else:
            mode = "Assist" if self.extend else "Audit"
            text = f"{mode} · {self.draws}×…"
        self.flow_button.configure(text=text)

    def _library(self, card):
        bar = frame(card)
        bar.pack(fill="x")
        label(bar, "Recent trays", 17, face="Georgia", bold=True).pack(side="left")
        button(bar, "Refresh", self._refresh, small=True).pack(side="right")
        tk.Checkbutton(bar, text="Hide maps", variable=self.hide_maps, command=self._refresh,
                       bg=WHITE, fg=GREEN, activebackground=WHITE, font=(FONT, 9)).pack(side="right", padx=8)
        panel = frame(card, pady=12)
        panel.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(panel, orient="vertical")
        self.table = ttk.Treeview(panel, show="tree", columns=("state",), height=4, selectmode="browse",
                                  yscrollcommand=scroll.set)
        self.table.column("#0", width=175, minwidth=80)
        self.table.column("state", width=90, minwidth=75, stretch=False, anchor="center")
        scroll.configure(command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self._details)
        self.table.bind("<Double-1>", self.open_selected)
        self.table.bind("<Return>", self.open_selected)
        frame(card, LINE, height=1).pack(fill="x")
        details = frame(card)
        details.pack(fill="x")
        self.preview_image = label(details)
        self.card["title"] = label(details, "", 12, bold=True)
        self.card["title"].pack(fill="x", pady=(12, 3))
        self.card["time"] = label(details, "", 9, MUTED)
        self.card["time"].pack(fill="x")
        self.card["summary"] = label(details, "", 10, MUTED, wraplength=316, height=3)
        self.card["summary"].pack(fill="x", pady=(4, 9))
        self.primary = button(card, "Open review", self.open_selected, main=True)
        self.primary.pack(fill="x")
        actions = frame(card)
        actions.pack(fill="x", pady=(7, 0))
        self.vessel = button(actions, "Map to vessel…", self.map_selected, small=True)
        self.vessel.pack(side="left", fill="x", expand=True)
        self.compare = button(actions, "Compare maps", self.compare_selected, small=True)
        row = frame(card)
        row.pack(fill="x", pady=(8, 0))
        self.revise = button(row, "Revise…", self.revise_selected, small=True)
        self.revise.pack(side="left", fill="x", expand=True)
        self.models = button(row, "Export 3D…", self.show_models, small=True)
        self.models.pack(side="left", fill="x", expand=True, padx=6)
        self.files = button(row, "Folder", self.show_folder, small=True)
        self.files.pack(side="left", fill="x", expand=True)

    def _source(self, local):
        self.paths[self.local.get()] = self.folder.get()
        self.local.set(local)
        self.folder.set(self.paths[local])
        self._review(None)
        for k, b in enumerate(self.modes):
            b.configure(bg=GREEN if k == int(local) else WASH, fg=WHITE if k == int(local) else GREEN)
        if local:
            self.browse.pack(side="right", padx=(6, 0))
            self.hint.configure(text="Only OBJ, PLY and STL files will be copied to Spartan.")
        else:
            self.browse.pack_forget()
            self.hint.configure(text="Full folder path starting with /   ·   OBJ, PLY or STL")
        self.launch.configure(text="Transfer and assemble" if local else "Assemble tray")

    def reset(self):
        self._source(False)
        self.paths = {True: "", False: ""}
        self.title.set("")
        self.folder.set("")
        self.units.set(next(iter(UNITS)))
        self.quality.set(next(iter(QUALITY)))
        self.preview.set(False)
        self.profile, self.draws, self.extend = "none", 3, False
        self._prediction_label()
        self.path.field.focus_set()

    def browse_folder(self):
        path = filedialog.askdirectory(title="One scan per sherd", mustexist=True)
        if path:
            try:
                items = client.scan_list(path)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Check the folder", str(exc))
                return
            self.folder.set(path)
            self.path.field.xview_moveto(1.)
            self.hint.configure(text=f"{len(items)} scans   ·   Copies go to a new folder on Spartan.")

    def _review(self, path):
        self.review = path
        if path:
            self.remove.pack(side="right")
            self.review_name.configure(text=path.name[:26], fg=GREEN)
        else:
            self.remove.pack_forget()
            self.review_name.configure(text="Optional", fg=MUTED)

    def choose_review(self, tray=None):
        file = filedialog.askopenfilename(title="Choose the JSON saved from My review",
                                          filetypes=[("Saved review", "*.json")])
        if not file:
            return False
        try:
            data = client._document(file, "review-1")
            if tray is not None and data.get("tray") != tray:
                raise ValueError("This review belongs to a different tray.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Check the saved review", str(exc))
            return False
        self._review(Path(file))
        return True

    def _selected(self):
        ids = self.table.selection()
        return self.recent.get(ids[0]) if ids else None

    def _refresh(self, focus=None):
        current = self.table.selection()
        self.table.delete(*self.table.get_children())
        records = list(client.history())
        if focus and any(dest == focus and info.get("mapped") for dest, info in records):
            self.hide_maps.set(False)
        self.recent = {dest.name: (dest, info) for dest, info in records
                       if not self.hide_maps.get() or not info.get("mapped")}
        for key, (dest, record) in self.recent.items():
            text = record["title"][:40]
            if record.get("mapped"):
                stamp = datetime.strptime(key[:13], "%Y%m%d-%H%M").strftime("%d %b %H:%M")
                # Keep the identifying suffix readable when names share a prefix.
                name = Path(record["guide"]["file"]).stem
                if len(name) > 18:
                    name = name[:5]+"…"+name[-12:]
                text = stamp+"   ·   "+name
            if record.get("export"):
                text = record["export"]["description"]+"   ·   "+record["title"][:18]
            if record.get("complete") and record.get("export"):
                state = "3D model"
            elif record.get("complete") and record.get("mapped"):
                state = "Unmarked" if record["guide"].get("ignore_marked") else "Map"
                if record["guide"].get("regions"):
                    state = "Regions"
                if not record.get("surface_checks"):
                    state = "Earlier"
            elif record.get("complete"):
                state = "Models" if record["rebuild"] else f"{record['counts']['tray']} scans"
            else:
                state = "Collect" if record["status"] == "COMPLETED|0:0" else "Check job"
            self.table.insert("", "end", iid=key, text=text, values=(state,))
        if self.recent:
            key = focus.name if focus else (current[0] if current else "")
            if key not in self.recent:
                key = next(iter(self.recent))
            self.table.selection_set(key)
            self.table.see(key)
        self._details()

    def _original(self, info):
        """Link only to the assembly with the same saved placements and scan inventory."""
        digest = info.get("placements_sha256")
        if not digest:
            return None
        for dest, record in self.recent.values():
            if (record.get("complete") and not record.get("mapped") and not record.get("export") and not record["rebuild"]
                    and record.get("tray") == info.get("tray")
                    and isinstance(record.get("sha256"), dict)
                    and record["sha256"].get("placements.json") == digest
                    and (dest/"review.html").is_file()):
                return dest/"review.html"
        return None

    def _details(self, event=None):
        selected = self._selected()
        self.preview_image.pack_forget()
        self.compare.pack_forget()
        self.revise.configure(text="Revise…", command=self.revise_selected)
        self.vessel.configure(text="Map to vessel…", command=self.map_selected)
        self.models.configure(text="Export 3D…")
        self.card["summary"].configure(wraplength=316)
        for b in (self.files, self.primary, self.revise, self.models, self.vessel):
            b.configure(state="disabled")
        if not selected:
            self.card["title"].configure(text="No trays yet")
            self.card["time"].configure(text="Your reviews will appear here.")
            self.card["summary"].configure(text="Choose a scan folder to start. Your original files stay unchanged.")
            return
        dest, info = selected
        preview = dest/"preview.png"
        if preview.is_file():
            try:
                self.photo = tk.PhotoImage(file=str(preview))
                self.preview_image.configure(image=self.photo)
                self.card["summary"].configure(wraplength=212)
                self.preview_image.pack(side="right", before=self.card["title"])
            except tk.TclError:
                pass
        self.card["title"].configure(text=info["title"][:37])
        stamp = datetime.strptime(dest.name[:13], "%Y%m%d-%H%M").strftime("%d %b %Y   %H:%M")
        self.card["time"].configure(text=f"{stamp}     ·     Job {info['job']}     ·     {info['units']}")
        self.files.configure(state="normal")
        if info.get("complete"):
            if info.get("export"):
                product = info["exported"]
                local = "Sherds.glb" in product["portable"]
                self.primary.configure(text="Open 3D model" if local else "Open export notes", state="normal")
                self.vessel.configure(text="Copy full model path", command=lambda: self.copy(info["models"]),
                                      state="normal")
                parent = self._export_parent(info)
                self.revise.configure(text="Source", command=lambda: self._refresh(parent),
                                      state="normal" if parent else "disabled")
                self.models.configure(text="Save GLB…", state="normal" if local else "disabled")
                link = "Optional guide available" if "With-guide.glb" in product["portable"] else "Sherds only"
                self.card["summary"].configure(text=product["description"]+"\n"+(link if local else "Full detail on Spartan"))
                return
            n = info["counts"]
            word = "assembly" if n["groups"] == 1 else "assemblies"
            note = f"{n['groups']} {word}   ·   {n['placed']} placed   ·   {n['loose']} unplaced"
            if n["repeats"]:
                note += f"\nIncludes {n['repeats']} possible repeat scans."
            elif info.get("preview"):
                note += "\nPreview   ·   Placements saved"
            elif info.get("models"):
                note += "\nOBJ and GLB on Spartan"
            self.primary.configure(text="Copy model path" if info["rebuild"] else "Open review", state="normal")
            self.vessel.configure(state="disabled" if self.busy else "normal")
            if info.get("mapped"):
                trial = info["mapping"]
                if info.get("surface_checks"):
                    self.compare.pack(side="left", expand=True, fill="x", padx=(6, 0))
                    self.compare.configure(text="Preparing…" if self.comparing else "Compare maps",
                                           state="disabled" if self.comparing else "normal")
                self.primary.configure(text="Open vessel map" if info.get("surface_checks") else "Open earlier map")
                note = (f"{trial['reference'][:29]}   ·   {100*trial['scale']:g}%\n"
                        f"{trial['count']} of {trial['eligible']} on guide   ·   {trial['ambiguous']} ambiguous")
                turns = info.get("turn_map")
                if (isinstance(turns, dict) and isinstance(turns.get("scale"), (int, float))
                        and isinstance(turns.get("count"), int)):
                    note = (f"Wall fit {100*trial['scale']:g}%   ·   {trial['count']}/{trial['eligible']} mapped\n"
                            f"Wall turns {100*turns['scale']:g}%   ·   {turns['count']}/{trial['eligible']} mapped")
                review = self._original(info)
                if review:
                    self.revise.configure(text="Joins", state="normal", command=lambda: _open(review))
                if not info.get("surface_checks"):
                    note = "Earlier map without the surface crossing check. Use Map to vessel to compare again."
            else:
                self.revise.configure(state="normal" if not self.busy else "disabled")
            if n["groups"] or info.get("mapped") or info.get("prediction"):
                self.models.configure(text="Export 3D…",
                                      state="normal" if not self.busy else "disabled")
        else:
            note = "Resume to check this job and collect the results."
            if "|" in info["status"] and info["status"] != "COMPLETED|0:0":
                note = f"Spartan reported {info['status']}\nCheck the folder and scale before starting a new job."
            self.primary.configure(text="Resume job", state="disabled" if self.busy else "normal")
        self.card["summary"].configure(text=note)

    def compare_selected(self):
        selected = self._selected()
        if not selected or self.comparing:
            return
        records = list(self.recent.values())
        self.comparing = True
        self._details()

        def prepare():
            try:
                self.events.put(("comparison", client.compare_saved(selected, records)))
            except Exception as exc:
                self.events.put(("comparison_error", str(exc)))

        Thread(target=prepare, daemon=True).start()

    def open_selected(self, event=None):
        if not self._selected():
            return
        dest, info = self._selected()
        if not info.get("complete"):
            if not self.busy:
                self._start(dest=dest)
        elif info["rebuild"]:
            self.copy(info["models"])
        elif (dest/"review.html").is_file():
            _open(dest/"review.html")
        elif not self.busy:
            self._start(dest=dest)

    def show_folder(self):
        _open(self._selected()[0])

    def revise_selected(self):
        _, info = self._selected()
        if self.choose_review(info["tray"]):
            review = self.review
            self.fill(info)
            self._review(review)
            self.title.set(info["title"]+" · revised")
            self.status.configure(text="Review loaded. Start a new fit to apply your decisions.", fg=GREEN)

    def fill(self, info):
        self._source(False)
        self.folder.set(info["source"])
        self.title.set(info["title"])
        self.units.set(_name(UNITS, info["units"]))
        self.quality.set(_name(QUALITY, info.get("quality")))
        self.preview.set(bool(info.get("preview")))
        request = info.get("prediction") or {}
        key = request.get("models", "none")
        self.profile = key if key in client.PROFILES else "none"
        self.draws = request.get("draws", 3)
        self.extend = bool(self.profile != "none" and request.get("extend"))
        self._prediction_label()
        self.path.field.xview_moveto(1.)

    def copy(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        if not self.busy:
            self.status.configure(text="Spartan path copied.", fg=GREEN)

    def _export_parent(self, info):
        task = info["export"]
        name = "vessel.json" if task["vessel_sha256"] else "placements.json"
        signature = task["vessel_sha256"] or info["placements_sha256"]
        for folder, row in client.history():
            if (row.get("complete") and not row.get("export") and row["tray"] == info["tray"]
                    and bool(row.get("mapped")) == bool(task["vessel_sha256"])
                    and row.get("sha256", {}).get(name) == signature):
                return folder
        return None

    def save_model(self):
        dest, info = self._selected()
        path = dest/"Sherds.glb"
        name = "Sherd-Fit-"+info["export"]["key"]+"-preview.glb"
        target = filedialog.asksaveasfilename(parent=self.root, title="Save sherds only · display copy",
                                              initialfile=name, defaultextension=".glb",
                                              filetypes=[("Binary glTF", "*.glb")])
        if not target:
            return
        try:
            client.save_display(path, info, Path(target))
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("Could not save the model", str(exc))
            return
        self.status.configure(text="Saved the sherds as "+Path(target).name, fg=GREEN)

    def show_models(self):
        dest, info = self._selected()
        if info.get("export"):
            self.save_model()
            return
        try:
            options = client.export_choices(dest, info)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            messagebox.showerror("Cannot read the saved positions", str(exc))
            return
        if not options:
            messagebox.showinfo("No model to export", "No sherds were placed. Try another map or assembly.")
            return
        dialog = tk.Toplevel(self.root)
        dialog.configure(bg=WHITE, padx=24, pady=20)
        dialog.title("Export 3D model")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        label(dialog, "Export a 3D model", 17, bold=True, face="Georgia").pack(anchor="w")
        label(dialog, "Keep the saved positions and all open gaps. No new fit.", ink=MUTED).pack(
            anchor="w", pady=(4, 16))
        label(dialog, "Saved layout", 10, bold=True).pack(anchor="w", pady=(0, 5))
        menu = ttk.Combobox(dialog, values=[x.description for x in options], state="readonly",
                            font=(FONT, 11), width=49, height=12)
        menu.pack(fill="x")
        menu.current(0)
        note = label(dialog, ink=MUTED, wraplength=462, height=3)
        note.pack(fill="x", pady=(5, 4))
        include = tk.BooleanVar(dialog, False)
        check = tk.Checkbutton(dialog, text="Also make a copy with the hypothetical guide", variable=include,
                               bg=WHITE, fg=GREEN, activebackground=WHITE, font=(FONT, 10))
        if any(x.trial is not None for x in options):
            check.pack(anchor="w", pady=(0, 8))
        panel = frame(dialog, WASH, padx=13, pady=11)
        panel.pack(fill="x")
        label(panel, "On this computer", 10, bold=True).pack(anchor="w")
        label(panel, "Rotate the display copy offline and save a GLB or OBJ. "
              "Each sherd stays a separate object.", ink=MUTED, wraplength=438).pack(anchor="w")
        label(panel, "Full detail on Spartan", 10, bold=True).pack(anchor="w", pady=(8, 0))
        label(panel, "GLB in metres and OBJ with MTL in millimetres. "
              "Original triangles checked after export.", ink=MUTED, wraplength=438).pack(anchor="w")

        def explain(_=None):
            item = options[menu.current()]
            if item.trial is None:
                include.set(False)
                check.configure(state="disabled")
                text = ("Space the sections apart for display. Their positions relative to one another "
                        "are unknown." if item.key == "sections" else "Keep this section in its saved frame.")
                if item.key.startswith("flow-"):
                    text = ("Unverified trial from Model checks. This export leaves the assembly unchanged. "
                            "Sherds may overlap or belong to different vessels.")
            else:
                check.configure(state="normal")
                text = "One possible arrangement on "+info["guide"]["file"]+"."
                if item.ambiguous:
                    text += f" Other positions are plausible for {item.ambiguous} sherds."
                if item.repeat is not None:
                    text += " This is a repeat search."
            note.configure(text=text)

        def start():
            try:
                request = client.export_options(dest, info, options[menu.current()].key, include.get())
            except (OSError, ValueError, KeyError, TypeError) as exc:
                messagebox.showerror("Cannot export this layout", str(exc), parent=dialog)
                return
            dialog.destroy()
            self._start(options=request)

        menu.bind("<<ComboboxSelected>>", explain)
        explain()
        button(dialog, "Create 3D model on Spartan", start, main=True).pack(fill="x", pady=(15, 5))
        if info.get("models"):
            label(dialog, "Already available on Spartan", 9, MUTED).pack(anchor="w", pady=(8, 4))
            row = frame(dialog)
            row.pack(fill="x")
            button(row, "Copy model path", lambda: self.copy(info["models"]), small=True).pack(
                side="left", expand=True, fill="x")
            if info.get("turn_models"):
                button(row, "Copy wall turns path", lambda: self.copy(info["turn_models"]), small=True).pack(
                    side="left", expand=True, fill="x", padx=(6, 0))
        if not info.get("mapped") and info["counts"]["groups"]:
            button(dialog, "Rebuild separate full files for each section", lambda: self.rebuild(dialog, dest, info),
                   small=True).pack(fill="x", pady=(6, 0))
        menu.focus_set()

    def map_selected(self):
        """Choose a new hypothesis for the saved, unmodified assembly."""
        if self.busy or not self._selected():
            return
        from sherd_fit.vessel_options import region_record, sizes_to_scales
        dest, info = self._selected()
        path = dest/"placements.json"
        if not path.is_file():
            messagebox.showerror("Missing assembly", "Collect this tray again to recover its placements.json.")
            return
        pop = tk.Toplevel(self.root)
        pop.title("Map to vessel")
        pop.configure(bg=WHITE, padx=23, pady=19)
        pop.transient(self.root)
        pop.grab_set()
        pop.bind("<Escape>", lambda _: pop.destroy())
        label(pop, "Map to a vessel guide", 17, bold=True, face="Georgia").pack(anchor="w")
        label(pop, info["title"][:56]+"   ·   Scans in "+info["units"], 10, GREEN, True).pack(anchor="w", pady=(4, 8))
        label(pop, "Keep the joins and sherd sizes fixed. Missing clay and changes in the drawing are allowed.",
              10, MUTED, wraplength=500).pack(fill="x")
        remote = tk.BooleanVar(value=False)
        field = tk.StringVar()
        units = tk.StringVar()
        tolerance = tk.StringVar(value="4")
        ignore_marked = tk.BooleanVar(value=False)
        levels = tk.StringVar(value="80,90,100,110,120")
        presets = {"Original": "100", "80–120%": "80,90,100,110,120",
                   "60–160%": ",".join(str(n) for n in range(60, 161, 5))}
        paths = {False: "", True: ""}
        origin = frame(pop)
        origin.pack(fill="x", pady=(17, 5))
        label(origin, "Vessel model", 10, bold=True).pack(side="left")
        hint = label(pop, "", 9, MUTED)
        line = frame(pop)
        line.pack(fill="x")
        box = entry(line, field)

        def browse():
            name = filedialog.askopenfilename(parent=pop, title="Choose the vessel guide",
                                              filetypes=[("Vessel meshes", "*.obj *.ply *.stl")])
            if name:
                field.set(name)
                box.field.xview_moveto(1.)

        pick = button(line, "Browse…", browse, small=True)
        box.pack(fill="x", expand=True, side="left")
        hint.pack(fill="x", pady=(4, 11))

        def switch():
            on_cluster = remote.get()
            paths[not on_cluster] = field.get()
            field.set(paths[on_cluster])
            if on_cluster:
                pick.pack_forget()
                hint.configure(text="Enter the full path to one OBJ, PLY or STL on Spartan.")
            else:
                pick.pack(side="right", padx=(8, 0))
                hint.configure(text="Only this model and the saved assembly will be copied to Spartan.")
            box.field.focus_set()

        tk.Checkbutton(origin, text="Already on Spartan", variable=remote, bg=WHITE, fg=GREEN,
                       activebackground=WHITE, font=(FONT, 9, "bold"), command=switch).pack(side="right")
        switch()
        options = frame(pop)
        options.pack(fill="x")
        unit_box = choice(options, "Model units", units, UNITS)
        unit_box.set("Choose units")
        col = frame(options)
        col.pack(side="left", fill="x", expand=True)
        label(col, "Wall tolerance in mm", 10, bold=True).pack(anchor="w", pady=(0, 5))
        entry(col, tolerance).pack(fill="x")
        bar = frame(pop)
        bar.pack(fill="x", pady=(16, 6))
        label(bar, "Model sizes in %", 10, bold=True).pack(side="left")
        for name, value in reversed(list(presets.items())):
            button(bar, name, lambda v=value: levels.set(v), small=True).pack(side="right", padx=(6, 0))
        entry(pop, levels).pack(fill="x")
        label(pop, "Enter up to 21 sizes between 25% and 400%. The original size is always included.",
              9, MUTED, wraplength=485).pack(fill="x", pady=(5, 8))
        tk.Checkbutton(pop, text="Ignore marked reconstruction during fitting", variable=ignore_marked,
                       bg=WHITE, fg=GREEN, activebackground=WHITE, font=(FONT, 10, "bold")).pack(anchor="w")
        label(pop, "For a marked PLY only. To omit a local feature on any guide, use Edit guide areas in a map.",
              9, MUTED, wraplength=495).pack(fill="x", pady=(1, 5))
        selected_regions = None
        strip = frame(pop)
        strip.pack(fill="x", pady=(2, 11))

        def set_regions(value):
            nonlocal selected_regions
            selected_regions = value
            if value is None:
                region_info.configure(text="Optional saved areas")
                clear.configure(state="disabled")
            else:
                n = len(value["boxes"])
                region_info.configure(text=f"{n} {'area' if n == 1 else 'areas'} to omit  ·  "
                                      f"{value['units']}  ·  {value['guide_sha256'][:8]}")
                clear.configure(state="normal")

        def attach():
            name = filedialog.askopenfilename(parent=pop, title="Choose regions saved in the vessel map",
                                              filetypes=[("Guide areas", "*.json")])
            if not name:
                return
            try:
                if units.get() not in UNITS:
                    raise ValueError("Choose the guide units first.")
                selection = region_record(name, UNITS[units.get()])
                if (info.get("mapped") and info["guide"].get("path") == field.get()
                        and info["mapping"].get("sha256") != selection["guide_sha256"]):
                    raise ValueError("Those areas were drawn on a different guide.")
                set_regions(selection)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Check the guide areas", str(exc), parent=pop)

        button(strip, "Load areas…", attach, small=True).pack(side="left")
        clear = button(strip, "Clear areas", lambda: set_regions(None), small=True)
        clear.pack(side="right")
        region_info = label(strip, "", 9, MUTED)
        region_info.pack(side="left", padx=(9, 0))
        set_regions(None)
        if info.get("mapped"):
            earlier = info["guide"]
            if not earlier.get("sha256") and earlier.get("path"):
                remote.set(True)
                switch()
                field.set(earlier["path"])
                box.field.xview_moveto(1.)
            units.set(next(k for k, v in UNITS.items() if v == earlier["units"]))
            tolerance.set(f"{earlier['tolerance_mm']:g}")
            levels.set(",".join(f"{n:g}" for n in earlier["sizes"]))
            ignore_marked.set(earlier.get("ignore_marked", False))
            if earlier.get("regions"):
                set_regions(earlier["regions"])
        actions = frame(pop)
        actions.pack(fill="x")

        def start():
            ref = field.get().strip().strip('"')
            local = not remote.get()
            try:
                if not ref:
                    raise ValueError("Choose the reference model.")
                if units.get() not in UNITS:
                    raise ValueError("Select model units. They can differ from the scans.")
                size_list = levels.get().strip()
                count = len(sizes_to_scales(size_list))
                try:
                    limit = float(tolerance.get())
                except ValueError:
                    limit = 0.
                if not .25 <= limit <= 15.:
                    raise ValueError("Use a wall tolerance from 0.25 to 15 mm.")
                model = Path(ref)
                if local and (not model.is_file() or model.is_symlink()):
                    raise ValueError("Choose a regular vessel file on this computer.")
                if not local and not ref.startswith("/"):
                    raise ValueError("Enter a full Spartan path, starting with /.")
                if model.suffix.lower() not in client.SCAN_FORMATS:
                    raise ValueError("Choose one OBJ, PLY or STL model.")
                if ignore_marked.get() and model.suffix.lower() != ".ply":
                    raise ValueError("Use a marked PLY or turn off Ignore marked reconstruction.")
                if selected_regions:
                    region_record(selected_regions, UNITS[units.get()])
                confirmed = client.selection([model]) if local else None
                if local:
                    mb = confirmed[model.name][0]/1e6
                    if not messagebox.askokcancel("Copy reference to Spartan",
                            f"Copy {model.name} ({mb:.1f} MB) and this tray’s placements.json to Spartan "
                            f"for one study with {count} model {'size' if count == 1 else 'sizes'}?", parent=pop):
                        return
            except (ValueError, OSError) as exc:
                messagebox.showerror("Check the vessel guide", str(exc), parent=pop)
                return
            options = dict(source=info["source"], title=info["title"], units=info["units"],
                           placements=path, quality=info.get("quality", "standard"), reference=ref,
                           reference_local=local, confirmed_reference=confirmed, reference_units=UNITS[units.get()],
                           sizes=size_list, tolerance=limit, ignore_marked=ignore_marked.get(),
                           regions=selected_regions)
            pop.destroy()
            self._start(options=options)

        button(actions, "Cancel", pop.destroy).pack(side="left")
        button(actions, "Compare on Spartan", start, main=True).pack(side="right")
        pop.update_idletasks()
        pop.minsize(pop.winfo_reqwidth(), pop.winfo_reqheight())

    def rebuild(self, dialog, dest, info):
        dialog.destroy()
        if messagebox.askokcancel("Recreate on Spartan", "Submit a job to rebuild the original models "
                                   "in a new folder from the source scans and saved positions?"):
            self._start(options=dict(source=info["source"], title=info["title"],
                                     units=info["units"], placements=dest/"placements.json"))

    def submit(self):
        path = self.folder.get().strip().strip('"')
        try:
            if self.local.get():
                scans = client.scan_list(path)
                selected = client.selection(scans)
                size = sum(size for size, _ in selected.values())/1e6
                if not messagebox.askokcancel("Transfer and assemble",
                        f"Copy {len(scans)} scans ({size:,.1f} MB) from\n{path}\n\n"
                        f"to a new input folder in {client.AREA} on Spartan?\n"
                        "Subfolders and other file types stay here."):
                    return
            elif not path.startswith("/"):
                raise ValueError("Enter a Spartan folder starting with / or choose This computer.")
            self._start(options=dict(source=path, local=self.local.get(), title=self.title.get(),
                                     confirmed=selected if self.local.get() else None,
                                     units=UNITS[self.units.get()], quality=QUALITY[self.quality.get()],
                                     review=self.review, preview=self.preview.get(), models=self.profile,
                                     draws=self.draws, extend=self.extend))
        except (OSError, ValueError) as exc:
            messagebox.showerror("Check your scans", str(exc))

    def _start(self, *, options=None, dest=None):
        if self.busy:
            return
        self.busy, self.active = True, dest
        self.launch.configure(state="disabled")
        self.flow_button.configure(state="disabled")
        self.bar.pack(side="right")
        self.bar.start(16)
        self._details()
        self.status.configure(text="Connecting to Spartan…", fg=GREEN)

        def send(text):
            self.events.put(("status", text))

        def work():
            try:
                path = dest
                if path is None:
                    path = client.submit(**options, progress=send)
                    self.events.put(("submitted", path))
                result = client.collect(path, progress=send)
                self.events.put(("finished", (path, result)))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind in ("comparison", "comparison_error"):
                    self.comparing = False
                    self._details()
                    if kind == "comparison":
                        _open(value)
                    else:
                        messagebox.showerror("Could not compare these maps", value)
                elif kind == "status":
                    self.status.configure(text=value[:100])
                elif kind == "submitted":
                    self.active = value
                    self._refresh(value)
                else:
                    self.bar.stop()
                    self.bar.pack_forget()
                    self.busy = False
                    self.launch.configure(state="normal")
                    self.flow_button.configure(state="normal")
                    self._refresh(self.active)
                    if kind == "error":
                        msg = ("Check Recent trays to resume this job." if self.active else
                               "Check the input folder and the connection to Spartan.")
                        self.status.configure(text=msg, fg=WARNING)
                        messagebox.showerror("Could not finish this tray", value)
                    else:
                        _, result = value
                        hint = "Model path ready to copy." if result["rebuild"] else "Open the review in Recent trays."
                        if result.get("export"):
                            hint = "Open the 3D model in Recent trays." if result["exported"]["portable"] else "Full models available on Spartan."
                        self.status.configure(text=f"Job {result['job']} finished. {hint}", fg=GREEN)
                    self.active = None
        except Empty:
            pass
        self.root.after(120, self._poll)

    def guide(self):
        pop = tk.Toplevel(self.root)
        pop.title("Working with Sherd Fit")
        pop.configure(bg=WHITE, padx=28, pady=22)
        pop.transient(self.root)
        label(pop, "From scans to proposed joins", 16, bold=True, face="Georgia").pack(anchor="w")
        for title, note in [
                ("1    One folder per tray", "Use one scaled triangle mesh per piece, including both sides "
                 "and the broken faces. Check the units against a known dimension. Hidden files and "
                 "subfolders are ignored."),
                ("2    Choose where your scans are", "Paste a Spartan folder or choose This computer to "
                 "send only the scans in your selected folder. The fit runs on Spartan. Preview only "
                 "keeps a review and placement record without retaining large models."),
                ("3    Inspect the proposed joins", "Open a review, select a sherd and check its joins "
                 "against the actual pieces. Look closely at the priority joins. Colours distinguish "
                 "neighbours. An assembly may be incomplete or separate from another part of the same pot."),
                ("4    Keep your work", "Choose Save review before closing the report. To apply your "
                 "decisions, select its tray here, choose Revise and open the saved JSON. Keep the "
                 "same source scans, filenames and units. The earlier result stays available."),
                ("5    Compare a vessel guide", "Select a finished tray and choose Map to vessel. "
                 "Supply the guide separately with its own units. Compare sizes, alternative positions and "
                 "wall cuts. Use Compare maps for a side-by-side view of saved studies. A map cannot "
                 "establish a shared origin or confirm a join."),
                ("6    Export a 3D model", "Choose Export 3D on a saved assembly or map. Select a section or "
                 "layout, then Create 3D model. Open the 3D result to rotate and save a display copy. "
                 "Copy full model path locates the original triangles on Spartan.")]:
            label(pop, title, 11, GREEN, bold=True).pack(anchor="w", pady=(14, 3))
            label(pop, note, 10, MUTED, wraplength=485).pack(anchor="w")
        button(pop, "Close", pop.destroy, main=True).pack(fill="x", pady=(19, 0))
        pop.bind("<Escape>", lambda _: pop.destroy())

    def close(self):
        if self.busy:
            if not self.active:
                messagebox.showinfo("Preparing your tray", "Wait until the job number appears before closing.")
                return
            if not messagebox.askokcancel("Leave this job on Spartan",
                    "The job will continue. Reopen Sherd Fit and choose Resume job to collect your results."):
                return
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        Window(root)
    except Exception as exc:
        root.withdraw()
        messagebox.showerror("Sherd Fit could not start", str(exc))
        raise
    root.mainloop()


if __name__ == "__main__":
    main()
