"""Setup window for the eForms Form 1 helper (Tkinter): the first-run setup wizard as a desktop window, for people who
would rather not use the terminal menu. Same questions, same checks and the same data/trust.yaml as
ui.settings_flow (tests/test_gui.py saves both from the same answers and compares). Filing itself stays in the
menu (atf.cmd): the window opens it.

Start: "Start eForms Helper.cmd" (Windows; installs first if needed) or "Start eForms Helper.command" (macOS), or
.venv python src/gui.py. `Setup` holds the answers and saving (no window: tests drive it directly); `App` is the
window. Keep Python 3.9-compatible."""
import os
import subprocess
import sys
import traceback
from datetime import date
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import atf  # noqa: E402
import ui  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
US = "United States of America"  # as ui._birthplace saves it
PHOTO = (".jpg", ".jpeg", ".png")
# What read_template() can fill, in words (the template step lists what it read)
READ_LABELS = [("trust.name", "Trust name"), ("responsible_persons.0.dob", "Your date of birth"),
               ("responsible_persons.0.place_of_birth.state", "Your state of birth"),
               ("responsible_persons.0.home_address.state", "State you live in"), ("firearm.model", "Model"),
               ("cleo.department", "CLEO agency"), ("cleo.official", "CLEO official"), ("cleo.title", "Official's title"),
               ("cleo.address.street", "Agency street"), ("cleo.address.city", "Agency city"),
               ("cleo.address.state", "Agency state"), ("cleo.address.zip", "Agency ZIP")]


# ---------- answers and saving (no window) ----------
def state_default(cur):
    """The state as the list spells it, else as saved (ui._state's default)."""
    upper = {x.upper(): x for x in ui.STATES}
    return upper.get(str(cur or "").upper(), str(cur or ""))


def state_value(cur, picked):
    """ui._state: an unchanged state keeps its saved spelling; a new one is spelled as the list spells it."""
    picked = str(picked or "").strip()
    if str(cur or "").upper() == picked.upper():
        return cur
    return {x.upper(): x for x in ui.STATES}[picked.upper()]


def check_need(s):
    return None if str(s or "").strip() else "Required"


def check_date(s):
    ok = ui._date(str(s or ""))
    return None if ok is True else "Type it as MM/DD/YYYY, for example 01/02/1980"


def check_state(s):
    return None if str(s or "").strip().upper() in {x.upper() for x in ui.STATES} else "Pick a state from the list"


def check_file(s, suffixes=(), required=True):
    s = str(s or "").strip()
    if not s:
        return "Choose the file" if required else None
    p = Path(ui._clean_path(s))
    if not p.is_file():
        return "File not found: choose it again"
    if suffixes and p.suffix.lower() not in suffixes:
        return f"Choose a {' or '.join(suffixes)} file"
    return None


def check_inches(s):
    return None if str(s or "").strip().replace(".", "", 1).isdigit() else "A number of inches, e.g. 12 or 6.5"


def check_description(s):
    n = len(str(s or "").strip())
    if not n:
        return "Type a description"
    return None if n <= atf.DESCRIPTION_MAX else f"{n} characters: the Form 1 PDF eForms makes prints only the first {atf.DESCRIPTION_MAX}"


def check_birth_country(s):
    s = str(s or "").strip().upper()
    if not s:
        return "Type the country"
    return "That's the United States: answer Yes above" if atf.born_in_us({"place_of_birth": {"country": s}}) else None


# ---------- suggested answers (editable dropdowns: typing anything else is fine) ----------
# Each short list holds only values the repo already uses; each passes its field's check (tests/test_gui.py).
TRUST_TITLES = ["Settlor", "Trustee", "Co-Trustee", "Grantor"]  # ui defaults (Settlor; Trustee for others),
#   examples/trust.example.yaml (Co-Trustee), the trust page's old hint (Grantor)
CLEO_TITLES = ["CHIEF OF POLICE", "SHERIFF"]  # ui default; "your police chief or sheriff" (CLEO page)
MODELS = ["N/A"]  # ui default, examples/trust.example.yaml, README (template step 5: "e.g. N/A")
COMMON_CALIBERS = ["9", "22", "5.56", "45", "30"]
COMMON_LENGTHS = ["12", "6.5", "7"]


def _length_key(s):
    return atf._num(s)


def suggestions(values, check=check_need, key=str.upper):
    """The values in order without blanks, repeats (same key: case-insensitive by default) or any that fail check."""
    out, seen = [], set()
    for v in values:
        v = str(v if v is not None else "").strip()
        if v and key(v) not in seen and check(v) is None:
            seen.add(key(v))
            out.append(v)
    return out


def _most_used(values, key):
    """Distinct values (same key = one), most used first (ties: first seen), each as it's most often spelled."""
    groups = {}  # key -> {spelling: count}; dicts keep first-seen order
    for v in values:
        v = str(v or "").strip()
        if v:
            spell = groups.setdefault(key(v), {})
            spell[v] = spell.get(v, 0) + 1
    ranked = sorted(groups.values(), key=lambda s: -sum(s.values()))  # stable: ties keep first-seen order
    return [max(s, key=s.get) for s in ranked]


def suggest_calibers(rows):
    """Calibers to offer for a suppressor: those in the inventory (rows as atf.load_rows() gives them), most used first,
    compared with atf.caliber_key (".22" = "22") and spelled as most often typed; then COMMON_CALIBERS. That list is
    what the repo's own made-up inventories use most: tests/ (9, 22, 5.56, 45 in that order of use, then 30;
    "12" there is a shotgun gauge, left out) and examples/suppressors.example.csv (22)."""
    return suggestions(_most_used((r.get("caliber") for r in rows), atf.caliber_key) + COMMON_CALIBERS,
                       key=atf.caliber_key)


def suggest_lengths(rows):
    """Overall lengths (inches) to offer for a suppressor: those in the inventory, most used first ("12" = "12.0"),
    then COMMON_LENGTHS: 12 (ui's default, examples/suppressors.example.csv, README), 6.5 (the inches check's own
    example, tests/test_menu.py) and 7 (tests/test_menu.py). Only values that pass check_inches."""
    return suggestions(_most_used((r.get("overall_length") for r in rows), _length_key) + COMMON_LENGTHS,
                       check=check_inches, key=_length_key)


def picked_races(races):
    """ui._race: one race = a string (as settings always were), several = a list, in eForms' order."""
    picked = [r for r in atf.RACES if r in races]
    return picked[0] if len(picked) == 1 else picked


def birthplace(saved, cur_state, born_us, state, country):
    """ui._birthplace from the answers."""
    if born_us:
        return {**(saved or {}), "country": US, "state": state_value(cur_state, state)}
    return {**(saved or {}), "country": str(country).strip().upper(), "state": ""}


def _read(reader, path):
    try:
        return reader(path) or {}
    except Exception:
        return {}


