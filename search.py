from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
import os
import re
import unicodedata
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup

MEDIA_CATEGORIES = {"videos", "gif", "images"}


def duckduckgo(query):
    response = requests.get(
        "https://html.duckduckgo.com/html/",
        params={"q": query},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=8,
    )
    response.raise_for_status()
    page = BeautifulSoup(response.text, "html.parser")
    if page.select_one("#challenge-form, .anomaly-modal"):
        raise ValueError("DuckDuckGo 暂时要求人工验证")
    hits = []
    for result in page.select(".result")[:6]:
        link = result.select_one(".result__a[href]")
        if link is None:
            continue
        url = urljoin(response.url, link["href"])
        redirect = dict(parse_qsl(urlsplit(url).query)).get("uddg")
        snippet = result.select_one(".result__snippet")
        hits.append({
            "title": link.get_text(" ", strip=True),
            "href": redirect or url,
            "body": snippet.get_text(" ", strip=True) if snippet else "",
        })
    return hits


def bing(query):
    response = requests.get(
        "https://www.bing.com/search",
        params={"q": query, "format": "rss", "setlang": "zh-Hans" if has_chinese(query) else "en"},
        timeout=8,
    )
    response.raise_for_status()
    feed = ElementTree.fromstring(response.content)
    channel = feed.find("channel")
    if channel is None:
        raise ValueError("Bing 未返回 RSS 搜索结果")
    return [
        {
            "title": item.findtext("title", ""),
            "href": item.findtext("link", ""),
            "body": item.findtext("description", ""),
        }
        for item in channel.findall("item")[:6]
    ]


def google_news(query):
    locale = {"hl": "zh-CN", "gl": "TW", "ceid": "TW:zh-Hans"} if has_chinese(query) else {}
    response = requests.get(
        "https://news.google.com/rss/search", params={"q": query, **locale}, timeout=8
    )
    response.raise_for_status()
    feed = ElementTree.fromstring(response.content)
    return [
        {
            "title": item.findtext("title", ""),
            "href": item.findtext("link", ""),
            "body": " · ".join(filter(None, (item.findtext("source"), item.findtext("pubDate")))),
        }
        for item in feed.findall("./channel/item")[:20]
    ]


def bing_origin(query):
    return "https://cn.bing.com" if has_chinese(query) else "https://www.bing.com"


def bing_web_page(query):
    response = requests.get(f"{bing_origin(query)}/search", params={"q": query}, timeout=8)
    response.raise_for_status()
    page = BeautifulSoup(response.content, "html.parser")
    hits = []
    for item in page.select("li.b_algo")[:20]:
        link = item.select_one("h2 a[href]")
        if link is None:
            continue
        snippet = item.select_one(".b_caption p, p")
        hits.append({
            "title": link.get_text(" ", strip=True),
            "href": urljoin(response.url, link["href"]),
            "body": snippet.get_text(" ", strip=True) if snippet else "",
        })
    return hits


def bing_media(query, *, category):
    index = "videos" if category == "videos" else "images"
    params = {"q": f"{query} GIF" if category == "gif" else query}
    if category == "gif":
        params.update(qft="+filterui:photo-animatedgif", first=1)
    response = requests.get(f"{bing_origin(query)}/{index}/search", params=params, timeout=8)
    response.raise_for_status()
    page = BeautifulSoup(response.content, "html.parser")
    if index == "videos":
        return [
            {
                "href": urljoin(response.url, link["href"]),
                "title": re.split(r"\s*(?:来源|source)\s*[:：]", link.get("aria-label", ""), maxsplit=1, flags=re.I)[0],
                "video_result": True,
            }
            for link in page.select("a.mc_vtvc_link[href]")[:20]
        ]
    hits = []
    for link in page.select("a.iusc[m]")[:30]:
        try:
            metadata = json.loads(link["m"])
        except json.JSONDecodeError:
            continue
        media_url = metadata.get("murl")
        if not media_url or not metadata.get("purl"):
            continue
        # The alt text is often the search phrase repeated on every tile.
        # Use the result's own title to determine whether it actually matches.
        image = link.find("img")
        hits.append({
            "title": metadata.get("t") or (image.get("title", "") if image else ""),
            "href": metadata["purl"],
            "media_url": media_url,
        })
    return hits


