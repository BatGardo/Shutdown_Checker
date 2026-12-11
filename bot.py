"""Bot logic: DTEK outage schedule per group, emergency alerts, Deye inverters (read-only).

Commands:
    /start            subscribe and show help
    /group 33.1       set the group (also accepts just "33.1")
    /now              current status and schedule
    /week             weekly template
    /tracker 10       send the status every 10 minutes (0 = off)
    /remind 15        warn 15 min before power goes off (0 = off)
    /remind_on 15     warn 15 min before power comes back (0 = off)
    /deye             grid status and battery of the inverters linked to this chat
    /lang uk          language of this chat: uk or en (texts in texts.py)
    /grid_delete off  keep Grid Off/On alerts in this chat (on = delete after ALERT_TTL, default)
    /myid             this chat's id (for DEYE_n_OWNER_CHAT)
    /stop             unsubscribe

Always sent: schedule changes, tomorrow's schedule when it appears, emergency outage alerts
(from the public preview of a news channel, CHANNELS) and schedules applying again after them.
Inverter alerts (grid lost / back, stale data, token expiry) go only to that inverter's owner chat.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import threading
import time
import traceback
import urllib.request
from datetime import date, datetime, timedelta, timezone

import deye
import dtek
import texts
from config import Inverter, Settings
from telegram import Telegram, TelegramError
from texts import t

def _seconds(name: str, default: int) -> int:
    """Intervals can be shortened through the environment (used by tests)."""
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


FETCH_EVERY = 5 * 60                         # seconds between mirror and channel downloads
TICK = _seconds("TICK_SECONDS", 30)          # seconds between checks
SAVE_EVERY = _seconds("SAVE_SECONDS", 30)    # seconds between state saves (only when something changed)
EMERGENCY_FRESH = timedelta(hours=24)
EARLY_OFF = timedelta(minutes=30)            # grid lost this long before a scheduled outage = that outage

# Channel with emergency news per region. DTEK's own @dtek_ua is late, so Kyiv uses "єСвітло Київ".
CHANNELS = {"kyiv": "esvitlo_kyiv_ua"}
# Triggers, matched against posts of the channel (user-defined, 2026-11-20, extended 2026-12-01):
#   emergency start: "💡У Києві застосовані екстрені відключення світла!"
#                    "💡У Києві застосовані аварійні відключення світла!"
#   emergency end:   "💡Екстрені відключення світла у Києві скасовані."
#                    "💡Нагадуємо, що зараз діють графіки погодинних відключень."
# The channel sometimes deletes the "скасовані" post minutes later, so the "зараз діють графіки"
# reminder must end emergency mode too. Other posts (news, "schedules will apply tomorrow",
# "most of the city is without power") do not change the state.
# Only the city of Kyiv counts (2026-12-07): start and cancel posts must say "у Києві" and must not mention
# the region ("Київщина", "область"), e.g. "на частині Київщини запроваджено екстрені відключення" is not ours.
# Start needs the user's word "застосов…" ("запроваджено" was dropped: it came only in region posts).
EMERGENCY_RE = r"(екстрен|аварійн)\w*\s+відключ"
APPLIED_RE = r"застосов\w*"
CANCEL_RE = r"скасов\w*|скасува\w*"
SCHEDULES_NOW_RE = r"(зараз|наразі|знову)\s+(діють|діятимуть)\s+графік"
KYIV_RE = r"\bу\s+Києві\b"
REGION_RE = r"Київщин\w*|област\w*"   # not "район": Kyiv city has districts too
EMERGENCY_REPEAT = timedelta(hours=3)

DEYE_EVERY = _seconds("DEYE_POLL_SECONDS", 300)   # seconds between Deye Cloud polls per inverter
ALERT_TTL = _seconds("ALERT_TTL_SECONDS", 30 * 60)  # every message except the status is deleted after this
DEYE_STALE = timedelta(minutes=20)  # no fresh data / API errors this long -> tell the owner
TOKEN_WARN_DAYS = 7

# Texts are in texts.py (English and Ukrainian). option: (max minutes, example, text when on, text when off)
OPTIONS = {
    "/tracker": (1440, "/tracker 10", "tracker_on", "tracker_off"),
    "/remind": (180, "/remind 15", "remind_set", "remind_unset"),
    "/remind_on": (180, "/remind_on 15", "remind_on_set", "remind_on_unset"),
}


def log(msg: str) -> None:
    print(f"{datetime.now():%d.%m %H:%M:%S} {msg}", flush=True)


# ---------- emergency channel ----------

def fetch_channel_posts(channel: str) -> list[dict]:
    """Latest posts of a public channel: [{id, date (aware UTC), text, url}], oldest first."""
    req = urllib.request.Request(f"https://t.me/s/{channel}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        page = resp.read().decode("utf-8", "replace")
    posts = []
    for block in page.split('class="tgme_widget_message_wrap')[1:]:
        pid = re.search(r'data-post="[^"/]+/(\d+)"', block)
        body = re.search(r'<div class="tgme_widget_message_text[^>]*>(.*?)</div>', block, re.S)
        when = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        if not (pid and body and when):
            continue
        text = re.sub(r"<br\s*/?>", "\n", body.group(1))
        text = html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
        posts.append({"id": int(pid.group(1)), "date": datetime.fromisoformat(when.group(1)).astimezone(timezone.utc),
                      "text": text, "url": f"https://t.me/{channel}/{pid.group(1)}"})
    return sorted(posts, key=lambda p: p["id"])


def classify(post: dict) -> str | None:
    """'emergency' (started), 'schedules_back' (cancelled / schedules apply now) or None."""
    text = post["text"]
    if re.search(REGION_RE, text, re.I):
        return None
    if re.search(EMERGENCY_RE, text, re.I) and re.search(KYIV_RE, text, re.I):
        if re.search(CANCEL_RE, text, re.I):
            return "schedules_back"
        if re.search(APPLIED_RE, text, re.I):
            return "emergency"
    if re.search(SCHEDULES_NOW_RE, text, re.I):
        return "schedules_back"
    return None


def emergency_message(post: dict, kind: str, lang: str = "en") -> str:
    """Short own alert; the channel's text is not copied, only linked."""
    title = t(lang, "em_started" if kind == "emergency" else "em_ended")
    local = post["date"].astimezone().strftime("%H:%M")
    return f"{title} ({local}). <a href=\"{post['url']}\">{t(lang, 'source')}</a>"


