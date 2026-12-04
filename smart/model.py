"""Compose a dated timetable. Week boundaries and all clock times are Kyiv-local."""
import re
from copy import deepcopy
from datetime import date, timedelta

DAY_NAMES = ["понеділ", "вівтор", "серед", "четвер", "п'ятниц", "субот", "неділ"]
PARITIES = ["чисельник", "знаменник"]


def iso(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"Некоректна дата {value}")
    return date.fromisoformat(value)


def slot(value):
    if not str(value).isdigit() or not 1 <= int(value) <= 12:
        raise ValueError(f"Некоректний номер пари {value}")
    return int(value)


def clocks(bells):
    previous = ""
    for key in sorted(bells, key=slot):
        start, end = bells[key]
        if not all(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t) for t in (start, end)):
            raise ValueError("Некоректний час дзвінка")
        if not previous <= start < end:
            raise ValueError("Дзвінки перетинаються")
        previous = end


def parity(day, cfg):
    anchor = iso(cfg["anchor"])
    monday = anchor - timedelta(days=anchor.weekday())
    return ((day - monday).days // 7) % 2


def regular(cfg, weekday, index):
    if weekday not in range(1, 8) or index not in (0, 1):
        raise ValueError("Некоректний навчальний день або тип тижня")
    lessons = {}
    for n, item in enumerate(cfg["week"][str(weekday)], 1):
        key = item[index] if isinstance(item, list) else item
        if key:
            lessons[n] = dict(cfg["subjects"][key], kind="base")
    return lessons


def compose(day, cfg, publications, manual):
    index = parity(day, cfg)
    weekday = day.isoweekday()
    lessons = regular(cfg, weekday, index)
    bells = deepcopy(cfg["bells"])
    sources, notes = [], []
    records = [p for p in publications if p["date"] == day.isoformat()]
    # A complete table supersedes earlier tables. Later announcements amend it.
    last = max((i for i, p in enumerate(records) if p.get("full")), default=0)
    records = [p for i,p in enumerate(records) if i >= last or not p.get("full")]
    if day.isoformat() in manual["dates"]:
        records.append(dict(manual["dates"][day.isoformat()], manual=True))

    pending = {}

    def apply_changes(changes):
        for key, change in changes.items():
            n = slot(key)
            if change.get("cancel"):
                lessons[n] = dict(lessons.get(n, {"subject":"Пару скасовано", "teacher":"", "room":""}), kind="cancelled")
                continue
            if change.get("as_planned") and n not in lessons:
                raise ValueError("«За розкладом» без предмета у базі")
            item = dict(lessons.get(n, {})) if change.get("as_planned") else {"room":"", "teacher":""}
            item.update({k:v for k,v in change.items() if k in ("subject", "teacher", "room")})
            if not isinstance(item.get("subject"), str) or not item["subject"].strip():
                raise ValueError("Пропущено назву предмета")
            lessons[n] = dict(item, kind="changed")

    for p in records:
        if p.get("manual"):
            apply_changes(pending)
            pending.clear()
        if p.get("group", cfg["group"]) != cfg["group"]:
            raise ValueError("Група виправлення відрізняється")
        next_index = PARITIES.index(p.get("parity",PARITIES[index]))
        if "weekday" in p or next_index != index:
            index = next_index
            weekday = p.get("weekday",weekday)
            lessons = regular(cfg, weekday, index)
        if p.get("off"):
            lessons.clear()
            pending.clear()
        if p.get("short"):
            bells = {}
        bells.update(p.get("bells", {}))
        if p.get("source"):
            sources.append(p["source"])
        if p.get("note"):
            notes.append(p["note"])
        for rule in p.get("copies", []):
            target = slot(rule["to"])
            candidate = regular(cfg, rule["weekday"], PARITIES.index(rule.get("parity", PARITIES[index]))).get(slot(rule["from"]))
            if candidate:
                lessons[target] = dict(candidate, kind="changed")
            else:
                lessons.pop(target, None)
        pending.update(p.get("lessons", {}))
    apply_changes(pending)
    clocks(bells)
    rows = []
    for n, lesson in sorted(lessons.items()):
        start, end = bells.get(str(n), [None, None])
        rows.append(dict(lesson, number=n, start=start, end=end))
    active = [r for r in rows if r["kind"] != "cancelled"]
    return {"date":day.isoformat(), "parity":PARITIES[index], "lessons":rows, "sources":list(dict.fromkeys(sources)),
            "notes":notes, "adjusted":bool(records), "teaching":bool(active),
            "end":max((r["end"] for r in active), default=None) if all(r["end"] for r in active) else None}

