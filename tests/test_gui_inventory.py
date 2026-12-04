"""Your inventory in the window (src/gui_inventory.py): the table and its views, adding suppressors (the same CSV as
the terminal's add_flow from the same answers), editing queued items (filed/approved locked), and server mode. Window
tests share conftest's one Tk; skipped without a display (e.g. Linux CI)."""
import os
from pathlib import Path

import pytest
import yaml

from conftest import atf, queue, ui
import gui
import gui_inventory as gi
import remote
from test_gui import grab
from test_server_mode import connect as server_connect, fake  # noqa: F401  (fake: the fake inventory server fixture)

NEVER = lambda *a, **k: pytest.fail("no confirmation expected")  # noqa: E731


def rows():
    return {r["serial_number"]: r for r in atf.load_rows()}


def texts(w):
    """Every text the window shows (labels, buttons, table cells), to check what a screenshot could carry."""
    out = []
    try:
        out.append(str(w.cget("text")))
    except Exception:
        pass
    if w.winfo_class() == "Treeview":
        out += [str(x) for iid in w.get_children() for x in w.item(iid, "values")]
    for c in w.winfo_children():
        out += texts(c)
    return out


def shown(root):
    return " | ".join(texts(root))


def inventory_rows():
    """Made-up inventory: approved (built, with conditions), filed, pending, queued, an SBR in the queue."""
    base = {c: "" for c in atf.COLS}
    atf.save_rows([
        dict(base, serial_number="T10", caliber="9", overall_length="7", status="approved", application_number="900000110",
             filed_date="01/05/2026", approved_date="03/01/2026", eform_id="1000110", built="yes", design="PCC Short"),
        dict(base, serial_number="T2", caliber="22", overall_length="6.5", status="approved", application_number="900000102",
             filed_date="01/05/2026", approved_date="02/20/2026", conditions="see letter"),
        dict(base, serial_number="T11", caliber="9", overall_length="7", status="filed", application_number="900000111",
             filed_date="11/01/2026"),
        dict(base, serial_number="T12", caliber="45", overall_length="12", status="pending"),
        dict(base, serial_number="T13", caliber="9", overall_length="7", status=""),
        dict(base, serial_number="T14", caliber="9", overall_length="7", status="")])


SBR = {"serial_number": "XYZ123", "type": "SHORT BARRELED RIFLE", "mfr_code": "", "mfr_name": "EXAMPLE ARMS LLC",
       "mfr_address": "ANYTOWN, OH", "mfr_country": "UNITED STATES", "model": "M4E1", "caliber": "5.56", "unit": "CALIBER",
       "barrel_length": "10.3", "overall_length": "30", "description": "", "photo": "", "status": ""}


# ---------- no window ----------
def test_add_plan_checks_like_add_flow(configured):
    queue(("T054", "9", "filed"), ("T057", "9"))
    have = atf.load_rows()
    ok = {"count": "2", "serial": "T055", "caliber": "9", "length": "12"}
    assert gi.add_plan(have, ok) == ({}, ["T055", "T056"])
    assert gi.add_plan(have, dict(ok, count="101"))[0]["count"] == "A number from 1 to 100"
    assert gi.add_plan(have, dict(ok, serial=" "))[0]["serial"] == "Enter a serial number"
    assert gi.add_plan(have, dict(ok, serial="t054"))[0]["serial"] == "That serial is already in the list"
    assert gi.add_plan(have, dict(ok, serial="XYZ"))[0]["serial"].startswith("To add several")
    assert gi.add_plan(have, dict(ok, count="5"))[0]["serial"] == "Already in your list: T057. Nothing added."
    assert gi.add_plan(have, dict(ok, caliber=" ", length="six"))[0].keys() == {"caliber", "length"}
    assert gi.add_defaults(have) == {"count": "1", "serial": "T058", "caliber": "9", "length": "12"}