def has_chinese(query):
    return bool(re.search(r"[\u3400-\u9fff]", query))


def tavily(query):
    response = requests.post(
        "https://api.tavily.com/search",
        headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"},
        json={"query": query, "max_results": 6},
        timeout=10,
    )
    response.raise_for_status()
    return [
        {"title": hit["title"], "href": hit["url"], "body": hit.get("content", "")}
        for hit in response.json()["results"]
    ]


def serpapi(query, *, category):
    engine, result_key = {
        "videos": ("google_videos", "video_results"),
        "gif": ("google_images", "images_results"),
        "images": ("google_images", "images_results"),
        "news": ("google_news", "news_results"),
        "web": ("google", "organic_results"),
    }[category]
    if category == "gif":
        query += " GIF"
    params = {"engine": engine, "q": query, "api_key": os.environ["SERPAPI_API_KEY"]}
    if has_chinese(query):
        params["hl"] = "zh-cn"
    try:
        response = requests.get("https://serpapi.com/search.json", params=params, timeout=15)
        response.raise_for_status()
    except requests.HTTPError as error:
        raise ValueError(f"SerpApi 返回 HTTP {error.response.status_code}") from None
    payload = response.json()
    if payload.get("error"):
        raise ValueError("SerpApi 查询未成功，请检查账户和请求额度")
    hits = []
    items = payload.get(result_key) or []
    for item in items:
        articles = item.get("stories") or [item]
        for article in articles:
            if not article.get("link"):
                continue
            hit = {"title": article.get("title") or "", "href": article["link"], "body": article.get("snippet") or ""}
            if category in {"gif", "images"}:
                hit["media_url"] = article.get("original")
            elif category == "videos":
                hit["video_result"] = True
            hits.append(hit)
    return hits[:10]


def brave(query, *, category):
    params = {"q": query, "count": 10}
    if has_chinese(query):
        params["search_lang"] = "zh-hans"
    response = requests.get(
        f"https://api.search.brave.com/res/v1/{category}/search",
        headers={"X-Subscription-Token": os.environ["BRAVE_SEARCH_API_KEY"]},
        params=params,
        timeout=10,
    )
    response.raise_for_status()
    payload = response.json()
    results = payload.get("web", {}).get("results", []) if category == "web" else payload.get("results", [])
    hits = []
    for item in results:
        if not item.get("url"):
            continue
        body = BeautifulSoup(item.get("description") or "", "html.parser").get_text(" ", strip=True)
        hit = {"title": item.get("title") or "", "href": item["url"], "body": body}
        if category == "images":
            hit["media_url"] = (item.get("properties") or {}).get("url")
        elif category == "videos":
            hit["video_result"] = True
        hits.append(hit)
    return hits


def search_category(question):
    for category, pattern in (
        ("gif", r"gif|动图"),
        ("images", r"图片|图集|原图|照片|表情包"),
        ("videos", r"视频|短片|巡演|演唱会|B站|YouTube|抖音|(?<![a-z0-9])cos(?:play)?(?![a-z0-9])"),
        ("news", r"纠纷|起诉|判决|开庭|最新进展|新闻"),
    ):
        if re.search(pattern, question, re.IGNORECASE):
            return category
    return "web"


def media_keywords(query, category):
    filler = {
        "videos": r"视频链接|视频|短片|链接|地址|在哪看",
        "gif": r"gif|动图|图片链接|图片|表情包|链接|地址",
        "images": r"图片链接|图片|原图|链接|地址",
    }
    pattern = filler.get(category)
    if pattern is None:
        return query
    clean = re.sub(pattern, " ", query, flags=re.IGNORECASE)
    clean = re.sub(r"([\u3400-\u9fff])([A-Za-z0-9])", r"\1 \2", clean)
    clean = re.sub(r"([A-Za-z0-9])([\u3400-\u9fff])", r"\1 \2", clean)
    return " ".join(clean.split()) or query


