"""One isolated browser session per question. Only public, read-only navigation."""
import re
from functools import lru_cache
from fetch import validate_url


@lru_cache(maxsize=1)
def engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def recognize(png):
    rows, _ = engine()(png)
    return "\n".join(text for _, text, prob in rows or [] if prob >= .55)[:4500]


def guard(route):
    request = route.request
    if request.method != "GET" or request.resource_type in {"media", "font"}:
        return route.abort()
    try:
        validate_url(request.url)
    except (ValueError, OSError):
        return route.abort()
    route.continue_()


class Reader:
    def __init__(self):
        self.pw = self.browser = self.page = None
        self.images = []

    def close(self):
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self.pw:
                self.pw.stop()

    def open(self, url):
        from playwright.sync_api import sync_playwright
        validate_url(url)
        if not self.page:
            self.pw = sync_playwright().start()
            self.browser = self.pw.chromium.launch(channel="msedge", headless=True, chromium_sandbox=True)
            context = self.browser.new_context(service_workers="block", accept_downloads=False,
                                               viewport={"width":1360,"height":920})
            context.route("**/*", guard)
            context.route_web_socket("**/*", lambda socket: socket.close())
            self.page = context.new_page()
            self.page.set_default_timeout(10000)
        response = self.page.goto(url, wait_until="domcontentloaded", timeout=16000)
        if not response or response.status >= 400:
            return f"网页未打开，HTTP {response.status if response else '无响应'}，请改查公开来源"

    def act(self, action, value):
        if action == "browser":
            error = self.open(value)
            if error:
                return error
        page = self.page
        if not page:
            return "请先调用 browser 打开网页"
        if action == "ocr":
            if value == "screen":
                png = page.screenshot()
            elif value.isdecimal() and 1 <= int(value) <= len(self.images):
                image = self.images[int(value)-1]
                box = image.bounding_box()
                if not box or box["width"] * box["height"] > 8000000:
                    return "图片尺寸异常，请改用 screen"
                png = image.screenshot()
            else:
                return "请选择当前页面列出的图片编号"
            return {"url":page.url,"title":page.title(),"text":recognize(png)}
        if action == "navigate":
            if value == "scroll":
                page.mouse.wheel(0, 780)
            elif value == "next":
                page.get_by_role("button", name=re.compile(
                    r"^(下一页|加载更多|查看更多|Next|Load more)$", re.I)).first.click(timeout=3000)
            elif value.startswith("search ") and value[7:].strip():
                field = page.locator('input[type=search]:visible,input[placeholder*=搜索]:visible,input[role=searchbox]:visible').first
                field.fill(value[7:180],timeout=3000)
                field.press("Enter")
            else:
                return "仅支持 scroll、next 或 search 关键词"
        page.wait_for_timeout(1600)
        validate_url(page.url)
        links = page.locator("a[href]").evaluate_all(
            "as => as.slice(0,500).map(a => [a.href,a.innerText.slice(0,150)])")
        self.images = []
        labels = []
        for img in page.locator("img,canvas").element_handles()[:100]:
            box = img.bounding_box()
            if box and box["width"]>=100 and box["height"]>=80 and -box["height"] < box["y"] < 1200:
                self.images.append(img)
                labels.append([len(self.images),(img.get_attribute("alt") or "")[:80],round(box["width"]),round(box["height"])])
            if len(labels)>=10:
                break
        return dict(url=page.url,title=page.title(),links=links,images=labels,
                    text=page.locator("body").inner_text()[:150000])


def render(url):
    reader = Reader()
    try:
        return reader.act("browser",url)
    finally:
        reader.close()
