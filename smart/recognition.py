"""Ruled-table OCR for the public XPK sheets, including headerless continuations."""
import io
import json
import re
import subprocess
import tempfile
import unicodedata
from datetime import date, datetime, timedelta
from itertools import groupby
from pathlib import Path

from PIL import Image, ImageOps

from .model import DAY_NAMES, PARITIES, parity, slot

MONTHS = "січня лютого березня квітня травня червня липня серпня вересня жовтня листопада грудня".split()
MONTH_DATE = r"(?<!\d)(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(\d{4})"
NUM_DATE = r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\d)"


class Review(ValueError):
    """The evidence is incomplete. Keep the previous successful interpretation."""


def clean(text):
    return unicodedata.normalize("NFKC", text).lower().replace("’", "'").replace("ʼ", "'").replace("–", "-").replace("—", "-")


def dates_in(text):
    text = clean(text)
    days = {date(int(y), MONTHS.index(m) + 1, int(d)) for d, m, y in re.findall(MONTH_DATE, text)}
    days.update(date(int(y), int(m), int(d)) for d, m, y in re.findall(NUM_DATE, text))
    return days


def normalized_label(text):
    text = unicodedata.normalize("NFKC",text).upper().replace("|", "І")
    text = re.sub(r"[\s_.:‐‑–—-]", "", text)
    text = text.translate(str.maketrans({"I":"І", "Ї":"І", "L":"І"})).replace("П1", "ПІ")
    return re.sub(r"^PІ(?=\d)", "ПІ", text)


def group_key(text):
    text = normalized_label(text)
    return re.sub(r"(^|[,;/])ПІ162(?=$|[,;/])", r"\1ПІ262", text)