def platform_links(query, category):
    keyword = quote(media_keywords(query, category), safe="")
    if category == "videos":
        return [
            ("B站", f"https://search.bilibili.com/video?keyword={keyword}"),
            ("抖音", f"https://www.douyin.com/search/{keyword}?type=video"),
        ]
    if category in {"gif", "images"}:
        image_keyword = keyword + ("%20GIF" if category == "gif" else "")
        image_filter = "&qft=%2Bfilterui%3Aphoto-animatedgif" if category == "gif" else ""
        return [
            ("Bing 图片", f"{bing_origin(query)}/images/search?q={image_keyword}{image_filter}"),
            ("百度图片", f"https://image.baidu.com/search/index?tn=baiduimage&word={image_keyword}"),
        ]
    return []


def giphy(query):
    response = requests.get(
        "https://api.giphy.com/v1/gifs/search",
        params={"api_key": os.environ["GIPHY_API_KEY"], "q": query, "limit": 6},
        timeout=8,
    )
    response.raise_for_status()
    return [
        {
            "title": hit["title"],
            "href": hit["url"],
            "media_url": hit["images"]["original"]["url"],
        }
        for hit in response.json()["data"]
        if hit.get("url") and (hit.get("images", {}).get("original") or {}).get("url")
    ]


def platform_search(query, *, domains):
    sites = " OR ".join(f"site:{domain}" for domain in domains)
    allowed = tuple(domain.lower() for domain in domains)
    results = (tavily if os.getenv("TAVILY_API_KEY") else bing)(f"{query} ({sites})")
    return [
        hit for hit in results
        if any(
            (host := urlsplit(hit["href"]).hostname or "").lower() == domain
            or host.lower().endswith("." + domain)
            for domain in allowed
        )
    ]


