"""Resolve Dove towers using the public directory and follow the public log."""
import csv
import io
import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE = "https://dove.cccbr.org.uk/"


def records(question):
    if not re.search(r"dove['’]s\s+guide|dove\.cccbr", question, re.I):
        return []
    directory = requests.get(BASE + "towers.csv", timeout=30)
    directory.raise_for_status()
    words = set(re.findall("[a-z]{3,}", question.lower()))
    def score(row):
        names = " ".join(row[k] or "" for k in ("Place", "Place2", "Dedicn", "County"))
        return len(words.intersection(re.findall("[a-z]{3,}", names.lower())))
    rows = csv.DictReader(io.StringIO(directory.content.decode("utf-8-sig")))
    tower = max(rows, key=score, default=None)
    if not tower or not score(tower) or not tower["TowerID"].isdigit():
        return []
    urls = [BASE + "tower/" + tower["TowerID"]]
    result = []
    for url in urls:
        response = requests.get(url, timeout=18)
        response.raise_for_status()
        page = BeautifulSoup(response.content, "html.parser")
        for link in page.select("a[href]"):
            target = urljoin(url, link["href"])
            if target.startswith(BASE + "updates.php?tower=") and len(urls) == 1:
                urls.append(target)
        lines = []
        for tr in page.select("tr"):
            if tr.find("tr"):
                continue
            line = " | ".join(c.get_text(" ", strip=True) for c in tr.find_all(["td","th"], recursive=False))
            if tr.find("th") or len(lines) < 40 or any(y in line for y in re.findall(r"[12]\d{3}", question)):
                lines.append(line)
        result.append(dict(url=url, title=page.title.get_text(strip=True), snippet="", 正文="\n".join(lines)[:14000]))
    return result