# ---------- schedule helpers ----------

def day_hashes(data: dict, group: str, today: datetime) -> dict[str, str]:
    out = {}
    for day, slots in dtek.fact_days(data, dtek.group_key(group)):
        if day.date() >= today.date():
            out[day.strftime("%Y-%m-%d")] = hashlib.sha1(",".join(slots).encode()).hexdigest()[:12]
    return out


def outage_starts(data: dict, group: str, now: datetime) -> list[tuple[datetime, datetime, bool]]:
    """(start, end, end_known) of every outage in the actual schedule from today on. Days are joined
    into one timeline: an outage at 00:00 is a start if the evening before had power, and one that
    crosses midnight is not split. end_known is False when it runs to the end of published data."""
    days = [(d, s) for d, s in dtek.fact_days(data, dtek.group_key(group)) if d.date() >= now.date()]
    timeline: list[tuple[datetime, str]] = []
    for day, slots in days:
        if timeline and timeline[-1][0] + timedelta(minutes=30) != day:
            timeline.append((day - timedelta(minutes=30), "gap"))
        timeline += [(day + timedelta(minutes=30 * i), s) for i, s in enumerate(slots)]
    out, i = [], 0
    while i < len(timeline):
        if timeline[i][1] == "off" and (i == 0 or timeline[i - 1][1] != "off"):
            j = i
            while j < len(timeline) and timeline[j][1] == "off":
                j += 1
            end_known = j < len(timeline) and timeline[j][1] != "gap"
            out.append((timeline[i][0], timeline[i][0] + timedelta(minutes=30 * (j - i)), end_known))
            i = j
        else:
            i += 1
    return out


def span_end(begins: datetime, ends: datetime, lang: str = "en") -> str:
    if ends.date() == begins.date():
        return f"{ends:%H:%M}"
    if ends == datetime.combine(begins.date() + timedelta(days=1), datetime.min.time()):
        return "24:00"
    return f"{ends:%H:%M}" + t(lang, "next_day")


