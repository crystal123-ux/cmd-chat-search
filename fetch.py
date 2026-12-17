import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup


def validate_url(url):
    target = urlsplit(url)
    if (
        target.scheme not in {"http", "https"}
        or not target.hostname
        or target.username is not None
        or target.port not in {None, 80, 443}
    ):
        raise ValueError("请输入公开网页的 HTTP 或 HTTPS 地址")
    addresses = socket.getaddrinfo(target.hostname, None, type=socket.SOCK_STREAM)
    if not addresses or any(
        not ipaddress.ip_address(address[4][0]).is_global for address in addresses
    ):
        raise ValueError("网页地址须指向公网")


def fetch(url, *, limit=12000, links=False):
    with requests.Session() as session:
        session.trust_env = False
        for _ in range(5):
            validate_url(url)
            with session.get(url, allow_redirects=False, stream=True, timeout=(5, 8)) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers["Location"])
                    continue
                response.raise_for_status()
                content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
                if content_type not in {"text/html", "application/xhtml+xml", "text/plain"}:
                    raise ValueError("当前支持 HTML 和纯文本页面")
                data = bytearray()
                for chunk in response.iter_content(16384):
                    data.extend(chunk)
                    if len(data) >= 1_000_000:
                        break
                encoding = response.encoding if "charset=" in response.headers.get(
                    "Content-Type", ""
                ).lower() else None
                if content_type == "text/plain":
                    title = ""
                    content = data.decode(encoding or "utf-8", errors="replace")
                else:
                    page = BeautifulSoup(bytes(data), "html.parser", from_encoding=encoding)
                    title = page.title.get_text(" ", strip=True) if page.title else ""
                    for node in page.select("script, style, nav, footer, header, aside, noscript"):
                        node.decompose()
                    main = page.select_one("main, article") or page.body or page
                    if links:
                        anchors = [(a["href"], a.get_text(" ", strip=True)[:250])
                                   for a in page.select("a[href]")[:500]]
                        for row in main.select("tr"):
                            if not row.find("tr"):
                                row.replace_with("\n" + " | ".join(
                                    cell.get_text(" ", strip=True) for cell in
                                    row.find_all(["td", "th"], recursive=False)) + "\n")
                    content = main.get_text(" ", strip=True)
                if not content.strip():
                    raise ValueError("网页没有可提取的正文")
                result = {"url": url, "title": title, "text": content[:limit]}
                if links and content_type != "text/plain":
                    result["links"] = anchors
                return result
    raise ValueError("网页重定向次数过多")
