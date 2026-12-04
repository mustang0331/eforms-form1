"""Your inventory in the window (src/gui.py): the table with the terminal's views, adding suppressors, and editing or
removing queued ones. Same questions, checks and engine calls as ui.inventory_flow / add_flow / edit_queued_flow /
_edit_many_queued (tests/test_gui_inventory.py runs add_flow and this from the same answers and compares the CSV).
Every read and write goes through atf (load_rows, add_queued, edit_queued, edit_queued_many, remove_queued): this
module never writes a file. Screenshot-safe like the menu: no trust name, application numbers as their last 4 digits.
Adding an SBR/SBS/AOW, and changing an SBR's markings, stay in the terminal menu. Keep Python 3.9-compatible."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import atf  # noqa: E402
import gui  # noqa: E402
import remote  # noqa: E402
import ui  # noqa: E402

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except ImportError:
    tk = None

STATUS_TEXT = {"approved": "✔ approved", "filed": "● filed", "pending": "⚠ pending", "": "○ queued",
               "disapproved": "✖ disapproved"}
# ui.STATUS's colours (green, blue, bold yellow, cyan, bold red), darkened to read on white. The terminal colours only
# the Status cell; Tk 8.6's ttk.Treeview can only tag whole items (cell tags came in Tk 9.0), so the whole row is coloured.
STATUS_INK = {"approved": (gui.GOOD, False), "filed": (gui.ACCENT, False), "pending": ("#8A6A00", True),
              "": ("#0E7490", False), "disapproved": (gui.BAD, True)}  # (colour, bold)
# ui.inventory_flow's views, in its order (key, label, which rows); "sbrs" is added when there are any
VIEWS = [("all", "All", lambda r: True), ("approved", "Approved", lambda r: r["status"] == "approved"),
         ("progress", "In progress", lambda r: r["status"] in ui.IN_PROGRESS), ("queued", "Queued", lambda r: r["status"] == ""),
         ("built", "Built", atf.is_built),
         ("unbuilt", "Approved, not built", lambda r: r["status"] == "approved" and not atf.is_built(r))]
# widths in px at 100% (App.px scales them); they add up to less than the table's width, and all stretch to fill it
COLUMNS = [("serial", "Serial", 120), ("caliber", "Caliber", 70), ("length", "Length", 65), ("status", "Status", 115),
           ("filed", "Filed", 95), ("approved", "Approved", 200), ("days", "Days", 75), ("built", "Built / design", 160),
           ("ident", "App # / eForm", 110)]
BUILD_COLUMNS = [("serial", "Serial", 120), ("caliber", "Caliber", 80), ("length", "Length", 80),  # ui.build_table
                 ("approved", "Approved", 120), ("days", "Days", 75), ("built", "Built", 110), ("design", "Design", 220)]
SBR_COLUMNS = [("serial", "Serial", 120), ("type", "Type", 60), ("caliber", "Caliber/gauge", 110), ("model", "Model", 120),
               ("barrel", "Barrel", 70), ("length", "Length", 70), ("status", "Status", 115), ("approved", "Approved", 170),
               ("ident", "eForm", 115)]
NFA_ADD_NOTE = ("Adding an SBR, SBS or AOW stays in the helper's menu: Open the helper > Add suppressors or an SBR.")
NFA_EDIT_NOTE = ("An SBR, SBS or AOW's manufacturer, model, barrel length, description and markings photo are changed in "
                 "the helper's menu (Edit or remove a queued item).")


# ---------- what the screens show and check (no window) ----------
def plain(markup):
    """The menu's rich markup as plain text (ui.summary, ui.wait_line)."""
    from rich.text import Text
    return Text.from_markup(markup).plain


def load():
    """(rows, problem): the inventory, or [] and why it couldn't be read (server unreachable and nothing seen yet)."""
    try:
        return atf.load_rows(), None
    except remote.ServerError as e:
        return [], f"Your inventory server can't be reached: {e}"
    except FileNotFoundError:  # set up, but nothing added yet (the menu makes the empty file on start)
        return [], None


def read_only():
    """With a server that can't be reached: the last data seen is shown, and nothing can be changed."""
    return bool(atf.server_settings()) and atf.SERVER_STATE.get("online") is False


