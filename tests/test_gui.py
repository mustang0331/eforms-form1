"""The setup window (src/gui.py). Its answers must make exactly the settings the terminal wizard makes, so each
setup is run both ways from the same answers and the saved files compared. Window tests need a display (skipped
without one, e.g. on Linux CI)."""
import os
import shutil

import pytest
import yaml

from conftest import FIXTURE, FIXTURE_ANSWERS, OTHER_RP, D, atf, ui
import gui

QUIT = lambda kw: "quit"  # noqa: E731


def saved():
    return yaml.safe_load((atf.DATA / "trust.yaml").read_text(encoding="utf-8"))


def fresh():
    """Back to a first run: no settings, no template, no inventory."""
    for p in (atf.DATA / "trust.yaml", atf.FORMS / "5320.23.pdf", atf.SUPP):
        p.unlink(missing_ok=True)


def files(sandbox, *names):
    f = sandbox / "files"
    for name in names:
        (f / name).write_bytes(b"x")
    return f


def test_trust_setup_saves_what_the_terminal_wizard_saves(sandbox, answers, screen):
    f = files(sandbox, "prints.eft", "me.jpg", "My Trust.pdf", "printer.jpg")
    tpl = f / "signed 5320.pdf"
    shutil.copy(FIXTURE, tpl)
    answers(True, False, D, str(tpl), "Doe Family Trust", D, D, "Male", ["Asian"], D, D, "Ohio",
            D, "Pat Chief", D, D, D, D, "Clark", D, D, D, D,
            str(f / "prints.eft"), str(f / "me.jpg"), str(f / "My Trust.pdf"), True, str(f / "printer.jpg"), "3d printer",
            False, "done", QUIT)
    ui.menu()
    terminal = saved()
    fresh()
    s = gui.Setup(first=True)
    assert s.choose_template(tpl) == FIXTURE_ANSWERS
    v = s.defaults()
    assert (v["kind"], v["trust_name"], v["title"], v["cleo_official"]) == ("trust", "DOE FAMILY TRUST", "Settlor", "PAT EXAMPLE")
    v.update(trust_name="Doe Family Trust", races=["Asian"], cleo_official="Pat Chief", cleo_county="Clark",
             eft=str(f / "prints.eft"), photo=str(f / "me.jpg"), trust_document=str(f / "My Trust.pdf"),
             docs=[{"path": str(f / "printer.jpg"), "description": "3D PRINTER"}])
    assert s.save(v) == []                                             # complete, and the template stamps
    assert saved() == terminal
    assert (atf.FORMS / "5320.23.pdf").read_bytes() == tpl.read_bytes() and atf.SUPP.exists()


def test_individual_setup_saves_what_the_terminal_wizard_saves(sandbox, answers, screen):
    f = files(sandbox, "prints.eft", "me.jpg")
    cleo = ["SPRINGFIELD POLICE DEPARTMENT", "Pat Chief", "CHIEF OF POLICE", "200 MAIN ST", "45502", "Springfield", "Clark", "Ohio"]
    answers(True, False, "individual", "01/02/1980", "Male", ["White"], True, "Ohio", "Ohio",
            *["No"] * len(atf.QUESTIONS_11), "N/A", *cleo, D, D, D, str(f / "prints.eft"), str(f / "me.jpg"), False, QUIT)
    ui.menu()
    terminal = saved()
    fresh()
    s = gui.Setup(first=True)
    v = s.defaults("individual")
    v.update(dob="01/02/1980", races=["White"], birth_state="Ohio", home_state="Ohio", upin="N/A",
             answers={q: "No" for q, _ in atf.QUESTIONS_11}, eft=str(f / "prints.eft"), photo=str(f / "me.jpg"),
             **dict(zip(["cleo_department", "cleo_official", "cleo_title", "cleo_street", "cleo_zip", "cleo_city",
                         "cleo_county", "cleo_state"], cleo)))
    assert s.save(v) == []
    assert saved() == terminal and saved()["individual"]["upin"] == ""  # "N/A" = no UPIN, as in the terminal
    assert not (atf.FORMS / "5320.23.pdf").exists()


