"""Publish text-only rows from the official NAOJ astronomical event tables."""
import json
import re
from datetime import datetime, timezone
from html import escape
from html.parser import HTMLParser
from pathlib import Path

from update_astronomy_news import get

OUTPUT = Path(__file__).resolve().parents[1] / "sky-events.json"
SOURCES = {
    "solar": "https://www.nao.ac.jp/astro/basic/solar-eclipse-list.html",
    "lunar": "https://www.nao.ac.jp/astro/basic/lunar-eclipse-list.html",
    "meteor": "https://www.nao.ac.jp/astro/basic/major-meteor-shower.html",
    "comet": "https://www.nao.ac.jp/new-info/pcom.html",
}


class TableRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
            self.cell = None
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.row is not None and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.rows.append(self.row)
            self.row = self.cell = None


def valid_row(key, cells):
    if len(cells) < 3:
        return False
    first, second, third = cells[:3]
    if key == "comet":
        return (len(cells) >= 11 and re.fullmatch(r"\d+P", first)
                and re.fullmatch(r"\d{4}\s+\d{1,2}\s+\d{1,2}", third) and cells[10])
    if key == "meteor":
        return "流星群" in first and re.search(r"\d{1,2}月\s*\d{1,2}日", third)
    kind = "日食" if key == "solar" else "月食"
    return re.fullmatch(r"\d{4}年\s*\d{1,2}月\s*\d{1,2}日", first) and kind in second and third


def update():
    previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
    pages = dict(previous.get("pages", {}))
    updated = False
    for key, url in SOURCES.items():
        try:
            parser = TableRows()
            parser.feed(get(url, encoding="cp932" if key == "comet" else "utf-8-sig"))
            rows = [row for row in parser.rows if valid_row(key, row)]
            if not rows:
                raise ValueError("no recognizable event rows")
            table = "<table>" + "".join(
                "<tr>" + "".join("<td>" + escape(cell) + "</td>" for cell in row) + "</tr>"
                for row in rows
            ) + "</table>"
            pages[key] = {"table": table, "checkedAt": datetime.now(timezone.utc).isoformat()}
            updated = True
            print(f"{key}: {len(rows)} official rows")
        except (OSError, ValueError) as error:
            print(f"{key}: {error}; keeping the previous data")
    if updated:
        OUTPUT.write_text(json.dumps({"pages": pages}, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    update()