def server_note():
    """ui.server_line in words: (text, bad), or None without a server."""
    if not atf.server_settings():
        return None
    st = atf.SERVER_STATE
    if st.get("online"):
        return f"On your server ({st.get('address') or ''})", False
    if st.get("seen"):
        return (f"⚠  Your server can't be reached: this is the last data seen ({st['seen']}), read-only. "
                f"{st.get('problem') or ''}").strip(), True
    return None


def days(r):
    n = atf.wait_days(r)
    if n is None:
        return ""
    return str(n) if r["status"] == "approved" else f"{n} so far"


def serial_label(r):
    return r["serial_number"] + (f"  {atf.nfa_short(r['type'].upper())}" if atf.is_nfa_row(r) else "")


def table(rows, view):
    """[(serial, values, status)] for a suppressor view, in serial order: ui.inventory_table's columns (COLUMNS), or
    for Built / Approved, not built ui.build_table's (BUILD_COLUMNS)."""
    keep = {k: f for k, _, f in VIEWS}[view]
    out = []
    for r in sorted((r for r in rows if keep(r)), key=lambda r: atf.serial_key(r["serial_number"])):
        if view in ("built", "unbuilt"):
            out.append((r["serial_number"], (r["serial_number"], r["caliber"], r["overall_length"], r["approved_date"],
                                             days(r), "✔ built" if atf.is_built(r) else "not built", r["design"]),
                        r["status"]))
            continue
        approved = (r["approved_date"] + ("  ⚠ conditions" if r["conditions"] else "")) if r["status"] == "approved" else ""
        built = ("✔ built" + (f": {r['design']}" if r["design"] else "")) if atf.is_built(r) else ""
        ident = ui.short(r["application_number"]) or (f"eForm {ui.short(r['eform_id'])}" if r["eform_id"] else "")
        out.append((r["serial_number"], (serial_label(r), r["caliber"], r["overall_length"],
                                         STATUS_TEXT.get(r["status"], r["status"]), r["filed_date"], approved, days(r),
                                         built, ident), r["status"]))
    return out


def sbr_table(sbrs):
    """[(serial, values, status)] for the other NFA items (ui.sbr_table): always approved."""
    return [(r["serial_number"], (r["serial_number"], atf.nfa_short(r["type"]), r["caliber"], r["model"], r["barrel_length"],
                                  r["overall_length"], STATUS_TEXT["approved"],
                                  r["approved_date"] + ("  ⚠ conditions" if r["conditions"] else ""),
                                  f"eForm {ui.short(r['eform_id'])}" if r["eform_id"] else ""), "approved")
            for r in sorted(sbrs, key=lambda r: atf.serial_key(r["serial_number"]))]


def add_defaults(rows):
    """add_flow's defaults: the next serial after the last row, its caliber and length (else the settings' length)."""
    last = rows[-1] if rows else {"serial_number": "", "caliber": ""}
    length = last.get("overall_length") or str((ui._settings().get("firearm") or {}).get("overall_length") or "12")
    return {"count": "1", "serial": ui.next_serial(last["serial_number"]), "caliber": last["caliber"], "length": length}


def add_plan(rows, v):
    """add_flow's checks on the answers: ({field: problem}, serials to add). Any clash = a problem, nothing to add."""
    taken = {r["serial_number"].upper() for r in rows}
    probs = {}
    count = v["count"].strip()
    if not (count.isdigit() and 1 <= int(count) <= 100):
        probs["count"] = "A number from 1 to 100"
    n = int(count) if "count" not in probs else 1
    serial = v["serial"].strip()
    if not serial:
        probs["serial"] = "Enter a serial number"
    elif serial.upper() in taken:
        probs["serial"] = "That serial is already in the list"
    elif n > 1 and not ui.next_serial(serial):
        probs["serial"] = "To add several, the serial needs a number to count up from"
    if not v["caliber"].strip():
        probs["caliber"] = "Enter a caliber"
    inches = ui._inches(v["length"])
    if inches is not True:
        probs["length"] = inches
    serials = ui.serial_run(serial, n) if serial else []
    clash = [x for x in serials if x.upper() in taken]
    if clash and "serial" not in probs:
        probs["serial"] = f"Already in your list: {', '.join(clash)}. Nothing added."
    return probs, ([] if probs else serials)


