"""DTEK power outage schedule for one group.

Data sources: https://github.com/Baskerville42/outage-data-ua (copy of the
DisconSchedule object from dtek-kem.com.ua, normally refreshed about every 5 minutes;
weekly template and other regions) and, for Kyiv, the actual schedule from the
YASNO public API (app.yasno.ua), which wins for the days it has published.
Standard library only.

Usage:
    py dtek.py                  show today/tomorrow for the saved group
    py dtek.py --group 15.1     use another group once
    py dtek.py --set-group      ask for the group and save it
    py dtek.py --week           also show the weekly plan
    py dtek.py --watch 10       re-check every 10 minutes, beep on change
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import texts
from texts import t

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.json"
MIRROR = "https://raw.githubusercontent.com/Baskerville42/outage-data-ua/main/data/{region}.json"
REGIONS = ("kyiv", "kyiv-region", "dnipro", "odesa")

# Each hourly value split into two half-hour states: "on", "off", "maybe".
HALVES = {
    "yes": ("on", "on"),
    "no": ("off", "off"),
    "maybe": ("maybe", "maybe"),
    "first": ("off", "on"),
    "second": ("on", "off"),
    "mfirst": ("maybe", "on"),
    "msecond": ("on", "maybe"),
}


# ---------- config and data ----------

def load_config() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def get_json(url: str, user_agent: str = "dtek-shutdowns-script"):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch(region: str) -> dict:
    """Mirror data (actual schedule + weekly template). For regions YASNO covers, the actual schedule
    is taken from YASNO and merged in (the mirror stood still from 2026-11-30). Either source may fail
    alone; only when both fail the error is raised."""
    data, error = None, None
    try:
        data = get_json(MIRROR.format(region=region))
    except Exception as exc:
        error = exc
    if region in YASNO_IDS:
        try:
            data = apply_yasno(data or {}, get_json(YASNO.format(*YASNO_IDS[region]), "Mozilla/5.0"))
        except Exception as exc:
            if data is None:
                raise exc from error
            data["yasnoError"] = f"{type(exc).__name__}: {exc}"
    if data is None:
        raise error
    return data


# YASNO (DTEK's retail brand) public API, the same data as the DTEK site. Region id, DSO id.
YASNO = "https://app.yasno.ua/api/blackout-service/public/shutdowns/regions/{}/dsos/{}/planned-outages"
YASNO_IDS = {"kyiv": (25, 902)}
YASNO_TYPES = {"Definite": "off", "NotPlanned": "on"}   # anything else: "maybe"


def yasno_slots(slots: list[dict]) -> list[str] | None:
    """48 half-hour states from YASNO slots [{"start": 0, "end": 300, "type": "Definite"}, ...] (minutes)."""
    if not slots:
        return None
    out = []
    for i in range(48):
        mid = i * 30 + 15
        kind = next((s.get("type") for s in slots if s.get("start", 0) <= mid < s.get("end", 0)), "NotPlanned")
        out.append(YASNO_TYPES.get(kind, "maybe"))
    return out


def apply_yasno(data: dict, yasno: dict) -> dict:
    """Put YASNO's today/tomorrow into data["fact"]["data"] (same shape as the mirror: {timestamp of local
    midnight: {"GPV33.1": slots}}), overriding the mirror for those days. Days YASNO has not published
    (status WaitingForSchedule, no slots) are left as they were."""
    fact = data.setdefault("fact", {})
    days = fact.setdefault("data", {})
    by_date = {datetime.fromtimestamp(int(ts)).date(): ts for ts in days}
    updated, used = None, 0
    for group, info in yasno.items():
        if not isinstance(info, dict):
            continue
        for key in ("today", "tomorrow"):
            day = info.get(key) or {}
            slots = yasno_slots(day.get("slots") or [])
            if slots is None or not day.get("date"):
                continue
            date = datetime.fromisoformat(day["date"]).astimezone().date()
            ts = by_date.setdefault(date, str(int(datetime(date.year, date.month, date.day).timestamp())))
            days.setdefault(ts, {})[group_key(group)] = slots
            used += 1
        try:
            when = datetime.fromisoformat(info["updatedOn"]).astimezone()
            updated = max(updated, when) if updated else when
        except (KeyError, TypeError, ValueError):
            pass
    if not used:
        raise ValueError("YASNO returned no schedule")
    if updated:
        fact["update"] = f"{updated:%d.%m.%Y %H:%M}"
    data["yasnoAt"] = datetime.now().isoformat(timespec="seconds")
    return data


def group_key(group: str) -> str:
    group = group.strip().upper().removeprefix("GPV")
    return f"GPV{group}"


def known_groups(data: dict) -> list[str]:
    names = set(data.get("preset", {}).get("sch_names", {}))
    for groups in data.get("fact", {}).get("data", {}).values():
        names |= {g for g in groups if g.startswith("GPV")}
    return sorted(names, key=lambda k: tuple(int(p) for p in k[3:].split(".")))


def ask_group(data: dict) -> str:
    groups = [g[3:] for g in known_groups(data)]
    print("Groups:", ", ".join(groups))
    print("Find your group by address at https://www.dtek-kem.com.ua/ua/shutdowns")
    while True:
        value = input("Your group (for example 15.1): ").strip()
        if group_key(value) in known_groups(data):
            return value.upper().removeprefix("GPV")
        print("Unknown group, try again.")


# ---------- schedule logic ----------

def half_slots(hours: dict) -> list[str]:
    """48 half-hour states from {"1": "yes", ..., "24": "no"}; hour "1" is 00:00-01:00.
    A list is already 48 states (YASNO days, see apply_yasno)."""
    if isinstance(hours, list):
        return list(hours)
    slots: list[str] = []
    for h in range(1, 25):
        slots.extend(HALVES.get(hours.get(str(h), "yes"), ("maybe", "maybe")))
    return slots


def intervals(slots: list[str]) -> list[tuple[int, int, str]]:
    """Merge equal neighbouring slots into (start_slot, end_slot, state)."""
    out: list[tuple[int, int, str]] = []
    for i, state in enumerate(slots):
        if out and out[-1][2] == state:
            out[-1] = (out[-1][0], i + 1, state)
        else:
            out.append((i, i + 1, state))
    return out


def hhmm(slot: int) -> str:
    return f"{slot // 2:02d}:{30 * (slot % 2):02d}"


def times(slots: list[str], state: str) -> list[str]:
    return [f"  {hhmm(a)}-{hhmm(b)}" for a, b, s in intervals(slots) if s == state]


def describe(slots: list[str], lang: str = "en") -> list[str]:
    """Outages of one day (power-on times are listed separately, see power_on)."""
    off, maybe = times(slots, "off"), times(slots, "maybe")
    if not off and not maybe:
        return [t(lang, "no_outages")]
    lines = off or [t(lang, "none")]
    if maybe:
        lines += [t(lang, "possible")] + ["  " + m for m in maybe]
    lines.append(t(lang, "total_off", h=f"{slots.count('off') / 2:g}"))
    return lines


def power_on(slots: list[str], lang: str = "en") -> list[str]:
    on = times(slots, "on")
    if not on:
        return [t(lang, "none")]
    return on + [t(lang, "total_on", h=f"{slots.count('on') / 2:g}")]


def fact_days(data: dict, gkey: str) -> list[tuple[datetime, list[str]]]:
    days = []
    for ts, groups in sorted(data.get("fact", {}).get("data", {}).items(), key=lambda kv: int(kv[0])):
        if gkey in groups:
            days.append((datetime.fromtimestamp(int(ts)), half_slots(groups[gkey])))
    return days


def preset_day(data: dict, gkey: str, weekday: int) -> list[str] | None:
    """weekday: 0 = Monday. Preset uses 1..7."""
    week = data.get("preset", {}).get("data", {}).get(gkey)
    if not week or str(weekday + 1) not in week:
        return None
    return half_slots(week[str(weekday + 1)])


def now_status(slots: list[str], now: datetime, next_day: list[str] | None = None, lang: str = "en") -> str:
    """'✅ power on until 11:30'; looks into tomorrow when the state lasts past midnight."""
    cur = now.hour * 2 + (1 if now.minute >= 30 else 0)
    state = slots[cur]
    nxt = next((i for i in range(cur + 1, 48) if slots[i] != state), None)
    if nxt is not None:
        until = t(lang, "until", t=hhmm(nxt))
    elif next_day:
        tom = next((i for i in range(48) if next_day[i] != state), None)
        until = t(lang, "until_tomorrow", t=hhmm(tom)) if tom is not None else t(lang, "until_end_tomorrow")
    else:
        until = t(lang, "until_end_day")
    return f"{t(lang, 'state_' + state)} {until}"


# ---------- output ----------

def day_title(day: datetime, now: datetime, lang: str = "en") -> str:
    rel = {0: t(lang, "today"), 1: t(lang, "tomorrow")}.get((day.date() - now.date()).days, "")
    return f"{rel}{day:%d.%m} ({texts.days(lang)[day.weekday()]})"


def report(data: dict, group: str, week: bool = False, mode: str | None = None) -> str:
    header, body = report_parts(data, group, week, mode)
    title = f"DTEK, {data.get('regionAffiliation', data.get('regionId'))}, group {group}"
    return "\n".join([title] + header + [""] + body)


def report_parts(data: dict, group: str, week: bool = False,
                 mode: str | None = None, lang: str = "en") -> tuple[list[str], list[str]]:
    """(header, body). Header: power now, mode (no title; report() adds it for the console). Body: power-on times, outages, update time.
    mode: optional line about schedules vs emergency outages, supplied by the bot."""
    gkey = group_key(group)
    if gkey not in known_groups(data):
        raise SystemExit(f"Group {group} not found. Known: {', '.join(g[3:] for g in known_groups(data))}")

    now = datetime.now()
    days = [(d, s) for d, s in fact_days(data, gkey) if d.date() >= now.date()]
    today = next((s for d, s in days if d.date() == now.date()), None)
    tomorrow = next((s for d, s in days if (d.date() - now.date()).days == 1), None)

    from_template = False
    if today is None:
        # An empty actual schedule does not mean "no outages" (mirror incident 2026-10-30).
        plan = preset_day(data, gkey, now.weekday())
        from_template = True
        if plan:
            days = [(now.replace(hour=0, minute=0, second=0, microsecond=0), plan)] + days
            today = plan

    out = []
    if today:
        out.append(now_status(today, now, tomorrow, lang) + (t(lang, "by_template") if from_template else ""))
    else:
        out.append(t(lang, "unknown_today"))
    if mode:
        out.append(mode)
    if from_template:
        out.append(t(lang, "no_actual"))

    header, out = out, []
    for day, slots in days:
        out += ["", t(lang, "power_on_title", day=day_title(day, now, lang))] + power_on(slots, lang)
    for day, slots in days:
        out += ["", t(lang, "no_power_title", day=day_title(day, now, lang))] + describe(slots, lang)
    out = out[1:]   # no leading blank line

    if week:
        out += ["", t(lang, "week_title")]
        for wd in range(7):
            plan = preset_day(data, gkey, wd)
            out.append(f" {texts.days(lang)[wd]}:")
            out += describe(plan, lang) if plan else [t(lang, "no_data")]

    out += ["", t(lang, "updated_by_dtek", t=data.get("fact", {}).get("update", "?"))]
    warning = freshness_warning(data, lang)
    if warning:
        out.append(warning)
    return header, out


STALE_AFTER = timedelta(hours=2)   # the mirror normally commits every ~5 minutes


def freshness_warning(data: dict, lang: str = "en", now: datetime | None = None) -> str | None:
    """None when the actual schedule was read live (YASNO answered) or the mirror is fresh. Otherwise
    a warning: the mirror says the DTEK site fails, or the mirror itself has not updated for a while."""
    if data.get("yasnoAt"):
        return None
    status = data.get("lastUpdateStatus", {})
    if status and not status.get("ok", True):
        return stale_warning(data.get("lastUpdated"), lang)
    when = parse_utc(data.get("lastUpdated"))
    if when and (now or datetime.now().astimezone()) - when > STALE_AFTER:
        return t(lang, "source_stale", t=short_time(when))
    return None


def parse_utc(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()
    except (AttributeError, ValueError):
        return None


def short_time(when: datetime) -> str:
    return f"{when:%H:%M}" if when.date() == datetime.now().date() else f"{when:%d.%m %H:%M}"


def stale_warning(last_ok: str | None, lang: str = "en") -> str:
    """Plain-language warning when the mirror could not read the DTEK site on its last run."""
    when = parse_utc(last_ok)
    return t(lang, "stale", since=t(lang, "since", t=short_time(when)) if when else "")


def signature(data: dict, gkey: str) -> str:
    fact = {ts: g.get(gkey) for ts, g in data.get("fact", {}).get("data", {}).items()}
    return json.dumps(fact, sort_keys=True)


def beep() -> None:
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
    except Exception:
        print("\a", end="")


def watch(region: str, group: str, minutes: float, week: bool) -> None:
    last = None
    print(f"Checking every {minutes:g} min. Close the window or press Ctrl+C to stop.\n")
    while True:
        try:
            data = fetch(region)
            sig = signature(data, group_key(group))
            if sig != last:
                if last is not None:
                    print("=" * 50, "\nSCHEDULE CHANGED", datetime.now().strftime("%H:%M"))
                    beep()
                print(report(data, group, week), "\n")
                last = sig
            else:
                print(f"{datetime.now():%H:%M} no changes")
        except Exception as exc:  # network errors should not stop the loop
            print(f"{datetime.now():%H:%M} error: {exc}")
        time.sleep(minutes * 60)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="DTEK outage schedule for one group")
    p.add_argument("--group", help="group like 15.1 (default: saved in config.json)")
    p.add_argument("--region", choices=REGIONS, help="default: kyiv or saved value")
    p.add_argument("--set-group", action="store_true", help="ask for the group and save it")
    p.add_argument("--week", action="store_true", help="also show the weekly plan")
    p.add_argument("--watch", type=float, metavar="MIN", help="re-check every MIN minutes")
    p.add_argument("--json", action="store_true", help="print the raw mirror JSON")
    args = p.parse_args()

    cfg = load_config()
    region = args.region or cfg.get("region", "kyiv")
    data = fetch(region)

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return

    group = args.group or cfg.get("group")
    if args.set_group or not group:
        group = ask_group(data)
        cfg.update(region=region, group=group)
        save_config(cfg)
        print(f"Saved group {group} to {CONFIG.name}\n")

    if args.watch:
        watch(region, group, args.watch, args.week)
    else:
        print(report(data, group, args.week))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