class Setup:
    """The wizard's answers and how they become data/trust.yaml, exactly as ui.settings_flow makes it."""

    def __init__(self, first=False):
        path = atf.DATA / "trust.yaml"
        self.t = yaml.safe_load(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
        self.t = self.t or {}
        self.first = first
        self.kind = atf.applicant_type(self.t)
        self.tpl = atf.FORMS / "5320.23.pdf"
        self.new_tpl = None
        self.pre = _read(atf.read_template, self.tpl) if self.tpl.exists() else {}
        self.others = [dict(o) for o in (self.t.get("responsible_persons") or [])[1:]]
        self.copies = {}  # {template name in forms/: new file}, copied in only on save

    def has_template(self):
        return bool(self.new_tpl) or self.tpl.exists()

    def choose_template(self, path):
        self.new_tpl = Path(path)
        self.pre = _read(atf.read_template, self.new_tpl)
        return self.pre

    def keep_template(self):
        self.new_tpl = None
        self.pre = _read(atf.read_template, self.tpl) if self.tpl.exists() else {}

    def get(self, path, default="", kind=None):
        """A newly chosen template wins over saved settings (e.g. a new chief); a kept one only fills gaps.
        Individuals have no template, so only their settings count."""
        pre = self.pre if (kind or self.kind) == "trust" else {}
        if self.new_tpl:
            return pre.get(path) or atf._get(self.t, path) or default
        return atf._get(self.t, path) or pre.get(path) or default

    def defaults(self, kind=None):
        """What each question starts with (= the terminal wizard's defaults), as plain values."""
        kind = kind or self.kind
        g = lambda p, d="": self.get(p, d, kind)  # noqa: E731
        born_us = atf.born_in_us({"place_of_birth": {"country": g("responsible_persons.0.place_of_birth.country")}})
        saved = atf.answers_11(self.t)
        return {
            "kind": kind, "trust_name": g("trust.name"), "title": g("responsible_persons.0.title", "Settlor"),
            "dob": g("responsible_persons.0.dob"), "sex": str(g("responsible_persons.0.sex", "Male")).title(),
            "races": atf.races({"race": g("responsible_persons.0.race")}), "born_us": born_us,
            "birth_state": state_default(g("responsible_persons.0.place_of_birth.state")),
            "birth_country": "" if born_us else str(g("responsible_persons.0.place_of_birth.country") or "").upper(),
            "home_state": state_default(g("responsible_persons.0.home_address.state")),
            "answers": {q: saved.get(q) if saved.get(q) in ("No", "Yes") else "" for q, _ in atf.QUESTIONS_11},
            "upin": atf.upin(self.t),
            "cleo_department": g("cleo.department"), "cleo_official": g("cleo.official"),
            "cleo_title": g("cleo.title", "CHIEF OF POLICE"), "cleo_street": g("cleo.address.street"),
            "cleo_zip": str(g("cleo.address.zip")), "cleo_city": g("cleo.address.city"),
            "cleo_county": g("cleo.address.county"), "cleo_state": state_default(g("cleo.address.state")),
            "model": str(g("firearm.model", "N/A")), "overall_length": str(g("firearm.overall_length", "12")),
            "description": g("firearm.description", ui.DEFAULT_DESCRIPTION),
            "eft": g("files.eft"), "photo": g("files.photo"), "trust_document": g("files.trust_document"),
            "docs": [dict(d) for d in (self.t.get("docs") or [])]}

    SUGGEST = {"title": ("responsible_persons.0.title", ["Settlor"] + TRUST_TITLES),
               "cleo_title": ("cleo.title", CLEO_TITLES), "model": ("firearm.model", MODELS),
               "overall_length": ("firearm.overall_length", COMMON_LENGTHS)}

    def suggest(self, name, kind=None):
        """What an editable dropdown offers: the saved value, the template's, then the short common list."""
        pre = self.pre if (kind or self.kind) == "trust" else {}
        path, common = self.SUGGEST[name]
        if name == "overall_length":
            return suggestions([atf._get(self.t, path), *common], check=check_inches, key=_length_key)
        return suggestions([atf._get(self.t, path), pre.get(path), *common])

    def build(self, v):
        """The settings the answers make (ui.settings_flow, step for step). Returns (settings, template copies)."""
        kind = v["kind"]
        trust_filing = kind == "trust"
        g = lambda p, d="": self.get(p, d, kind)  # noqa: E731
        t = dict(self.t)
        trust = dict(t.get("trust") or {})
        rp = dict((t.get("responsible_persons") or [{}])[0])
        if trust_filing:
            trust["name"] = v["trust_name"].strip()
            rp["title"] = v["title"].strip()
        rp["dob"] = v["dob"].strip()
        rp["sex"] = v["sex"]
        rp["race"] = picked_races(v["races"])
        rp["place_of_birth"] = birthplace(rp.get("place_of_birth"), g("responsible_persons.0.place_of_birth.state"),
                                          v["born_us"], v["birth_state"], v["birth_country"])
        rp["home_address"] = {**(rp.get("home_address") or {}),
                              "state": state_value(g("responsible_persons.0.home_address.state"), v["home_state"])}
        ind = dict(t.get("individual") or {})
        if not trust_filing:
            ind["answers"], ind["upin"] = dict(v["answers"]), v["upin"].strip()
            ind["upin"] = atf.upin({"individual": ind})  # "N/A" etc. = none
        cl = dict(t.get("cleo") or {})
        cl["department"], cl["official"] = v["cleo_department"].strip(), v["cleo_official"].strip()
        cl["title"] = v["cleo_title"].strip()
        addr = dict(cl.get("address") or {})
        addr["street"] = v["cleo_street"].strip()
        z = v["cleo_zip"].strip()
        addr["zip"] = addr.get("zip") if str(addr.get("zip")) == z else z
        addr["city"], addr["county"] = v["cleo_city"].strip(), v["cleo_county"].strip()
        addr["state"] = state_value(g("cleo.address.state"), v["cleo_state"])
        cl["address"] = addr
        fa = dict(t.get("firearm") or {})
        fa["model"], fa["overall_length"] = v["model"].strip(), v["overall_length"].strip()
        fa.pop("manufacturer_code", None)  # always FMI for a Form 1 (config/mapping.yaml)
        fa["description"] = v["description"].strip()
        files = dict(t.get("files") or {})
        files["eft"], files["photo"] = ui._clean_path(v["eft"]), ui._clean_path(v["photo"])
        if trust_filing:
            files["trust_document"] = ui._clean_path(v["trust_document"])
            files["trust_document_desc"] = g("files.trust_document_desc", "TRUST")
        docs = [dict(d) for d in v["docs"]]
        others = self.others if trust_filing else list((t.get("responsible_persons") or [])[1:])
        copies = dict(self.copies) if trust_filing else {}
        if kind == "individual" or "applicant_type" in t:  # older trust settings stay as they were
            t["applicant_type"] = kind
        t.update({"trust": trust, "responsible_persons": [rp] + others,
                  "cleo": cl, "firearm": fa, "files": files, "docs": docs})
        if not trust_filing:
            t["individual"] = ind
        if not t.get("trust"):  # an individual who never had a trust
            t.pop("trust", None)
        if self.first:
            t["accepted_disclaimer"] = date.today().isoformat()
        return t, copies

    def save(self, v):
        """Write everything (the template only now, so leaving the window early never replaces it). Returns the
        problems to fix before filing (empty = ready), as the terminal wizard reports them."""
        t, copies = self.build(v)
        atf.DATA.mkdir(exist_ok=True)
        if self.new_tpl and v["kind"] == "trust":
            atf.FORMS.mkdir(exist_ok=True)
            self.tpl.write_bytes(self.new_tpl.read_bytes())
        ui._save_settings(t, copies)
        if not atf.server_settings() and not atf.SUPP.exists():  # as ui.menu: a server holds the inventory
            atf.save_rows([])
        self.t, self.new_tpl, self.copies = t, None, {}
        trust_filing = v["kind"] == "trust"
        return atf.settings_problems(t) + (ui._check_template(atf.other_rps(t)) if trust_filing else [])

    # --- the trust's other responsible persons (ui._other_rp / _other_rps) ---
    def person_pre(self, p, new_tpl=None):
        cur = atf.FORMS / p["template"] if p.get("template") else None
        src = new_tpl or (cur if cur and cur.is_file() else None)
        return _read(atf.read_person, src) if src else {}

    def person_defaults(self, i=None, new_tpl=None):
        p = self.others[i] if i is not None else {}
        pre = self.person_pre(p, new_tpl)
        if new_tpl:
            g = lambda k, d="": pre.get(k) or atf._get(p, k) or d  # noqa: E731
        else:
            g = lambda k, d="": atf._get(p, k) or pre.get(k) or d  # noqa: E731
        born_us = atf.born_in_us({"place_of_birth": {"country": g("place_of_birth.country")}})
        return pre, {
            "title": g("title", "Trustee"), "first_name": g("first_name"), "middle_name": g("middle_name"),
            "last_name": g("last_name"), "suffix": g("suffix") if g("suffix") in atf.NAME_SUFFIXES else "",
            "email": g("email"), "dob": g("dob"), "sex": str(g("sex", "Male")).title(),
            "races": atf.races({"race": g("race")}), "born_us": born_us,
            "birth_state": state_default(g("place_of_birth.state")),
            "birth_country": "" if born_us else str(g("place_of_birth.country") or "").upper(),
            "street": g("home_address.street"), "zip": str(g("home_address.zip")), "city": g("home_address.city"),
            "home_state": state_default(g("home_address.state")), "eft": g("eft"), "photo": g("photo"),
            "_birth_state_cur": g("place_of_birth.state"), "_home_state_cur": g("home_address.state")}

    def set_person(self, i, v, new_tpl=None):
        """Add (i None) or change another responsible person from the answers (ui._other_rp)."""
        p = dict(self.others[i]) if i is not None else {}
        rest = [o for j, o in enumerate(self.others) if j != i]
        _, d = self.person_defaults(i, new_tpl)
        p["title"] = v["title"].strip()
        p["first_name"], p["middle_name"], p["last_name"] = (v[k].strip() for k in ("first_name", "middle_name", "last_name"))
        p["suffix"] = v["suffix"]
        p["email"] = v["email"].strip()
        p["dob"] = v["dob"].strip()
        p["sex"] = v["sex"]
        p["race"] = picked_races(v["races"])
        p["place_of_birth"] = birthplace(p.get("place_of_birth"), d["_birth_state_cur"], v["born_us"], v["birth_state"],
                                         v["birth_country"])
        addr = dict(p.get("home_address") or {})
        addr["street"] = v["street"].strip()
        z = v["zip"].strip()
        addr["zip"] = addr.get("zip") if str(addr.get("zip")) == z else z
        addr["city"] = v["city"].strip()
        addr["state"] = state_value(d["_home_state_cur"], v["home_state"])
        p["home_address"] = addr
        p["eft"], p["photo"] = ui._clean_path(v["eft"]), ui._clean_path(v["photo"])
        if not p.get("template"):  # forms/5320.23_<name>.pdf, unique among the trust's responsible persons
            taken, tag = {o.get("template") for o in rest}, ui._slug(f"{p['first_name']} {p['last_name']}")
            n, name = 1, f"5320.23_{tag}.pdf"
            while name in taken:
                n += 1
                name = f"5320.23_{tag}-{n}.pdf"
            p["template"] = name
        if i is None:
            self.others.append(p)
        else:
            self.others[i] = p
        if new_tpl:
            self.copies[p["template"]] = Path(new_tpl)
        return p

    def remove_person(self, i):
        self.copies.pop(self.others.pop(i)["template"], None)


def person_problems(v):
    """{field: problem} for date of birth, race, birthplace and home state (you or another responsible person)."""
    out = {"dob": check_date(v["dob"]), "races": None if v["races"] else "Tick at least one",
           "birth_state": check_state(v["birth_state"]) if v["born_us"] else None,
           "birth_country": None if v["born_us"] else check_birth_country(v["birth_country"]),
           "home_state": check_state(v["home_state"])}
    return {k: m for k, m in out.items() if m}


def person_checks(v, has_template):
    """{field: problem} for another responsible person's answers."""
    out = {"template": None if has_template else "Choose their signed 5320.23",
           "title": check_need(v["title"]), "first_name": check_need(v["first_name"]),
           "last_name": check_need(v["last_name"]), "street": check_need(v["street"]), "zip": check_need(v["zip"]),
           "city": check_need(v["city"]), "eft": check_file(v["eft"], (".eft",)), "photo": check_file(v["photo"], PHOTO)}
    return dict({k: m for k, m in out.items() if m}, **person_problems(v))


# ---------- desktop helpers ----------
def open_menu():
    """The helper's menu (filing, inventory) in its own terminal window. Returns None, or what to tell the user."""
    if os.name == "nt":
        subprocess.Popen(["cmd", "/c", "start", "eForms Form 1 helper", str(ROOT / "atf.cmd")], cwd=str(ROOT))
        return None
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-a", "Terminal", str(ROOT / "atf")], cwd=str(ROOT))
        return None
    return f"Open a terminal in {ROOT} and run ./atf"


def make_shortcut(folder=None):
    """Windows: an "eForms Form 1 helper" shortcut that opens this window without a console (pythonw). folder = None:
    the desktop (wherever Windows keeps it, OneDrive included). Returns the shortcut's path."""
    env = dict(os.environ, ATF_DIR=str(ROOT), ATF_TARGET=str(ROOT / ".venv" / "Scripts" / "pythonw.exe"),
               ATF_ARGS=f'"{ROOT / "src" / "gui.py"}"', ATF_FOLDER=str(folder or ""))
    script = ("$f = if ($env:ATF_FOLDER) { $env:ATF_FOLDER } else { [Environment]::GetFolderPath('Desktop') }; "
              "$p = Join-Path $f 'eForms Form 1 helper.lnk'; "
              "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($p); "
              "$s.TargetPath = $env:ATF_TARGET; $s.Arguments = $env:ATF_ARGS; $s.WorkingDirectory = $env:ATF_DIR; "
              "$s.Description = 'eForms Form 1 helper'; $s.Save(); Write-Output $p")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env,
                       capture_output=True, text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    path = (r.stdout or "").strip().splitlines()
    if r.returncode or not path or not Path(path[-1]).exists():
        raise RuntimeError((r.stderr or "").strip() or "the shortcut wasn't made")
    return path[-1]


def inventory_line():
    """The terminal home's one-line summary (ui.summary) as plain text; None if the inventory can't be read."""
    try:
        from rich.text import Text
        return Text.from_markup(ui.summary(atf.load_rows())).plain
    except Exception:  # no inventory file yet, or the server can't be reached with nothing seen
        return None


def save_error():
    """The traceback to out/last_error.txt (as the menu does); returns its path."""
    out = atf.OUT / "last_error.txt"
    try:
        out.parent.mkdir(exist_ok=True)
        out.write_text(traceback.format_exc(), encoding="utf-8")
    except OSError:
        pass
    return out


# ---------- the window ----------
try:
    import tkinter as tk
    import tkinter.font as tkfont
    import webbrowser
    from tkinter import filedialog, messagebox, simpledialog, ttk
except ImportError:  # some Pythons come without it (Linux: python3-tk; Homebrew: python-tk)
    tk = None

W, H = 1100, 720
BG, SIDE, LINE, PANEL = "#FFFFFF", "#F2F4F7", "#D0D5DD", "#F8FAFC"
INK, MUTED, ACCENT, GOOD, BAD = "#101828", "#5B6474", "#1F5FBF", "#1E7B34", "#B42318"


class ListVar:
    """A list answer (race ticks, supporting documents) kept alongside the Tk variables."""

    def __init__(self, value):
        self.value, self.picks = list(value or []), None

    def get(self):
        if self.picks:
            self.value = [r for r, v in self.picks.items() if v.get()]
        return list(self.value)

    def set(self, value):
        self.value, self.picks = list(value or []), None


class Form:
    """The answers of one page set (the wizard, or a person dialog): Tk variables made from plain defaults, the
    field widgets, and their error lines."""

    def __init__(self, app, defaults):
        self.app, self.vars, self.rings, self.errs = app, {}, {}, {}
        self.defaults = {}
        for k, val in defaults.items():
            if isinstance(val, bool):
                self.vars[k] = tk.BooleanVar(app.root, value=val)
            elif isinstance(val, list):
                self.vars[k] = ListVar(val)
            elif isinstance(val, dict):
                self.vars[k] = {q: tk.StringVar(app.root, value=a) for q, a in val.items()}
            else:
                self.vars[k] = tk.StringVar(app.root, value=val)
            self.defaults[k] = val

    def values(self):
        return {k: ({q: a.get() for q, a in x.items()} if isinstance(x, dict) else x.get()) for k, x in self.vars.items()}

    def refill(self, new):
        """New defaults (another template, or trust vs individual): answers still at their old default take the new
        one; answers the user changed stay."""
        now = self.values()
        for k, val in new.items():
            if k in self.vars and now.get(k) == self.defaults.get(k) and val != self.defaults.get(k):
                x = self.vars[k]
                if isinstance(x, dict):
                    for q, a in val.items():
                        x[q].set(a)
                else:
                    x.set(val)
        self.defaults = dict(new)

    def labelled(self, parent, name, label, make, hint=None, row=0, col=0, colspan=1, wrap=380):
        box = ttk.Frame(parent)
        box.grid(row=row, column=col, columnspan=colspan, sticky="nw", padx=(0, 28), pady=(8, 2))
        ttk.Label(box, text=label, style="Field.TLabel", wraplength=self.app.px(wrap * colspan), justify="left").pack(anchor="w")
        ring = tk.Frame(box, bg=BG, padx=2, pady=2)
        ring.pack(anchor="w", pady=(2, 0))
        make(ring).pack(anchor="w")
        err = ttk.Label(box, text="", style="Bad.TLabel", wraplength=self.app.px(wrap * colspan))
        err.ring = ring  # packed under it only while there is a problem (show), so no blank line otherwise
        if hint:
            ttk.Label(box, text=hint, style="Hint.TLabel", wraplength=self.app.px(wrap * colspan), justify="left").pack(anchor="w")
        self.rings[name], self.errs[name] = ring, err
        return box

    def entry(self, parent, name, label, width=34, **kw):
        v = self.vars[name]
        return self.labelled(parent, name, label, lambda p: ttk.Entry(p, textvariable=v, width=width, font=self.app.font), **kw)

    def combo(self, parent, name, label, values, width=24, **kw):
        v = self.vars[name]
        return self.labelled(parent, name, label, lambda p: ttk.Combobox(p, textvariable=v, values=values, width=width,
                                                                          state="readonly", font=self.app.font), **kw)

    def suggest(self, parent, name, label, values, width=24, check=check_need, key=str.upper, **kw):
        """An editable dropdown: type anything, or pick a suggestion. The field's default comes first; only values that
        pass check are offered. Saves exactly what's in the box, as an entry would."""
        v = self.vars[name]
        values = suggestions([self.defaults.get(name), *values], check=check, key=key)
        return self.labelled(parent, name, label, lambda p: ttk.Combobox(p, textvariable=v, values=values, width=width,
                                                                          font=self.app.font), **kw)

    def radios(self, parent, name, label, options, var=None, **kw):
        v = var or self.vars[name]
        return self.labelled(parent, name, label, lambda p: radio_row(p, v, options), **kw)

    def file(self, parent, name, label, kinds, width=46, var=None, **kw):
        """A path box + Choose file… (the normal Open window, which gives the file's full location)."""
        v = var or self.vars[name]

        def make(p):
            f = ttk.Frame(p)
            e = ttk.Entry(f, textvariable=v, width=width, font=self.app.font)
            e.pack(side="left")
            end = lambda *a: e.winfo_exists() and e.xview_moveto(1.0)  # noqa: E731  (long paths: show the file name)
            e.bind("<Configure>", end)  # once it has a size (earlier, scrolling does nothing)
            v.trace_add("write", lambda *a: e.after_idle(end) if e.winfo_exists() else None)

            def pick():
                cur = Path(ui._clean_path(v.get())).parent if v.get().strip() else Path.home()
                got = filedialog.askopenfilename(parent=p.winfo_toplevel(), title=label, filetypes=kinds,
                                                 initialdir=str(cur if cur.is_dir() else Path.home()))
                if got:
                    v.set(str(Path(got)))
            ttk.Button(f, text="Choose file…", command=pick).pack(side="left", padx=(8, 0))
            return f
        return self.labelled(parent, name, label, make, **kw)

    def races(self, parent, name, label, **kw):
        lv = self.vars[name]
        picks = {r: tk.BooleanVar(self.app.root, value=r in lv.get()) for r in atf.RACES}
        lv.picks = picks

        def make(p):
            f = ttk.Frame(p)
            for i, r in enumerate(atf.RACES):
                ttk.Checkbutton(f, text=r, variable=picks[r]).grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 30), pady=1)
            return f
        return self.labelled(parent, name, label, make, **kw)

    def show(self, problems):
        """Red outline + message on each field with a problem; clears the rest. Returns how many problems."""
        for name, ring in list(self.rings.items()):
            msg = problems.get(name)
            try:
                ring.configure(bg=BAD if msg else BG)
                err = self.errs[name]
                err.configure(text=f"⚠  {msg}" if msg else "")
                err.pack(anchor="w", after=err.ring) if msg else err.pack_forget()
            except tk.TclError:  # no longer on screen
                pass
        return len(problems)

    def person_fields(self, g, start, home_label):
        """Date of birth, sex, birthplace, race and home state: yours on About you, theirs in the person dialog."""
        self.entry(g, "dob", "Date of birth (MM/DD/YYYY)", width=16, row=start, col=0)
        self.radios(g, "sex", "Sex (as eForms lists it)", [("Male", "Male"), ("Female", "Female")], row=start, col=1)
        born = self.vars["born_us"]
        self.radios(g, "born_us", "Born in the United States?", [("Yes", True), ("No", False)], row=start + 1, col=0)
        place = ttk.Frame(g)
        place.grid(row=start + 1, column=1, sticky="nw")

        def redraw(*a):
            if not place.winfo_exists():
                return
            for w in place.winfo_children():
                w.destroy()
            if born.get():
                self.combo(place, "birth_state", "State of birth", ui.STATES, row=0)
            else:
                self.entry(place, "birth_country", "Country of birth, as eForms spells it", width=24, row=0,
                           hint="For example GERMANY, KOREA, SOUTH, PHILIPPINES")
        redraw()
        born.trace_add("write", redraw)
        self.races(g, "races", "Race / ethnicity (tick one or more)", row=start + 2, col=0, colspan=2)
        self.combo(g, "home_state", home_label, ui.STATES, row=start + 3, col=0)


