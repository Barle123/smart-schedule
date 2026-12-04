"""Run once with python -m smart.update. Persist state before publishing the API."""
import argparse
import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .feed import URL, download, revision, scan
from .model import clocks, compose, iso
from .recognition import Review, decode

ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger("smart")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    os.replace(tmp,path)


def dated_parts(record):
    return [record, *record.get("related", [])]


def poll(state, cfg, manual, now, *, list_posts=scan, fetch=download, recognize=decode, retry=False):
    now = now.astimezone(timezone.utc)
    checked = now.isoformat(timespec="seconds")
    known = state["posts"]
    errors = []
    telegram_ok = False
    try:
        posts = list_posts(state["cursor"])
        telegram_ok = True
    except Exception as exc:
        errors.append(f"Telegram: {exc}")
        posts = []
    ignored = {str(x) for x in manual["reviewed_posts"]}
    if retry:
        # Keys are saved even when older than the current web preview.
        for key, entry in known.items():
            if entry.get("error") and key not in ignored and telegram_ok and not any(str(p["id"]) == key for p in posts):
                try:
                    from .feed import Preview, PREVIEW
                    page = Preview()
                    page.feed(fetch(f"{PREVIEW}?before={int(key)+1}").decode())
                    posts.extend(p for p in page.posts if str(p["id"]) == key)
                except Exception as exc:
                    errors.append(f"Повторна перевірка {key}: {exc}")
    for post in sorted(posts,key=lambda p:p["id"]):
        key = str(post["id"])
        if post["id"] <= state["cursor"] and key not in known:
            continue
        sig = revision(post)
        old = known.get(key,{})
        if key in ignored or (sig == old.get("revision") and not (retry and old.get("error"))):
            continue
        entry = dict(old, revision=sig, source=post["url"], posted=post["time"],
                     photos=[p["link"] for p in post["photos"]])
        try:
            images = [fetch(p["url"]) for p in post["photos"]]
            record = recognize(post,images,cfg)
            earlier = [part for k,entry_before in sorted(known.items(),key=lambda kv:int(kv[0]))
                       if int(k)<post["id"] and k not in ignored and "record" in entry_before
                       for part in dated_parts(entry_before["record"])]
            for part in dated_parts(record):
                compose(iso(part["date"]),cfg,[*earlier,part],{"dates":{}})
            entry.update(record=record)
            entry.pop("error",None)
        except (Review, ValueError) as exc:
            entry["error"] = str(exc)
            LOG.warning("%s %s", post["url"],exc)
        except Exception as exc:
            # Keep this post retryable; later complete posts may still publish.
            errors.append(f"{post['url']}: {exc}")
            continue
        known[key] = entry
    if not errors and posts:
        state["cursor"] = max(state["cursor"],max(p["id"] for p in posts))
    if telegram_ok:
        # Durable hourly heartbeat limits commits. The API carries every check.
        if state.get("last_contact","")[:13] != checked[:13] or errors:
            state["last_contact"] = checked
    for msg in errors:
        LOG.error("%s",msg)
    issues = [{"source":v["source"],"message":v["error"]} for k,v in known.items() if v.get("error") and k not in ignored]
    status = "unavailable" if errors else "review" if issues else "ok"
    records = [p for k,v in sorted(known.items(),key=lambda kv:int(kv[0]))
               if "record" in v and k not in ignored for p in dated_parts(v["record"])]
    today = now.astimezone(cfg["zone"]).date()
    dates = {today + timedelta(days=i) for i in range(-7,36)}
    dates.update(iso(p["date"]) for p in records)
    dates.update(iso(d) for d in manual["dates"])
    days = [compose(d,cfg,records,manual) for d in sorted(dates)]
    # Hash only present/future corrections, independent of the polling heartbeat.
    signature = hashlib.sha256(json.dumps([d for d in days if d["adjusted"] and iso(d["date"])>=today],sort_keys=True).encode()).hexdigest()
    return {"display_source":records[-1].get("source") if records else None, "display_date":records[-1]["date"] if records else today.isoformat(), "version":1,"group":cfg["group"],"timezone":cfg["timezone"],"channel":URL,
            "checked_at":checked,"last_contact":checked if telegram_ok else state.get("last_contact"),
            "status":status,"errors":errors,"review":issues,"revision":signature,"days":days,
            "photos":{v["source"]:v["photos"] for v in known.values() if v.get("photos")}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--retry",action="store_true",help="Повторити OCR дописів із помилкою")
    parser.add_argument("--state",type=Path,default=ROOT/".runtime/state.json")
    parser.add_argument("--output",type=Path,default=ROOT/"public/api/schedule.json")
    args = parser.parse_args()
    args.state.parent.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(args.state.parent/"errors.log",encoding="utf-8")])
    cfg = read(ROOT/"config/schedule.json")
    cfg["zone"] = ZoneInfo(cfg["timezone"])
    clocks(cfg["bells"])
    manual = read(ROOT/"config/manual.json")
    seed = read(ROOT/"config/seed.json")
    state = read(args.state) if args.state.exists() else seed
    # Import a human-verified reading into a previously failed cached revision.
    for key, verified in seed["posts"].items():
        cached = state["posts"].get(key, {})
        if (cached.get("error") and verified.get("verified") and
                cached.get("revision") == verified["revision"]):
            state["posts"][key] = verified.copy()
    api = poll(state,cfg,manual,datetime.now(timezone.utc),retry=args.retry)
    save(args.state,state)
    save(args.output,api)
    print(f"{api['status']} | {api['checked_at']} | {len(api['days'])} dates")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

