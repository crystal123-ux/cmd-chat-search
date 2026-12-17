import json
import unittest
from unittest.mock import Mock
import requests
from research import Research
from bench import excerpt
from fetch import validate_url


def response(text="", *calls):
    message = dict(content=text, tool_calls=[
        {"function":dict(name=n,arguments=json.dumps(dict(value=v)))} for n,v in calls])
    return {"choices":[{"message":message}]}


class BenchTest(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.lookup = Mock(return_value=[dict(url="https://example.org/",title="馆藏")])
        self.fetch = Mock(side_effect=lambda url,**kw:dict(
            url=url,title="馆藏",text="周三" if url.endswith("2") else "目录",
            links=[("/2","下一页")]))
        self.agent = Research("闭馆时间", self.api,"model",self.lookup,self.fetch,excerpt,print)

    def test_follow(self):
        self.api.side_effect = [response("",("web_search","展馆"),("web_search","展馆公告")),
                                response("",("web_fetch","https://example.org/")),
                                response("",("web_fetch","https://example.org/2")),response("周三")]
        self.assertEqual(self.agent.run([]),"周三")
        self.assertEqual(self.lookup.call_count,2)
        self.assertIn("https://example.org/2",self.api.call_args_list[2].args[1]["messages"][1]["content"])
        self.assertIn("周三",self.api.call_args.args[1]["messages"][1]["content"])

    def test_fallback(self):
        err = requests.Response()
        err.status_code=400
        self.api.side_effect = [requests.HTTPError(response=err),
            response('{"name":"web_fetch","value":"https://example.org/2"}'),
            response('{"answer":"周三"}')]
        self.assertEqual(self.agent.run([]),"周三")
        self.assertNotIn("tools",self.api.call_args.args[1])

    def test_empty_budget(self):
        self.lookup.return_value=[]
        self.api.return_value=response("",("web_search","重复"))
        self.assertEqual(self.agent.run([]),"未查到")
        self.assertEqual(self.lookup.call_count,1)
        self.assertEqual(self.api.call_count,3)

    def test_private(self):
        with self.assertRaises(ValueError):
            validate_url("http://127.0.0.1/")
