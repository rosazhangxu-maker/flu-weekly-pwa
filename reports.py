"""Extract and cross-check the two regions of each Chinese weekly report."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re
import unicodedata
from urllib.parse import urlsplit

SOURCES = (
    "https://ivdc.chinacdc.cn/cnic/zyzx/lgzb/",
    "https://www.chinacdc.cn/jksj/jksj04_14249/",
    "https://www.cpma.org.cn/zhyfyxh/jksj06/new_list.shtml",
)
HOSTS = {urlsplit(url).hostname for url in SOURCES} | {"www.cpma.org.cn", "cpma.org.cn"}


def check_url(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in HOSTS:
        raise ValueError("非周报来源地址")
    return url


def regional(ili, rate, tests=None, positives=None):
    ili, rate = Decimal(str(ili)), Decimal(str(rate))
    if not (0 <= ili <= 100 and 0 <= rate <= 100):
        raise ValueError("比例越界")
    index = (ili * rate).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    values = dict(ili=float(ili), rate=float(rate), index=float(index))
    if tests is not None:
        if not 0 <= positives <= tests or not tests:
            raise ValueError("标本计数异常")
        # Some reports round first to hundredths and then to tenths.
        exact = Decimal(positives * 100) / tests
        if abs(exact - rate) > Decimal("0.055"):
            raise ValueError(f"阳性率 {rate}% 与计数 {positives}/{tests} 不符")
        values.update(tests=tests, positives=positives)
    return values


def record(year, week, url, south, north, proof):
    end = date.fromisocalendar(year, week, 7)
    return dict(year=year, week=week, end=end.isoformat(), url=check_url(url),
                south=south, north=north, proof=proof)


def parse_text(text, year, week, url):
    text = unicodedata.normalize("NFKC", text)
    flat = re.sub(r"\s+", "", text)
    end = date.fromisocalendar(year, week, 7)
    if not re.search(fr"截至{end.year}年0?{end.month}月0?{end.day}日", flat):
        raise ValueError("报告截至日与周次不符")
    if not re.search(fr"{year}年第0?{week}周", flat):
        raise ValueError("报告年份或周次不匹配")
    table = re.search(r"表1流感样病例监测实验室检测结果第0?(\d+)周南方省份北方省份合计检测数", flat)
    if not table or int(table[1]) != week:
        raise ValueError("表 1 周次或南北顺序异常")
    # Preserve whitespace between the three numerical cells.
    counts = re.search(r"检测数\s*(\d+)\s+(\d+)\s+(\d+)\s*阳性数", text)
    if not counts:
        raise ValueError("无法区分检测数三列")
    tests = list(map(int, counts.groups()))
    positive_row = flat[table.end():].split("A型", 1)[0]
    pairs = re.findall(r"(\d+)\((\d+(?:\.\d+)?)%\)", positive_row)
    if len(pairs) != 3:
        raise ValueError("阳性数行格式异常")
    positives = [int(pair[0]) for pair in pairs]
    if tests[0] + tests[1] != tests[2] or positives[0] + positives[1] != positives[2]:
        raise ValueError("南北检测数或阳性数与合计不符")
    regional(0, pairs[2][1], tests[2], positives[2])
    regions = []
    for i, name in enumerate(("南方", "北方")):
        values = {Decimal(v) for v in re.findall(
            name + r"省份哨点医院报告的ILI%为(\d+(?:\.\d+)?)%", flat)}
        if len(values) != 1:
            raise ValueError(f"{name} ILI 缺失或有冲突 {values}")
        reported = re.findall(name + r"省份检测到(\d+)(?:\([\d.]+%\))?份流感病毒阳性[标样]本",
                              flat[:table.start()])
        if not reported or any(int(n) != positives[i] for n in reported):
            raise ValueError(f"{name}摘要与表 1 阳性数不符")
        regions.append(regional(values.pop(), pairs[i][1], tests[i], positives[i]))
    return record(year, week, url, *regions, "pdf")


def parse_pdf(data, year, week, url):
    import pypdfium2 as pdfium
    if not data.startswith(b"%PDF-"):
        raise ValueError("附件不是 PDF 文件")
    with pdfium.PdfDocument(data) as doc:
        pages = []
        for i in range(min(6, len(doc))):
            page = doc[i]
            pages.append(page.get_textpage().get_text_bounded())
            page.close()
    return parse_text("\n".join(pages), year, week, url)