def new_rows(serials, v):
    """The rows add_flow hands atf.add_queued."""
    return [{"caliber": v["caliber"].strip(), "serial_number": x, "overall_length": v["length"].strip(), "status": ""}
            for x in serials]


def run_text(serials):
    return serials[0] if len(serials) == 1 else f"{serials[0]} – {serials[-1]} ({len(serials)} suppressors)"


def queued(rows):
    """The rows that can be edited, in serial order. Filed/approved rows are the record of what was submitted: locked."""
    return sorted((r for r in rows if r["status"] == ""), key=lambda r: atf.serial_key(r["serial_number"]))


def caliber_check(nfa):
    return ui._one_caliber if nfa else (lambda v: bool(v.strip()) or "Enter a caliber")


def edit_changes(rows, r, v):
    """edit_queued_flow's checks for one queued row: ({field: problem}, {column: new value} = only what changed)."""
    nfa = atf.is_nfa_row(r)
    others = {x["serial_number"].upper() for x in rows if x is not r}
    new = {"serial_number": v["serial"].strip(), "caliber": v["caliber"].strip(), "overall_length": v["length"].strip()}
    changes = {k: x for k, x in new.items() if x != r[k]}
    # Only what changed is checked, as the menu checks the one field it changes (an empty length = the settings' one)
    probs = {}
    if "serial_number" in changes:
        if not new["serial_number"]:
            probs["serial"] = "Enter a serial number"
        elif new["serial_number"].upper() in others:
            probs["serial"] = "That serial is already in the list"
    ok = caliber_check(nfa)(v["caliber"]) if "caliber" in changes else True
    if ok is not True:
        probs["caliber"] = ok
    ok = ui._inches(v["length"]) if "overall_length" in changes else True
    if ok is not True:
        probs["length"] = ok
    if not probs and changes and nfa:
        bad = atf.nfa_row_problems(dict(r, **changes))
        if bad:
            probs["_row"] = "; ".join(bad)
    return probs, changes


def many_checks(sel, what, value):
    """_edit_many_queued's checks: (the value's problem, the SBR rows' problems, the value stripped)."""
    nfa = any(atf.is_nfa_row(r) for r in sel)
    ok = ui._inches(value) if what == "overall_length" else caliber_check(nfa)(value)
    if ok is not True:
        return ok, None, value
    value = value.strip()
    bad = [f"{r['serial_number']}: {'; '.join(p)}" for r in sel if atf.is_nfa_row(r)
           for p in [atf.nfa_row_problems(dict(r, **{what: value}))] if p]
    return None, (" | ".join(bad) or None), value


# ---------- the screens ----------
class Screen:
    """Shared by the three screens: the window frame, a title, and saving through the engine."""

    def __init__(self, app):
        self.app = app
        app.wizard, app.wheel, app.screen = None, None, self
        app.clear()
        self.rows, self.problem = load()
        px = app.px
        self.bar = ttk.Frame(app.root, padding=(px(32), px(12)))
        self.bar.pack(side="bottom", fill="x")
        tk.Frame(app.root, bg=gui.LINE, height=1).pack(side="bottom", fill="x")
        self.body = ttk.Frame(app.root, padding=(px(32), px(24), px(32), px(8)))
        self.body.pack(fill="both", expand=True)

    def header(self, title, lead=None, parent=None):
        parent = parent or self.body
        ttk.Label(parent, text=title, style="H1.TLabel").pack(anchor="w")
        if lead:
            ttk.Label(parent, text=lead, style="Lead.TLabel", wraplength=self.app.px(1000), justify="left").pack(
                anchor="w", pady=(self.app.px(4), self.app.px(10)))

    def line(self, parent, text, style="Lead.TLabel", wrap=1000, **pack):
        lab = ttk.Label(parent, text=text, style=style, wraplength=self.app.px(wrap), justify="left")
        lab.pack(anchor="w", **pack)
        return lab

    def save(self, do):
        """Run one engine write. A server that's unreachable or refuses (remote.ServerError, atf.ServerReadOnly): a
        plain message and False; the engine changed nothing. Anything else: the details in out/last_error.txt."""
        try:
            do()
            return True
        except (remote.ServerError, atf.ServerReadOnly) as e:
            messagebox.showerror("Not saved", f"{e}\n\nNothing was changed.", parent=self.app.root)
        except Exception:
            self.app.error("That wasn't saved")
        return False

    def styles(self):
        st, f = ttk.Style(self.app.root), self.app.family
        st.configure("Inv.Treeview", rowheight=self.app.px(28), font=(f, 11), background=gui.BG, fieldbackground=gui.BG)
        st.configure("Inv.Treeview.Heading", font=(f, 10, "bold"))
        st.configure("H2.TLabel", font=(f, 14, "bold"))
        st.configure("Warn.TLabel", foreground="#B54708", font=(f, 10, "bold"))


