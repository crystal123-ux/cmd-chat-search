# 终端联网问答

在终端输入中文问题，程序可以直接回答，也可以搜索网页、读取正文并附上来源。搜索并发调用 DuckDuckGo、Bing 和 Wikipedia，中文查询另加百度。各后端的结果按网址去重，按倒数排名融合（RRF）排序，保留来源后端。一个后端失败时，其他后端仍可提供结果。

## 用 VS Code 运行

需要 Python 3.10 或以上版本、VS Code 和一个可用的 DeepSeek API Key。可以在 DeepSeek 开放平台创建密钥。[DeepSeek 开放平台](https://platform.deepseek.com/)

1. 解压 ZIP。在 VS Code 中选择「文件 → 打开文件夹」，打开解压后的 `terminal-web-agent` 文件夹。左侧应能看到 `cli_agent.py` 和 `requirements.txt`。
2. 在 VS Code 里选择「终端 → 新建终端」，按照下面对应系统的命令配置项目。
3. 看到 `你>` 就可以输入问题。用 `/help` 查看命令，用 `/quit` 退出。

### Windows PowerShell

首次使用时，创建项目专用的虚拟环境，安装依赖并复制配置模板。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

在 VS Code 左侧打开 `.env`，把自己的密钥填到 `DEEPSEEK_API_KEY=` 后并保存。用 DeepSeek 官方接口时，地址与模型名可先使用模板值。其余搜索服务的密钥可以留空。

配置好以后，每次在项目终端运行这条命令启动。

```powershell
.\.venv\Scripts\python.exe -m cli_agent
```

如果终端里已有 Conda 的 `(base)`，上面的安装和启动命令依然使用项目自己的 `.venv`。

### macOS 或 Linux

在 VS Code 终端创建环境并安装依赖。

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
```

编辑并保存 `.env` 后，每次用 `./.venv/bin/python -m cli_agent` 启动。

### 用 F5 启动

也可安装 VS Code 的 Microsoft Python 扩展，按 `Ctrl+Shift+P`（macOS 用 `Cmd+Shift+P`），执行 `Python: Select Interpreter`，选中项目的 `.venv`。然后按 F5，选择「启动终端联网问答」。程序会在集成终端里等待输入。

如果使用 agent2api，把 `MODEL_BASE_URL` 设为它的 OpenAI 兼容 API 根地址，例如 `http://127.0.0.1:8080/v1`，并把 `MODEL_NAME` 设为该接口支持工具调用的模型。密钥写在自己电脑的 `.env`，分享项目时使用 `.env.example`。

## 现场演示

1. 输入「用一句话解释什么是递归」，检查终端回答。
2. 输入「查一下 Python 官网目前提供下载的最新稳定版本，给我官方来源」。先输入 /trace 开启检索详情。观察 web-search 的各后端计数、去重和筛选后的数量以及 web-fetch 的网页正文读取记录。
3. 追问「刚才那版支持哪些 Windows 系统」，检查上下文和引用。
4. 输入「打开 https://www.python.org/downloads/windows/，总结这个页面提供什么」，直接检查网页读取。
5. 用 /clear 清空对话，用 /quit 退出。

Wikipedia 根据查询切换中英文，时效性强的主题可能返回较少结果。网页读取支持公开 HTML 和纯文本，部分需要 JavaScript 渲染或登录的页面只能读取服务器返回的文字。使用实际搜索结果和网页正文核对模型答案。

## 知识库和分区

`knowledge.json` 保存人工定位的作品和待核实线索。相似问题匹配后，已定位的作品直接显示知识库链接。待核实条目按条目里的分区和关键词联网搜索，后续改写查询仍按相同实体筛选。新闻分区包含无 Key 的 Google 新闻 RSS，视频、图片和 GIF 分区分别查询 Bing 视频或图片索引。

中文素材搜索会读取 Bing 国内版的公开网页、视频卡片或图片卡片。终端列出最多三个候选的标题和作品页，GIF 另附索引提供的图片地址。部分匹配会标明已命中的词与待核对的词。搜索索引提供的素材仍需核对实际内容，候选为空时会提供搜索页入口。

纠纷题如果没有读到符合双方关键词的原文，终端显示已知新闻索引线索，案件阶段仍标为未核实。

## 发布

仅将本目录初始化为 Git 仓库并上传到 GitHub 公开仓库。发布前用 git status 检查 .env 未进入追踪范围。发布后用未登录窗口打开仓库链接，确认可以查看代码和 README。




## 搜索质量与输出

默认显示回答和简短的搜索提示。在终端输入 /trace 可以切换详细输出，现场可查看各后端状态及筛选后的结果标题。中文视频相关查询还会尝试 B 站站内搜索。

如果公共搜索后端频繁返回无关结果，可以在本机的 .env 加入独立的 TAVILY_API_KEY。配置后，搜索会并行查询 Tavily 并融合结果。DeepSeek 密钥只负责模型接口。

若需要找新闻、视频或 GIF，可以在本机的 .env 添加 BRAVE_SEARCH_API_KEY，使用有对应接口权限的 Brave Search API 密钥。程序按查询选择新闻、视频、图片或网页索引。用 /trace 可查看 Brave 是否返回结果。图片索引可返回来源页及待核实的原图地址。

终端按用户原问题选择分区。视频查 B 站站内搜索和限定在 B 站、抖音、YouTube 的站点索引。GIF 查 GIPHY、Tenor、SOOGIF 站点索引，配置 GIPHY_API_KEY 时也直接查 GIPHY。图片查图片站点索引；配置 Brave 密钥后加用相应的图片、视频或新闻索引。使用 /trace 可查看分区、关键词和后端状态。站点索引会过滤落在目标站点之外的链接。

也可配置 SERPAPI_API_KEY，让同一个搜索账号提供 Google 网页、Google 新闻、视频和图片索引，并与其他后端融合。在 PowerShell 运行下面的命令可以独立检查实际搜索入口、返回条数与接口错误，无需调用 DeepSeek：

    .\.venv\Scripts\python.exe -m search "黄仁勋 AI 世界巡演 视频"

待核实的部分匹配会在终端标明已命中和待核对的关键词。

## 中转站简答模式（Windows）

在本目录 .env 同时更新以下三项，先核对域名并使用该站签发的密钥。不要分享 .env。

```dotenv
DEEPSEEK_API_KEY=
MODEL_BASE_URL=https://api.mlczc.sbs/v1
MODEL_NAME=gpt-6.2-sol
```

运行 `.\run-agent.bat --models` 可查询模型 ID。旧版 BENCH_API_KEY 如有值会优先使用并固定请求上述中转站，BENCH_MODEL 优先于 MODEL_NAME。

运行 `.\run-agent.bat` 后粘贴多行题目，另起一行输入 `/go` 提交。也可使用 `.\run-agent.bat "题目内容"` 或通过 UTF-8 管道输入至 EOF。一次一题。
### 工具调用与费用

启动 `.\run-agent.bat --debug` 可在标准错误查看工具调用、候选来源与失败原因。标准输出只写答案。避免公开包含私人题目或网址的日志。

research.py 每轮通过 Chat Completions 的 tools 请求模型决策，程序执行工具并在下轮提供历史记录。遇到 HTTP 400/422 会尝试 JSON 指令。最多 8 轮工具决策和一轮总结，兼容重试可能额外请求一次。最多执行 12 个不同工具请求（含最多 6 次浏览器操作及 OCR），目录预查与搜索后端的实际 HTTP 请求另计。历史记录随请求发送到所配置的模型服务，复杂题可能比旧版更贵。

- web_search 调用 search.py，多引擎并发和 RRF 排序。可选在 .env 设置 SEARXNG_URL 为自己信任且已开启 JSON 搜索的实例地址。默认不需要额外密钥。
- web_fetch 提取静态网页、表格行及相关链接。模型可以继续请求详情或下一页。
- browser 使用 Playwright 和已安装的 Microsoft Edge，无登录状态渲染公开网页，仅允许 GET。可尝试搜索框、滚动和翻页，不处理登录、验证码和任意按钮。
- 保留原有 Dove 和 Anthropic 目录预查。没有可核实证据时返回未查到。

离线测试用 `.\.venv\Scripts\python.exe -m unittest test_bench`。部署前切勿提交 .env 或 .venv。

### 无需绑卡的搜索与本地 OCR

已装过旧版的环境需执行 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`。使用 Windows 自带 Edge。无需新增 API Key，模型请求仍按中转站计费。

- 默认将网页关键词同时提交给 DDGS 的 Google、Yandex 后端和原有引擎。可在 .env 添加 ENABLE_DDGS=0 关闭新增后端。site: 限制域名，中文词组和引号内的名称优先。公开搜索可能限流或不收录目标内容。
- browser 打开公开页面，navigate 使用 scroll、next 或 search 关键词。浏览器会话仅在本题内保留。列表里有下一页链接时可直接打开链接。
- ocr 对当前页面的图片编号或 screen 视口运行本地 RapidOCR。识别文本随检索记录发送给模型，原图不上传模型。昵称、数字可能识别错误，应结合正文核实。
- Windows 离线回归测试运行 `.\.venv\Scripts\python.exe -m unittest test_bench test_upgrade`。