def radio_row(parent, var, options):
    f = ttk.Frame(parent)
    for text, value in options:
        ttk.Radiobutton(f, text=text, value=value, variable=var).pack(side="left", padx=(0, 18))
    return f


class Scroll:
    """A page that scrolls (mouse wheel included) when it's taller than the window."""

    def __init__(self, app, parent, padding=(40, 28, 40, 20)):
        self.canvas = tk.Canvas(parent, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(parent, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = ttk.Frame(self.canvas, padding=padding)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        app.wheel = self.canvas


class App:
    """One window: "setup is done" (home) or the setup wizard."""

    def __init__(self, root, first=None):
        self.root, self.wizard, self.wheel = root, None, None
        root.title("eForms Form 1 helper")
        root.configure(bg=BG)
        self.family = "Segoe UI" if os.name == "nt" else tkfont.nametofont("TkDefaultFont").actual("family")
        self.font = (self.family, 11)
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)  # 1.25 on a display at 125%
        root.geometry(f"{self.px(W)}x{self.px(H)}")
        root.minsize(self.px(900), self.px(560))
        self._styles()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind_all("<MouseWheel>", lambda e: self._wheel(int(-e.delta / 120)))
        root.bind_all("<Button-4>", lambda e: self._wheel(-1))
        root.bind_all("<Button-5>", lambda e: self._wheel(1))
        if first is None:
            first = not (atf.DATA / "trust.yaml").exists()
        self.start_wizard(first) if first else self.home()

    def px(self, n):
        """Pixels at this display's scale (Tk scales fonts by itself, not pixel sizes)."""
        return int(n * self.scale)

    def _wheel(self, n):
        try:
            if self.wheel is not None:
                self.wheel.yview_scroll(n, "units")
        except tk.TclError:
            pass

    def _styles(self):
        st = ttk.Style(self.root)
        if "vista" in st.theme_names():
            st.theme_use("vista")
        f = self.family
        st.configure(".", font=(f, 11))
        self.root.option_add("*TCombobox*Listbox.font", (f, 11))  # the dropdown's list (not a ttk widget)
        st.configure("TFrame", background=BG)
        st.configure("Side.TFrame", background=SIDE)
        st.configure("TLabel", background=BG, foreground=INK)
        st.configure("H1.TLabel", font=(f, 20, "bold"))
        st.configure("Lead.TLabel", foreground=MUTED, font=(f, 11))
        st.configure("Field.TLabel", font=(f, 11, "bold"))
        st.configure("Hint.TLabel", foreground=MUTED, font=(f, 10))
        st.configure("Good.TLabel", foreground=GOOD, font=(f, 11, "bold"))
        st.configure("Bad.TLabel", foreground=BAD, font=(f, 10, "bold"))
        st.configure("TRadiobutton", background=BG)
        st.configure("TCheckbutton", background=BG)
        st.configure("Big.TButton", font=(f, 12), padding=(18, 8))

    def clear(self):
        for w in self.root.winfo_children():
            w.destroy()

    def main_button(self, parent, text, command):
        """The main action: a plain tk.Button (the Windows theme ignores colours on its own buttons)."""
        return tk.Button(parent, text=text, command=command, bg=ACCENT, fg="#FFFFFF", activebackground="#174A96",
                         activeforeground="#FFFFFF", relief="flat", bd=0, font=(self.family, 12, "bold"), padx=30, pady=9,
                         cursor="hand2")

    def close(self):
        if self.wizard and self.wizard.changed() and not messagebox.askyesno(
                "Close setup?", "Nothing has been saved yet. Close setup anyway?", parent=self.root):
            return
        self.root.destroy()

    def panel(self, parent, rows):
        box = tk.Frame(parent, bg=PANEL, highlightthickness=1, highlightbackground=LINE, padx=16, pady=10)
        for r, (k, val) in enumerate(rows):
            tk.Label(box, text=k, bg=PANEL, fg=MUTED, font=(self.family, 10)).grid(row=r, column=0, sticky="w", padx=(0, 16), pady=2)
            tk.Label(box, text=str(val), bg=PANEL, fg=INK, font=self.font, wraplength=self.px(560), justify="left").grid(
                row=r, column=1, sticky="w", pady=2)
        return box

    # --- home: setup is done ---
    def home(self, note=None, problems=None):
        self.wizard, self.wheel = None, None
        self.clear()
        body = ttk.Frame(self.root, padding=(48, 40))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="eForms Form 1 helper", style="H1.TLabel").pack(anchor="w")
        if problems is None:
            try:
                problems = atf.settings_problems()
            except Exception:
                problems = ["Your settings couldn't be read: open Change my settings."]
        if note:
            ttk.Label(body, text=note, style="Good.TLabel", wraplength=self.px(900)).pack(anchor="w", pady=(10, 0))
        if problems:
            ttk.Label(body, text="Fix these before filing (Change my settings):", style="Field.TLabel").pack(anchor="w", pady=(16, 2))
            for p in problems:
                ttk.Label(body, text=f"•  {p}", style="Bad.TLabel", wraplength=self.px(900), justify="left").pack(anchor="w")
        else:
            ttk.Label(body, text="✔  Your setup is complete.", style="Good.TLabel").pack(anchor="w", pady=(16, 0))
        line = inventory_line()
        if line:
            ttk.Label(body, text=line, style="Lead.TLabel", wraplength=self.px(900)).pack(anchor="w", pady=(16, 0))
        ttk.Label(body, text="Filing and approvals are in the helper's menu, which opens in its own window. Your inventory "
                  "(adding suppressors, changing queued ones) is here too.",
                  style="Lead.TLabel", wraplength=self.px(900)).pack(anchor="w", pady=(16, 18))
        row = ttk.Frame(body)
        row.pack(anchor="w")
        self.main_button(row, "Open the helper", self.open_menu).pack(side="left")
        ttk.Button(row, text="Your inventory", style="Big.TButton", command=self.inventory).pack(side="left", padx=(12, 0))
        ttk.Button(row, text="Change my settings", style="Big.TButton",
                   command=lambda: self.start_wizard(False)).pack(side="left", padx=12)
        if os.name == "nt":
            ttk.Button(row, text="Add a desktop shortcut", style="Big.TButton", command=self.shortcut).pack(side="left")

    def inventory(self):
        import gui_inventory  # (it imports this module)
        return gui_inventory.Inventory(self)

    def open_menu(self):
        try:
            msg = open_menu()
        except Exception:
            return self.error("The helper's menu didn't open")
        if msg:
            messagebox.showinfo("Open the helper", msg, parent=self.root)
        else:
            self.root.destroy()

    def shortcut(self):
        try:
            path = make_shortcut()
        except Exception:
            return self.error("The shortcut wasn't made")
        messagebox.showinfo("Shortcut added", f"Added “{Path(path).stem}” to your desktop.", parent=self.root)

    def error(self, what):
        path = save_error()
        messagebox.showerror("Something went wrong", f"{what}. The details are in {path}.", parent=self.root)

    def start_wizard(self, first):
        self.clear()
        self.wizard = Wizard(self, Setup(first=first))