def test_saving_the_defaults_changes_nothing(configured):
    """Opening Settings and saving without changes: the file stays as it was (state spellings, ZIP types)."""
    before = saved()
    s = gui.Setup()
    assert s.save(s.defaults()) == [] and saved() == before


def test_a_new_template_wins_a_kept_one_only_fills_gaps(configured):
    t = saved()
    t["cleo"]["official"] = "OLD CHIEF"
    del t["cleo"]["address"]["city"]
    (atf.DATA / "trust.yaml").write_text(yaml.safe_dump(t), encoding="utf-8")
    kept = gui.Setup().defaults()
    assert kept["cleo_official"] == "OLD CHIEF" and kept["cleo_city"] == FIXTURE_ANSWERS["cleo.address.city"]
    newt = configured / "files" / "new.pdf"
    shutil.copy(FIXTURE, newt)
    s = gui.Setup()
    s.choose_template(newt)
    assert s.defaults()["cleo_official"] == FIXTURE_ANSWERS["cleo.official"]
    assert s.defaults("individual")["cleo_official"] == "OLD CHIEF"   # an individual has no template


def test_other_responsible_person_add_and_remove(configured):
    f = files(configured, "jane.eft", "jane.jpg")
    theirs = configured / "files" / "jane 5320.pdf"
    shutil.copy(FIXTURE, theirs)
    s = gui.Setup()
    pre, d = s.person_defaults(None, theirs)
    assert pre and d["dob"] == FIXTURE_ANSWERS["responsible_persons.0.dob"]            # read from their template
    d.update({k: OTHER_RP[k] for k in ("title", "first_name", "last_name", "email", "sex")},
             street="300 ELM ST", zip="45503", city="Springfield", home_state="Ohio", races=["White"],
             eft=str(f / "jane.eft"), photo=str(f / "jane.jpg"))
    p = s.set_person(None, d, theirs)
    assert p["template"] == "5320.23_jane-roe.pdf" and p["race"] == "White" and p["home_address"]["zip"] == "45503"
    v = s.defaults()
    assert s.save(v) == []                                                     # both templates stamp
    assert (atf.FORMS / "5320.23_jane-roe.pdf").read_bytes() == theirs.read_bytes()
    assert [r.get("first_name") for r in saved()["responsible_persons"]] == [None, "Jane"]
    s = gui.Setup()
    s.remove_person(0)
    s.save(s.defaults())
    assert len(saved()["responsible_persons"]) == 1


def test_checks():
    assert gui.check_date("1/2/80") and gui.check_date("01/02/1980") is None
    assert gui.check_state("ohio") is None and gui.check_state("Ohoi")
    assert gui.check_inches("6.5") is None and gui.check_inches("six")
    assert gui.check_description("x" * 100) is None and "101 characters" in gui.check_description("x" * 101)
    assert gui.check_birth_country("usa") and gui.check_birth_country("germany") is None
    assert gui.check_file("") == "Choose the file" and gui.check_file("", required=False) is None
    assert gui.state_value("OHIO", "Ohio") == "OHIO" and gui.state_value("OHIO", "Texas") == "Texas"
    assert gui.picked_races(["White", "Asian"]) == ["Asian", "White"] and gui.picked_races(["White"]) == "White"


