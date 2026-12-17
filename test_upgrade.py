import unittest
from unittest.mock import patch
from search import rank_web
from browser_read import Reader


class UpgradeTest(unittest.TestCase):
    def test_domain_and_phrase(self):
        hits = [dict(title=t, url="https://"+d, snippet="", score=1)
                for t,d in [("甲乙","badexample.org"),("无关","example.org"),("甲乙","www.example.org")]]
        self.assertEqual(rank_web('site:example.org "甲乙"',hits), [hits[2],hits[1]])

    def test_local_browser(self):
        from playwright.sync_api import sync_playwright
        reader = Reader()
        try:
            reader.pw = sync_playwright().start()
            reader.browser = reader.pw.chromium.launch(channel="msedge",headless=True)
            reader.page = reader.browser.new_page()
            reader.page.set_content("""<input type=search onkeydown="if(event.key=='Enter') document.title=this.value">
                <button onclick="this.textContent='第二页'">下一页</button>
                <div><canvas width=600 height=160></canvas></div>
                <script>let c=document.querySelector('canvas').getContext('2d');
                c.fillStyle='white';c.fillRect(0,0,600,160);c.fillStyle='black';
                c.font='42px Microsoft YaHei';c.fillText('第一名 星空 9527',24,90)</script>
                <div style="height:2500px"></div>""")
            with patch("browser_read.validate_url"):
                self.assertEqual(reader.act("navigate","search 星光")["title"],"星光")
                self.assertIn("第二页",reader.act("navigate","next")["text"])
                result = reader.act("ocr","1")["text"]
                print(result)
                self.assertIn("星空",result)
                self.assertIn("9527",result)
                reader.act("navigate","scroll")
                self.assertGreater(reader.page.evaluate("window.scrollY"),0)
        finally:
            reader.close()