class Inventory(Screen):
    """The table with the terminal's views, the summary line, and the way to add or edit."""

    def __init__(self, app, view="all", note=None):
        super().__init__(app)
        self.styles()
        self.sbrs = []
        if not self.problem:
            try:
                self.sbrs = atf.load_sbrs()
            except Exception:
                self.sbrs = []
        views = [(k, label) for k, label, _ in VIEWS] + ([("sbrs", atf.nfa_label(self.sbrs))] if self.sbrs else [])
        self.view = tk.StringVar(app.root, value=view if view in dict(views) else "all")
        self.header("Your inventory")
        if note:
            self.line(self.body, note, "Good.TLabel", pady=(0, app.px(6)))
        if self.problem:
            self.line(self.body, f"✖  {self.problem}", "Bad.TLabel", pady=(app.px(8), app.px(8)))
            ttk.Button(self.body, text="Try again", style="Big.TButton", command=lambda: Inventory(app)).pack(anchor="w")
            self._bar(can_change=False)
            return
        row = ttk.Frame(self.body)
        row.pack(anchor="w", fill="x", pady=(app.px(4), app.px(8)))
        ttk.Label(row, text="Show:", style="Field.TLabel").pack(side="left", padx=(0, app.px(10)))
        for key, label in views:
            ttk.Radiobutton(row, text=label, value=key, variable=self.view, style="Toolbutton",
                            command=self.fill).pack(side="left", padx=(0, app.px(4)))
        self.count = ttk.Label(row, text="", style="Hint.TLabel")
        self.count.pack(side="left", padx=(app.px(12), 0))
        box = ttk.Frame(self.body)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, style="Inv.Treeview", show="headings", selectmode="browse")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        for status, (ink, bold) in STATUS_INK.items():
            self.tree.tag_configure(f"s-{status}", foreground=ink, font=(app.family, 11, "bold") if bold else (app.family, 11))
        self.under = ttk.Frame(self.body)
        self.under.pack(anchor="w", fill="x", pady=(app.px(8), 0))
        self.fill()
        self._bar(can_change=not read_only())

    def fill(self):
        """Show the chosen view (the summary line is always the whole inventory, as in the menu)."""
        view, px = self.view.get(), self.app.px
        cols = SBR_COLUMNS if view == "sbrs" else BUILD_COLUMNS if view in ("built", "unbuilt") else COLUMNS
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(columns=[c for c, _, _ in cols])
        for c, title, width in cols:
            self.tree.heading(c, text=title, anchor="w")
            self.tree.column(c, width=px(width), minwidth=px(50), anchor="center" if c == "days" else "w", stretch=True)
        lines = sbr_table(self.sbrs) if view == "sbrs" else table(self.rows, view)
        for serial, values, status in lines:
            self.tree.insert("", "end", iid=serial, values=values, tags=(f"s-{status}",))
        self.count.configure(text=f"{len(lines)} shown")
        for w in self.under.winfo_children():
            w.destroy()
        if view == "sbrs":
            self.line(self.under, plain(ui.sbr_summary(self.sbrs)))
            cond = [r["serial_number"] for r in self.sbrs if r["conditions"]]
        else:
            self.line(self.under, plain(ui.summary(self.rows)))
            if ui.wait_line(self.rows):
                self.line(self.under, plain(ui.wait_line(self.rows)), "Hint.TLabel")
            keep = {k: f for k, _, f in VIEWS}[view]
            cond = [r["serial_number"] for r in self.rows if keep(r) and r["status"] == "approved" and r["conditions"]]
        if cond:
            where = "on your server" if atf.server_settings() else ("in data/sbrs.csv" if view == "sbrs" else "in data/suppressors.csv")
            self.line(self.under, f"⚠  Approved with conditions: {', '.join(cond)} (the conditions are {where})", "Warn.TLabel")
        note = server_note()
        if note:
            self.line(self.under, note[0], "Warn.TLabel" if note[1] else "Hint.TLabel")

    def _bar(self, can_change):
        px = self.app.px
        ttk.Button(self.bar, text="←  Home", style="Big.TButton", command=self.app.home).pack(side="left")
        self.add_button = self.app.main_button(self.bar, "Add suppressors…", lambda: AddSuppressors(self.app))
        self.add_button.pack(side="right")
        self.edit_button = ttk.Button(self.bar, text="Edit queued items…", style="Big.TButton",
                                      command=lambda: EditQueued(self.app))
        self.edit_button.pack(side="right", padx=px(12))
        if not can_change:
            self.add_button.configure(state="disabled", cursor="")
        if not can_change or not queued(self.rows):
            self.edit_button.state(["disabled"])
        if read_only():
            ttk.Label(self.bar, text="Read-only while your server can't be reached", style="Warn.TLabel").pack(
                side="right", padx=px(12))