# ---------- adding ----------
def test_adding_in_the_window_saves_what_add_flow_saves(configured, root, answers, screen, monkeypatch):
    queue(("T054", "9", "filed"), ("T040", "22"))
    start = atf.SUPP.read_bytes()
    answers("silencer", "5", "T055", "9", "6.5", True, False)
    ui.add_flow()
    terminal = atf.SUPP.read_bytes()
    atf.SUPP.write_bytes(start)

    asked = []
    monkeypatch.setattr(gi.messagebox, "askyesno", lambda *a, **k: asked.append(a) or True)
    app = gui.App(root)
    s = gi.AddSuppressors(app)
    v = s.form.vars
    assert v["count"].get() == "1" and v["serial"].get() == "T041" and v["caliber"].get() == "22"   # after the last row
    v["count"].set("5")
    v["serial"].set("T055")
    v["caliber"].set("9")
    v["length"].set("6.5")
    assert "T055, T056, T057, T058, T059" in s.preview.cget("text")                 # shown before adding
    assert s.add_button.cget("text") == "Add 5 suppressors"
    assert s.add() is True
    assert atf.SUPP.read_bytes() == terminal
    assert "T055 – T059 (5 suppressors)" in asked[0][1]
    assert "Added T055 – T059 (5 suppressors), caliber 9, 6.5\"" in shown(root) and not root.shown
    assert app.screen.form.vars["serial"].get() == "T060"                            # ready for more


def test_adding_one_asks_nothing_and_suggests_your_calibers(configured, root, answers, screen, monkeypatch):
    queue(("T1", "45"), ("T2", "45"), ("T3", ".22"))
    start = atf.SUPP.read_bytes()
    answers("silencer", "1", "T9", "45", "7", False)
    ui.add_flow()
    terminal = atf.SUPP.read_bytes()
    atf.SUPP.write_bytes(start)
    monkeypatch.setattr(gi.messagebox, "askyesno", NEVER)
    s = gi.AddSuppressors(gui.App(root))
    box = s.form.rings["caliber"].winfo_children()[0]
    assert str(box.cget("state")) == "normal" and list(box.cget("values"))[:2] == [".22", "45"]   # default first, then most used
    s.form.vars["serial"].set("T9")
    s.form.vars["caliber"].set("45")
    s.form.vars["length"].set("7")
    assert s.add() is True and atf.SUPP.read_bytes() == terminal


def test_a_clash_adds_nothing(configured, root, monkeypatch):
    queue(("T054", "9", "filed"), ("T057", "9"))
    start = atf.SUPP.read_bytes()
    monkeypatch.setattr(gi.messagebox, "askyesno", NEVER)
    s = gi.AddSuppressors(gui.App(root))
    s.form.vars["count"].set("5")
    s.form.vars["serial"].set("T055")
    assert "Already in your list: T057" in s.preview.cget("text")
    assert s.add() is False
    assert "Already in your list: T057. Nothing added." in s.form.errs["serial"].cget("text")
    assert atf.SUPP.read_bytes() == start


def test_saying_no_adds_nothing(configured, root, monkeypatch):
    queue(("T054", "9"))
    start = atf.SUPP.read_bytes()
    monkeypatch.setattr(gi.messagebox, "askyesno", lambda *a, **k: False)
    s = gi.AddSuppressors(gui.App(root))
    s.form.vars["count"].set("3")
    assert s.add() is False and atf.SUPP.read_bytes() == start


# ---------- editing queued items ----------
def test_filed_and_approved_rows_are_locked(configured, root):
    inventory_rows()
    e = gi.EditQueued(gui.App(root))
    assert list(e.tree.get_children()) == ["T13", "T14"]                              # queued only, serial order
    for serial in ("T10", "T2", "T11", "T12"):                                        # approved, filed, pending
        assert e.pick(serial) is False
        e.mode.set("many")
        assert e.tick(serial) is False
        e.mode.set("one")
    assert e.pick("T13") is True and e.form.vars["serial"].get() == "T13"


def test_bulk_edit_changes_only_the_ticked_rows(configured, root, monkeypatch):
    queue(("T1", "9"), ("T2", "9"), ("T3", "9"), ("T4", "9", "filed", "900000004"), ("T5", "22", "approved"))
    before = rows()
    monkeypatch.setattr(gi.messagebox, "askyesno", lambda *a, **k: True)
    app = gui.App(root)
    e = gi.EditQueued(app)
    e.mode.set("many")
    e.switch()
    assert e.tick("T1") and e.tick("T3")
    assert e.form.vars["value"].get() == "9"                                          # both 9: offered as it is
    e.form.vars["value"].set("45")
    assert [e.before.item(i, "values") for i in e.before.get_children()] == [("T1", "9", "45"), ("T3", "9", "45")]
    assert e.save_many() is True
    after = rows()
    assert after["T1"]["caliber"] == after["T3"]["caliber"] == "45"
    for s in ("T2", "T4", "T5"):
        assert after[s] == before[s]
    assert "Updated 2: T1, T3" in shown(root)
    e = app.screen                                                                    # still Several at once
    e.tick("T2")
    e.what.set("overall_length")
    root.update_idletasks()                                                           # the panel redraws for length
    e.form.vars["value"].set("six")
    assert e.save_many() is False and "A number of inches" in e.form.errs["value"].cget("text")
    e.form.vars["value"].set("7.25")
    assert e.save_many() is True and rows()["T2"]["overall_length"] == "7.25" and rows()["T1"]["overall_length"] == ""


