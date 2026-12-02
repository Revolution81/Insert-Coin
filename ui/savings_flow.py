"""
Spending Edition (Store build): the screens for what only the Savings
Edition has
(core/edition.py). Each says what the feature does, then OK shows the
project's link as a QR to scan with a phone.
"""
from __future__ import annotations

from core.edition import ABOUT, PROJECT_URL, SAVINGS_ONLY, WHERE

from .input import Kind
from .widgets import MessageScreen


class SavingsScreen(MessageScreen):
    """A message whose last page's OK shows the link; BACK just leaves."""

    def __init__(self, title, lines):
        super().__init__(title, lines, border="gold")

    def handle(self, ev, app):
        last = self.page >= len(self.pages()) - 1
        if ev.kind is Kind.SELECT and last:
            app.pop()
            show_link(app)
        elif ev.kind in (Kind.BACK, Kind.HOME):
            app.pop()
        else:
            super().handle(ev, app)


def show_link(app):
    from .qrscreens import AnimatedQRScreen
    app.push(AnimatedQRScreen("SAVINGS EDITION", [PROJECT_URL],
                              ["github.com/", "Revolution81/", "Insert-Coin"]))


def savings_only(app, feature: str):
    """The SAVINGS screen for one left-out feature (a key of SAVINGS_ONLY)."""
    title, lines = SAVINGS_ONLY[feature]
    app.push(SavingsScreen(title, lines + [""] + WHERE))


def savings_action(feature: str):
    return lambda app, *_: savings_only(app, feature)


def savings_edition(app):
    """SETUP › SAVINGS EDITION: what the Savings Edition adds."""
    app.push(SavingsScreen("SAVINGS EDITION", ABOUT))


def store_update(app):
    """SETUP › UPDATE in the Spending Edition's Store build: the Store does it."""
    app.push(MessageScreen("UPDATE", [
        "Updates come from M5Stack's",
        "Store: open Store on the",
        "home screen.",
        "",
        "The Savings Edition installs",
        "only releases signed with",
        "the project's own key."]))