class AddSuppressors(Screen):
    """add_flow: how many, the first serial, caliber, length; the serials it will add shown before adding."""

    def __init__(self, app, note=None):
        super().__init__(app)
        self.styles()
        px = app.px
        self.header("Add suppressors", "One, or a run with serials counted up from the first (A055 → A055, A056, …), all "
                    "with the same caliber and length. They go in your queue, ready to file.")
        if note:
            self.line(self.body, note, "Good.TLabel", pady=(0, px(4)))
        self.form = gui.Form(app, add_defaults(self.rows))
        g = ttk.Frame(self.body)
        g.pack(anchor="w", fill="x")
        f = self.form
        f.entry(g, "count", "How many?", width=6, row=0, col=0, hint="1 to 100")
        f.entry(g, "serial", "First serial number", width=20, row=0, col=1, hint="Exactly as it will be engraved")
        f.suggest(g, "caliber", "Caliber", gui.suggest_calibers(self.rows), width=12, row=1, col=0,
                  hint="Pick one or type it")
        f.suggest(g, "length", "Overall length (inches)", gui.suggest_lengths(self.rows), width=8, check=gui.check_inches,
                  key=gui._length_key, row=1, col=1)
        ttk.Label(self.body, text="Will add", style="Field.TLabel").pack(anchor="w", pady=(px(16), px(2)))
        self.preview = tk.Label(self.body, text="", bg=gui.PANEL, fg=gui.INK, font=app.font, anchor="w", justify="left",
                                wraplength=px(980), padx=px(14), pady=px(10), highlightthickness=1,
                                highlightbackground=gui.LINE)
        self.preview.pack(anchor="w", fill="x")
        self.line(self.body, NFA_ADD_NOTE, "Hint.TLabel", pady=(px(14), 0))
        ttk.Button(self.bar, text="←  Inventory", style="Big.TButton", command=lambda: Inventory(app)).pack(side="left")
        self.add_button = app.main_button(self.bar, "Add", self.add)
        self.add_button.pack(side="right")
        self.note = ttk.Label(self.bar, text="", style="Bad.TLabel")
        self.note.pack(side="right", padx=px(16))
        if read_only():
            self.add_button.configure(state="disabled", cursor="")
            self.note.configure(text="Read-only while your server can't be reached")
        for k in ("count", "serial", "caliber", "length"):
            f.vars[k].trace_add("write", lambda *a: self.show_preview())
        self.show_preview()

    def show_preview(self):
        if not self.preview.winfo_exists():
            return
        v = self.form.values()
        probs, serials = add_plan(self.rows, v)
        if serials:
            text = (", ".join(serials) if len(serials) > 1 else serials[0]) + \
                f"\n{len(serials)} suppressor{'s' if len(serials) > 1 else ''}, caliber {v['caliber'].strip()}, " \
                f"{v['length'].strip()}\""
            self.preview.configure(text=text, fg=gui.INK)
        else:
            self.preview.configure(text="⚠  " + "; ".join(sorted(set(probs.values()))), fg=gui.BAD)
        n = len(serials)
        self.add_button.configure(text=f"Add {n} suppressors" if n > 1 else "Add")

    def add(self):
        v = self.form.values()
        probs, serials = add_plan(self.rows, v)
        if self.form.show(probs):
            self.note.configure(text=f"Fix {len(probs)} thing{'s' if len(probs) > 1 else ''} to add")
            return False
        cal, length = v["caliber"].strip(), v["length"].strip()
        if len(serials) > 1 and not messagebox.askyesno(
                "Add suppressors", f"Add {serials[0]} – {serials[-1]} ({len(serials)} suppressors), caliber {cal}, {length}\"?",
                parent=self.app.root):
            return False
        if not self.save(lambda: atf.add_queued(new_rows(serials, v))):
            return False
        AddSuppressors(self.app, note=f"✔  Added {run_text(serials)}, caliber {cal}, {length}\". Add more, or go back to "
                                      "your inventory.")
        return True


