"""All user-facing bot texts in English ("en") and Ukrainian ("uk").

t(lang, key, **values) formats one text; unknown languages fall back to English.
A chat's language: CHANNEL_n_LANG for channels, /lang for private chats, DEFAULT_LANG otherwise.
"""

from __future__ import annotations

LANGS = ("en", "uk")
ALIASES = {"ua": "uk", "ukr": "uk", "укр": "uk", "eng": "en", "англ": "en"}

DAYS = {
    "en": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
    "uk": ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"),
}

TEXTS: dict[str, dict[str, str]] = {
    # ---------- schedule (dtek.py) ----------
    "today": {"en": "today ", "uk": "сьогодні "},
    "tomorrow": {"en": "tomorrow ", "uk": "завтра "},
    "state_on": {"en": "✅ power on", "uk": "✅ світло є"},
    "state_off": {"en": "❌ NO POWER", "uk": "❌ СВІТЛА НЕМАЄ"},
    "state_maybe": {"en": "⚠️ possible outage", "uk": "⚠️ можливе відключення"},
    "until": {"en": "until {t}", "uk": "до {t}"},
    "until_tomorrow": {"en": "until tomorrow {t}", "uk": "до завтра {t}"},
    "until_end_tomorrow": {"en": "until end of tomorrow", "uk": "до кінця завтрашнього дня"},
    "until_end_day": {"en": "until end of day", "uk": "до кінця дня"},
    "by_template": {"en": " (by weekly template, NOT reliable)", "uk": " (за тижневим шаблоном, НЕНАДІЙНО)"},
    "unknown_today": {"en": "❓ unknown, no schedule for today", "uk": "❓ невідомо, графіка на сьогодні немає"},
    "no_actual": {"en": "DTEK has not published today's actual schedule.",
                  "uk": "ДТЕК ще не опублікував фактичний графік на сьогодні."},
    "power_on_title": {"en": "✅ Power on {day}:", "uk": "✅ Світло є {day}:"},
    "no_power_title": {"en": "❌ No power {day}:", "uk": "❌ Світла немає {day}:"},
    "no_outages": {"en": "  no outages", "uk": "  відключень немає"},
    "none": {"en": "  none", "uk": "  немає"},
    "possible": {"en": "  possible outage:", "uk": "  можливе відключення:"},
    "total_off": {"en": "  total without power: {h} h", "uk": "  усього без світла: {h} год"},
    "total_on": {"en": "  total with power: {h} h", "uk": "  усього зі світлом: {h} год"},
    "week_title": {"en": "Weekly plan (template, may differ from actual):",
                   "uk": "Тижневий план (шаблон, може відрізнятися від фактичного):"},
    "no_data": {"en": "  no data", "uk": "  немає даних"},
    "updated_by_dtek": {"en": "Schedule updated by DTEK: {t}", "uk": "Графік оновлено ДТЕК: {t}"},
    "since": {"en": " since {t}", "uk": " з {t}"},
    "stale": {"en": "⚠️ DTEK site is not responding{since}, the schedule may be outdated.",
              "uk": "⚠️ Сайт ДТЕК не відповідає{since}, графік може бути застарілим."},
    "source_stale": {"en": "⚠️ Schedule data has not been updated since {t}, the schedule may be outdated.",
                     "uk": "⚠️ Дані графіка не оновлювались з {t}, графік може бути застарілим."},

    # ---------- inverter (deye.py) ----------
    "grid_on": {"en": "✅ grid ON", "uk": "✅ є мережа"},
    "grid_off": {"en": "❌ grid OFF", "uk": "❌ немає мережі"},
    "grid_unknown": {"en": "❓ grid unknown", "uk": "❓ мережа невідома"},
    "grid_unknown_long": {"en": "❓ unknown (no grid voltage in inverter data)",
                          "uk": "❓ невідомо (у даних інвертора немає напруги мережі)"},
    "switches": {"en": "   🔌 Grid on: {on} · off: {off}", "uk": "   🔌 Світло увімкнули: {on} · вимкнули: {off}"},
    "was_off": {"en": " — no power for {d}", "uk": " — світла не було {d}"},
    "was_on": {"en": " — power was on for {d}", "uk": " — світло було {d}"},
    "dur_h": {"en": "{h} h", "uk": "{h} год"},
    "dur_m": {"en": "{m} min", "uk": "{m} хв"},
    "data_old":{"en": " (data {n} min old)", "uk": " (дані {n} хв тому)"},
    "data_at": {"en": "data {t}, {n} min ago", "uk": "дані {t}, {n} хв тому"},
    "volt": {"en": "V", "uk": "В"},
    "hertz": {"en": "Hz", "uk": "Гц"},

    # ---------- status (bot.py) ----------
    "mode_emergency": {"en": "Mode: 🚨 EMERGENCY outages, schedules do NOT apply (reported {t})",
                       "uk": "Режим: 🚨 ЕКСТРЕНІ відключення, графіки НЕ діють (повідомлено {t})"},
    "mode_unknown": {"en": "Mode: unknown, news channel unavailable",
                     "uk": "Режим: невідомий, канал новин недоступний"},
    "mode_schedules": {"en": "Mode: 📋 schedules apply", "uk": "Режим: 📋 діють графіки"},
    "updated": {"en": "Updated {t}", "uk": "Оновлено {t}"},
    "inverter_error": {"en": "🏠 {name}: error ({err})", "uk": "🏠 {name}: помилка ({err})"},
    "schedule_new": {"en": "New schedule published", "uk": "Опубліковано новий графік"},
    "schedule_changed": {"en": "Schedule changed", "uk": "Графік змінено"},

    # ---------- emergency ----------
    "em_started": {"en": "🚨 <b>Emergency outages started</b>: schedules do not apply",
                   "uk": "🚨 <b>Почалися екстрені відключення</b>: графіки не діють"},
    "em_ended": {"en": "✅ <b>Emergency outages ended</b>: schedules apply again",
                 "uk": "✅ <b>Екстрені відключення скасовано</b>: знову діють графіки"},
    "source": {"en": "Source", "uk": "Джерело"},

    # ---------- inverter alerts ----------
    "grid_lost": {"en": "⚡ <b>{name}: grid lost</b> at {t}.{took} Running on the battery: {bat}",
                  "uk": "⚡ <b>{name}: мережа зникла</b> о {t}.{took} Працюємо від батареї: {bat}"},
    "return_at": {"en": "🕒 By schedule, power should return at {t}.",
                  "uk": "🕒 За графіком світло має повернутися о {t}."},
    "return_not_before": {"en": "🕒 By schedule, power will not return before {t} (the next day's schedule is not out yet).",
                          "uk": "🕒 За графіком світло повернеться не раніше {t} (графіка на наступний день ще немає)."},
    "return_unplanned": {"en": "🕒 Not a scheduled outage: by schedule, power should be on now.",
                         "uk": "🕒 Це відключення не за графіком: зараз світло має бути."},
    "return_emergency": {"en": "🚨 Emergency outages are in effect, the return time is unknown.",
                         "uk": "🚨 Діють екстрені відключення, час повернення світла невідомий."},
    "grid_back": {"en": "✅ <b>{name}: grid is back</b> at {t}{volts}.{took} {bat}",
                  "uk": "✅ <b>{name}: мережа повернулася</b> о {t}{volts}.{took} {bat}"},
    "took_without": {"en": " No power for {d}.", "uk": " Світла не було {d}."},
    "took_with": {"en": " Power was on for {d}.", "uk": " Світло було {d}."},
    "deye_unreadable": {"en": "🏠 {name}: cannot read Deye Cloud for {n} min: {err}\nIf the token expired, run "
                              "Deye register.bat again and send the new lines to the bot admin (slot DEYE_{i}).",
                        "uk": "🏠 {name}: не вдається прочитати Deye Cloud уже {n} хв: {err}\nЯкщо токен "
                              "закінчився, запустіть Deye register.bat ще раз і надішліть нові рядки "
                              "адміністратору бота (слот DEYE_{i})."},
    "deye_readable": {"en": "🏠 {name}: Deye Cloud is readable again.", "uk": "🏠 {name}: Deye Cloud знову читається."},
    "deye_stale": {"en": "🏠 {name}: no fresh inverter data since {t}. The logger or its internet may be down, "
                         "so the grid state is unknown.",
                   "uk": "🏠 {name}: немає свіжих даних інвертора з {t}. Можливо, не працює логер або його "
                         "інтернет, тому стан мережі невідомий."},
    "deye_fresh": {"en": "🏠 {name}: inverter data is fresh again. {line}",
                   "uk": "🏠 {name}: дані інвертора знову свіжі. {line}"},
    "token_expired": {"en": "has expired", "uk": "закінчився"},
    "token_expires": {"en": "expires in {d} day(s), on {date}", "uk": "закінчується через {d} дн., {date}"},
    "token_warn": {"en": "🔑 {name}: Deye token {when}. Run Deye register.bat again and send the new lines to "
                         "the bot admin (slot DEYE_{i}).",
                   "uk": "🔑 {name}: токен Deye {when}. Запустіть Deye register.bat ще раз і надішліть нові "
                         "рядки адміністратору бота (слот DEYE_{i})."},
    "deye_cloud_error": {"en": "🏠 {name}: Deye Cloud error ({err})", "uk": "🏠 {name}: помилка Deye Cloud ({err})"},

    # ---------- reminders ----------
    "remind_off": {"en": "⚠️ Power goes off in {n} min: {start}-{end} (group {g})",
                   "uk": "⚠️ Світло зникне через {n} хв: {start}-{end} (група {g})"},
    "remind_back": {"en": "🔌 Power comes back in {n} min: {t} (group {g})",
                    "uk": "🔌 Світло повернеться через {n} хв: {t} (група {g})"},
    "next_day": {"en": " next day", "uk": " наступного дня"},

    # ---------- command replies ----------
    "myid": {"en": "This chat's id: <code>{id}</code>\nPut it into DEYE_n_OWNER_CHAT to get that inverter's "
                   "alerts here.",
             "uk": "Id цього чату: <code>{id}</code>\nВкажіть його в DEYE_n_OWNER_CHAT, щоб отримувати тут "
                   "сповіщення інвертора."},
    "send_start": {"en": "Send /start first.", "uk": "Спочатку надішліть /start."},
    "your_group": {"en": "Your group: {g}. Example: /group 33.1", "uk": "Ваша група: {g}. Приклад: /group 33.1"},
    "not_set": {"en": "not set", "uk": "не задана"},
    "unknown_group": {"en": "Unknown group {g}. Example: /group 33.1", "uk": "Невідома група {g}. Приклад: /group 33.1"},
    "group_set": {"en": "Group set to {g}.", "uk": "Групу встановлено: {g}."},
    "option_value": {"en": "{cmd}: {value}. Example: {example} (0 = off)",
                     "uk": "{cmd}: {value}. Приклад: {example} (0 = вимкнено)"},
    "minutes": {"en": "{n} min", "uk": "{n} хв"},
    "off": {"en": "off", "uk": "вимкнено"},
    "tracker_on": {"en": "Tracker on: status every {n} min.", "uk": "Трекер увімкнено: статус кожні {n} хв."},
    "tracker_off": {"en": "Tracker off.", "uk": "Трекер вимкнено."},
    "remind_set": {"en": "I will warn {n} min before an outage.", "uk": "Попереджу за {n} хв до відключення."},
    "remind_unset": {"en": "Outage reminder off.", "uk": "Нагадування про відключення вимкнено."},
    "remind_on_set": {"en": "I will warn {n} min before power returns.",
                      "uk": "Попереджу за {n} хв до повернення світла."},
    "remind_on_unset": {"en": "Power-back reminder off.", "uk": "Нагадування про повернення світла вимкнено."},
    "stopped": {"en": "Stopped. Send /start to subscribe again.",
                "uk": "Зупинено. Надішліть /start, щоб підписатися знову."},
    "no_inverter": {"en": "No inverter is linked to this chat. Its id is <code>{id}</code>: put it into "
                          "DEYE_n_OWNER_CHAT in the Render settings.",
                    "uk": "До цього чату не прив'язано інвертор. Його id <code>{id}</code>: вкажіть його в "
                          "DEYE_n_OWNER_CHAT у налаштуваннях Render."},
    "need_group": {"en": "Set your group first, for example: /group 33.1",
                   "uk": "Спочатку вкажіть групу, наприклад: /group 33.1"},
    "on": {"en": "on", "uk": "увімкнено"},
    "off_word": {"en": "off", "uk": "вимкнено"},
    "grid_delete_usage": {"en": "Deleting Grid Off/On alerts: {state}. Change: /grid_delete on or /grid_delete off",
                          "uk": "Видалення сповіщень про світло (Grid Off/On): {state}. Змінити: /grid_delete on "
                                "або /grid_delete off"},
    "grid_delete_on": {"en": "Grid Off/On alerts will be deleted after {n} min.",
                       "uk": "Сповіщення про світло (Grid Off/On) видалятимуться через {n} хв."},
    "grid_delete_off": {"en": "Grid Off/On alerts will stay in this chat. Other messages are still deleted.",
                        "uk": "Сповіщення про світло (Grid Off/On) залишатимуться в чаті. Інші повідомлення "
                              "видаляються, як і раніше."},
    "lang_set":{"en": "Language: English.", "uk": "Мова: українська."},
    "lang_usage": {"en": "Language: English. Change: /lang uk or /lang en",
                   "uk": "Мова: українська. Змінити: /lang uk або /lang en"},
    "help": {
        "en": "I send the DTEK outage schedule for your group.\n\n"
              "/group 33.1 - set your group\n"
              "/now - current status and schedule\n"
              "/week - weekly template\n"
              "/tracker 10 - send the status every N minutes (0 = off)\n"
              "/remind 15 - warn N minutes before an outage (0 = off)\n"
              "/remind_on 15 - warn N minutes before power returns (0 = off)\n"
              "/deye - inverter grid status and battery (owner chats only)\n"
              "/lang uk - мова: українська\n"
              "/grid_delete off - keep Grid Off/On alerts (on = delete after 30 min)\n"
              "/myid - this chat's id\n"
              "/stop - stop messages\n\n"
              "Always on: schedule changes and emergency outage announcements.\n"
              "Find your group by address: https://www.dtek-kem.com.ua/ua/shutdowns",
        "uk": "Я надсилаю графік відключень ДТЕК для вашої групи.\n\n"
              "/group 33.1 - вказати групу\n"
              "/now - поточний стан і графік\n"
              "/week - тижневий шаблон\n"
              "/tracker 10 - оновлювати статус кожні N хвилин (0 = вимкнено)\n"
              "/remind 15 - попереджати за N хвилин до відключення (0 = вимкнено)\n"
              "/remind_on 15 - попереджати за N хвилин до повернення світла (0 = вимкнено)\n"
              "/deye - мережа й заряд батареї інвертора (лише для чату власника)\n"
              "/lang en - language: English\n"
              "/grid_delete off - не видаляти сповіщення про світло (on = видаляти через 30 хв)\n"
              "/myid - id цього чату\n"
              "/stop - зупинити повідомлення\n\n"
              "Завжди: зміни графіка та оголошення про екстрені відключення.\n"
              "Дізнатися групу за адресою: https://www.dtek-kem.com.ua/ua/shutdowns",
    },
}