def test_suggest_calibers_and_lengths():
    rows = [{"caliber": c, "overall_length": n} for c, n in
            [("45", "7"), (".22", "6.5"), ("22", "6.5"), ("22", "12.0"), ("9mm", ""), ("22", "6.50"), (" ", "long")]]
    cal = gui.suggest_calibers(rows)
    assert cal[:3] == ["22", "45", "9mm"]                            # most used first; ".22" = "22", spelled as most typed
    assert cal[3:] == ["9", "5.56", "30"]                            # then the common list, without what's there already
    assert gui.suggest_calibers([]) == gui.COMMON_CALIBERS
    assert gui.suggest_lengths(rows) == ["6.5", "7", "12.0"]         # "6.50" = "6.5"; blank and "long" left out; 12 = 12.0
    assert gui.suggest_lengths([]) == gui.COMMON_LENGTHS
    for c in gui.COMMON_CALIBERS:
        assert gui.check_need(c) is None and ui._one_caliber(c) is True
    for n in gui.COMMON_LENGTHS:
        assert gui.check_inches(n) is None


def test_suggestions_put_the_saved_value_first_and_pass_the_checks(configured):
    t = saved()
    t["responsible_persons"][0]["title"] = "trustee"
    t["cleo"]["title"] = "SHERIFF"
    t["firearm"].update(model="MK1", overall_length=6.5)
    (atf.DATA / "trust.yaml").write_text(yaml.safe_dump(t), encoding="utf-8")
    s = gui.Setup()
    assert s.suggest("title") == ["trustee", "Settlor", "Co-Trustee", "Grantor"]       # one Trustee, the saved spelling
    assert s.suggest("cleo_title") == ["SHERIFF", "CHIEF OF POLICE"]                   # saved, then template = default
    assert s.suggest("model")[0] == "MK1" and "N/A" in s.suggest("model")
    assert s.suggest("overall_length") == ["6.5", "12", "7"]
    for name, check in (("title", gui.check_need), ("cleo_title", gui.check_need), ("model", gui.check_need),
                        ("overall_length", gui.check_inches)):
        assert all(check(x) is None for x in s.suggest(name))
    assert all(gui.check_need(x) is None for x in gui.TRUST_TITLES + gui.CLEO_TITLES + gui.MODELS)


# ---------- the window ----------
@pytest.fixture(scope="session")
def tk_root():
    """ONE Tk for the whole run: creating Tk again and again in one process fails now and then on Windows ("Can't
    find a usable tk.tcl"), which skipped a test at random. No display = skipped, except on Windows (a real failure)."""
    tk = pytest.importorskip("tkinter")
    if os.name == "nt" and os.environ.get("ATF_GUI_SHOTS"):
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # as gui.main(): screenshots show the real thing
    try:
        r = tk.Tk()
    except tk.TclError as e:
        if os.name == "nt":
            raise
        pytest.skip(f"no display ({e})")
    r.withdraw()
    yield r
    tk.Tk.destroy(r)


@pytest.fixture
def root(tk_root, monkeypatch):
    """The shared Tk, emptied; message boxes recorded in .shown; destroy() (closing the app) recorded, not done."""
    for w in tk_root.winfo_children():
        w.destroy()
    tk_root.shown, tk_root.closed = [], False
    monkeypatch.setattr(tk_root, "destroy", lambda: setattr(tk_root, "closed", True), raising=False)
    for name in ("showinfo", "showerror"):
        monkeypatch.setattr(gui.messagebox, name, lambda *a, **k: tk_root.shown.append(a))
    yield tk_root
    for w in tk_root.winfo_children():
        w.destroy()


