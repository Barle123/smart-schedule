import unittest
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from smart.feed import Preview, revision, scan
from smart.model import compose, iso, parity
from smart.recognition import Review, decode, group_key, pair_numbers
from smart.update import ROOT, poll, read

CFG = read(ROOT/"config/schedule.json")
CFG["zone"] = ZoneInfo(CFG["timezone"])
MANUAL = {"dates":{}, "reviewed_posts":[]}
NOW = datetime(2026,12,4,10,0,tzinfo=timezone.utc)
SAMPLE = Path(__file__).parent/"fixtures"


def post(n, caption="", photos=()):
    return {"id":n, "caption":caption, "photos":[{"url":u,"link":u,"ratio":""} for u in photos],
            "url":f"https://t.me/replacements_xpk/{n}", "time":NOW.isoformat(), "edited":""}


def doc(date="2026-12-04", **kwargs):
    return {"date":date,"full":True,"lessons":{},**kwargs}


def day(key,*records):
    return compose(iso(key),CFG,records,MANUAL)


class Timetable(unittest.TestCase):
    def test_working_saturday(self):
        record = decode(post(1,"05.12.2026 Робоча субота за розкладом понеділка"),[],CFG)
        self.assertEqual(len(day("2026-12-05",record)["lessons"]),4)

    def test_saturday_only_extra_lesson(self):
        a=day("2026-12-05",doc("2026-12-05",lessons={"2":{"subject":"Практика"}}))
        self.assertEqual([r["number"] for r in a["lessons"]],[2])

    def test_individual_cancellation_beats_general_copy(self):
        individual=doc(lessons={"4":{"cancel":True}})
        general=doc(full=False,copies=[{"to":4,"from":2,"weekday":4}])
        a=day("2026-12-04",individual,general)
        self.assertEqual(a["lessons"][-1]["subject"],"Захист України")
        self.assertEqual(a["lessons"][-1]["kind"],"cancelled")
        self.assertEqual(a["end"],"13:10")

    def test_last_complete_table_supersedes_removed_row(self):
        old=doc(lessons={"1":{"cancel":True},"2":{"subject":"Англійська"}})
        corrected=doc(lessons={"2":{"subject":"Хімія"}})
        rows=day("2026-12-04",old,corrected)["lessons"]
        self.assertEqual([r["subject"] for r in rows[:2]],["Математика","Хімія"])
        self.assertEqual(rows[0]["kind"],"base")

    def test_alternating_week_boundary(self):
        self.assertEqual(parity(iso("2026-12-06"),CFG),0)
        self.assertEqual(parity(iso("2026-12-07"),CFG),1)
        self.assertEqual(day("2026-12-11")["lessons"][0]["subject"],"Фізична культура")
        self.assertEqual(len(day("2026-12-08")["lessons"]),3)

    def test_unplanned_holiday(self):
        record=decode(post(1,"04.12.2026 Заняття скасовано"),[],CFG)
        self.assertFalse(day("2026-12-04",record)["teaching"])

    def test_shortened_day_and_extra_pair(self):
        record=decode(post(1,"04.12.2026 Скорочені пари\n1 пара 08:30–09:10\n2 пара 09:20–10:00\n3 пара 10:10–10:50"),[],CFG)
        self.assertEqual(day("2026-12-04",record)["end"],"10:50")
        extra=doc(lessons={"5":{"subject":"Семінар"}})
        self.assertIsNone(day("2026-12-04",extra)["end"])

    def test_manual_has_last_word(self):
        result=compose(iso("2026-12-04"),CFG,[doc(lessons={"2":{"cancel":True}})],
                       {"dates":{"2026-12-04":{"lessons":{"2":{"subject":"Практика","room":"111"}}}}})
        self.assertEqual(result["lessons"][1]["room"],"111")

    def test_guards(self):
        for bad in ["17-9","2-3","0","25-26","8:30"]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):pair_numbers(bad)
        for bad in ["31.02.2026 Вихідний","04.12.2027 Вихідний","04.12.2026 Скорочені пари","04.12.2026 Невідома вказівка"]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):decode(post(1,bad),[],CFG)
        self.assertEqual(group_key("ПI – 262"),"ПІ262")
        self.assertEqual(group_key("пі 162"),"ПІ262")
        self.assertEqual(group_key("PI–162"),"ПІ262")
        self.assertNotEqual(group_key("ПМ-162"),"ПІ262")
        self.assertNotEqual(group_key("ПМ-262"),"ПІ262")
        with self.assertRaises(ValueError):
            day("2026-12-04",doc(lessons={"0":{"subject":"Фізика"}}))


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.state={"cursor":0,"posts":{}}

    def update(self,posts,**kw):
        return poll(self.state,CFG,MANUAL,NOW,list_posts=lambda _:posts,**kw)

    def test_transfer_updates_both_dates_and_keeps_source_week(self):
        api=self.update([post(1,"Навчальний день з 04.12.2026 перенесено на 12.12.2026")])
        days={d["date"]:d for d in api["days"]}
        self.assertFalse(days["2026-12-04"]["teaching"])
        self.assertEqual(days["2026-12-12"]["lessons"][0]["subject"],"Математика")
        self.assertEqual(days["2026-12-12"]["parity"],"чисельник")

    def test_table_preserves_earlier_working_day_notice(self):
        key="2026-12-05"
        working=doc(key,full=False,weekday=1)
        table=doc(key,parity="чисельник",lessons={"4":{"cancel":True}})
        rows=day(key,working,table)["lessons"]
        self.assertEqual(len(rows),4)
        self.assertEqual(rows[0]["subject"],"Українська література")

    def test_real_telegram_album_and_attached_sheet(self):
        photos=[(SAMPLE/name).read_bytes() for name in ("893.jpg","894.jpg")]
        p=post(893,photos=("a","b")); p["time"]="2026-12-03T13:42:25+00:00"
        record=decode(p,photos,CFG)
        self.assertEqual(record["date"],"2026-12-04")
        self.assertEqual(record["lessons"],{"4":{"cancel":True}})
        self.assertEqual(record["copies"],[{"to":4,"from":2,"weekday":4,"parity":"чисельник"}])
        self.assertEqual(decode(p,[(SAMPLE/"attached.jpg").read_bytes()],CFG),record)

    def test_two_photos_second_contains_target_no_reprocessing(self):
        p=post(7,photos=("a","b"))
        fetch=Mock(side_effect=[b"one",b"two"])
        with patch("smart.recognition.read_sheet",side_effect=[(["04.12.2026"],{}),([],{"1":{"cancel":True}})]) as ocr:
            self.update([p],fetch=fetch)
            self.update([p],fetch=fetch)
        self.assertEqual([c.args[0] for c in ocr.call_args_list],[b"one",b"two"])
        self.assertEqual(self.state["posts"]["7"]["record"]["lessons"],{"1":{"cancel":True}})
        self.assertEqual(fetch.call_count,2)

    def test_tomorrow_visible_in_same_run(self):
        api=self.update([post(1,"04.12.2026 Робоча субота за розкладом понеділка"),
                         post(2,"Завтра навчання за розкладом четверга")])
        days={d["date"]:d for d in api["days"]}
        self.assertEqual(len(days["2026-12-04"]["lessons"]),4)
        self.assertEqual(days["2026-12-05"]["lessons"][1]["subject"],"Захист України")

    def test_republication_and_bad_revision_keep_success(self):
        p=post(1,"04.12.2026 Заняття скасовано")
        q=post(2,"04.12.2026 Навчання за розкладом четверга")
        self.update([p,q])
        api=self.update([p,dict(q,caption="Не читається")])
        self.assertEqual(api["status"],"review")
        self.assertEqual(next(d for d in api["days"] if d["date"]=="2026-12-04")["end"],"13:10")

    def test_telegram_unavailable_preserves_data(self):
        self.update([post(1,"04.12.2026 Вихідний")])
        api=poll(self.state,CFG,MANUAL,NOW,list_posts=Mock(side_effect=OSError("offline")))
        self.assertEqual(api["status"],"unavailable")
        self.assertFalse(next(d for d in api["days"] if d["date"]=="2026-12-04")["teaching"])
        self.assertTrue(api["last_contact"])

    def test_failed_photo_retries_atomically(self):
        p=post(1,photos=("a","b"))
        result=self.update([p],fetch=Mock(side_effect=[b"one",OSError("timeout")]))
        self.assertEqual(result["status"],"unavailable")
        self.assertFalse(self.state["posts"])
        self.update([p],fetch=lambda _:b"ok",recognize=lambda *_:doc())
        self.assertEqual(self.state["cursor"],1)

    def test_pagination_and_album_links(self):
        def page(n,more):
            return (('<a class="tme_messages_more" data-before="9"></a>' if more else '')+
                    f'<div data-post="replacements_xpk/{n}"><time datetime="{NOW.isoformat()}"></time>'+
                    ''.join(f'<a class="tgme_widget_message_photo_wrap" href="p{i}" style="background-image:url(\'https://t.me/img{i}\')"></a>' for i in [1,2])+
                    '<div class="tgme_widget_message_text"><div>Текст<br>допису</div></div></div>').encode()
        fetch=Mock(side_effect=[page(10,True),page(6,False)])
        posts=scan(6,fetch)
        self.assertEqual([p["id"] for p in posts],[6,10])
        self.assertEqual(posts[-1]["caption"],"Текст\nдопису")
        self.assertEqual(len(posts[-1]["photos"]),2)
        changed=deepcopy(posts[-1]);changed["photos"][0]["url"]+="?signature=rotated"
        self.assertEqual(revision(posts[-1]),revision(changed))
        with self.assertRaises(OSError):scan(6,lambda _:b"<html>Login</html>")

