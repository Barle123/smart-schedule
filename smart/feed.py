"""Read the Telegram web preview using public HTTPS only."""
import hashlib
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

CHANNEL = "replacements_xpk"
URL = f"https://t.me/{CHANNEL}"
PREVIEW = f"https://t.me/s/{CHANNEL}"


def download(url, limit=12_000_000):
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not (host == "t.me" or host.endswith((".telesco.pe", ".telegram-cdn.org", ".cdn-telegram.org", ".t.me"))):
        raise ValueError("Непідтримуваний домен медіафайлу Telegram")
    with urlopen(Request(url, headers={"User-Agent":"Mozilla/5.0 (Smart Schedule public preview)"}), timeout=25) as response:
        raw = response.read(limit+1)
    if not raw or len(raw) > limit:
        raise OSError("Порожня або завелика відповідь Telegram")
    return raw


class Preview(HTMLParser):
    def __init__(self):
        super().__init__()
        self.posts = []
        self.post = None
        self.caption_depth = 0
        self.older = False

    def handle_starttag(self, tag, pairs):
        a = dict(pairs)
        classes = a.get("class","").split()
        if "tme_messages_more" in classes and "data-before" in a:
            self.older = True
        if "data-post" in a and re.fullmatch(CHANNEL+r"/\d+", a["data-post"]):
            n = int(a["data-post"].split("/")[1])
            self.post = {"id":n,"url":f"{URL}/{n}","photos":[],"caption":"","time":"","edited":""}
            self.posts.append(self.post)
            self.caption_depth = 0
        if self.post is None:
            return
        if tag == "div" and (self.caption_depth or "tgme_widget_message_text" in classes):
            self.caption_depth += 1
        if self.caption_depth and tag == "br":
            self.post["caption"] += "\n"
        if tag == "time" and "datetime" in a:
            self.post["time"] = a["datetime"]
        if "tgme_widget_message_photo_wrap" in classes:
            m = re.search(r"background-image:\s*url\(['\"]?([^'\")]+)", a.get("style",""))
            if not m:
                raise OSError("Зображення є, але посилання недоступне")
            self.post["photos"].append({"url":m[1],"link":a.get("href",self.post["url"]),"ratio":a.get("data-ratio","")})
        if any("edited" in c for c in classes):
            self.post["edited"] = a.get("title","edited")

    def handle_endtag(self, tag):
        if tag == "div" and self.caption_depth:
            self.caption_depth -= 1

    def handle_data(self, data):
        if self.caption_depth:
            self.post["caption"] += data


def revision(post):
    # The CDN signature and view counter can change on every request.
    media = [(p["link"],p["ratio"]) for p in post["photos"]]
    return hashlib.sha256(json.dumps([post["caption"],post["edited"],media],ensure_ascii=False).encode()).hexdigest()


def scan(cursor, fetch=download):
    url = PREVIEW
    found = {}
    previous = None
    while True:
        page = Preview()
        page.feed(fetch(url).decode("utf-8"))
        if not page.posts:
            raise OSError("Telegram не повернув публікацій")
        for p in page.posts:
            if datetime.fromisoformat(p["time"]).tzinfo is None:
                raise ValueError("Невідомий часовий пояс допису")
            found[p["id"]] = p
        first = min(p["id"] for p in page.posts)
        if first <= cursor or not page.older or cursor == 0:
            break
        if previous is not None and first >= previous:
            raise OSError("Не вдалося продовжити історію каналу")
        previous = first
        url = f"{PREVIEW}?before={first}"
    return [found[k] for k in sorted(found)]