def test_window_first_run_trust(sandbox, root):
    f = files(sandbox, "prints.eft", "me.jpg", "trust.pdf")
    tpl = f / "signed.pdf"
    shutil.copy(FIXTURE, tpl)
    app = gui.App(root)
    w = app.wizard
    assert w.key() == "welcome" and [k for k, _ in w.steps()][-1] == "review"
    w.go_next()
    assert w.key() == "welcome" and "Tick this" in w.form.errs["accept"].cget("text")    # must accept first
    w.accepted.set(True)
    w.go_next()
    w.go_next()                                                                         # who: a trust (default)
    assert w.key() == "template"
    w.go_next()
    assert w.form.errs["new_template"].cget("text").endswith("Choose the file")
    w.new_tpl.set(str(tpl))
    w.go_next()
    assert w.key() == "trust" and w.form.vars["trust_name"].get() == FIXTURE_ANSWERS["trust.name"]   # read from it
    w.go_next()
    assert w.key() == "you" and w.form.vars["dob"].get() == "01/02/1980"
    w.form.vars["dob"].set("1/2/80")
    w.go_next()
    assert w.key() == "you" and w.form.rings["dob"].cget("bg") == gui.BAD and "Fix 2 things" in w.note.cget("text")
    w.form.vars["dob"].set("01/02/1980")
    w.form.vars["races"].set(["White"])
    w.go_next()
    assert w.key() == "cleo"
    w.go_next()
    assert set(w.form.errs) >= {"cleo_county"} and w.form.errs["cleo_county"].cget("text")       # the template has no county
    w.form.vars["cleo_county"].set("Clark")
    w.go_next()
    w.go_next()                                                                         # firearm: defaults
    assert w.key() == "files"
    w.form.vars["eft"].set(str(f / "prints.eft"))
    w.form.vars["photo"].set(str(f / "me.jpg"))
    w.form.vars["trust_document"].set(str(f / "trust.pdf"))
    w.go_next()
    w.go_next()                                                                         # others: just you
    assert w.key() == "review" and w.next.cget("text") == "Save"
    w.go_next()
    t = saved()
    assert app.wizard is None and t["trust"]["name"] == FIXTURE_ANSWERS["trust.name"] and t["cleo"]["address"]["county"] == "Clark"
    assert t["responsible_persons"][0]["race"] == "White" and t["accepted_disclaimer"]
    assert (atf.FORMS / "5320.23.pdf").read_bytes() == tpl.read_bytes() and atf.settings_problems() == []
    assert not root.shown                                                               # no error popups


def test_window_individual_skips_trust_steps(configured, root):
    app = gui.App(root)
    app.start_wizard(False)                                                             # Change my settings
    w = app.wizard
    w.form.vars["kind"].set("individual")
    w.go_next()
    assert [k for k, _ in w.steps()] == ["who", "you", "questions", "cleo", "firearm", "files", "review"]
    assert w.key() == "you"
    w.go_next()
    w.go_next()
    assert w.key() == "questions" and len([k for k in w.form.errs if k.startswith("11.")]) == len(atf.QUESTIONS_11)
    for a in w.form.vars["answers"].values():
        a.set("No")
    w.go_next()
    assert w.key() == "cleo"


def test_window_cancel_and_rare_breed_save_nothing(sandbox, root, monkeypatch):
    app = gui.App(root)
    app.wizard.accepted.set(True)
    app.wizard.rare_breed.set("Yes")
    app.wizard.go_next()
    assert root.shown and root.shown[0][1] == "SHAME" and root.closed and not (atf.DATA / "trust.yaml").exists()


def test_window_home_when_set_up(configured, root, monkeypatch):
    app = gui.App(root)
    assert app.wizard is None                                                           # set up: home, not the wizard
    app.start_wizard(False)
    assert app.wizard.key() == "who" and not app.wizard.changed()
    app.wizard.form.vars["cleo_title"].set("SHERIFF")
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
    assert app.wizard.changed()
    app.wizard.cancel()
    assert app.wizard is None and saved()["cleo"]["title"] == "CHIEF OF POLICE"


def test_window_suggestions_and_the_standard_description(configured, root):
    app = gui.App(root)
    app.start_wizard(False)
    w = app.wizard
    w.i = [k for k, _ in w.steps()].index("firearm")
    w.show()
    box = w.form.rings["overall_length"].winfo_children()[0]
    assert str(box.cget("state")) == "normal" and list(box.cget("values"))[:2] == ["12", "6.5"]   # editable; saved first
    w.form.vars["overall_length"].set("8.25")                                       # anything can be typed
    w.desc_text.delete("1.0", "end")
    w.desc_text.insert("1.0", "SOMETHING ELSE")
    w.form.vars["description"].set("SOMETHING ELSE")         # as typing does (key events don't reach a hidden window)
    w.std_desc.invoke()
    assert w.form.vars["description"].get() == ui.DEFAULT_DESCRIPTION
    assert w.desc_text.get("1.0", "end").strip() == ui.DEFAULT_DESCRIPTION
    w.go_next()
    w.i = len(w.steps()) - 1
    w.show()
    w.go_next()                                                                         # save
    assert saved()["firearm"]["overall_length"] == "8.25" and saved()["firearm"]["description"] == ui.DEFAULT_DESCRIPTION


