"""Fetch astronomy headlines for the static Pages site."""
import json
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

ASTROARTS = "https://www.astroarts.co.jp/article/hl/c/phenomena"
NAOJ = "https://www.nao.ac.jp/news/science/"
SKY = "https://skyandtelescope.com/astronomy-news/observing-news/rss"
OUTPUT = Path(__file__).resolve().parents[1] / "astronomy-news.json"


def get(url, encoding="utf-8-sig"):
    request = Request(url, headers={"User-Agent": "MiyakoPhotoGuide/1.0 (astronomy news reader)"})
    with urlopen(request, timeout=18) as response:
        return response.read(2_000_000).decode(encoding)


def plain(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", "", html)).split())


def entry(title, date, url, source, note=""):
    if not title or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        return None
    return dict(title=title, date=date, url=url, source=source, note=note)


def astroarts(html):
    headings = re.split(r"<h3\b[^>]*>(.*?)</h3>", html, flags=re.I | re.S)
    for heading, following in zip(headings[1::2], headings[2::2]):
        anchor = re.search(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', heading, re.I | re.S)
        date = re.search(r"(20\d\d)/([01]\d)/([0-3]\d)", plain(following))
        if anchor and date and re.search(r"/article/hl/a/\d+", anchor[1]):
            yield entry(plain(anchor[2]), "-".join(date.groups()),
                        urljoin(ASTROARTS, unescape(anchor[1])), "アストロアーツ")


def naoj(html):
    articles = re.finditer(r'<a\b[^>]*href=["\']([^"\']*/news/science/(20\d\d)/(20\d{6})[^"\']*\.html)["\'][^>]*>(.*?)</a>',
                           html, re.I | re.S)
    for article in articles:
        title = plain(article[4])
        date = datetime.strptime(article[3], "%Y%m%d").date().isoformat()
        title = re.sub(r"^研究成果\s*\d{4}年\d{1,2}月\d{1,2}日\s*", "", title)
        if len(title) > 8:
            yield entry(title, date, urljoin(NAOJ, article[1]), "国立天文台")


# Short Japanese topic descriptions derived from explicit subjects in the headline.
SKY_TOPICS = [
    (r"jupiter.s moons.*(?:eclipse|occult)", "木星の衛星どうしが隠し合う現象",
     "ガリレオ衛星どうしの食や掩蔽がテーマです。観測時刻は地点ごとに確認してください。"),
    (r"\b(geminid|perseid|leonid|quadrantid|orionid|lyrid|ursid)s?\b", "流星群の観測",
     "見頃を調べるときは、記事に記載された時刻のタイムゾーンと宮古島の月明かりを確認してください。"),
    (r"\blunar eclipse\b", "月食の観測",
     "宮古島で見える時間帯は、日本時間の月食時刻と月の出入りを照らし合わせて確認してください。"),
    (r"\bsolar eclipse\b", "日食の観測",
     "観測できる範囲は地域によって異なります。宮古島が対象に含まれるかを別途確認してください。"),
    (r"\bcomet\b", "彗星の観測",
     "宮古島から撮影する場合は、対象の彗星の方角・高度・明るさを観測日ごとに確認してください。"),
]


def overseas(xml):
    for item in ElementTree.fromstring(xml).findall("./channel/item"):
        title = plain(item.findtext("title", ""))
        url = item.findtext("link", "").strip()
        try:
            date = parsedate_to_datetime(item.findtext("pubDate", "")).date().isoformat()
        except (TypeError, ValueError):
            continue
        for pattern, topic, note in SKY_TOPICS:
            if re.search(pattern, title, re.I):
                story = entry(topic, date, url, "Sky & Telescope", note)
                if story:
                    story["originalTitle"] = title
                    yield story
                break


def update():
    previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
    feeds = dict(previous["feeds"])
    for name, url, parse, limit in [
        ("astroarts", ASTROARTS, astroarts, 8),
        ("naoj", NAOJ, naoj, 4),
        ("overseas", SKY, overseas, 4),
    ]:
        try:
            articles = {article["url"]: article for article in parse(get(url)) if article}
            if articles:
                feeds[name] = sorted(articles.values(), key=lambda item: item["date"], reverse=True)[:limit]
            else:
                print(f"{name}: no matching articles; keeping previous entries")
        except (OSError, ValueError, ElementTree.ParseError) as error:
            print(f"{name}: {error}; keeping previous entries")
    if feeds != previous["feeds"]:
        OUTPUT.write_text(json.dumps({"feeds": feeds}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    update()

