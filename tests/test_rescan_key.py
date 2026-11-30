"""Hold Tab or Fn+R: RESCAN from any of the app's screens, and the add-on notes."""
import ui.input as inp
from ui.input import Event, Kind, Mode, Translator

from test_app import app, enter, press  # noqa: F401


def _keys(tr, *seq):
    out = []
    for name, value in seq:
        out += tr.feed(name, value)
    return out


def test_fn_r_is_rescan_in_menus_and_while_typing():
    for mode in (Mode.MENU, Mode.TEXT):
        tr = Translator(mode)
        fn = next(iter(inp.KEY_FN))
        evs = _keys(tr, (fn, 1), ("KEY_R", 1), ("KEY_R", 0), (fn, 0))
        assert evs == [Event(Kind.RESCAN)]


def test_fn_r_as_m5s_driver_sends_it(monkeypatch):
    """M5's driver reports Fn as KEY_DVD and applies its own Fn layer."""
    tr = Translator(Mode.TEXT)
    evs = _keys(tr, ("KEY_DVD", 1), ("KEY_R", 1), ("KEY_R", 0), ("KEY_DVD", 0))
    assert evs == [Event(Kind.RESCAN)]
    assert _keys(tr, ("KEY_R", 1)) == [Event(Kind.CHAR, "r")]       # plain R types r


def test_driver_fn_never_sticks(monkeypatch):
    tr = Translator(Mode.TEXT)
    _keys(tr, ("KEY_DVD", 1))                         # no release ever comes
    assert _keys(tr, ("KEY_A", 1)) == [Event(Kind.CHAR, "a")]       # any key ends it
    assert _keys(tr, ("KEY_R", 1)) == [Event(Kind.CHAR, "r")]
    clock = [100.0]
    monkeypatch.setattr(inp.time, "monotonic", lambda: clock[0])
    _keys(tr, ("KEY_DVD", 1))
    clock[0] += 5                                     # and so does time
    assert _keys(tr, ("KEY_R", 1)) == [Event(Kind.CHAR, "r")]


def test_plain_r_is_still_the_receive_hotkey():
    tr = Translator(Mode.MENU)
    assert _keys(tr, ("KEY_R", 1)) == [Event(Kind.HOTKEY, "R")]


def _clock(monkeypatch, start=100.0):
    clock = [start]
    monkeypatch.setattr(inp.time, "monotonic", lambda: clock[0])
    return clock


def test_tab_tap_is_still_tab_sent_when_it_comes_up(monkeypatch):
    for mode in (Mode.MENU, Mode.TEXT):
        clock = _clock(monkeypatch)
        tr = Translator(mode)
        assert _keys(tr, ("KEY_TAB", 1)) == []            # nothing yet on the way down
        clock[0] += 0.3
        assert tr.tick() == []
        assert _keys(tr, ("KEY_TAB", 0)) == [Event(Kind.TAB)]


def test_holding_tab_is_rescan_and_never_tab(monkeypatch):
    for mode in (Mode.MENU, Mode.TEXT):
        clock = _clock(monkeypatch)
        tr = Translator(mode)
        _keys(tr, ("KEY_TAB", 1))
        clock[0] += inp.TAB_HOLD_S
        assert tr.tick() == [Event(Kind.RESCAN)]         # fires while still held
        assert tr.tick() == []                           # once per hold
        clock[0] += 2
        assert _keys(tr, ("KEY_TAB", 2), ("KEY_TAB", 0)) == []   # no TAB after it


def test_held_tab_with_auto_repeat_and_without_tick(monkeypatch):
    clock = _clock(monkeypatch)
    tr = Translator(Mode.TEXT)
    _keys(tr, ("KEY_TAB", 1))
    clock[0] += 0.5
    assert _keys(tr, ("KEY_TAB", 2)) == []
    clock[0] += 0.6
    assert _keys(tr, ("KEY_TAB", 2)) == [Event(Kind.RESCAN)]
    assert _keys(tr, ("KEY_TAB", 0)) == []
    # no repeats and nobody ticking: the long press is still RESCAN on release
    _keys(tr, ("KEY_TAB", 1))
    clock[0] += 1.5
    assert _keys(tr, ("KEY_TAB", 0)) == [Event(Kind.RESCAN)]


def test_tab_release_without_a_press_does_nothing():
    tr = Translator(Mode.MENU)
    assert _keys(tr, ("KEY_TAB", 0)) == []
    _keys(tr, ("KEY_TAB", 1))
    tr.reset()                                           # keyboard handed over
    assert _keys(tr, ("KEY_TAB", 0)) == [] and tr.tick() == []


def test_signer_screens_keep_a_long_tab_as_tab(monkeypatch):
    clock = _clock(monkeypatch)
    tr = Translator(Mode.TEXT, hold_rescan=False)
    _keys(tr, ("KEY_TAB", 1))
    clock[0] += 3
    assert tr.tick() == []
    assert _keys(tr, ("KEY_TAB", 0)) == [Event(Kind.TAB)]


def test_tab_still_clears_a_tapped_shift():
    tr = Translator(Mode.TEXT)
    shift = next(iter(inp.KEY_SHIFT))
    _keys(tr, (shift, 1), (shift, 0), ("KEY_TAB", 1), ("KEY_TAB", 0))
    assert _keys(tr, ("KEY_A", 1)) == [Event(Kind.CHAR, "a")]


def test_hold_tab_rescans_from_any_screen(app, monkeypatch):  # noqa: F811
    n = []
    monkeypatch.setattr(app, "refresh_hardware", lambda: n.append(1) or app.hw)
    clock = _clock(monkeypatch, 1000.0)
    before = app.top
    app.feed("KEY_TAB", 1)
    app.pump()
    assert n == []
    clock[0] += inp.TAB_HOLD_S
    app.pump()                                           # still held: scans now
    app.pump()
    assert n == [1] and app.top is before
    app.feed("KEY_TAB", 0)
    app.pump()
    assert n == [1] and app.top is before                # and no Tab on release


def test_rescan_from_any_screen_shows_what_it_found(app, monkeypatch):  # noqa: F811
    n = []
    monkeypatch.setattr(app, "refresh_hardware", lambda: n.append(1) or app.hw)
    app.hw.update({"grove": "chip", "grove_units": ["chip"], "ext": "cap"})
    before = app.top
    app.feed("KEY_DVD", 1)
    app.feed("KEY_R", 1)
    app.pump()
    assert n == [1] and app.top is before                 # back where it was
    assert app.toast_lines == ["SIDE: M5 CHIP", "TOP: NFC CAP"]
    img = app.render(0)
    assert img.size == (320, 170)


def test_rescan_refreshes_an_open_hardware_menu(app, monkeypatch):  # noqa: F811
    from ui.hardware_flow import hardware_menu
    monkeypatch.setattr(app, "refresh_hardware", lambda: app.hw)
    hardware_menu(app)
    depth = len(app.stack)
    app.rescan_anywhere()
    app.pump()
    assert app.top.title == "HARDWARE" and len(app.stack) == depth


def test_nothing_plugged_in_summary(app):  # noqa: F811
    app.hw.update({"grove": None, "grove_units": [], "ext": None})
    assert app.addon_summary() == ["SIDE: NOTHING", "TOP: NOTHING"]