@pytest.mark.skipif(not os.environ.get("ATF_GUI_SHOTS"), reason="set ATF_GUI_SHOTS=<folder> for screenshots (needs Pillow)")
def test_screenshots(sandbox, root):
    """Not a check: a PNG of each page with made-up data, to look at (ATF_GUI_SHOTS=<folder>)."""
    from pathlib import Path
    ImageGrab = pytest.importorskip("PIL.ImageGrab")
    out = Path(os.environ["ATF_GUI_SHOTS"])
    out.mkdir(parents=True, exist_ok=True)
    f = files(sandbox, "prints.eft", "me.jpg", "trust.pdf", "printer.jpg")
    tpl = f / "5320.23 signed.pdf"
    shutil.copy(FIXTURE, tpl)
    root.deiconify()
    app = gui.App(root)
    w = app.wizard

    def shot(name):
        root.update()
        root.after(300)
        root.update()
        if os.name == "nt":
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            rect = (ctypes.c_long * 4)()
            ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect))
            box = tuple(rect)
        else:
            box = (root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx() + root.winfo_width(),
                   root.winfo_rooty() + root.winfo_height())
        ImageGrab.grab(bbox=box, all_screens=True).save(out / f"{name}.png")

    root.geometry("+20+20")
    root.lift()
    root.attributes("-topmost", True)
    shot("01-welcome")
    w.accepted.set(True)
    w.go_next()
    shot("02-who")
    w.go_next()
    w.new_tpl.set(str(tpl))
    shot("03-template")
    w.go_next()
    shot("04-trust")
    w.go_next()
    w.form.vars["dob"].set("1/2/80")
    w.go_next()
    shot("05-you-error")
    w.form.vars["dob"].set("01/02/1980")
    w.form.vars["races"].set(["White"])
    w.go_next()
    w.form.vars["cleo_county"].set("Clark")
    shot("06-cleo")
    w.go_next()
    shot("07-firearm")
    w.go_next()
    for k, name in (("eft", "prints.eft"), ("photo", "me.jpg"), ("trust_document", "trust.pdf")):
        w.form.vars[k].set(str(f / name))
    w.form.vars["docs"].set([{"path": str(f / "printer.jpg"), "description": "3D PRINTER"}])
    w.show()
    shot("08-files")
    w.go_next()
    shot("09-others")
    dialog = gui.PersonDialog(w, None)
    root.update()
    dialog.top.geometry("+60+60")
    root.update()
    import ctypes
    if os.name == "nt":
        hwnd = ctypes.windll.user32.GetParent(dialog.top.winfo_id())
        rect = (ctypes.c_long * 4)()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect))
        root.after(300)
        root.update()
        ImageGrab.grab(bbox=tuple(rect), all_screens=True).save(out / "10-person-dialog.png")
    dialog.close()
    w.go_next()
    shot("11-review")
    w.go_next()
    shot("12-home")
    app.start_wizard(False)
    app.wizard.form.vars["kind"].set("individual")
    app.wizard.go_next()
    app.wizard.go_next()
    shot("13-questions")
    root.attributes("-topmost", False)
    root.withdraw()


@pytest.mark.skipif(os.name != "nt", reason="Windows shortcuts")
def test_desktop_shortcut_into_a_folder(tmp_path):
    path = gui.make_shortcut(tmp_path)
    assert path.endswith("eForms Form 1 helper.lnk") and (tmp_path / "eForms Form 1 helper.lnk").exists()