def test_one_item_change_and_remove(configured, root, monkeypatch):
    queue(("T1", "9"), ("T2", "9"), ("T4", "9", "filed"))
    app = gui.App(root)
    e = gi.EditQueued(app)
    e.pick("T2")
    e.form.vars["serial"].set("t4")
    assert e.save_one() is False and "already in the list" in e.form.errs["serial"].cget("text")
    e.form.vars["serial"].set("T3")
    e.form.vars["caliber"].set("22")
    e.form.vars["length"].set("6.5")
    assert e.save_one() is True
    r = rows()
    assert set(r) == {"T1", "T3", "T4"} and (r["T3"]["caliber"], r["T3"]["overall_length"]) == ("22", "6.5")
    e = app.screen
    e.pick("T1")
    monkeypatch.setattr(gi.messagebox, "askyesno", lambda *a, **k: False)
    assert e.remove() is False and "T1" in rows()
    monkeypatch.setattr(gi.messagebox, "askyesno", lambda *a, **k: True)
    assert e.remove() is True and set(rows()) == {"T3", "T4"}
    assert "Removed T1" in shown(root)


def test_a_row_filed_meanwhile_is_not_reported_removed(configured, root, monkeypatch):
    """Picked while queued, filed (e.g. from the menu) before Remove: remove_queued leaves it, so no "Removed"."""
    queue(("T1", "9"), ("T2", "9"))
    app = gui.App(root)
    e = gi.EditQueued(app)
    e.pick("T1")
    now = atf.load_rows()
    now[0].update(status="filed", application_number="900000001", filed_date="12/01/2026")
    atf.save_rows(now)
    monkeypatch.setattr(gi.messagebox, "askyesno", lambda *a, **k: True)
    assert e.remove() is False and rows()["T1"]["status"] == "filed"
    assert root.shown[-1][0] == "Not removed" and "T1 wasn't removed: it's no longer queued (now ● filed)" in root.shown[-1][1]
    assert "Removed T1" not in shown(root) and list(app.screen.tree.get_children()) == ["T2"]


def test_a_queued_sbr_gets_its_caliber_checks(configured, root):
    photo = configured / "files" / "markings.jpg"
    atf.add_queued([dict(SBR, photo=str(photo))])                                    # photo not there yet
    e = gi.EditQueued(gui.App(root))
    e.pick("XYZ123")
    assert gi.NFA_EDIT_NOTE in shown(root)
    e.form.vars["caliber"].set("MULTI")
    assert e.save_one() is False and e.form.errs["caliber"].cget("text").endswith(
        "One caliber: the one you'll build in. Put MULTI in the description")
    e.form.vars["caliber"].set("9")
    assert e.save_one() is False and "markings photo not found" in e.err.cget("text")   # atf.nfa_row_problems
    assert rows()["XYZ123"]["caliber"] == "5.56"
    photo.write_bytes(b"x")
    assert e.save_one() is True and rows()["XYZ123"]["caliber"] == "9"


