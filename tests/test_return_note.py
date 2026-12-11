"""Offline checks of the "power should return at" line in the grid-lost alert: py tests\\test_return_note.py"""

import sys
import types
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bot

DAY = datetime(2026, 12, 11)


def slots(*off, maybe=()):
    """48 states; off / maybe: (start hour, end hour) pairs."""
    out = ["on"] * 48
    for state, spans in (("off", off), ("maybe", maybe)):
        for a, b in spans:
            out[int(a * 2):int(b * 2)] = [state] * int((b - a) * 2)
    return out


def data(today=None, tomorrow=None):
    days = {DAY: today, DAY + timedelta(days=1): tomorrow}
    return {"fact": {"data": {str(int(d.timestamp())): {"GPV33.1": s} for d, s in days.items() if s}}}


def note(d, hour, minute, lang="en"):
    return bot.return_note(d, "33.1", DAY.replace(hour=hour, minute=minute), lang)


def main():
    plain = data(slots((16, 20)))
    late = slots((20.5, 24))
    cases = [
        ("inside the outage", note(plain, 16, 8), "return at 20:00."),
        ("early by 20 min", note(plain, 15, 40), "return at 20:00."),
        ("too early: unplanned", note(plain, 15, 20), "Not a scheduled outage"),
        ("at the planned end: unplanned", note(plain, 20, 0), "Not a scheduled outage"),
        ("Ukrainian", note(plain, 16, 8, "uk"), "має повернутися о 20:00."),
        ("over midnight", note(data(late, slots((0, 3))), 21, 0), "return at 03:00 next day."),
        ("until midnight, tomorrow known", note(data(late, slots((5, 8))), 21, 0), "return at 24:00."),
        ("tomorrow unknown", note(data(late), 21, 0), "not return before 24:00"),
        ("early, starts at 00:00", note(data(slots(), slots((0, 4))), 23, 45), "return at 04:00 next day."),
        ("possible outage", note(data(slots(maybe=[(16, 20)])), 17, 0), None),
        ("no schedule for today", note(data(None, slots((0, 4))), 12, 0), None),
    ]

    def fake(emergency, refresh):
        return types.SimpleNamespace(state={"chats": {"5": {"group": "33.1"}}}, emergency_now=lambda: emergency,
                                     refresh=refresh)

    def broken():
        raise OSError("offline")

    inv = types.SimpleNamespace(owner_chat=5, group=None, key="inv1")
    when = DAY.replace(hour=16, minute=8)
    cases += [
        ("bot: chat group used", bot.Bot.expected_return(fake(None, lambda: plain), inv, when, "en"), "at 20:00."),
        ("bot: emergency", bot.Bot.expected_return(fake({"id": 1}, lambda: plain), inv, when, "en"), "Emergency"),
        ("bot: schedule unavailable", bot.Bot.expected_return(fake(None, broken), inv, when, "en"), None),
    ]
    bad = 0
    for name, got, want in cases:
        ok = got == "" if want is None else want in got
        bad += not ok
        print("PASS" if ok else "FAIL", name, repr(got))
    print("ALL PASSED" if not bad else f"{bad} FAILED")
    return bad


if __name__ == "__main__":
    sys.exit(main())