class Wizard:
    """The setup steps, in the terminal wizard's order; steps that don't apply (trust vs individual) are skipped."""

    STEPS = [("welcome", "Welcome"), ("who", "Who files the forms"), ("template", "Your 5320.23 template"),
             ("trust", "Trust"), ("you", "About you"), ("questions", "Questions 11.A-11.M"), ("cleo", "CLEO"),
             ("firearm", "Firearm"), ("files", "Files"), ("others", "Other responsible persons"), ("review", "Check and save")]

    def __init__(self, app, setup):
        self.app, self.s, self.i = app, setup, 0
        self.form = Form(app, setup.defaults())
        self.start = self.form.values()
        self.others_start = [dict(o) for o in setup.others]
        self.accepted = tk.BooleanVar(app.root, value=False)
        self.rare_breed = tk.StringVar(app.root, value="No")
        self.keep = tk.StringVar(app.root, value="keep" if setup.tpl.exists() else "new")
        self.new_tpl = tk.StringVar(app.root, value="")
        self.template_state = None  # the template the defaults came from: None = the current one, else the new file
        self.kind_state = setup.kind
        self._layout()
        self.show()

    def changed(self):
        return (self.form.values() != self.start or self.s.others != self.others_start or bool(self.s.copies)
                or bool(self.new_tpl.get().strip()) or self.accepted.get())

    def values(self):
        return self.form.values()

    def steps(self):
        trust = self.form.vars["kind"].get() == "trust"
        skip = set() if self.s.first else {"welcome"}
        skip |= {"questions"} if trust else {"template", "trust", "others"}
        return [(k, t) for k, t in self.STEPS if k not in skip]

    def key(self):
        return self.steps()[self.i][0]

    # --- frame: step list | scrolling page | Back / Cancel / Next ---
    def _layout(self):
        root = self.app.root
        self.side = ttk.Frame(root, style="Side.TFrame", width=self.app.px(270))
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)
        tk.Frame(root, bg=LINE, width=1).pack(side="left", fill="y")
        col = ttk.Frame(root)
        col.pack(side="left", fill="both", expand=True)
        bar = ttk.Frame(col, padding=(32, 14))
        bar.pack(side="bottom", fill="x")
        tk.Frame(col, bg=LINE, height=1).pack(side="bottom", fill="x")
        self.back = ttk.Button(bar, text="←  Back", style="Big.TButton", command=self.go_back)
        self.back.pack(side="left")
        ttk.Button(bar, text="Cancel setup", style="Big.TButton", command=self.cancel).pack(side="left", padx=12)
        self.next = self.app.main_button(bar, "Next  →", self.go_next)
        self.next.pack(side="right")
        self.note = ttk.Label(bar, text="", style="Bad.TLabel")
        self.note.pack(side="right", padx=16)
        self.scroll = Scroll(self.app, col)
        self.page = self.scroll.inner

    def cancel(self):
        if self.s.first:
            return self.app.close()
        if self.changed() and not messagebox.askyesno("Cancel?", "Leave without saving your changes?", parent=self.app.root):
            return
        self.app.home()

    def _sidebar(self):
        for w in self.side.winfo_children():
            w.destroy()
        steps, fam = self.steps(), self.app.family
        tk.Label(self.side, text="Setup", bg=SIDE, fg=INK, font=(fam, 15, "bold"), anchor="w").pack(fill="x", padx=22, pady=(24, 2))
        tk.Label(self.side, text=f"Step {self.i + 1} of {len(steps)}", bg=SIDE, fg=MUTED, font=(fam, 10),
                 anchor="w").pack(fill="x", padx=22, pady=(0, 16))
        for n, (_, name) in enumerate(steps):
            if n < self.i:
                mark, fg, bg, weight = "✔", GOOD, SIDE, "normal"
            elif n == self.i:
                mark, fg, bg, weight = "▶", "#FFFFFF", ACCENT, "bold"
            else:
                mark, fg, bg, weight = str(n + 1), MUTED, SIDE, "normal"
            row = tk.Frame(self.side, bg=bg)
            row.pack(fill="x", padx=12, pady=1)
            tk.Label(row, text=mark, width=3, bg=bg, fg=fg, font=(fam, 11, "bold")).pack(side="left", padx=(6, 0), pady=7)
            tk.Label(row, text=name, bg=bg, fg=INK if n < self.i else fg, font=(fam, 11, weight), anchor="w").pack(side="left", fill="x")
        tk.Label(self.side, text="Nothing is saved until the last step.", bg=SIDE, fg=MUTED, font=(fam, 9),
                 anchor="w", wraplength=self.app.px(230), justify="left").pack(side="bottom", fill="x", padx=22, pady=18)

    def show(self):
        for w in self.page.winfo_children():
            w.destroy()
        self.form.rings, self.form.errs = {}, {}
        self.note.configure(text="")
        self._sidebar()
        getattr(self, "page_" + self.key())()
        self.next.configure(text="Save" if self.i == len(self.steps()) - 1 else "Next  →")
        self.back.state(["disabled"] if self.i == 0 else ["!disabled"])
        self.app.wheel = self.scroll.canvas
        self.scroll.canvas.yview_moveto(0)

    def header(self, title, lead):
        ttk.Label(self.page, text=title, style="H1.TLabel").pack(anchor="w")
        ttk.Label(self.page, text=lead, style="Lead.TLabel", wraplength=self.app.px(740), justify="left").pack(anchor="w", pady=(4, 12))

    def grid(self):
        g = ttk.Frame(self.page)
        g.pack(anchor="w", fill="x")
        return g

    def go_back(self):
        if self.i:
            self.i -= 1
            self.show()

    def go_next(self):
        problems = getattr(self, "check_" + self.key(), lambda: {})()
        if self.form.show(problems):
            n = len(problems)
            self.note.configure(text=f"Fix {n} thing{'s' if n > 1 else ''} to continue")
            return
        leave = getattr(self, "leave_" + self.key(), None)
        if leave and leave() is False:
            return
        if self.i == len(self.steps()) - 1:
            return self.save()
        self.i += 1
        self.show()

    # --- the steps ---
    def page_welcome(self):
        self.header("Welcome", "This sets up your details once. You can change them later.")
        box = tk.Frame(self.page, bg=PANEL, highlightthickness=1, highlightbackground=LINE, padx=16, pady=12)
        box.pack(anchor="w", fill="x")
        tk.Label(box, text=ui.DISCLAIMER, bg=PANEL, fg=INK, font=self.app.font, wraplength=self.app.px(700), justify="left").pack(anchor="w")
        g = self.grid()
        self.form.labelled(g, "accept", "Before you start", lambda p: ttk.Checkbutton(
            p, text="I understand and accept", variable=self.accepted), row=0)
        self.form.radios(g, "rare_breed", "Do you own a RareBreed product?", [("No", "No"), ("Yes", "Yes")],
                         var=self.rare_breed, row=1)

    def check_welcome(self):
        return {} if self.accepted.get() else {"accept": "Tick this to go on (or Cancel setup)"}

    def leave_welcome(self):
        if self.rare_breed.get() == "Yes":  # the author's rule (ui._rare_breed_check): nothing saved, the next start asks again
            messagebox.showinfo("eForms Form 1 helper", "SHAME", parent=self.app.root)
            self.app.root.destroy()
            return False

    def page_who(self):
        self.header("Who files the Form 1s?", "You can change this later.")
        v = self.form.vars["kind"]
        for value, title, text in (
                ("trust", "A trust", "You are a responsible person; a 5320.23 goes with each form."),
                ("individual", "Me, as an individual", "No 5320.23; you answer questions 11.A-11.M once here.")):
            f = ttk.Frame(self.page)
            f.pack(anchor="w", pady=6)
            ttk.Radiobutton(f, text=title, value=value, variable=v).pack(anchor="w")
            ttk.Label(f, text=text, style="Hint.TLabel").pack(anchor="w", padx=(24, 0))

    def leave_who(self):
        self._refresh_defaults()

    def _refresh_defaults(self):
        """After trust vs individual or the template changes: new defaults for the answers not changed yet."""
        kind = self.form.vars["kind"].get()
        choice = self._template_choice() if kind == "trust" else None
        if (kind, choice) == (self.kind_state, self.template_state):
            return
        if choice:
            self.s.choose_template(ui._clean_path(choice))
        else:
            self.s.keep_template()
        self.form.refill(dict(self.s.defaults(kind), kind=kind))
        self.kind_state, self.template_state = kind, choice

    def page_template(self):
        self.header("Your 5320.23 template",
                    "The signed 5320.23 you made once with the free generator (Form 1, your details, your CLEO, signed, "
                    "serial TEMPLATE, caliber 00). It is copied for each suppressor, and your answers are read from it so "
                    "you don't type them twice.")
        link = ttk.Label(self.page, text=f"Make it at {ui.GENERATOR_URL}", style="Hint.TLabel", cursor="hand2")
        link.pack(anchor="w", pady=(0, 6))
        link.bind("<Button-1>", lambda e: webbrowser.open(ui.GENERATOR_URL))
        g = self.grid()
        if self.s.tpl.exists():
            self.form.radios(g, "keep", "Your current template", [("Keep it", "keep"), ("Use a different file", "new")],
                             var=self.keep, row=0)
        self.form.file(g, "new_template", "Different file (PDF)" if self.s.tpl.exists() else "Template file (PDF)",
                       [("PDF", "*.pdf")], var=self.new_tpl, row=1)
        self.read_box = ttk.Frame(self.page)
        self.read_box.pack(anchor="w", fill="x", pady=(10, 0))
        self._show_read()
        for v in (self.keep, self.new_tpl):
            v.trace_add("write", lambda *a: self._show_read())

    def _template_choice(self):
        """None = keep the current template; else the chosen file ("" = none chosen yet)."""
        if self.keep.get() == "keep" and self.s.tpl.exists():
            return None
        return self.new_tpl.get().strip()

    def _show_read(self):
        if not self.read_box.winfo_exists():
            return
        for w in self.read_box.winfo_children():
            w.destroy()
        choice = self._template_choice()
        if choice is not None and (not choice or check_file(choice, (".pdf",))):
            return
        pre = _read(atf.read_template, Path(ui._clean_path(choice)) if choice else self.s.tpl)
        if not pre:
            ttk.Label(self.read_box, text="⚠  Couldn't read answers from it (was it made with the generator?). "
                      "You'll type them in.", style="Bad.TLabel", wraplength=self.app.px(740)).pack(anchor="w")
            return
        ttk.Label(self.read_box, text=f"✔  Read {len(pre)} answers from it (never the SSN). You'll check them on the next steps.",
                  style="Good.TLabel").pack(anchor="w", pady=(0, 6))
        self.app.panel(self.read_box, [(label, pre[k]) for k, label in READ_LABELS if pre.get(k)]).pack(anchor="w", fill="x")

    def check_template(self):
        choice = self._template_choice()
        m = None if choice is None else check_file(choice, (".pdf",))
        return {"new_template": m} if m else {}

    def leave_template(self):
        self._refresh_defaults()

    def page_trust(self):
        self.header("Trust", "Exactly as on the trust document.")
        g = self.grid()
        self.form.entry(g, "trust_name", "Trust name", width=48, row=0)
        self.form.suggest(g, "title", "Your title in the trust", self.s.suggest("title", "trust"), width=24, row=1,
                          hint="Pick one or type it as the trust document names you")

    def check_trust(self):
        v = self.values()
        out = {"trust_name": check_need(v["trust_name"]), "title": check_need(v["title"])}
        return {k: m for k, m in out.items() if m}

    def page_you(self):
        trust = self.form.vars["kind"].get() == "trust"
        self.header("About you", "As on your ID." + ("" if trust else " Your name, address, phone and email come from "
                                                     "your eForms account."))
        self.form.person_fields(self.grid(), 0, "State you live in")

    def check_you(self):
        return person_problems(self.values())

    def page_questions(self):
        self.header("Questions 11.A-11.M", "ATF's wording, asked on every Form 1 you file as an individual. Your answers are "
                    "saved, filled in on each form and shown for you to confirm before every batch. 11.M.2 is answered N/A.")
        g = self.grid()
        answers = self.form.vars["answers"]
        for n, (q, text) in enumerate(atf.QUESTIONS_11):
            self.form.radios(g, q, f"{q}.  {text}", [("No", "No"), ("Yes", "Yes")], var=answers[q], row=n, wrap=720)
            answers[q].trace_add("write", lambda *a: self._warn_yes())
        self.form.entry(g, "upin", "Unique Personal Identification Number (UPIN), if ATF issued you one", width=20,
                        row=len(atf.QUESTIONS_11), hint="Leave it empty if you don't have one.")
        self.warn = ttk.Label(self.page, text="", style="Bad.TLabel", wraplength=self.app.px(740))
        self.warn.pack(anchor="w", pady=(10, 0))
        self._warn_yes()

    def _warn_yes(self):
        if getattr(self, "warn", None) is not None and self.warn.winfo_exists():
            yes = any(a.get() == "Yes" for a in self.form.vars["answers"].values())
            self.warn.configure(text="You answered Yes to at least one question. This helper only files when every answer "
                                     "is No: file this application yourself in eForms." if yes else "")

    def check_questions(self):
        return {q: "Answer this" for q, a in self.form.vars["answers"].items() if a.get() not in ("No", "Yes")}

    def page_cleo(self):
        self.header("CLEO", "The chief law enforcement officer you notify: usually your police chief or sheriff.")
        g, f = self.grid(), self.form
        f.entry(g, "cleo_department", "Agency / department", width=36, row=0, col=0)
        f.entry(g, "cleo_official", "Official's name", width=28, row=0, col=1)
        f.suggest(g, "cleo_title", "Official's title", self.s.suggest("cleo_title", f.vars["kind"].get()), width=24,
                  row=1, col=0, hint="As on your 5320.23" if f.vars["kind"].get() == "trust" else None)
        f.entry(g, "cleo_street", "Agency street address", width=36, row=2, col=0)
        f.entry(g, "cleo_zip", "Agency ZIP", width=10, row=2, col=1)
        f.entry(g, "cleo_city", "Agency city", width=24, row=3, col=0)
        f.entry(g, "cleo_county", "Agency county", width=20, row=3, col=1, hint="Without the word County")
        f.combo(g, "cleo_state", "Agency state", ui.STATES, row=4, col=0)

    def check_cleo(self):
        v = self.values()
        out = {k: check_need(v[k]) for k in ("cleo_department", "cleo_official", "cleo_title", "cleo_street", "cleo_zip",
                                              "cleo_city", "cleo_county")}
        out["cleo_state"] = check_state(v["cleo_state"])
        return {k: m for k, m in out.items() if m}

    def page_firearm(self):
        self.header("Firearm", "The same for every suppressor you file.")
        g, f = self.grid(), self.form
        kind = f.vars["kind"].get()
        f.suggest(g, "model", "Model", self.s.suggest("model", kind), width=20, row=0, col=0)
        f.suggest(g, "overall_length", "Default overall length (inches)", self.s.suggest("overall_length", kind), width=10,
                  check=check_inches, key=_length_key, row=0, col=1, hint="For new suppressors; each one can have its own.")
        var = f.vars["description"]
        under = ttk.Frame(self.page)
        count = ttk.Label(under, style="Hint.TLabel")

        def make(p):
            t = tk.Text(p, width=70, height=3, wrap="word", font=self.app.font, relief="solid", bd=1)
            t.insert("1.0", var.get())

            def sync(*a):
                text = t.get("1.0", "end").strip().replace("\n", " ")
                if text != var.get():
                    var.set(text)
                count.configure(text=f"{len(text)} of {atf.DESCRIPTION_MAX} characters")

            def standard():  # only the app's own wording: this is a statement on a federal form
                t.delete("1.0", "end")
                t.insert("1.0", ui.DEFAULT_DESCRIPTION)
                sync()
            t.bind("<KeyRelease>", sync)
            sync()
            self.desc_text, self.desc_standard = t, standard
            return t
        f.labelled(g, "description", f"Description (up to {atf.DESCRIPTION_MAX} characters; edit if you like)", make,
                   row=1, col=0, colspan=2)
        under.pack(anchor="w", fill="x", pady=(self.app.px(4), 0))
        self.std_desc = ttk.Button(under, text="Use the standard description", command=self.desc_standard)
        self.std_desc.pack(side="left")
        count.pack(side="left", padx=self.app.px(12))

    def check_firearm(self):
        v = self.values()
        out = {"model": check_need(v["model"]), "overall_length": check_inches(v["overall_length"]),
               "description": check_description(v["description"])}
        return {k: m for k, m in out.items() if m}

    def page_files(self):
        trust = self.form.vars["kind"].get() == "trust"
        self.header("Files", "Uploaded with each Form 1. They stay where they are: the helper remembers where.")
        g, f = self.grid(), self.form
        f.file(g, "eft", "Fingerprint file (.eft)", [("Fingerprint file", "*.eft")], row=0,
               hint="From your fingerprinting appointment.")
        f.file(g, "photo", "Photo of you (eForms requires it)", [("Photo", "*.jpg *.jpeg *.png")], row=1)
        if trust:
            f.file(g, "trust_document", "Trust document (PDF)", [("PDF", "*.pdf")], row=2)
        ttk.Label(self.page, text="Supporting documents", style="Field.TLabel").pack(anchor="w", pady=(16, 0))
        ttk.Label(self.page, text="Uploaded with each firearm, e.g. photos of the tools or materials you'll use.",
                  style="Hint.TLabel").pack(anchor="w")
        self.docs_box = ttk.Frame(self.page)
        self.docs_box.pack(anchor="w", fill="x", pady=4)
        self._docs()

    def _docs(self):
        for w in self.docs_box.winfo_children():
            w.destroy()
        docs = self.form.vars["docs"]
        for n, d in enumerate(docs.get()):
            row = ttk.Frame(self.docs_box)
            row.pack(anchor="w", pady=2)
            ttk.Label(row, text=f"{Path(d['path']).name}  ({d['description']})", width=56).pack(side="left")
            ttk.Button(row, text="Remove", command=lambda n=n: (docs.set(docs.get()[:n] + docs.get()[n + 1:]), self._docs())).pack(side="left")
        ttk.Button(self.docs_box, text="Add a supporting document…", command=self._add_doc).pack(anchor="w", pady=(6, 0))

    def _add_doc(self):
        got = filedialog.askopenfilename(parent=self.app.root, title="Supporting document")
        if not got:
            return
        desc = simpledialog.askstring("Supporting document", "Short description (e.g. 3D PRINTER):", parent=self.app.root)
        if desc and desc.strip():
            docs = self.form.vars["docs"]
            docs.set(docs.get() + [{"path": str(Path(got)), "description": desc.strip().upper()}])
            self._docs()

    def check_files(self):
        v = self.values()
        out = {"eft": check_file(v["eft"], (".eft",)), "photo": check_file(v["photo"], PHOTO)}
        if v["kind"] == "trust":
            out["trust_document"] = check_file(v["trust_document"], (".pdf",))
        return {k: m for k, m in out.items() if m}

    def page_others(self):
        self.header("Other responsible persons",
                    "Everyone else the trust names as a responsible person (e.g. a co-trustee) goes on each Form 1 too, "
                    "with their own signed 5320.23, photo and fingerprints. You are responsible person 1.")
        box = ttk.Frame(self.page)
        box.pack(anchor="w", fill="x")
        if not self.s.others:
            ttk.Label(box, text="Just you so far.", style="Lead.TLabel").pack(anchor="w", pady=(0, 8))
        for n, p in enumerate(self.s.others):
            row = ttk.Frame(box)
            row.pack(anchor="w", pady=3)
            ttk.Label(row, text=f"{n + 2}.  {ui._rp_label(p)}", width=48).pack(side="left")
            ttk.Button(row, text="Change…", command=lambda n=n: PersonDialog(self, n)).pack(side="left", padx=(0, 8))
            ttk.Button(row, text="Remove", command=lambda n=n: self._remove(n)).pack(side="left")
        ttk.Button(box, text="Add a responsible person…", style="Big.TButton",
                   command=lambda: PersonDialog(self, None)).pack(anchor="w", pady=(10, 0))

    def _remove(self, n):
        if messagebox.askyesno("Remove", f"Remove {ui._rp_label(self.s.others[n])}?", parent=self.app.root):
            self.s.remove_person(n)
            self.show()

    def page_review(self):
        v = self.values()
        trust = v["kind"] == "trust"
        self.header("Check and save", "Nothing has been saved yet. Go Back to change anything, or Save.")
        rows = [("Files as", "a trust" if trust else "an individual")]
        if trust:
            rows += [("Trust", v["trust_name"]), ("Your title", v["title"]),
                     ("5320.23 template", "the new file" if self.s.new_tpl else "your current one"),
                     ("Other responsible persons", str(len(self.s.others)) if self.s.others else "none")]
        else:
            rows += [("Questions 11.A-11.M", "all No" if set(v["answers"].values()) == {"No"} else "at least one Yes")]
        rows += [("Date of birth", v["dob"]), ("CLEO", f"{v['cleo_official']}, {v['cleo_department']}"),
                 ("Model / length", f"{v['model']}, {v['overall_length']} in"),
                 ("Fingerprints", Path(v["eft"]).name), ("Photo", Path(v["photo"]).name),
                 ("Supporting documents", str(len(v["docs"])) if v["docs"] else "none")]
        self.app.panel(self.page, rows).pack(anchor="w", fill="x")

    def save(self):
        try:
            problems = self.s.save(self.values())
        except Exception:
            return self.app.error("Your settings weren't saved")
        trust = self.values()["kind"] == "trust"
        self.app.home("✔  Settings saved." + ("" if problems or not trust else " Your 5320.23 template stamps correctly."),
                      problems)