# Bot menu (setMyCommands): English by default, Ukrainian for Telegram clients in Ukrainian.
COMMANDS = {
    "en": [
        ("now", "Current status and schedule"),
        ("group", "Set group, e.g. /group 33.1"),
        ("tracker", "Status every N min, e.g. /tracker 10, 0 = off"),
        ("remind", "Warn N min before outage, 0 = off"),
        ("remind_on", "Warn N min before power returns, 0 = off"),
        ("week", "Weekly template"),
        ("deye", "Inverter grid status and battery"),
        ("lang", "Language: /lang uk or /lang en"),
        ("grid_delete", "Delete Grid Off/On alerts: on / off"),
        ("myid", "This chat's id"),
        ("stop", "Stop messages"),
    ],
    "uk": [
        ("now", "Поточний стан і графік"),
        ("group", "Вказати групу, напр. /group 33.1"),
        ("tracker", "Статус кожні N хв, напр. /tracker 10, 0 = вимк."),
        ("remind", "Попередити за N хв до відключення, 0 = вимк."),
        ("remind_on", "Попередити за N хв до повернення світла, 0 = вимк."),
        ("week", "Тижневий шаблон"),
        ("deye", "Мережа й батарея інвертора"),
        ("lang", "Мова: /lang uk або /lang en"),
        ("grid_delete", "Видаляти сповіщення про світло: on / off"),
        ("myid", "Id цього чату"),
        ("stop", "Зупинити повідомлення"),
    ],
}


def norm_lang(value: str | None) -> str | None:
    """'uk', 'UA', 'укр' -> 'uk'; 'en' -> 'en'; anything else -> None."""
    value = (value or "").strip().lower()
    value = ALIASES.get(value, value)
    return value if value in LANGS else None


def norm_switch(value: str | None) -> bool | None:
    """on/1/yes/так -> True, off/0/no/ні -> False, anything else (empty too) -> None."""
    value = (value or "").strip().lower()
    if value in ("on", "1", "yes", "true", "так", "увімк"):
        return True
    if value in ("off", "0", "no", "false", "ні", "вимк"):
        return False
    return None


def t(lang: str | None, key: str, **values) -> str:
    entry = TEXTS[key]
    text = entry.get(lang or "en") or entry["en"]
    return text.format(**values) if values else text


def days(lang: str | None) -> tuple[str, ...]:
    return DAYS.get(lang or "en", DAYS["en"])