def return_note(data: dict, group: str, when: datetime, lang: str = "en") -> str:
    """Line for the grid-lost alert: when power should return by the actual schedule. The outage may have
    started up to EARLY_OFF ahead of the schedule. '' when there is no actual schedule for that day."""
    today = next((s for d, s in dtek.fact_days(data, dtek.group_key(group)) if d.date() == when.date()), None)
    if today is None:
        return ""
    for begins, ends, end_known in outage_starts(data, group, when):
        if begins - EARLY_OFF <= when < ends:
            return "\n" + t(lang, "return_at" if end_known else "return_not_before", t=span_end(when, ends, lang))
    if today[when.hour * 2 + when.minute // 30] == "maybe":
        return ""
    return "\n" + t(lang, "return_unplanned")


def duration(lang: str, span: timedelta) -> str:
    """'4 h 53 min', '5 h', '12 min' (Ukrainian: год / хв)."""
    mins = max(0, int(span.total_seconds() // 60))
    h, m = divmod(mins, 60)
    parts = ([t(lang, "dur_h", h=h)] if h else []) + ([t(lang, "dur_m", m=m)] if m or not h else [])
    return " ".join(parts)


def pre(text: str) -> str:
    return f"<pre>{html.escape(text)}</pre>"


# ---------- bot ----------

class Bot:
    def __init__(self, settings: Settings, tg: Telegram, store):
        self.settings, self.tg, self.store = settings, tg, store
        self.region = settings.region
        self.channel = CHANNELS.get(self.region)
        self.lock = threading.RLock()
        self.save_lock = threading.Lock()
        self.state: dict = {"offset": 0, "chats": {}}
        self.dirty = False
        self.data: dict | None = None
        self.fetched_at = 0.0
        self.posts: list[dict] = []
        self.posts_at = 0.0
        self.inverters = settings.inverters
        self.clients = {inv.key: deye.DeyeCloud(inv.base_url, inv.token) for inv in self.inverters}
        self.readings: dict[str, dict] = {}
        self.polled: dict[str, float] = {}
        self.last_tick = 0.0

    # ---------- state ----------
    def load_state(self) -> None:
        loaded = self.store.load() or {}
        loaded.setdefault("offset", 0)
        loaded.setdefault("chats", {})
        self.state = loaded
        log(f"state loaded from {self.store.describe()}: {len(self.state['chats'])} chats")

    def save(self) -> None:
        self.dirty = True

    def flush(self) -> None:
        # One save at a time: otherwise an older snapshot (saver thread) could be written after a newer one
        # (immediate save after a grid change) and a restart would re-announce that change.
        with self.save_lock:
            with self.lock:
                if not self.dirty:
                    return
                snapshot = json.loads(json.dumps(self.state))   # deep copy: threads keep changing the state
                self.dirty = False
            try:
                self.store.save(snapshot)
            except Exception as exc:
                self.dirty = True
                log(f"state save failed: {exc}")

    # ---------- data ----------
    def refresh(self) -> dict:
        if self.data is None or time.time() - self.fetched_at > FETCH_EVERY:
            self.data = dtek.fetch(self.region)
            self.fetched_at = time.time()
            if self.data.get("yasnoError"):
                log(f"YASNO failed, mirror only: {self.data['yasnoError']}")
        return self.data

    def refresh_posts(self) -> list[dict]:
        if self.channel and time.time() - self.posts_at > FETCH_EVERY:
            try:
                self.posts = fetch_channel_posts(self.channel)
            except Exception as exc:
                log(f"channel fetch failed: {exc}")
            self.posts_at = time.time()
        return self.posts

    def emergency_now(self) -> dict | None:
        self.refresh_posts()
        em = self.state.get("emergency")
        if not em or not em.get("active"):
            return None
        post = {**em["post"], "date": datetime.fromisoformat(em["post"]["date"])}
        return post if datetime.now(timezone.utc) - post["date"] < EMERGENCY_FRESH else None

    def lang(self, chat_id: int | None) -> str:
        """Chat language: set by /lang or CHANNEL_n_LANG, else DEFAULT_LANG."""
        chat = self.state["chats"].get(str(chat_id)) if chat_id is not None else None
        return (chat or {}).get("lang") or self.settings.default_lang

    # ---------- inverters ----------
    def owned(self, chat_id: int | None) -> list[Inverter]:
        return [inv for inv in self.inverters if chat_id is not None and inv.owner_chat == chat_id]

    def read_inverter(self, inv: Inverter) -> dict:
        reading = deye.grid_reading(self.clients[inv.key].latest(inv.device_sn), inv.voltage_key, inv.soc_key)
        self.readings[inv.key] = reading
        self.polled[inv.key] = time.time()
        return reading

    def inverter_lines(self, chat_id: int | None) -> list[str]:
        lines, lang = [], self.lang(chat_id)
        for inv in self.owned(chat_id):
            reading = self.readings.get(inv.key)
            if reading is None:
                try:
                    reading = self.read_inverter(inv)
                except Exception as exc:
                    lines.append(t(lang, "inverter_error", name=inv.name, err=exc))
                    continue
            lines.append(deye.short(reading, inv.name, lang))
            switches = self.switch_line(inv, lang)
            if switches:
                lines.append(switches)
        return lines

    def switch_line(self, inv: Inverter, lang: str) -> str | None:
        """'   Grid on: 14:05 (2 h 10 min) · off: 09:12 — no power for 4 h 53 min' from the last real
        switches (not the schedule): the current state with how long it lasts, then the previous period."""
        st = self.state.get("deye", {}).get(inv.key, {})
        if not st.get("on_at") and not st.get("off_at"):
            return None
        now = datetime.now()
        at = {k: datetime.fromisoformat(st[k]) for k in ("on_at", "off_at") if st.get(k)}
        current = "on_at" if st.get("present") else "off_at"

        def fmt(key: str) -> str:
            if key not in at:
                return "—"
            text = f"{at[key]:%H:%M}" if at[key].date() == now.date() else f"{at[key]:%d.%m %H:%M}"
            if key == current:   # the current state: add how long it lasts
                text += f" ({duration(lang, now - at[key])})"
            return text

        line = t(lang, "switches", on=fmt("on_at"), off=fmt("off_at"))
        previous = "off_at" if current == "on_at" else "on_at"
        if current in at and previous in at and at[previous] <= at[current]:   # the period that just ended
            line += t(lang, "was_off" if current == "on_at" else "was_on", d=duration(lang, at[current] - at[previous]))
        return line

    # ---------- message housekeeping ----------
    def update_status(self, chat_id: int, text: str) -> None:
        """Tracker refresh: edit the existing status in place, which makes no notification at all.
        Sends a new status only when there is nothing to edit."""
        chat = self.state["chats"].get(str(chat_id)) or {}
        mid = chat.get("status_msg")
        if mid:
            try:
                self.tg.call("editMessageText", chat_id=chat_id, message_id=mid, text=text, parse_mode="HTML",
                             disable_web_page_preview=True)
                return
            except TelegramError as exc:
                if "not modified" in exc.description:
                    return
                log(f"chat {chat_id}: status edit failed ({exc}), sending a new one")
        self.send_status(chat_id, text)

    def send_status(self, chat_id: int, text: str) -> None:
        """Send the status and delete this chat's previous status, so only the latest one stays."""
        msg = self.tg.send(chat_id, text)
        with self.lock:
            chat = self.state["chats"].get(str(chat_id))
            old = chat.get("status_msg") if chat else None
            if chat is not None:
                chat["status_msg"] = msg["message_id"]
            self.save()
        if old and old != msg["message_id"]:
            self.tg.delete(chat_id, old)

    def send_alert(self, chat_id: int, text: str, loud: bool = False, keep: bool = False) -> None:
        """Every message except the status: alerts, reminders, replies. Silent unless loud (Grid Off/On).
        Deleted after ALERT_TTL, so the chat keeps only the one status message, unless keep."""
        msg = self.tg.send(chat_id, text, loud=loud)
        if not keep:
            self.schedule_delete(chat_id, msg["message_id"])

    def grid_delete(self, chat_id: int) -> bool:
        """Whether Grid Off/On alerts in this chat are deleted after ALERT_TTL (default yes).
        Set by CHANNEL_n_GRID_DELETE or /grid_delete; every other alert is always deleted."""
        value = (self.state["chats"].get(str(chat_id)) or {}).get("grid_delete")
        return True if value is None else bool(value)

    def schedule_delete(self, chat_id: int, message_id: int) -> None:
        with self.lock:
            self.state.setdefault("deletes", []).append(
                {"chat": chat_id, "id": message_id, "at": time.time() + ALERT_TTL})
            self.save()

    def process_deletes(self) -> None:
        with self.lock:
            pending = self.state.get("deletes", [])
            due = [d for d in pending if d["at"] <= time.time()]
            if not due:
                return
            self.state["deletes"] = [d for d in pending if d["at"] > time.time()]
            self.save()
        for d in due:
            self.tg.delete(d["chat"], d["id"])

    def check_inverters(self) -> None:
        for inv in self.inverters:
            if time.time() - self.polled.get(inv.key, 0) < DEYE_EVERY:
                continue
            try:
                self.check_inverter(inv)
            except Exception as exc:
                log(f"{inv.key}: check failed: {exc}")

    def check_inverter(self, inv: Inverter) -> None:
        owner, name = inv.owner_chat, html.escape(inv.name)
        lang = self.lang(owner)
        with self.lock:
            st = self.state.setdefault("deye", {}).setdefault(inv.key, {})
        self.warn_token(inv, st)
        self.polled[inv.key] = time.time()
        try:
            reading = self.read_inverter(inv)
        except Exception as exc:
            log(f"{inv.key}: {exc}")
            first = st.get("error_since") or time.time()
            st["error_since"] = first
            if time.time() - first >= DEYE_STALE.total_seconds() and not st.get("error_alerted"):
                self.send_alert(owner, t(lang, "deye_unreadable", name=name, n=DEYE_STALE.seconds // 60,
                                         err=html.escape(str(exc)), i=inv.index))
                st["error_alerted"] = True
            self.save()
            return
        if st.get("error_alerted"):
            self.send_alert(owner, t(lang, "deye_readable", name=name))
        st.update(error_since=None, error_alerted=False)

        at = reading["at"]
        if at and datetime.now() - at > DEYE_STALE:
            if not st.get("stale"):
                self.send_alert(owner, t(lang, "deye_stale", name=name, t=f"{at:%d.%m %H:%M}"))
                st["stale"] = True
            self.save()
            return
        if st.get("stale"):
            self.send_alert(owner, t(lang, "deye_fresh", name=name,
                                     line=html.escape(deye.short(reading, inv.name, lang))))
            st["stale"] = False

        present = reading["present"]
        if present is not None:
            when = at or datetime.now()
            if st.get("present") is not None and present != st["present"]:
                # How long the period that just ended lasted: only from a real switch (the first reading after
                # a start is not one, its period began earlier).
                took, began = "", st.get("off_at" if present else "on_at")
                if began and datetime.fromisoformat(began) < when:
                    took = t(lang, "took_without" if present else "took_with",
                             d=duration(lang, when - datetime.fromisoformat(began)))
                volts = f" ({reading['volts']:g} {t(lang, 'volt')})" if reading["volts"] is not None else ""
                text = (t(lang, "grid_back", name=name, t=f"{when:%H:%M}", volts=volts, took=took,
                          bat=deye.battery(reading)) if present else
                        t(lang, "grid_lost", name=name, t=f"{when:%H:%M}", took=took, bat=deye.battery(reading))
                        + self.expected_return(inv, when, lang))
                self.send_alert(owner, text, loud=True,   # the only messages with sound
                                keep=not self.grid_delete(owner))
                log(f"{inv.key}: grid {'on' if present else 'off'}")
                with self.lock:   # shown in the status: when the grid last came on / went off
                    st.update(present=present, since=when.isoformat(),
                              **{"on_at" if present else "off_at": when.isoformat()})
                    self.save()
                self.flush()   # at once, so a crash/restart does not announce it again
                self.refresh_status(owner)
                return
            if present != st.get("present"):   # first reading: state remembered silently, switch time unknown
                st.update(present=present, since=when.isoformat())
        self.save()

    def expected_return(self, inv: Inverter, when: datetime, lang: str) -> str:
        """return_note() for the owner chat's group (else DEYE_n_GROUP). Never raises: a schedule problem
        must not hold back the grid-lost alert."""
        group = (self.state["chats"].get(str(inv.owner_chat)) or {}).get("group") or inv.group
        if not group:
            return ""
        try:
            if self.emergency_now():
                return "\n" + t(lang, "return_emergency")
            return return_note(self.refresh(), group, when, lang)
        except Exception as exc:
            log(f"{inv.key}: no expected return time: {exc}")
            return ""

    def refresh_status(self, chat_id: int) -> None:
        """Edit the chat's status in place right away (after a grid change), if it has one."""
        chat = self.state["chats"].get(str(chat_id))
        if not chat or not chat.get("active") or not chat.get("status_msg"):
            return
        try:
            self.update_status(chat_id, self.status(chat.get("group"), chat_id=chat_id))
            chat["tracker_last"] = time.time()
        except Exception as exc:
            log(f"chat {chat_id}: status refresh failed: {exc}")

    def warn_token(self, inv: Inverter, st: dict) -> None:
        if not inv.token_expires:
            return
        days = (inv.token_expires - date.today()).days
        today = date.today().isoformat()
        if days <= TOKEN_WARN_DAYS and st.get("token_warned") != today:
            lang = self.lang(inv.owner_chat)
            when = (t(lang, "token_expired") if days < 0 else
                    t(lang, "token_expires", d=days, date=f"{inv.token_expires:%d.%m.%Y}"))
            self.send_alert(inv.owner_chat, t(lang, "token_warn", name=html.escape(inv.name), when=when,
                                              i=inv.index))
            st["token_warned"] = today

    # ---------- messages ----------
    def status(self, group: str | None, week: bool = False, chat_id: int | None = None) -> str:
        lang = self.lang(chat_id)
        post = self.emergency_now()
        if not self.channel:
            mode = None
        elif post:
            mode = t(lang, "mode_emergency", t=post["date"].astimezone().strftime("%d.%m %H:%M"))
        elif not self.posts:
            mode = t(lang, "mode_unknown")
        else:
            mode = t(lang, "mode_schedules")
        updated = f"\n<i>{t(lang, 'updated', t=f'{datetime.now():%H:%M}')}</i>"
        if not group:   # inverter-only chat: no schedule
            lines = self.inverter_lines(chat_id) + ([mode] if mode else [])
            return "\n".join(html.escape(line) for line in lines) + updated
        header, body = dtek.report_parts(self.refresh(), group, week, mode, lang)
        header = self.inverter_lines(chat_id) + header
        return "\n".join(html.escape(line) for line in header) + "\n" + pre("\n".join(body)) + updated

    def process_update(self, update: dict) -> None:
        with self.lock:
            self.state["offset"] = max(self.state.get("offset", 0), update.get("update_id", 0) + 1)
            self.save()
        msg = update.get("message")
        if msg:
            try:
                self.handle(msg)
            except Exception:
                log("handle failed:\n" + traceback.format_exc())

    def handle(self, msg: dict) -> None:
        chat_id = msg["chat"]["id"]
        # The user's own messages go too (bots may delete incoming messages in private chats),
        # so the chat keeps only the status.
        if msg.get("message_id") and msg["chat"].get("type", "private") == "private":
            self.schedule_delete(chat_id, msg["message_id"])
        text = (msg.get("text") or "").strip()
        if not text:
            return
        cmd, _, arg = text.partition(" ")
        cmd = cmd.split("@")[0].lower()
        key = str(chat_id)
        chat = self.state["chats"].get(key)
        lang = self.lang(chat_id)

        if cmd == "/myid":
            self.send_alert(chat_id, t(lang, "myid", id=chat_id))
            return
        if cmd == "/start":
            with self.lock:
                chat = self.state["chats"].setdefault(key, {"group": None, "remind": 0, "remind_on": 0,
                                                            "tracker": 0, "sent": {}, "reminded": []})
                chat["active"] = True
                self.save()
            self.send_alert(chat_id, html.escape(t(lang, "help")))
            if chat.get("group"):
                self.send_status(chat_id, self.status(chat["group"], chat_id=chat_id))
            return
        if cmd == "/deye":
            self.handle_deye(chat_id)
            return
        if chat is None:
            self.send_alert(chat_id, t(lang, "send_start"))
            return

        if cmd == "/lang":
            new = texts.norm_lang(arg)
            if not new:
                self.send_alert(chat_id, t(lang, "lang_usage"))
                return
            with self.lock:
                chat["lang"] = new
                self.save()
            self.send_alert(chat_id, t(new, "lang_set"))
            if chat.get("group") or self.owned(chat_id):   # redraw the status in the new language
                self.send_status(chat_id, self.status(chat.get("group"), chat_id=chat_id))
        elif cmd == "/group" or dtek.group_key(cmd) in dtek.known_groups(self.refresh()):
            value = arg.strip() if cmd == "/group" else cmd
            if not value:
                self.send_alert(chat_id, t(lang, "your_group", g=chat.get("group") or t(lang, "not_set")))
                return
            if dtek.group_key(value) not in dtek.known_groups(self.refresh()):
                self.send_alert(chat_id, t(lang, "unknown_group", g=html.escape(value)))
                return
            group = value.upper().removeprefix("GPV")
            with self.lock:
                chat.update(group=group, active=True, reminded=[], sent=day_hashes(self.refresh(), group, datetime.now()))
                self.save()
            self.send_status(chat_id, t(lang, "group_set", g=group) + "\n" + self.status(group, chat_id=chat_id))
        elif cmd in ("/now", "/today"):
            self.need_group(chat_id, chat) and self.send_status(chat_id, self.status(chat["group"], chat_id=chat_id))
        elif cmd == "/week":
            self.need_group(chat_id, chat) and self.send_status(chat_id, self.status(chat["group"], True, chat_id))
        elif cmd in OPTIONS:
            name = cmd[1:]
            limit, example, on_text, off_text = OPTIONS[cmd]
            try:
                minutes = max(0, min(limit, int(arg.strip())))
            except ValueError:
                value = t(lang, "minutes", n=chat[name]) if chat.get(name) else t(lang, "off")
                self.send_alert(chat_id, t(lang, "option_value", cmd=cmd, value=value, example=example))
                return
            if name == "tracker" and 0 < minutes < 5:
                minutes = 5
            with self.lock:
                chat[name] = minutes
                if name == "tracker":
                    chat["tracker_last"] = time.time()
                self.save()
            self.send_alert(chat_id, t(lang, on_text, n=minutes) if minutes else t(lang, off_text))
            if name == "tracker" and minutes and self.need_group(chat_id, chat):
                self.send_status(chat_id, self.status(chat["group"], chat_id=chat_id))
        elif cmd == "/grid_delete":
            value = texts.norm_switch(arg)
            if value is None:
                self.send_alert(chat_id, t(lang, "grid_delete_usage",
                                           state=t(lang, "on" if self.grid_delete(chat_id) else "off_word")))
                return
            with self.lock:
                chat["grid_delete"] = value
                self.save()
            self.send_alert(chat_id, t(lang, "grid_delete_on" if value else "grid_delete_off",
                                       n=ALERT_TTL // 60))
        elif cmd == "/stop":
            with self.lock:
                chat["active"] = False
                self.save()
            self.send_alert(chat_id, t(lang, "stopped"))
        else:
            self.send_alert(chat_id, html.escape(t(lang, "help")))

    def handle_deye(self, chat_id: int) -> None:
        lang = self.lang(chat_id)
        mine = self.owned(chat_id)
        if not mine:
            self.send_alert(chat_id, t(lang, "no_inverter", id=chat_id))
            return
        lines = []
        for inv in mine:
            try:
                lines.append(deye.describe(self.read_inverter(inv), inv.name, lang))
            except Exception as exc:
                lines.append(t(lang, "deye_cloud_error", name=inv.name, err=exc))
        self.send_alert(chat_id, html.escape("\n".join(lines)))

    def need_group(self, chat_id: int, chat: dict) -> bool:
        if chat.get("group"):
            return True
        self.send_alert(chat_id, t(self.lang(chat_id), "need_group"))
        return False

    # ---------- background ----------
    def check(self) -> None:
        data = self.refresh()
        now = datetime.now()
        self.check_channel()
        with self.lock:
            chats = [(k, c) for k, c in self.state["chats"].items()
                     if c.get("active") and (c.get("group") or self.owned(int(k)))]
        for key, chat in chats:
            try:
                self.check_chat(int(key), chat, data, now)
            except Exception as exc:
                log(f"chat {key}: {exc}")
                if isinstance(exc, TelegramError) and exc.code == 403:   # user blocked the bot
                    chat["active"] = False
        self.save()

    def setup_channel(self, ch) -> None:
        """A channel is a subscriber whose settings come from env (CHANNEL_n_*), re-applied on every
        start. Everything else (status, schedule changes, tracker, reminders, emergency alerts, and
        inverter alerts when DEYE_n_OWNER_CHAT is the channel) works as for a private chat."""
        with self.lock:
            chat = self.state["chats"].setdefault(str(ch.chat_id), {"sent": {}, "reminded": []})
            if chat.get("group") != ch.group:
                chat.update(sent={}, reminded=[], needs_status=True)
            if not chat.get("status_msg"):
                chat["needs_status"] = True
            if chat.get("lang") != ch.lang and chat.get("status_msg"):
                chat["needs_status"] = True   # repost the status in the new language
            chat.update(group=ch.group, tracker=ch.tracker, remind=ch.remind, remind_on=ch.remind_on,
                        lang=ch.lang, grid_delete=ch.grid_delete, active=True, is_channel=True)
            self.save()
        if not ch.group and not self.owned(ch.chat_id):
            log(f"WARNING: channel {ch.chat_id} has no group and no inverter (DEYE_n_OWNER_CHAT): nothing to post")
        log(f"channel {ch.chat_id}: group {ch.group or 'none (inverter only)'}, tracker {ch.tracker} min, remind {ch.remind} min, "
            f"remind_on {ch.remind_on} min, language {ch.lang or self.settings.default_lang}, "
            f"grid alerts {'deleted' if ch.grid_delete is not False else 'kept'}")

    def setup_owner_group(self, inv: Inverter) -> None:
        """DEYE_n_GROUP: subscribe the inverter owner's chat (private chat or channel) to that group,
        unless the chat already has a group (set by /group or by CHANNEL_n_GROUP, which win)."""
        if not inv.group:
            return
        try:
            known = dtek.known_groups(self.refresh())
        except Exception as exc:   # schedule mirror down at start: accept the group as given
            log(f"group check skipped: {exc}")
            known = None
        if known is not None and dtek.group_key(inv.group) not in known:
            log(f"WARNING: DEYE_{inv.index}_GROUP={inv.group} is not a known group, ignored")
            return
        is_channel = inv.owner_chat < 0
        with self.lock:
            chat = self.state["chats"].setdefault(str(inv.owner_chat), {"sent": {}, "reminded": []})
            if chat.get("group"):
                return
            chat.update(group=inv.group, active=True, needs_status=True, is_channel=is_channel,
                        tracker=chat.get("tracker", 10 if is_channel else 0),
                        remind=chat.get("remind", 0), remind_on=chat.get("remind_on", 0))
            self.save()
        log(f"inverter {inv.index}: chat {inv.owner_chat} subscribed to group {inv.group}")

    def check_chat(self, chat_id: int, chat: dict, data: dict, now: datetime) -> None:
        group = chat.get("group")
        if chat.pop("needs_status", False):   # channel: first status after setup; no "changed" alert for it
            chat["sent"] = day_hashes(data, group, now) if group else {}
            self.send_status(chat_id, self.status(group, chat_id=chat_id))
            chat["tracker_last"] = time.time()
        tracker = chat.get("tracker", 0)
        if not group:   # inverter-only chat: just keep its status fresh
            if tracker and time.time() - chat.get("tracker_last", 0) >= tracker * 60 - TICK / 2:
                self.update_status(chat_id, self.status(None, chat_id=chat_id))
                chat["tracker_last"] = time.time()
            return
        hashes = day_hashes(data, group, now)
        old = chat.get("sent", {})
        changed = [d for d, h in hashes.items() if old.get(d) != h]
        if changed:
            title = "schedule_new" if any(d not in old for d in changed) else "schedule_changed"
            self.send_status(chat_id, f"<b>{t(self.lang(chat_id), title)}</b>\n" + self.status(group, chat_id=chat_id))
            chat["tracker_last"] = time.time()
            log(f"chat {chat_id}: {t('en', title).lower()} ({', '.join(changed)})")
        chat["sent"] = hashes
        if tracker and time.time() - chat.get("tracker_last", 0) >= tracker * 60 - TICK / 2:
            self.update_status(chat_id, self.status(group, chat_id=chat_id))
            chat["tracker_last"] = time.time()
        self.remind(chat_id, chat, data, now)

    def check_channel(self) -> None:
        posts = self.refresh_posts()
        if not posts:
            return
        last = self.state.get("channel_last_id")
        first_run = last is None or self.state.get("channel") != self.channel
        em = self.state.setdefault("emergency", {"active": False, "alert_at": None, "post": None})
        if em.get("active") and em.get("post") and classify(em["post"]) != "emergency":
            # Started by a post the current rules no longer accept (e.g. a Kyiv-region post): undo silently.
            log(f"channel post {em['post'].get('id')} no longer counts as emergency: mode reset to schedules")
            em.update(active=False, alert_at=None)
            self.save()
        announced = False
        for post in posts:
            if not first_run and post["id"] <= last:
                continue
            kind = classify(post)
            if not kind:
                continue
            stored = {**post, "date": post["date"].isoformat()}
            if kind == "emergency":
                alert_at = datetime.fromisoformat(em["alert_at"]) if em.get("alert_at") else None
                send = not em["active"] or alert_at is None or post["date"] - alert_at >= EMERGENCY_REPEAT
                em.update(active=True, post=stored)
                if send:
                    em["alert_at"] = post["date"].isoformat()
            else:
                send = em["active"]
                em.update(active=False, post=stored)
            if send and not first_run:   # first run rebuilds the state without resending old posts
                self.broadcast(lambda lang, post=post, kind=kind: emergency_message(post, kind, lang))
                log(f"channel post {post['id']}: {kind}, broadcast")
                announced = True
        self.state["channel"] = self.channel
        self.state["channel_last_id"] = posts[-1]["id"] if first_run else max(last, posts[-1]["id"])
        if announced:   # save at once, so a crash/restart does not broadcast it again
            self.save()
            self.flush()

    def broadcast(self, make_text) -> None:
        """make_text(lang) -> text: every active chat gets it in its own language."""
        with self.lock:
            targets = [int(k) for k, c in self.state["chats"].items() if c.get("active")]
        for chat_id in targets:
            try:
                self.send_alert(chat_id, make_text(self.lang(chat_id)))
            except Exception as exc:
                log(f"chat {chat_id}: broadcast failed: {exc}")

    def remind(self, chat_id: int, chat: dict, data: dict, now: datetime) -> None:
        off_min, on_min = chat.get("remind", 0), chat.get("remind_on", 0)
        if not off_min and not on_min:
            return
        group = chat["group"]
        lang = self.lang(chat_id)
        done = set(chat.get("reminded", []))
        due = lambda at, n: n and at - timedelta(minutes=n) <= now < at
        left = lambda at: math.ceil((at - now).total_seconds() / 60)
        when = lambda at: ("" if at.date() == now.date() else t(lang, "tomorrow")) + f"{at:%H:%M}"
        for begins, ends, end_known in outage_starts(data, group, now):
            tag = f"{begins:%Y-%m-%d %H:%M}"
            if tag not in done and due(begins, off_min):
                self.send_alert(chat_id, t(lang, "remind_off", n=left(begins), start=when(begins), g=group,
                                           end=span_end(begins, ends, lang) if end_known else "?"))
                done.add(tag)
            on_tag = f"on {ends:%Y-%m-%d %H:%M}"
            if end_known and on_tag not in done and due(ends, on_min):
                self.send_alert(chat_id, t(lang, "remind_back", n=left(ends), t=when(ends), g=group))
                done.add(on_tag)
        keep_from = f"{now - timedelta(hours=1):%Y-%m-%d %H:%M}"
        chat["reminded"] = sorted(tag for tag in done if tag.removeprefix("on ") >= keep_from)

    def worker(self) -> None:
        while True:
            try:
                self.check()
            except Exception as exc:
                log(f"check failed: {exc}")
            try:
                self.process_deletes()
            except Exception as exc:
                log(f"deleting old alerts failed: {exc}")
            self.check_inverters()   # independent of the schedule mirror
            self.last_tick = time.time()
            time.sleep(TICK)

    def saver(self) -> None:
        while True:
            time.sleep(SAVE_EVERY)
            self.flush()

    def start(self) -> dict:
        """Load state, register commands, start background threads. Returns getMe."""
        me = self.tg.call("getMe")
        self.load_state()
        for ch in self.settings.channels:
            self.setup_channel(ch)
        for inv in self.inverters:
            self.setup_owner_group(inv)
        for code, commands in texts.COMMANDS.items():   # menu: English by default, Ukrainian for "uk" clients
            extra = {} if code == "en" else {"language_code": code}
            try:
                self.tg.call("setMyCommands", commands=[{"command": c, "description": d} for c, d in commands],
                             **extra)
            except Exception as exc:
                log(f"setMyCommands ({code}) failed: {exc}")
        for inv in self.inverters:
            log(f"inverter {inv.index} '{inv.name}' -> chat {inv.owner_chat}"
                + (f", token until {inv.token_expires}" if inv.token_expires else ""))
        threading.Thread(target=self.worker, daemon=True).start()
        threading.Thread(target=self.saver, daemon=True).start()
        return me
