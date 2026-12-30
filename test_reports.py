import unittest
from unittest.mock import patch
import json
from reports import parse_text, SOURCES, regional
from sync import DATA, check, update

SAMPLE = """
中国流感流行情况概要（截至 2026 年 11 月 22 日）
2026 年第 47 周，南方省份哨点医院报告的 ILI%为 4.9%。
2026 年第 47 周，北方省份哨点医院报告的 ILI%为 5.2%。
南方省份检测到 2365 份流感病毒阳性标本，北方省份检测到 2398 份流感病毒阳性标本。
表 1 流感样病例监测实验室检测结果
第47周 南方省份 北方省份 合计
检测数 11114 10230 21344
阳性数(%) 2365(21.3%) 2398(23.4%) 4763(22.3%)
A型
"""


class WeeklyReports(unittest.TestCase):
    def test_region_counts_and_rounding(self):
        row = parse_text(SAMPLE, 2026, 47, SOURCES[0])
        self.assertEqual([row[d]["tests"] for d in ("south", "north")], [11114, 10230])
        self.assertEqual([row[d]["index"] for d in ("south", "north")], [104.4, 121.7])
        self.assertEqual(regional(4.5, 16.3)["index"], 73.4)
        self.assertEqual(regional(3, 0, 220, 0)["index"], 0)

    def test_stop_on_conflict(self):
        for invalid in (SAMPLE.replace("21344", "21345"), SAMPLE.replace("11 月 22", "11 月 15"),
                        SAMPLE.replace("21.3%", "50.5%"), SAMPLE.replace("11114 10230", "1111410230"),
                        SAMPLE.replace("2365 份", "2398 份"), SAMPLE.replace("第47周", "第46周"),
                        SAMPLE + "北方省份哨点医院报告的ILI%为5.3%"):
            with self.assertRaises(ValueError):
                parse_text(invalid, 2026, 47, SOURCES[0])

    def test_retry_and_no_overwrite(self):
        rows = [r for r in json.loads(DATA.read_text()) if r["end"] <= "2026-11-15"]
        current = parse_text(SAMPLE, 2026, 47, SOURCES[0])
        with patch("sync.catalog", return_value={(2026, 47): SOURCES[0]}):
            with patch("sync.report", side_effect=OSError("timeout")):
                with self.assertRaises(RuntimeError):
                    update(rows)
            self.assertEqual(rows[-1]["week"], 46)
            with patch("sync.report", return_value=current) as fetch:
                new = update(rows)
                self.assertEqual(update(new), new)
                self.assertEqual(fetch.call_count, 1)
                check(new)

    def test_html_to_report(self):
        import sync
        listing = b'<a href="./202611/t.htm">2026 &#31532;47&#21608;</a>'
        detail = b'<a href="attachment.pdf">PDF</a>'
        with patch("sync.fetch", side_effect=[listing, detail, b"bytes"]), patch("sync.parse_pdf") as parse:
            url = sync.catalog(SOURCES[0])[(2026, 47)]
            sync.report(url, 2026, 47)
            parse.assert_called_once_with(b"bytes", 2026, 47, SOURCES[0] + "202611/t.htm")

    def test_stale_mirror_and_newest_recheck(self):
        current = parse_text(SAMPLE, 2026, 47, SOURCES[0])
        with patch("sync.catalog", return_value={(2026, 46): SOURCES[0]}):
            with self.assertRaisesRegex(RuntimeError, "目录落后"):
                update([current])
        with patch("sync.catalog", return_value={(2026, 47): SOURCES[1]}):
            with patch("sync.report", return_value=dict(current, url=SOURCES[1])) as fetch:
                self.assertEqual(update([current], verify_latest=True), [current])
                fetch.assert_called_once()
            revised = parse_text(SAMPLE.replace("4.9%", "5.0%"), 2026, 47, SOURCES[1])
            with patch("sync.report", return_value=revised):
                with self.assertRaises(RuntimeError):
                    update([current], verify_latest=True)

    def test_fallback(self):
        current = parse_text(SAMPLE, 2026, 47, SOURCES[0])
        with patch("sync.catalog", side_effect=[OSError("timeout"), {(2026, 47): SOURCES[1]}, {}]):
            with patch("sync.report", return_value=current):
                self.assertEqual(update([current], verify_latest=True), [current])

    def test_publisher(self):
        import publish
        import base64
        rows = json.loads(DATA.read_text())
        with patch("publish.github", return_value={"commit": {"sha": "test"}}) as api:
            publish.publish("gh-pages", rows, rows, "original")
            api.assert_not_called()
            with self.assertRaises(ValueError):
                publish.publish("gh-pages", rows[:-1], rows, "original")
            api.assert_not_called()
            publish.publish("gh-pages", rows, rows[:-1], "original")
            path, body = api.call_args.args
            self.assertEqual(path, "contents/weeks.json")
            self.assertEqual(body["branch"], "gh-pages")
            self.assertEqual(body["sha"], "original")
            self.assertEqual(json.loads(base64.b64decode(body["content"])), rows)

    def test_cloud_switch(self):
        import publish
        with patch("publish.github", return_value={"build_type": "workflow"}) as api:
            publish.main()
            api.assert_called_once_with("pages")
