import argparse
import csv
import os
import re
from urllib.parse import urljoin
import sys
from pathlib import Path
from urllib.parse import urlsplit

import requests
from dotenv import load_dotenv
from fetch import fetch
from dove import records
from search import search

BASE = "https://api.mlczc.sbs/v1"


def api(path, payload=None):
    key = os.getenv("BENCH_API_KEY")
    base = BASE
    if not key:
        key = os.getenv("DEEPSEEK_API_KEY")
        base = os.getenv("MODEL_BASE_URL", "https://api.deepseek.com").rstrip("/")
        if not base.startswith("https://"):
            raise ValueError("MODEL_BASE_URL 需使用 HTTPS")
    if not key:
        raise ValueError("请在 .env 填写 DEEPSEEK_API_KEY")
    response = requests.request(
        "GET" if payload is None else "POST", base + path,
        headers={"Authorization": "Bearer " + key}, json=payload,
        timeout=(8, 70), allow_redirects=False,
    )
    response.raise_for_status()
    return response.json()


def debug(message):
    if os.getenv("BENCH_DEBUG") == "1":
        print(message, file=sys.stderr)


SITES = {"知乎": "zhihu.com", "微博": "weibo.com", "抖音": "douyin.com"}


def lookup(query):
    hits = search(query, category="web", trace=debug)["results"]
    def priority(hit):
        host = urlsplit(hit["url"]).hostname or ""
        target = any((name in query or domain in query) and
                     (host == domain or host.endswith("." + domain))
                     for name, domain in SITES.items())
        return (not target, not host.endswith((".edu.cn", ".gov.cn", ".edu", ".ac.cn")))
    return sorted(hits, key=priority)[:4]


def blog_hits(question):
    base = "https://alignment.anthropic.com/"
    if "anthropic" not in question.lower():
        return []
    try:
        links = fetch(base, links=True).get("links", [])
    except (requests.RequestException, ValueError, OSError):
        return []
    words = set(re.findall(r"[a-z]{5,}|20\d\d", question.lower())) - {"anthropic", "tokens"}
    ranked = []
    for path, title in links:
        url = urljoin(base, path)
        score = sum(3 if w in path.lower() else int(w in title.lower()) for w in words)
        if score and url.startswith(base) and re.search(r"/20\d\d/.", url):
            ranked.append((score, url, title))
    return [dict(url=u, title=t, snippet="") for _, u, t in sorted(ranked, reverse=True)[:2]]


def excerpt(text, question):
    if len(text) <= 3500:
        return text
    phrases = re.findall(r"[a-zA-Z]+(?: +[a-zA-Z]+)+", question.lower())
    words = set(re.findall(r"[a-z]{4,}|[一-鿿]{2,6}", question.lower()))
    def score(chunk):
        chunk = chunk.lower()
        return 8 * sum(p in chunk for p in phrases) + sum(w in chunk for w in words)
    chunks = [text[i:i+1000] for i in range(0, len(text), 850)]
    return text[:450] + "\n…\n" + "\n…\n".join(sorted(chunks, key=score, reverse=True)[:3])


def answer(question):
    from research import Research
    model = os.getenv("BENCH_MODEL") or os.getenv("MODEL_NAME")
    agent = Research(question, api, model, lookup, fetch, excerpt, debug)
    initial = []
    try:
        initial.extend(records(question))
        for hit in blog_hits(question):
            initial.append(agent.run_tool("web_fetch", hit["url"]))
    except (requests.RequestException, ValueError, KeyError, AttributeError, csv.Error, OSError) as exc:
        debug("目录检索失败 " + type(exc).__name__)
    return agent.run(initial)


def main():
    load_dotenv(Path(__file__).with_name(".env"))
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", action="store_true")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("question", nargs="*")
    args = parser.parse_args()
    if args.debug:
        os.environ["BENCH_DEBUG"] = "1"
    if args.models:
        for model in api("/models")["data"]:
            print(model["id"])
        return
    if not (os.getenv("BENCH_MODEL") or os.getenv("MODEL_NAME")):
        raise ValueError("请在 .env 填写 MODEL_NAME")
    model = os.getenv("BENCH_MODEL") or os.getenv("MODEL_NAME")
    base = BASE if os.getenv("BENCH_API_KEY") else os.getenv("MODEL_BASE_URL", "https://api.deepseek.com")
    if urlsplit(base).hostname == "api.deepseek.com" and model.startswith("gpt-"):
        raise ValueError("GPT 模型与 DeepSeek 官方地址不匹配。请在 .env 同时配置中转站地址和对应密钥。")
    if args.question:
        question = " ".join(args.question)
    elif sys.stdin.isatty():
        print("粘贴完整题目，可含空行。最后另起一行输入 /go 并回车提交。", file=sys.stderr)
        question = "\n".join(iter(input, "/go"))
    else:
        question = sys.stdin.read()
    if not question.strip():
        raise ValueError("请输入题目")
    print(answer(question.strip()))


if __name__ == "__main__":
    try:
        main()
    except requests.HTTPError as exc:
        status = exc.response.status_code
        hint = {400: "检查请求参数和模型名", 401: "检查密钥与站点是否匹配",
                402: "检查余额", 403: "检查访问权限", 404: "检查接口地址和模型名",
                429: "检查额度或稍后重试"}.get(status, "检查服务状态及请求日志")
        print(f"HTTP {status}，{hint}", file=sys.stderr)
        sys.exit(1)
    except (ValueError, EOFError, requests.RequestException, KeyError, IndexError, TypeError, AttributeError) as exc:
        print(str(exc) if type(exc) is ValueError else
              f"调用失败 {type(exc).__name__}，请检查接口、模型和网络。", file=sys.stderr)
        sys.exit(1)