class EditQueued(Screen):
    """edit_queued_flow: pick one queued item to change its serial, caliber or length, or remove it; or tick several
    and change the caliber or length once (_edit_many_queued). Only queued items are listed: filed and approved ones
    are locked."""

    def __init__(self, app, note=None, mode="one"):
        super().__init__(app)
        self.styles()
        px = app.px
        self.items = queued(self.rows)
        self.by = {r["serial_number"]: r for r in self.items}
        self.mode = tk.StringVar(app.root, value=mode if len(self.items) > 1 else "one")
        self.what = tk.StringVar(app.root, value="caliber")
        self.what.trace_add("write", self._what_changed)
        self.current, self.ticked = None, []
        self.header("Edit queued items", "Only items not filed yet can change. Filed and approved ones are the record of "
                    "what was submitted, so they're locked.")
        if note:
            self.line(self.body, note, "Good.TLabel", pady=(0, px(6)))
        ttk.Button(self.bar, text="←  Inventory", style="Big.TButton", command=lambda: Inventory(app)).pack(side="left")
        if read_only():
            self.line(self.body, "⚠  Read-only while your server can't be reached: nothing can be changed now.", "Warn.TLabel")
            return
        if not self.items:
            self.line(self.body, "Nothing is queued.", "Field.TLabel")
            return
        if len(self.items) > 1:
            row = ttk.Frame(self.body)
            row.pack(anchor="w", pady=(0, px(8)))
            for value, text in (("one", "One item"), ("many", "Several at once: tick them, change the caliber or length once")):
                ttk.Radiobutton(row, text=text, value=value, variable=self.mode, style="Toolbutton",
                                command=self.switch).pack(side="left", padx=(0, px(4)))
        split = ttk.Frame(self.body)
        split.pack(fill="both", expand=True)
        left = ttk.Frame(split, width=px(430))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.tree = ttk.Treeview(left, style="Inv.Treeview", show="headings", selectmode="browse",
                                 columns=("tick", "serial", "caliber", "length"))
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        for c, title, width in (("tick", "", 40), ("serial", "Serial", 170), ("caliber", "Caliber", 100),
                                ("length", "Length", 90)):
            self.tree.heading(c, text=title, anchor="w")
            self.tree.column(c, width=px(width), minwidth=px(30), anchor="center" if c == "tick" else "w",
                             stretch=c == "serial")  # fills the list's width
        for r in self.items:
            self.tree.insert("", "end", iid=r["serial_number"],
                             values=("☐", serial_label(r), r["caliber"], r["overall_length"] or "?"))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._selected())
        self.tree.bind("<ButtonRelease-1>", self._clicked)
        tk.Frame(split, bg=gui.LINE, width=1).pack(side="left", fill="y", padx=(px(20), 0))
        self.panel = ttk.Frame(split, padding=(px(24), 0, 0, 0))
        self.panel.pack(side="left", fill="both", expand=True)
        self.switch()

    # --- choosing ---
    def switch(self):
        many = self.mode.get() == "many"
        self.tree.configure(displaycolumns=("tick", "serial", "caliber", "length") if many else ("serial", "caliber", "length"),
                            selectmode="none" if many else "browse")  # ticks, not a highlight, show what's chosen
        self.current, self.ticked = None, []
        for iid in self.tree.get_children():
            self.tree.set(iid, "tick", "☐")
        self.tree.selection_remove(*self.tree.selection())
        self.show()

    def _selected(self):
        sel = self.tree.selection()
        if self.mode.get() == "one" and sel and (self.current or {}).get("serial_number") != sel[0]:
            self.pick(sel[0])

    def _clicked(self, e):
        iid = self.tree.identify_row(e.y)
        if iid and self.mode.get() == "many":
            self.tick(iid)

    def pick(self, serial):
        """One item to change. A serial that isn't queued (filed, approved, pending, gone) can't be picked."""
        r = self.by.get(serial)
        if r is None:
            return False
        self.current = r
        if self.tree.selection() != (serial,):
            self.tree.selection_set(serial)
            self.tree.see(serial)
        self.show()
        return True

    def tick(self, serial):
        """Tick or untick a queued item for Several at once. Only queued items can be ticked."""
        if serial not in self.by:
            return False
        if serial in self.ticked:
            self.ticked.remove(serial)
        else:
            self.ticked.append(serial)
        self.ticked.sort(key=atf.serial_key)
        self.tree.set(serial, "tick", "☑" if serial in self.ticked else "☐")
        self.show()
        return True

    # --- the right-hand panel ---
    def show(self):
        for w in self.panel.winfo_children():
            w.destroy()
        self.form = None
        if self.mode.get() == "many":
            return self._many()
        if self.current is None:
            self.line(self.panel, "Pick an item on the left.", "Lead.TLabel", wrap=560)
            return
        self._one()

    def _one(self):
        r, px = self.current, self.app.px
        nfa = atf.is_nfa_row(r)
        unit = "Gauge" if (r.get("unit") or "").upper() == "GAUGE" else "Caliber"
        ttk.Label(self.panel, text=serial_label(r), style="H2.TLabel").pack(anchor="w")
        self.form = gui.Form(self.app, {"serial": r["serial_number"], "caliber": r["caliber"], "length": r["overall_length"]})
        g = ttk.Frame(self.panel)
        g.pack(anchor="w")
        f = self.form
        f.entry(g, "serial", "Serial number (exactly as engraved)" if nfa else "Serial number", width=20, row=0, col=0, wrap=300)
        f.suggest(g, "caliber", f"{unit} (one only)" if nfa else "Caliber", [] if nfa else gui.suggest_calibers(self.rows),
                  width=12, row=1, col=0, wrap=300)
        f.suggest(g, "length", "Overall length in inches (stock extended)" if nfa else "Overall length (inches)",
                  [] if nfa else gui.suggest_lengths(self.rows), width=8, check=gui.check_inches, key=gui._length_key,
                  row=2, col=0, wrap=300)
        self.err = self.line(self.panel, "", "Bad.TLabel", wrap=560)
        if nfa:
            self.line(self.panel, NFA_EDIT_NOTE, "Hint.TLabel", wrap=560, pady=(px(4), 0))
        row = ttk.Frame(self.panel)
        row.pack(anchor="w", pady=(px(16), 0))
        self.app.main_button(row, "Save changes", self.save_one).pack(side="left")
        ttk.Button(row, text="Remove from the queue…", style="Big.TButton", command=self.remove).pack(side="left", padx=px(12))

    def save_one(self):
        r = self.current
        probs, changes = edit_changes(self.rows, r, self.form.values())
        self.err.configure(text=f"✖  {probs['_row']}" if "_row" in probs else "")
        if self.form.show({k: m for k, m in probs.items() if k != "_row"}) or probs:
            return False
        if not changes:
            self.err.configure(text="Nothing changed.")
            return False
        if not self.save(lambda: atf.edit_queued(r["serial_number"], changes, r.get("version"))):
            return False
        EditQueued(self.app, note=f"✔  Updated {changes.get('serial_number', r['serial_number'])}")
        return True

    def remove(self):
        r = self.current
        if not messagebox.askyesno("Remove", f"Remove {r['serial_number']} from the queue?", default="no",
                                   parent=self.app.root):
            return False
        if not self.save(lambda: atf.remove_queued(r["serial_number"], r.get("version"))):
            return False
        # remove_queued drops only a row that's still queued: one filed meanwhile stays, and isn't "Removed"
        rows, problem = load()
        kept = [x for x in rows if x["serial_number"].upper() == r["serial_number"].upper()]
        if problem:
            messagebox.showerror("Not checked", f"{r['serial_number']}: the remove was sent, but your inventory couldn't "
                                 f"be read again to check it. {problem}", parent=self.app.root)
            EditQueued(self.app)
            return False
        if kept:
            why = (f"it's no longer queued (now {STATUS_TEXT.get(kept[0]['status'], kept[0]['status'])})"
                   if kept[0]["status"] else "it's still in the queue")
            messagebox.showerror("Not removed", f"{r['serial_number']} wasn't removed: {why}.", parent=self.app.root)
            EditQueued(self.app)
            return False
        EditQueued(self.app, note=f"✔  Removed {r['serial_number']}")
        return True

    def _many(self):
        px = self.app.px
        sel = [self.by[s] for s in self.ticked]
        if not sel:
            self.line(self.panel, "Tick the items to change on the left (click a row).", "Lead.TLabel", wrap=560)
            return
        what = self.what.get()
        ttk.Label(self.panel, text=f"{len(sel)} ticked", style="H2.TLabel").pack(anchor="w")
        same = {r[what] for r in sel}
        self.form = gui.Form(self.app, {"value": same.pop() if len(same) == 1 else ""})
        g = ttk.Frame(self.panel)
        g.pack(anchor="w")
        self.form.radios(g, "what", "Change", [("The caliber", "caliber"), ("The overall length", "overall_length")],
                         var=self.what, row=0, col=0, wrap=500)
        nfa = any(atf.is_nfa_row(r) for r in sel)
        if what == "caliber":
            self.form.suggest(g, "value", "Caliber (one only)" if nfa else "Caliber", gui.suggest_calibers(self.rows),
                              width=12, row=1, col=0)
        else:
            self.form.suggest(g, "value", "Overall length (inches)", gui.suggest_lengths(self.rows), width=8,
                              check=gui.check_inches, key=gui._length_key, row=1, col=0)
        self.err = self.line(self.panel, "", "Bad.TLabel", wrap=560)
        self.before =ttk.Treeview(self.panel, style="Inv.Treeview", show="headings", columns=("serial", "now", "becomes"),
                                   height=min(len(sel), 6), selectmode="none")
        for c, title, width in (("serial", "Serial", 170), ("now", "Now", 120), ("becomes", "Becomes", 120)):
            self.before.heading(c, text=title, anchor="w")
            self.before.column(c, width=px(width), stretch=False)
        self.before.pack(anchor="w", pady=(px(8), 0))
        self.form.vars["value"].trace_add("write", lambda *a: self._before(sel))
        self._before(sel)
        self.app.main_button(self.panel, f"Change these {len(sel)}", self.save_many).pack(anchor="w", pady=(px(14), 0))

    def _what_changed(self, *a):
        panel = getattr(self, "panel", None)
        if self.mode.get() == "many" and panel is not None and panel.winfo_exists():
            panel.after_idle(self.show)

    def _before(self, sel):
        if not self.before.winfo_exists():
            return
        what, v = self.what.get(), self.form.vars["value"].get().strip()
        self.before.delete(*self.before.get_children())
        for r in sel:
            self.before.insert("", "end", values=(r["serial_number"], r[what] or "?", v))

    def save_many(self):
        sel = [self.by[s] for s in self.ticked]
        what = self.what.get()
        bad, rows_bad, value = many_checks(sel, what, self.form.vars["value"].get())
        self.form.show({"value": bad} if bad else {})
        self.err.configure(text=f"✖  {rows_bad}" if rows_bad else "")
        if bad or rows_bad:
            return False
        if not messagebox.askyesno("Change", f"Change {'the ' + what.replace('_', ' ')} of these {len(sel)}?",
                                   parent=self.app.root):
            return False
        serials = [r["serial_number"] for r in sel]
        failed = {}

        def do():
            failed.update(atf.edit_queued_many(serials, {what: value}, {r["serial_number"]: r.get("version") for r in sel}))
        if not self.save(do):
            return False
        done = [s for s in serials if s not in failed]
        if failed:  # on a server each row is its own change: some may have saved
            messagebox.showerror("Not all changed", "\n".join(f"{s} not changed: {why}" for s, why in failed.items()),
                                 parent=self.app.root)
        names = ", ".join(done[:4]) + (", …" if len(done) > 4 else "")  # as ui._names
        EditQueued(self.app, mode="many", note=f"✔  Updated {len(done)}: {names}" if done else None)
        return True
