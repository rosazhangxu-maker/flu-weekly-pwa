"""Fetch public reports. Replace the published snapshot only after validation."""
import argparse
from collections import defaultdict
from datetime import datetime, date
from html import unescape
import json
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from zoneinfo import ZoneInfo

from reports import SOURCES, check_url, parse_pdf, record, regional

DATA = Path(__file__).parent / "web" / "weeks.json"
CHINA = ZoneInfo("Asia/Shanghai")
LINK = re.compile(r"""<a\b[^>]*?\bhref\s*=\s*["']?([^"'\s>]+)[^>]*>(.*?)</a\s*>""", re.I | re.S)
WEEK = re.compile(r"(20\d\d)年?第(\d{1,2})周")


class OfficialRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return super().redirect_request(request, fp, code, msg, headers, check_url(newurl))


def fetch(url):
    request = Request(check_url(url), headers={"User-Agent": "FluWeekly/1.0 (weekly public report reader)"})
    for attempt in range(2):
        try:
            with build_opener(OfficialRedirects).open(request, timeout=22) as response:
                data = response.read(25_000_001)
                if not data or len(data) > 25_000_000:
                    raise ValueError("响应为空或过大")
                return data
        except OSError:
            if attempt:
                raise
            time.sleep(2)


def links(base):
    html = fetch(base).decode("utf-8", errors="replace")
    for href, body in LINK.findall(html):
        url = urljoin(base, unescape(href)).split("#")[0]
        try:
            check_url(url)
        except ValueError:
            continue
        yield url, re.sub(r"\s+|<[^>]*>", "", unescape(body))


def catalog(page):
    result = {}
    for url, title in links(page):
        match = WEEK.search(title)
        if match and urlsplit(url).path.endswith((".html", ".htm", ".shtml")):
            year, week = map(int, match.groups())
            end = date.fromisocalendar(year, week, 7)
            if end <= datetime.now(CHINA).date():
                result[(year, week)] = url
    if not result:
        raise ValueError("目录没有有效期次")
    return result


def report(url, year, week):
    for attachment, title in links(url):
        if not urlsplit(attachment).path.lower().endswith(".pdf"):
            continue
        match = WEEK.search(title)
        if match and tuple(map(int, match.groups())) != (year, week):
            continue
        return parse_pdf(fetch(attachment), year, week, url)
    raise ValueError("未发现周报附件")


def check(rows):
    if not rows or rows[-1]["proof"] == "archive":
        raise ValueError("末期需有原文核验记录")
    last = ""
    for row in rows:
        regions = []
        for name in ("south", "north"):
            values = row[name]
            if row["proof"] in ("pdf", "reviewed"):
                regions.append(regional(values["ili"], values["rate"], values["tests"], values["positives"]))
            elif row["proof"] == "archive":
                regions.append(regional(values["ili"], values["rate"]))
            else:
                raise ValueError("来源标记异常")
        expected = record(row["year"], row["week"], row["url"], *regions, row["proof"])
        if row != expected or row["end"] <= last:
            raise ValueError(f"记录顺序、数值或日期异常 {row['end']}")
        last = row["end"]


def save(rows, path=DATA):
    check(rows)
    text = "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def update(rows, backfill=False, verify_latest=False):
    check(rows)
    known = {(r["year"], r["week"]): r for r in rows}
    pages = list(SOURCES)
    if backfill:
        pages.extend(urljoin(SOURCES[0], f"index_{i}.htm") for i in range(1, 12))
        pages.extend(urljoin(SOURCES[1], f"index_{i}.html") for i in range(1, 17))
    available = defaultdict(list)
    for page in pages:
        try:
            items = catalog(page)
            for key, url in items.items():
                if url not in available[key]:
                    available[key].append(url)
            print(f"{page} · {len(items)} 期，最新 {max(items)}", flush=True)
        except (OSError, ValueError) as exc:
            print(f"目录暂不可用 {page} · {exc}", flush=True)
    if not available:
        raise RuntimeError("所有目录均不可用，保留已发布版本")
    if max(available) < max(known):
        raise RuntimeError("可用目录落后于已发布周报，无法确认是否有更新")

    # Look at new weeks first. If one report is unavailable, retry it on later runs.
    failed = []
    for key in sorted(available, reverse=True):
        if key < (2023, 14):
            continue
        previous = known.get(key)
        if previous and previous["proof"] == "pdf" and not (verify_latest and key == max(available)):
            continue
        for url in dict.fromkeys(available[key]):
            try:
                candidate = report(url, *key)
                if previous and previous["proof"] in ("reviewed", "pdf"):
                    if any(candidate[d] != previous[d] for d in ("south", "north")):
                        raise ValueError("与已核验原文冲突")
                if not previous or previous["proof"] != "pdf":
                    known[key] = candidate
                print("核验通过", key, url, flush=True)
                break
            except Exception as exc:
                print(f"跳过 {key} {url} · {exc}", flush=True)
        else:
            failed.append(key)
    result = [known[key] for key in sorted(known)]
    check(result)
    if failed:
        print("待复查期次", failed)
    if max(known) < max(available) or max(available) in failed:
        raise RuntimeError("新一期尚未通过核验，保留上一版")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="只验证已生成数据")
    parser.add_argument("--backfill", action="store_true", help="额外读取历史目录")
    parser.add_argument("--verify-latest", action="store_true", help="重新下载并核对最新一期")
    args = parser.parse_args()
    rows = json.loads(DATA.read_text(encoding="utf-8"))
    check(rows)
    if not args.check:
        updated = update(rows, args.backfill, args.verify_latest)
        if updated != rows:
            save(updated)
            rows = updated
    print(f"{len(rows)} 期 · 截至 {rows[-1]['end']} · 南方 {rows[-1]['south']['index']} / 北方 {rows[-1]['north']['index']}")


if __name__ == "__main__":
    main()