def pair_numbers(text):
    s = clean(text).strip(" |.").replace(" ", "")
    m = re.fullmatch(r"(\d+)-(\d+)", s)
    if m:
        a, b = map(int, m.groups())
        if a % 2 and b % 2 == 0 and 1 <= a < b <= 24:
            return list(range((a+1)//2, b//2+1))
    if re.fullmatch(r"\d{1,2}", s):
        return [slot(s)]
    raise Review(f"Неоднозначний номер пари «{text}»")


def weekday(text):
    for i, stem in enumerate(DAY_NAMES, 1):
        if stem in text:
            return i
    raise Review("Не вдалося прочитати день тижня")


def announcement(text):
    """Full-match supported instructions. Unrecognised prose requires review."""
    line = clean(text).strip(" .!|").replace("чнсельник", "чисельник")
    line = re.sub(r"\s+", " ", line)
    ordinals = {"перш":1, "друг":2, "трет":3, "четверт":4, "п'ят":5}
    match = re.fullmatch(r"(?:завтра |сьогодні )?(\d+|[а-яіїєґ']+) пар[аиу]\s+(?:проводяться|проводиться|відбудеться) за розкладом (\d+)[-їої]* пар[иі] ([а-яіїєґ']+)(?:\s*\(?\s*(чисельник|знаменник)\s*\)?)?", line)
    if match:
        target, original, name, parity = match.groups()
        n = int(target) if target.isdigit() else next((v for k,v in ordinals.items() if target.startswith(k)), 0)
        rule = {"to":slot(n), "from":slot(original), "weekday":weekday(name)}
        if parity:
            rule["parity"] = parity
        return {"copies":[rule], "note":text.strip()}
    if re.fullmatch(r"(?:оголошено |позаплановий )?вихідний(?: день)?|занять не буде|заняття скасовано", line):
        return {"off":True, "note":text.strip()}
    m = re.fullmatch(r"(?:навчаємося|навчаємось|навчання|заняття|працюємо|робоча субота)[ ,]*(?:проводяться )?за розкладом ([а-яіїєґ']+)(?:\s*\((чисельник|знаменник)\))?", line)
    if m:
        return {"weekday":weekday(m[1]), **({"parity":m[2]} if m[2] else {}), "note":text.strip()}
    if re.fullmatch(r"(?:скорочен[а-яі]+ (?:розклад|пари|дзвінки)|розклад дзвінків)", line):
        return {"short":True}
    m = re.fullmatch(r"(\d{1,2})\s*(?:пара)?\s*[-:]?\s*(\d\d?:\d\d)\s*-\s*(\d\d?:\d\d)", line)
    if m:
        return {"bells":{str(slot(m[1])):[m[2].zfill(5),m[3].zfill(5)]}}
    raise Review(f"Невідоме оголошення «{text[:140]}»")


def borders(values, threshold):
    positions = [i for i, value in enumerate(values) if value < threshold]
    return [round(sum(xs)/len(xs)) for _, group in groupby(enumerate(positions), lambda p:p[1]-p[0])
            if (xs := [p[1] for p in group])]


def recognize(cells):
    if not cells:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for i, (im, block) in enumerate(cells):
            scale = min(6, max(2, round(55 / max(1, im.height))))
            mode = Image.Resampling.LANCZOS
            if block in ("pair","pair2"):
                scale = 3 if block == "pair" else 6
                mode = Image.Resampling.BICUBIC
                block = "pair"
            if block in ("group", "alternate"):
                scale = 4 if block == "group" else 6
                if block == "alternate":
                    mode = Image.Resampling.BICUBIC
                block = "group"
            im = ImageOps.expand(ImageOps.autocontrast(im).resize((im.width*scale, im.height*scale), mode), 12, 255)
            path = Path(tmp) / f"{i}.png"
            im.save(path)
            files.append({"path":str(path), "block":block})
        proc = subprocess.run(["node", str(Path(__file__).with_name("ocr.cjs"))], input=json.dumps(files),
                              capture_output=True, encoding="utf-8", timeout=300)
        if proc.returncode:
            raise RuntimeError("Tesseract: " + proc.stderr[-320:])
        return json.loads(proc.stdout)


def ink(im):
    return im.point(lambda v: 255 if v < 160 else 0).getbbox() is not None


def read_sheet(raw, group, context=None):
    with Image.open(io.BytesIO(raw)) as original:
        if original.width * original.height > 24_000_000:
            raise Review("Завелике зображення")
        im = ImageOps.exif_transpose(original).convert("L")
    binary = im.point(lambda v: 0 if v < 175 else 255)
    xs = borders(binary.resize((im.width,1), Image.Resampling.BOX).tobytes(), 83)
    ys = borders(binary.resize((1,im.height), Image.Resampling.BOX).tobytes(), 96)
    if len(xs) == 6 and xs[0] > im.width * .07:
        xs.insert(0, -1)
    if len(xs) != 7 or len(ys) < 2:
        raise Review("Не розпізнано межі шести колонок таблиці")
    # A title sits above the first horizontal rule. A cropped continuation
    # begins with a data row and has vertical dividers above its first rule.
    has_title = ys[0] > 3 and binary.getpixel((xs[2], ys[0]//2)) > 0
    top = im.crop((0,0,im.width,ys[0])) if has_title else None
    if not has_title and ys[0] > 3:
        ys.insert(0, -1)
    if im.height - ys[-1] > 5 and sum(binary.getpixel((x,(ys[-1]+im.height)//2)) == 0 for x in xs[1:-1]) >= 3:
        ys.append(im.height)
    header_images = [(top,True)] if top is not None else []
    groups, rows = [], []
    for y1, y2 in zip(ys,ys[1:]):
        if y2-y1 < 4:
            continue
        if binary.getpixel((xs[2], (y1+y2)//2)) > 0:
            header_images.append((im.crop((xs[0]+2,y1+1,xs[-1]-1,y2)),True))
            continue
        cells = [im.crop((max(0,a+1),max(0,y1+1),b,y2)) for a,b in zip(xs,xs[1:])]
        rows.append(cells)
        if ink(cells[0]):
            groups.append((len(rows)-1,cells[0]))
    if not groups and (context is None or "active" not in context or has_title):
        raise Review("Не прочитано жодної групи")
    readings = recognize(header_images + [(cell,"group") for _,cell in groups])
    headings = [v["text"] for v in readings[:len(header_images)]]
    labels = dict(zip((i for i,_ in groups), readings[len(header_images):]))
    uncertain = [(i, c) for i,c in groups if labels[i]["confidence"] < 65]
    for (i,_), alt in zip(uncertain, recognize([(c,"alternate") for _,c in uncertain])):
        first = labels[i]
        if first["text"] and first["text"] == alt["text"]:
            first["confidence"] = max(65, first["confidence"], alt["confidence"])
        elif alt["confidence"] > first["confidence"]:
            labels[i] = alt
    weak = [(i,c) for i,c in groups if labels[i]["confidence"] < 55]
    for (i,_), alt in zip(weak, recognize([(c,False) for _,c in weak])):
        if group_key(alt["text"]) == group_key(labels[i]["text"]) and alt["text"]:
            labels[i]["confidence"] = max(55,alt["confidence"])
        elif alt["confidence"] > labels[i]["confidence"]:
            labels[i] = alt
    target = group_key(group)
    first_is_header = (groups and groups[0][0] == 0 and
                       clean(recognize([(groups[0][1],False)])[0]["text"]).strip(" .|") == "група")
    selected = []
    active = None if has_title else (context or {}).get("active")
    for i, cells in enumerate(rows):
        if i in labels:
            g = group_key(labels[i]["text"])
            if i == 0 and first_is_header:
                continue
            # Multi-group cells can abbreviate the second group's prefix.
            pieces = re.split(r"[,;/]",g)
            prefix = re.sub(r"\d+$","",pieces[0])
            keys = [prefix+p if p.isdigit() and j else p for j,p in enumerate(pieces)]
            active = target in keys
            accepted_alias = target == "ПІ262" and normalized_label(labels[i]["text"]) == "ПІ162"
            if active and not accepted_alias and labels[i]["confidence"] < 45:
                raise Review(f"Низька впевненість у назві групи «{labels[i]['text']}»")
            if not active and not re.search(r"група",g,re.I):
                # Unreadable or near-target identifiers cannot prove absence.
                for k in keys:
                    suffix = re.search(r"\d{3}$", k)
                    other_prefix = re.match(r"^(?:П+М|ПІМ|М[ЕГ]|О[БЕ]|К[ІИ]|АТ|ЕК)",k)
                    if (other_prefix and not k.startswith(target[:-3])) or (k and k[0] in "МКАЕО" and k[0] != target[0]):
                        continue
                    if not suffix or (k.startswith(target[:-3]) and sum(a!=b for a,b in zip(k[-3:],target[-3:])) == 1 and labels[i]["confidence"] < 55):
                        raise Review(f"Нечітка назва групи «{labels[i]['text']}»")
                    if k.endswith(target[-3:]) and not re.fullmatch(r"(?:ПМ|МЕ|МГ|ОЕ|ОБ|КІ|КИ|АТ|ЕК|МЕВ|ПП|ПІ|МГТ)\d{3}",k):
                        raise Review(f"Уточніть групу «{labels[i]['text']}»")
        if active is None and any(ink(c) for c in cells[1:]):
            raise Review("Продовження таблиці без попередньої назви групи")
        if active and any(ink(c) for c in cells[1:]):
            selected.append(cells)
    if context is not None:
        context["active"] = active
    read_cells = [(cells[j],"pair" if j==1 else False) for cells in selected for j in [1,3,4,5] if ink(cells[j])]
    results = iter(recognize(read_cells))
    pair_checks = iter(recognize([(cells[1],"pair2") for cells in selected]))
    changes = {}
    for cells in selected:
        pair, subject, teacher, room = [next(results) if ink(c) else {"text":"","confidence":100}
                                       for c in [cells[1],cells[3],cells[4],cells[5]]]
        value = subject["text"].strip()
        if next(pair_checks)["text"] != pair["text"]:
            raise Review("Два читання номера пари розійшлися")
        if min(pair["confidence"],subject["confidence"]) < 55:
            raise Review(f"Нечіткий рядок групи {group}: {pair['text']} {value}")
        if re.fullmatch(r"(немає|нема)\s*пари|скасовано|пара скасована",clean(value).strip(" .")):
            change = {"cancel":True}
        else:
            if not re.search(r"[а-яіїєґ]{3}",value,re.I) or min(teacher["confidence"],room["confidence"]) < 55:
                raise Review("Нечіткий предмет, викладач або кабінет")
            change = ({"as_planned":True} if clean(value) in ("по розкладу","за розкладом") else {"subject":value})
            change.update({k:v["text"] for k,v in (("teacher",teacher),("room",room)) if v["text"]})
        for n in pair_numbers(pair["text"]):
            if str(n) in changes and changes[str(n)] != change:
                raise Review("Два різні рядки для однієї пари")
            changes[str(n)] = change
    return headings, changes


def decode(post, images, cfg):
    caption = re.sub(r"https://t\.me/\w+(?:/\d+)?", "",post["caption"]).strip()
    published = datetime.fromisoformat(post["time"]).astimezone(cfg["zone"]).date()
    headings = []
    changes = {}
    context = {}
    problems = []
    for index, raw in enumerate(images,1):
        try:
            lines, rows = read_sheet(raw,cfg["group"],context)
        except Review as exc:
            problems.append(f"Фото {index}: {exc}")
            context.clear()
            continue
        headings.extend(lines)
        for key, row in rows.items():
            if key in changes and changes[key] != row:
                problems.append(f"Фото {index}: суперечливі зміни пари {key}")
            changes[key] = row
    if problems:
        raise Review(" · ".join(problems))
    text = "\n".join([*headings,caption])
    dates = dates_in(text)
    transfer = re.fullmatch(r"(?:навчальний день|заняття) з (.+?) (?:переноситься|перенесено|переносяться) на (.+?)[.!]?", clean(caption))
    if not images and transfer and len(dates) == 2:
        original, destination = [dates_in(part) for part in transfer.groups()]
        if len(original) != 1 or len(destination) != 1 or any(abs((d-published).days)>45 for d in dates):
            raise Review("Уточніть дати перенесення")
        before, after = original.pop(), destination.pop()
        return {"date":before.isoformat(),"off":True,"source":post["url"],"note":caption,
                "related":[{"date":after.isoformat(),"weekday":before.isoweekday(),"parity":PARITIES[parity(before,cfg)],
                            "source":post["url"],"note":caption}]}
    if not dates:
        if re.search(r"\bзавтра\b",clean(caption)):
            dates.add(published + timedelta(days=1))
        elif "сьогодні" in clean(caption):
            dates.add(published)
    if len(dates) != 1:
        raise Review("Потрібна одна однозначна дата для всієї публікації")
    day = dates.pop()
    if abs((day-published).days) > 45:
        raise Review("Дата надто далека від часу публікації")
    record = {"date":day.isoformat(), "lessons":changes, "full":bool(images), "source":post["url"]}
    for line in text.splitlines():
        line = re.sub(NUM_DATE,"",re.sub(MONTH_DATE,"",clean(line))).strip(" ,:.-")
        if not line or re.fullmatch(r"(?:(?:уточнені|виправлені|оновлені) )?зам[іи]н[иін](?: в розкла[дц]і)?(?: на)?(?:\s*р)?|р|уточнення|виправлення",line):
            continue
        if re.fullmatch(r"[а-яіїєґ' -]+\s*[-–]\s*(?:ч[ин]сельник|знаменник)",line):
            if weekday(line.replace("п'ятнипя","п'ятниця")) != day.isoweekday():
                raise Review("День тижня не відповідає даті")
            record["parity"] = PARITIES[int("знаменник" in line)]
            continue
        if re.match(r"чергов[а-яі]+ викладач",line):
            continue
        if line in ("сьогодні","завтра"):
            continue
        action = announcement(line.removeprefix("завтра ").removeprefix("сьогодні "))
        for key, value in action.items():
            if key == "copies":
                record.setdefault(key,[]).extend(value)
            elif key == "bells":
                record.setdefault(key,{}).update(value)
            else:
                record[key] = value
    if record.get("short") and not record.get("bells"):
        raise Review("Скорочені пари без точних дзвінків")
    if not images and len(record) == 4:
        raise Review("Відсутні розпізнані вказівки")
    return record