def bilibili(query):
    response = requests.get(
        "https://api.bilibili.com/x/web-interface/search/type",
        params={"keyword": query, "search_type": "video"},
        timeout=8,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != 0:
        raise ValueError(f"B站搜索未返回结果（接口状态 {payload.get('code')}）")
    hits = []
    for video in (payload.get("data") or {}).get("result") or []:
        if not re.fullmatch(r"BV[A-Za-z0-9]+", video.get("bvid", "")):
            continue
        hits.append({
            "title": BeautifulSoup(video["title"], "html.parser").get_text(),
            "href": "https://www.bilibili.com/video/" + video["bvid"],
            "body": f"{video.get('author', '')} · {video.get('description', '')}",
        })
    return hits[:6]


def is_dictionary_hit(hit):
    host = urlsplit(hit["href"]).hostname or ""
    title = hit["title"]
    return host.removeprefix("www.") in {"zdic.net", "hanzidb.org", "hanyuguoxue.com", "chagushici.com"} or bool(
        re.match(r"^\s*[\u3400-\u9fff](?:[（(](?:汉语)?(?:汉字|文字|字)|姓(?:_|$))", title)
    )


def extra_search(query, *, engine):
    from ddgs import DDGS
    return DDGS(timeout=7).text(query, backend=engine, max_results=4)


def rank_web(query, hits):
    domain = re.search(r"\bsite:([\w.-]+)", query, re.I)
    if domain:
        site = domain[1].lower()
        hits = [h for h in hits if (urlsplit(h["url"]).hostname or "").removeprefix("www.") == site
                or (urlsplit(h["url"]).hostname or "").endswith("." + site)
                or urlsplit(h["url"]).hostname == site]
    terms = re.findall(r'(?=([一-鿿]{2}))', query.lower())
    words = set(filter(None, terms)) | set(re.findall(r"[a-z0-9]{3,}", query.lower()))
    phrases = re.findall(r'["「“]([^"」”]+)["」”]', query.lower())
    def weight(hit):
        text = (hit["title"] + " " + hit["snippet"]).lower()
        return (sum(p in text for p in phrases), sum(w in text for w in words), hit["score"])
    return sorted(hits, key=weight, reverse=True)


def searxng(query):
    base = os.environ["SEARXNG_URL"].rstrip("/")
    response = requests.get(base + "/search", params={"q": query, "format": "json"},
                            timeout=8, allow_redirects=False)
    response.raise_for_status()
    return [{"href": h["url"], "title": h.get("title") or h["url"],
             "body": h.get("content") or ""} for h in response.json()["results"][:10]]


def baidu(query):
    response = requests.get(
        "https://www.baidu.com/s",
        params={"wd": query},
        headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-CN,zh;q=0.9"},
        timeout=8,
    )
    response.raise_for_status()
    page = BeautifulSoup(response.content, "html.parser")
    if "wappass.baidu.com" == urlsplit(response.url).hostname or page.select_one("#verify-wrap"):
        raise ValueError("百度暂时要求人工验证")
    hits = []
    for result in page.select("#content_left .result, #content_left .result-op"):
        link = result.select_one("h3 a[href]")
        if link is None:
            continue
        hits.append({
            "title": link.get_text(" ", strip=True),
            "href": urljoin(response.url, link["href"]),
            "body": result.get_text(" ", strip=True)[:500],
        })
    return hits[:6]


def wikipedia(query):
    language = "zh" if has_chinese(query) else "en"
    response = requests.get(
        f"https://{language}.wikipedia.org/w/rest.php/v1/search/page",
        params={"q": query, "limit": 6},
        headers={"User-Agent": "TerminalWebAgent/1.0 (interactive student project)"},
        timeout=8,
    )
    response.raise_for_status()

    return [
        {
            "title": page["title"],
            "href": f"https://{language}.wikipedia.org/wiki/" + quote(page["key"]),
            "body": BeautifulSoup(page.get("excerpt") or "", "html.parser").get_text(),
        }
        for page in response.json()["pages"]
    ]


def is_web_link(value):
    if not isinstance(value, str):
        return False
    try:
        target = urlsplit(value)
    except ValueError:
        return False
    return target.scheme in {"https", "http"} and bool(target.hostname) and target.username is None


def is_gif(url):
    return is_web_link(url) and urlsplit(url).path.lower().endswith(".gif")


def is_video_hit(hit):
    if not is_web_link(hit["href"]):
        return False
    link = urlsplit(hit["href"])
    host = link.hostname.removeprefix("www.")
    path = link.path.rstrip("/")
    if host in {"bilibili.com", "douyin.com", "tiktok.com"}:
        return bool(re.search(r"/(?:video|shipin)/[A-Za-z0-9]+$", path))
    if host in {"youtube.com", "m.youtube.com"}:
        return (path == "/watch" and bool(dict(parse_qsl(link.query)).get("v"))) or path.startswith("/shorts/")
    if host == "youtu.be":
        return bool(path)
    if host == "iqiyi.com":
        return path.startswith("/v_") and path.endswith(".html")
    return bool(hit.get("video_result"))


def canonical_video(url):
    link = urlsplit(url)
    if link.hostname in {"bilibili.com", "www.bilibili.com", "m.bilibili.com"}:
        video = re.fullmatch(r"/(?:[a-zA-Z-]+/)?video/(BV[A-Za-z0-9]+|av[0-9]+)/?", link.path)
        if video:
            return "https://www.bilibili.com/video/" + video[1] + "/"
    return url


def merge(results):
    merged = {}
    for backend, hits in results.items():
        seen = set()
        for rank, hit in enumerate(hits, 1):
            if not is_web_link(hit["href"]):
                continue
            href = canonical_video(hit["href"])
            url = urlsplit(href)
            query = sorted(
                (key, value)
                for key, value in parse_qsl(url.query, keep_blank_values=True)
                if not key.lower().startswith("utm_")
            )
            key = (url.netloc.lower(), url.path.rstrip("/"), urlencode(query))
            if key in seen:
                continue
            seen.add(key)
            entry = merged.setdefault(
                key,
                {
                    "title": hit["title"],
                    "url": href,
                    "snippet": hit.get("body", "")[:500],
                    "backends": [],
                    "score": 0,
                },
            )
            entry["backends"].append(backend)
            entry["score"] += 1 / (60 + rank)
            if "media_url" not in entry and is_web_link(hit.get("media_url")):
                entry["media_url"] = hit["media_url"]
    return sorted(merged.values(), key=lambda hit: hit["score"], reverse=True)


def match_text(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def varied_matches(hits, limit=3):
    selected = []
    seen = set()
    hits = sorted(hits, key=lambda hit: len(hit["matched_terms"]), reverse=True)
    for hit in hits:
        terms = tuple(hit["matched_terms"])
        if terms not in seen:
            selected.append(hit)
            seen.add(terms)
    return (selected + [hit for hit in hits if hit not in selected])[:limit]


def format_media(result, query, category):
    matched = result["results"]
    candidates = matched or result["partial_matches"]
    if candidates:
        lines = ["找到以下候选，请按标题和来源核对作品：" if matched else "找到相关候选，部分关键词仍需核对："]
        for hit in candidates[:3]:
            title = re.sub(r"[\x00-\x1f\x7f]", " ", hit["title"]).strip()[:90] or hit["url"]
            lines.append(f"- {title} · {'、'.join(hit['backends'])}")
            if not matched and hit.get("matched_terms"):
                details = f"  对上 {'、'.join(hit['matched_terms'])}"
                if hit["missing_terms"]:
                    details += f" · 待核对 {'、'.join(hit['missing_terms'])}"
                lines.append(details)
            label = "视频页" if category == "videos" and not hit.get("source_page") else "来源页"
            lines.append(f"  {label} {hit['url']}")
            if hit.get("media_url"):
                label = "GIF 地址" if category == "gif" else "图片地址"
                lines.append(f"  {label}（搜索索引） {hit['media_url']}")
        return "\n".join(lines)
    return "可以从这些搜索页查看候选：\n" + "\n".join(
        f"- {name} {url}" for name, url in platform_links(query, category)
    )


def search(query, required_terms=(), *, category=None, term_aliases=None, original_query=None, trace=print):
    category = category or search_category(query)
    original_query = original_query or query
    query = media_keywords(query, category)
    trace(f"  分区 {category} · 关键词 {query}")
    if category == "videos":
        backends = {
            "Bilibili": bilibili,
            "Bing 视频": partial(bing_media, category=category),
            "Bing 网页": lambda _: bing_web_page(original_query),
            "视频平台索引": partial(platform_search, domains=("bilibili.com", "douyin.com", "youtube.com")),
            "网页线索": wikipedia,
        }
        if len(required_terms) >= 2:
            keywords = " ".join(f'"{term}"' for term in required_terms[:2])
            if keywords != original_query:
                backends["Bing 关键词"] = lambda _: bing_web_page(keywords)
    elif category == "gif":
        backends = {
            "Bing 动图": partial(bing_media, category=category),
            "GIF 站点索引": partial(platform_search, domains=("giphy.com", "tenor.com", "soogif.com")),
        }
        if os.getenv("GIPHY_API_KEY"):
            backends["GIPHY"] = giphy
    elif category == "images":
        backends = {
            "Bing 图片": partial(bing_media, category=category),
            "图片站点索引": partial(platform_search, domains=("pinterest.com", "huaban.com", "soogif.com")),
        }
    elif category == "news":
        backends = {"Google 新闻 RSS": google_news, "Bing": bing}
        if has_chinese(query):
            backends["Baidu"] = baidu
    else:
        backends = {"DuckDuckGo": duckduckgo, "Bing": bing, "Wikipedia": wikipedia}
        if has_chinese(query):
            backends["Baidu"] = baidu
    if category == "web" and os.getenv("ENABLE_DDGS", "1") == "1":
        for engine in ("google", "yandex"):
            backends["DDGS-" + engine] = partial(extra_search, engine=engine)
    if category == "web" and os.getenv("SEARXNG_URL"):
        backends["SearXNG"] = searxng
    if category in {"web", "news"} and os.getenv("TAVILY_API_KEY"):
        backends["Tavily"] = tavily
    if os.getenv("BRAVE_SEARCH_API_KEY"):
        index = "images" if category == "gif" else category
        backends[f"Brave {index}"] = partial(brave, category=index)
    if os.getenv("SERPAPI_API_KEY"):
        backends["SerpApi"] = partial(serpapi, category=category)
    results = {}
    statuses = {}
    with ThreadPoolExecutor(max_workers=len(backends)) as pool:
        pending = {name: pool.submit(backend, query) for name, backend in backends.items()}
        for name, future in pending.items():
            try:
                results[name] = future.result()
                statuses[name] = {"returned": len(results[name])}
                trace(f"  {name} 返回 {len(results[name])} 条")
            except ValueError as error:
                statuses[name] = {"error": str(error)}
                trace(f"  {name} 搜索失败（{error}）")
            except requests.HTTPError as error:
                statuses[name] = {"error": f"HTTP {error.response.status_code}"}
                trace(f"  {name} 搜索失败（HTTP {error.response.status_code}）")
            except ElementTree.ParseError:
                statuses[name] = {"error": "返回内容不是有效 RSS"}
                trace(f"  {name} 搜索失败（返回内容不是有效 RSS）")
            except Exception as error:
                statuses[name] = {"error": type(error).__name__}
                trace(f"  {name} 搜索失败（{type(error).__name__}）")
    if has_chinese(query) and not re.search(r"怎么读|怎么写|字义|拼音|读音|笔画|偏旁|部首", query):
        for name, hits in results.items():
            results[name] = [hit for hit in hits if not is_dictionary_hit(hit)]
    clues = merge({"网页线索": results.pop("网页线索", [])}) if category == "videos" else []
    related_pages = {}
    if category in {"gif", "videos"}:
        for name, hits in results.items():
            if category == "gif":
                results[name] = [hit for hit in hits if is_gif(hit.get("media_url") or hit["href"])]
                for hit in results[name]:
                    if not hit.get("media_url"):
                        hit["media_url"] = hit["href"]
            else:
                results[name] = [hit for hit in hits if is_video_hit(hit)]
                if name in {"Bing 网页", "Bing 关键词"}:
                    related_pages[name] = [hit for hit in hits if not is_video_hit(hit)]
    merged = merge(results)
    if category == "web":
        merged = rank_web(query, merged)
    terms = [term.strip() for term in required_terms if term.strip()]
    aliases = term_aliases or {}
    term_groups = [[match_text(name) for name in (term, *aliases.get(term, []))] for term in terms]
    candidates = []
    if terms:
        matches = []
        for hit in merge(related_pages):
            hit["source_page"] = True
            merged.append(hit)
        for hit in merged:
            source_page = hit.get("source_page")
            text = match_text(hit["title"] if source_page else hit["title"] + " " + hit["snippet"])
            matched = [term for term, group in zip(terms, term_groups) if any(name in text for name in group)]
            if len(matched) == len(terms) and not source_page:
                matches.append(hit)
            elif len(matched) >= (2 if source_page else 1):
                hit["matched_terms"] = matched
                hit["missing_terms"] = [term for term in terms if term not in matched]
                candidates.append(hit)
        merged = matches
    trace(f"  去重及相关性筛选后 {len(merged)} 条")
    for hit in merged[:3]:
        trace(f"  - {hit['title']} [{', '.join(hit['backends'])}]")
    return {
        "category": category,
        "results": merged[:8],
        "partial_matches": varied_matches(candidates) if not merged else [],
        "discovery_clues": clues[:3] if not merged else [],
        "backends": statuses,
    }


if __name__ == "__main__":
    import argparse

    from dotenv import load_dotenv
    from knowledge import lookup

    parser = argparse.ArgumentParser(description="直接测试搜索后端，不调用聊天模型")
    parser.add_argument("question")
    args = parser.parse_args()
    load_dotenv()
    providers = ("SERPAPI_API_KEY", "BRAVE_SEARCH_API_KEY", "TAVILY_API_KEY", "GIPHY_API_KEY")
    print("已配置的额外搜索接口：", ", ".join(key for key in providers if os.getenv(key)) or "无")
    entry = lookup(args.question) or {}
    query = entry.get("query", args.question)
    result = search(
        query, entry.get("required_terms", entry.get("anchors", ())),
        category=entry.get("category"), term_aliases=entry.get("term_aliases"),
        original_query=args.question,
    )
    if result["category"] in MEDIA_CATEGORIES:
        print(format_media(result, query, result["category"]))
    elif not result["results"]:
        for name, url in platform_links(query, result["category"]):
            print(f"站内搜索 · {name} {url}")