class PersonDialog:
    """Add or change another responsible person: their own template (read as soon as it's picked), details and files."""

    def __init__(self, wizard, i):
        self.w, self.i, self.app = wizard, i, wizard.app
        p = wizard.s.others[i] if i is not None else {}
        self.has_current = bool(p.get("template")) and (atf.FORMS / p["template"]).is_file()
        self.top = tk.Toplevel(self.app.root, bg=BG)
        self.top.title("Responsible person")
        self.top.transient(self.app.root)
        self.top.geometry(f"{self.app.px(900)}x{self.app.px(640)}")
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self.tpl = tk.StringVar(self.app.root, value="")
        self.read_from = None
        _, d = wizard.s.person_defaults(i)
        self.form = Form(self.app, {k: v for k, v in d.items() if not k.startswith("_")})
        bar = ttk.Frame(self.top, padding=(28, 12))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text="Cancel", style="Big.TButton", command=self.close).pack(side="left")
        self.app.main_button(bar, "OK", self.ok).pack(side="right")
        self.scroll = Scroll(self.app, self.top, padding=(28, 20, 28, 10))
        n = (i if i is not None else len(wizard.s.others)) + 2
        ttk.Label(self.scroll.inner, text=f"Responsible person {n}", style="H1.TLabel").pack(anchor="w")
        ttk.Label(self.scroll.inner, text="They make and sign their OWN 5320.23 with the generator (the CLEO where THEY "
                  "live, serial TEMPLATE, caliber 00). Each suppressor's serial, caliber and the filing date are stamped on "
                  "it: make sure they agree to that.", style="Lead.TLabel", wraplength=self.app.px(780), justify="left").pack(anchor="w", pady=(4, 8))
        self.g = ttk.Frame(self.scroll.inner)
        self.g.pack(anchor="w")
        self._fields()
        self.tpl.trace_add("write", lambda *a: self._read())
        self.top.grab_set()

    def close(self):
        self.app.wheel = self.w.scroll.canvas
        self.top.destroy()

    def _fields(self):
        for w in self.g.winfo_children():
            w.destroy()
        f = self.form
        f.rings, f.errs = {}, {}
        f.file(self.g, "template", "Their signed 5320.23 (PDF)" + (": empty = keep the current one" if self.has_current else ""),
               [("PDF", "*.pdf")], var=self.tpl, row=0, col=0, colspan=2)
        self.read_note = ttk.Label(self.g, text="", style="Good.TLabel")
        self.read_note.grid(row=1, column=0, columnspan=2, sticky="w")
        f.suggest(self.g, "title", "Their title in the trust", ["Trustee"] + TRUST_TITLES, width=20, row=2, col=0)
        f.entry(self.g, "email", "Email (optional)", width=28, row=2, col=1)
        f.entry(self.g, "first_name", "First name", width=20, row=3, col=0)
        f.entry(self.g, "middle_name", "Middle name or initial", width=20, row=3, col=1)
        f.entry(self.g, "last_name", "Last name", width=20, row=4, col=0)
        f.combo(self.g, "suffix", "Suffix", [""] + atf.NAME_SUFFIXES, width=6, row=4, col=1)
        f.entry(self.g, "street", "Home street address", width=30, row=5, col=0)
        f.entry(self.g, "zip", "Home ZIP", width=10, row=5, col=1)
        f.entry(self.g, "city", "Home city", width=20, row=6, col=0)
        f.person_fields(self.g, 7, "Home state (state of residence)")
        f.file(self.g, "eft", "Their fingerprint file (.eft)", [("Fingerprint file", "*.eft")], width=30, row=11, col=0)
        f.file(self.g, "photo", "Their photo (eForms requires it)", [("Photo", "*.jpg *.jpeg *.png")], width=30, row=11, col=1)

    def _new_tpl(self):
        s = self.tpl.get().strip()
        return Path(ui._clean_path(s)) if s else None

    def _read(self):
        """A valid template just picked: its details become the defaults (answers already typed stay)."""
        new = self._new_tpl()
        if not new or check_file(str(new), (".pdf",)) or new == self.read_from:
            return
        self.read_from = new
        pre, d = self.w.s.person_defaults(self.i, new)
        self.form.refill({k: v for k, v in d.items() if not k.startswith("_")})
        self._fields()
        self.read_note.configure(text=f"✔  Read {len(pre)} details from it (never the SSN)." if pre else "")

    def ok(self):
        v = self.form.values()
        new = self._new_tpl()
        problems = person_checks(v, self.has_current or bool(new))
        if new and check_file(str(new), (".pdf",)):
            problems["template"] = check_file(str(new), (".pdf",))
        if self.form.show(problems):
            return
        self.w.s.set_person(self.i, v, new)
        self.close()
        self.w.show()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if tk is None:
        sys.exit("This Python has no Tkinter, which the setup window needs. Linux: install python3-tk; macOS with "
                 "Homebrew: brew install python-tk. Or use the menu: ./atf")
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on scaled displays
        except Exception:
            pass
    root = tk.Tk()
    try:
        App(root, first=True if "--setup" in argv else None)
        root.mainloop()
    except Exception:
        path = save_error()
        try:
            messagebox.showerror("Something went wrong", f"The details are in {path}.")
        except Exception:
            pass
        raise


if __name__ == "__main__":
    sys.modules.setdefault("gui", sys.modules[__name__])  # gui_inventory's `import gui` gets this run, not a second copy
    main()