# ---------- the inventory table ----------
def test_inventory_views_columns_and_no_private_numbers(configured, root):
    inventory_rows()
    t = yaml.safe_load((atf.DATA / "trust.yaml").read_text(encoding="utf-8"))
    app = gui.App(root)
    inv = gi.Inventory(app)
    assert list(inv.tree.get_children()) == ["T2", "T10", "T11", "T12", "T13", "T14"]    # serial order: T2 before T10
    t10 = inv.tree.item("T10", "values")
    assert list(t10) == ["T10", "9", "7", "✔ approved", "01/05/2026", "03/01/2026", "55", "✔ built: PCC Short", "…0110"]
    assert inv.tree.item("T2", "values")[5] == "02/20/2026  ⚠ conditions"
    assert inv.tree.item("T11", "values")[6].endswith("so far")
    text = shown(root)
    assert "6 suppressors · 2 approved · 1 built · 2 in progress · 2 queued" in text      # ui.summary, plain
    assert "Approved with conditions: T2" in text and "Filed → approved: median" in text
    assert t["trust"]["name"] not in text.upper() and "900000110" not in text and "900000102" not in text
    for view, want in (("approved", ["T2", "T10"]), ("progress", ["T11", "T12"]), ("queued", ["T13", "T14"]),
                       ("built", ["T10"]), ("unbuilt", ["T2"])):
        inv.view.set(view)
        inv.fill()
        assert list(inv.tree.get_children()) == want, view
    assert "disabled" not in inv.edit_button.state() and inv.add_button.cget("state") == "normal"


def test_built_views_have_build_tables_columns(configured, root):
    """Built / Approved, not built: ui.build_table's columns (Serial Caliber Length Approved Days Built Design)."""
    inventory_rows()
    inv = gi.Inventory(gui.App(root), view="built")
    assert [inv.tree.heading(c, "text") for c in inv.tree.cget("columns")] == \
        ["Serial", "Caliber", "Length", "Approved", "Days", "Built", "Design"]
    assert list(inv.tree.item("T10", "values")) == ["T10", "9", "7", "03/01/2026", "55", "✔ built", "PCC Short"]
    inv.view.set("unbuilt")
    inv.fill()
    assert list(inv.tree.item("T2", "values")) == ["T2", "22", "6.5", "02/20/2026", "46", "not built", ""]
    inv.view.set("all")
    inv.fill()
    assert len(inv.tree.cget("columns")) == len(gi.COLUMNS)


def test_status_colours_are_the_terminals(configured, root):
    """ui.STATUS: approved green, filed blue, pending bold yellow, queued cyan, disapproved bold red."""
    assert set(gi.STATUS_INK) == set(ui.STATUS)
    for status, (ink, bold) in gi.STATUS_INK.items():
        assert bold == ("[bold" in ui.STATUS[status]), status
    inventory_rows()
    inv = gi.Inventory(gui.App(root))
    for serial, status in (("T10", "approved"), ("T11", "filed"), ("T12", "pending"), ("T13", "")):
        tag = inv.tree.item(serial, "tags")[0]
        assert tag == f"s-{status}" and str(inv.tree.tag_configure(tag, "foreground")) == gi.STATUS_INK[status][0]


def test_other_nfa_items_have_their_view(configured, root):
    inventory_rows()
    (atf.DATA / "sbrs.csv").write_text("serial_number,type,caliber,model,barrel_length,overall_length,approved_date,eform_id\n"
                                       "R1,SHORT BARRELED RIFLE,9,PCC,8,24,09/02/2026,2000001\n", encoding="utf-8")
    inv = gi.Inventory(gui.App(root), view="sbrs")
    assert list(inv.tree.item("R1", "values")) == ["R1", "SBR", "9", "PCC", "8", "24", "✔ approved", "09/02/2026", "eForm …0001"]
    assert "1 SBR" in shown(root)


def test_home_shows_the_summary_and_opens_the_inventory(configured, root):
    queue(("T1", "9"), ("T2", "9", "approved"))
    app = gui.App(root)
    assert "2 suppressors · 1 approved · 0 in progress · 1 queued" in shown(root)
    button = next(w for w in root.winfo_children()[0].winfo_children()[-1].winfo_children() if w.cget("text") == "Your inventory")
    button.invoke()
    assert isinstance(app.screen, gi.Inventory) and list(app.screen.tree.get_children()) == ["T1", "T2"]


def test_nothing_queued_means_nothing_to_edit(configured, root):
    queue(("T1", "9", "filed"))
    inv = gi.Inventory(gui.App(root))
    assert "disabled" in inv.edit_button.state()
    gi.EditQueued(inv.app)
    assert "Nothing is queued." in shown(root)


# ---------- server mode ----------
def test_a_server_error_shows_a_message_and_changes_nothing(configured, root, monkeypatch):
    queue(("T1", "9"), ("T2", "9"))
    start = atf.SUPP.read_bytes()

    def refuse(*a, **k):
        raise remote.ServerError("Not saved: your server can't be reached. No answer.")

    def read_only(*a, **k):
        raise atf.ServerReadOnly("Your inventory server is too old.")
    for name in ("add_queued", "remove_queued"):
        monkeypatch.setattr(atf, name, refuse)
    for name in ("edit_queued", "edit_queued_many"):
        monkeypatch.setattr(atf, name, read_only)
    monkeypatch.setattr(gi.messagebox, "askyesno", lambda *a, **k: True)
    app = gui.App(root)
    s = gi.AddSuppressors(app)
    assert s.add() is False and app.screen is s
    e = gi.EditQueued(app)
    e.pick("T1")
    e.form.vars["caliber"].set("45")
    assert e.save_one() is False
    assert e.remove() is False
    e.mode.set("many")
    e.switch()
    e.tick("T1")
    e.form.vars["value"].set("45")
    assert e.save_many() is False
    assert [m[0] for m in root.shown] == ["Not saved"] * 4, root.shown
    assert "can't be reached" in root.shown[0][1] and "Nothing was changed." in root.shown[0][1]
    assert "too old" in root.shown[1][1]
    assert atf.SUPP.read_bytes() == start and not (atf.OUT / "last_error.txt").exists()


def test_on_a_server_and_offline(fake, configured, root):  # noqa: F811
    server_connect(fake)
    app = gui.App(root)
    inv = gi.Inventory(app)
    assert list(inv.tree.get_children()) == ["A101", "A136"] and "On your server (https://127.0.0.1:" in shown(root)
    assert inv.add_button.cget("state") == "normal"
    fake["server"].shutdown()
    fake["server"].server_close()
    atf._FETCHED.clear()
    remote.Server.working.clear()
    inv = gi.Inventory(app)
    assert list(inv.tree.get_children()) == ["A101", "A136"]                            # the last data seen
    text = shown(root)
    assert "Your server can't be reached: this is the last data seen" in text and "read-only" in text
    assert inv.add_button.cget("state") == "disabled" and "disabled" in inv.edit_button.state()
    assert "disabled" == gi.AddSuppressors(app).add_button.cget("state")
    gi.EditQueued(app)
    assert "Read-only while your server can't be reached" in shown(root)
    atf._server_cache_path().unlink()
    atf._FETCHED.clear()
    gi.Inventory(app)
    assert "Your inventory server can't be reached" in shown(root) and "Try again" in shown(root)


# ---------- screenshots ----------
@pytest.mark.skipif(not os.environ.get("ATF_GUI_SHOTS"), reason="set ATF_GUI_SHOTS=<folder> for screenshots (needs Pillow)")
def test_inventory_screenshots(configured, root, monkeypatch):
    """Not a check: a PNG of each inventory screen with made-up data, to look at (ATF_GUI_SHOTS=<folder>)."""
    pytest.importorskip("PIL.ImageGrab")
    out = Path(os.environ["ATF_GUI_SHOTS"])
    out.mkdir(parents=True, exist_ok=True)
    inventory_rows()
    atf.add_queued([dict(SBR)])
    root.deiconify()
    root.geometry("+20+20")
    root.lift()
    root.attributes("-topmost", True)
    app = gui.App(root)
    grab(root, out / "20-home.png")
    inv = gi.Inventory(app)
    grab(root, out / "21-inventory.png")
    inv.view.set("built")
    inv.fill()
    grab(root, out / "22-inventory-built.png")
    inv.view.set("unbuilt")
    inv.fill()
    grab(root, out / "22-inventory-unbuilt.png")
    s = gi.AddSuppressors(app)
    s.form.vars["count"].set("10")
    s.form.vars["serial"].set("T055")
    grab(root, out / "23-add.png")
    monkeypatch.setattr(gi.messagebox, "askyesno", NEVER)                             # no real dialog on screen
    s.form.vars["count"].set("3")
    s.form.vars["serial"].set("T9")                                                   # T9, T10, T11: two are there
    s.add()
    grab(root, out / "24-add-clash.png")
    e = gi.EditQueued(app)
    e.pick("XYZ123")
    grab(root, out / "25-edit-one-sbr.png")
    e.pick("T13")
    e.form.vars["serial"].set("T14")
    e.save_one()
    grab(root, out / "26-edit-one-error.png")
    e.mode.set("many")
    e.switch()
    e.tick("T13")
    e.tick("T14")
    e.form.vars["value"].set("45")
    grab(root, out / "27-edit-many.png")
    root.attributes("-topmost", False)
    root.withdraw()
