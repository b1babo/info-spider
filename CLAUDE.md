# CLAUDE.md

Info-Spider 项目开发指南 - 给 Claude Code 的说明文档。

## 项目概述

Info-Spider 是一个 C/S 架构的数据采集系统，用于从社交平台（Twitter/X、Reddit、Product Hunt、Google、Bing）抓取数据。服务器常驻进程管理浏览器连接与 SQLite 存储，CLI / HTTP API 通过 **Actor × Session** 模型交互式执行操作。

### 概念模型（只有 3 个名词）

| 概念 | 是什么 | 来源 |
|---|---|---|
| **Actor** | 内置能力包，注册一组 action（封装好的 Playwright 页面操作 / API 调用） | `src/actors/` 自动发现 |
| **Profile** | 连接配置：远程浏览器 CDP 端口，或 API 密钥/代理 | `config.yaml` |
| **Session** | actor 的一次运行实例 = actor + profile + 初始化参数 | `POST /api/actors/{actor}/run` 创建 |

**没有 task、没有任务模板、没有调度。** 使用流程：`run`（拿 session_id）→ 反复调 action → `close`。详见 `docs/api-design.md`。

## 核心架构

```
src/
├── models.py              # Pydantic 数据模型 + AppConfig/Profile/DedupConfig
├── config.py              # load_config / db_path
├── cli.py                 # argparse CLI（main.py 的薄入口指向这里）
├── api_client.py          # api 模式 actor 共用的 httpx 客户端
├── utils.py / url_normalizer.py / page_extract.py / logging_setup.py
├── actors/
│   ├── base.py            # BaseActor：register_action / init / cleanup 生命周期
│   ├── registry.py        # pkgutil 自动发现 src/actors/** 下的 BaseActor 子类
│   ├── twitter/           # user, trending, random_reading, tweet, article
│   ├── reddit/            # community, post, home/popular/search（feed_base 公共基类：列表卡片直接建档，search 的 query 建父 keyword 词谱系串联；评论留给 post actor 补全）
│   ├── google/            # trends, suggest(api), search
│   ├── bing/              # search
│   ├── web/               # page(通用页面抽取，任意 URL)
│   ├── product_hunt/      # hunt(api)
│   ├── hackernews/        # hunt(api)：Algolia 首页/搜索(词建父)/单帖评论树
│   ├── rss/               # feed(api)：RSS 2.0+Atom 双格式，源建父 page，条目→article
│   └── arxiv/             # papers(api)：论文检索，query 建父 keyword(词谱系串联)
├── browser/connector.py   # BrowserConnection: CDP 连接 + context/page 生命周期
├── profiles/manager.py    # ProfileManager: 占用锁(409)/健康探测/列表
├── sessions/
│   ├── session.py         # Session: 内存指针, page/api_client, save_resources
│   └── manager.py         # SessionManager: run → invoke → close, tombstone(410)
├── storage/
│   ├── database.py        # sqlite3 WAL + 线程锁, schema(resources/analytics_history/sessions/action_runs)
│   ├── resources.py       # UPSERT + 全局去重 + 增长快照 + 查询
│   ├── action_log.py      # action_runs 执行历史
│   ├── session_log.py     # sessions 会话实体（run 建行 / close 收口，历史会话落库）
│   └── __init__.py        # Storage facade / init_storage
└── server/
    ├── app.py             # create_app + lifespan + run_server(uvicorn)
    ├── routes/            # actors.py sessions.py profiles.py data.py
    ├── schemas.py         # HTTP DTO（与 src/models.py 领域模型分离）
    ├── deps.py            # 从 app.state 取依赖
    └── errors.py          # AppError 族 → HTTP 状态码
```

**依赖方向（铁律）**：`server → sessions → actors → browser/profiles → storage`，只准向下依赖。HTTP DTO（`server/schemas.py`）与领域模型（`src/models.py`）分离。

### SessionManager (`src/sessions/manager.py`)

- `run(actor, profile, url, params)`：查 registry → 校验 mode 匹配 → 占用 profile（冲突 409）→ 建 Session + CDP 连接 → `actor.init()`。唯一兼容 profile 时可省略 profile 参数
- `invoke(session_id, action, params)`：执行业务 action，写入 action_runs 日志
- `close(session_id, force)`：`actor.cleanup()` → 关连接 → 释放 profile；关闭后保留 tombstone，再访问返回 410
- session 内存对象不持久化：重启即失效（tombstone 清空），数据无损（数据即存即落库）；会话元数据落 `sessions` 表（run 建行 / close 收口 / init 失败记 error），历史会话重启后仍是实存行（`GET /api/sessions-history` = sessions LEFT JOIN action_runs 汇总）

### BaseActor (`src/actors/base.py`)

- 类属性：`actor_name` / `actor_description` / `mode`（`"browser"` 或 `"api"`）/ `run_schema`（run 初始化参数 schema：`params`（与 action params_schema 同构）+ 可选 `url` 条目 + `requires_any`；缺省按 mode 推导 —— browser 要求 url、api 忽略 url。**约定：入口 URL 一律由 actor 构建，不作为输入暴露**——语义参数必填（`query`/`username`/`subreddit`/`tweet_url` 等，init 拼出固定入口，入口写进 actor_description）或常量入口（trending/random_reading 零参数）；`url` 键只保留给"目标即任意 URL"的 actor（web_page_actor）。url 键缺省与 `"url": None` 等价。run 端点建连接前按它预检，缺必填直接 400；Web UI 运行弹层按它渲染表单）/ `refetch`（可选重抓声明：`{platform, resource_types, action, url_to}`——本 actor 能单独重抓哪类资源，资源详情页"重新获取"按它解析 run 方式后自动串 run→action→close，url_to 为 `"url"` 写 run 顶层 url 键否则为 params 键名；执行不经过新端点）
- `setup_actions()` 中 `register_action(name, handler, description, params_schema, result_schema)` 注册业务 action（`result_schema`：返回值键 → {type, description}，暴露给 `GET /api/actors` 供 agent/MCP 做 outputSchema 映射；缺省只声明 `status` 键）
- handler 签名：`async def handler(self, session, params) -> Dict`，返回至少含 `"status"`
- 生命周期：`async def init(self, session, params)`（默认：有 url 则导航；可覆写做登录/搜索页跳转）、`async def cleanup(self, session)`（停止标志位；**不要**自己关 page，连接由 SessionManager 收）
- create / status / close **不是** action：`run` 即 create，`GET /api/sessions/{sid}` 即 status，close 端点即 close

### 数据模型 (`src/models.py`)

`Resource`（`resource_type` 必填枚举 + `platform` slug + `Analytics` + `conditions` + 内存嵌套 `comment_resource`）、`Author`、`Analytics`（7 项指标，含 `rank` = SERP 排名/章节序号，非搜索类恒 0）、`Profile`、`DedupConfig`、`AppConfig`。平台 slug：x / reddit / product_hunt / hacker_news / arxiv / google_trends / google_suggest / google_search / bing / web（RSS 源与条目归 web）。

**关系模型（定稿见 `docs/schema-design.md`）**：资源间的全部联系 = 两个正向 id 数组——`output_ids`（输入→输出：词生词、查询→结果、页→章节、评论→楼中楼）与 `comment_ids`（**对话类子节点**：reddit/HN 评论 + X 推文回复，行均入主表；X 回复行仍是 tweet 类型保全局身份，`save_resources` 以 `relation="comment"` 显式声明对话关系，缺省按子项类型路由）。没有关系表、没有 comments 附表。actor 采集时把输入建档为父资源（keyword/page/主推文），调 `session.save_resources(children, parent_resource=父)` 由 storage 维护数组；`keyword_id(词)` 让 suggest/search/trends 的同一个词命中同一行（词谱系跨平台串联）。

**resource_links 两类语义约定**（存储混装，models.py 常量组显式约定）：`CONTENT_LINK_TYPES`（link/image/video，内容组成 part-of，对象非资源，reddit/HN/PH 通用）与 `REF_LINK_TYPES`（quoted_tweet/retweeted_tweet/conversation_thread/reply_to，资源指涉 refers-to，对象是推文资源，仅 twitter 写入）。

## HTTP API

业务接口统一挂 `/api` 前缀；`/health` 留在根路径供存活探测。

```
GET  /health                          GET /api                      # 端点地图
GET  /api/actors          GET /api/actors/{name}           POST /api/actors/{name}/run   → 201 session_id
GET  /api/sessions        GET /api/sessions/{sid}          POST /api/sessions/{sid}/actions/{action}
POST  /api/sessions/{sid}/close          DELETE /api/sessions/{sid}       # force 丢弃
GET  /api/profiles        GET /api/profiles/{name}         POST /api/profiles/{name}/check
POST /api/profiles        PUT /api/profiles/{name}         # 新增/编辑：文本化写回 config.yaml 并热加载
GET /api/browser-exe      # 本机 msedge/chrome 完整路径（PATH → App Paths 注册表 → 常见安装位），UI 启动命令注释用
GET  /api/resources       GET /api/resources/{pk}     # 条件：platform/actor/resource_type(逗号多选)/q(内容·描述·作者·标签·URL)/author/first_seen与created各自after·before(ISO日期)/min_likes/min_views/min_captures/has_comments/has_outputs/session(会话建档first_session_id或触达last_session_id)
GET  /api/resources/{pk}/refetch     # 重抓方式解析：按 actor 的 refetch 声明匹配 (platform, resource_type) → {actor, mode, action, url, params}；无匹配/资源无URL → 404（UI 按钮置灰）；comment 行自动上溯父资源；只解析不建 session
PUT  /api/resources/{pk}  # 编辑资源（目前支持 hashtags；空数组 = 清空）
DELETE /api/resources/{pk}?cascade=   # 删 1 条或连同产出/评论闭包
GET  /api/stats           GET /api/stats/daily?days=30
GET  /api/stats/composition   GET /api/stats/actors   GET /api/stats/growth?movers=10
GET  /api/stats/lineage?limit=15      # 构成画像/能力健康度/Δ增长追踪/词谱系产出力
GET  /api/stats/keywords?limit=60      # 关键词词云（英文单词+中文 bigram，停用词去噪）
GET  /api/sessions-history?limit=50    # 历史会话（sessions 表 + action_runs 汇总，重启不丢）
GET  /api/actions-log
```

错误语义：未知 actor/action/session → 404；已关闭 session → 410；profile 缺失/模式不匹配 → 400；被占用 → 409；上游连不上 → 503；**action 执行了但抓取失败 → 200 + `{"status": "error"}`**（业务错误不占 5xx）。

## Web UI

`web-ui/` — 正式控制台（React 18 + TypeScript + Vite + react-router，无 UI 库，样式为原生 CSS）。`npm run build` 产出 `web-ui/dist/`；**dist 存在时 FastAPI 自动把它挂为站点根**（`/` 即控制台，前端路由 404 回落 index.html，SPA fallback 见 `src/server/app.py`），API 端点地图挪到 `GET /api`。开发时 `npm run dev`（Vite 5173 端口，`/api` 与 `/health` 代理到 7666）。页面：总览（KPI + 30 天入库趋势 + 平台分布 + 最近执行）、资源库（筛选/搜索/排序/分页 + 高级筛选：入库时间范围·有产出/有评论）、资源详情（指标 + analytics_history 增长 + 评论 + raw JSON）、统计（类型/作者/标签分布 + 内容新鲜度直方图 + 关键词词云 + 能力健康度表 + Δ增长榜·每日新增互动 + 词谱系产出力榜）、能力（action 清单 + 运行弹层）、会话（列表 + 详情内执行 action）、连接（profile 清单 + 新增/编辑弹层 + 健康探测）。`designs/` 下为早期 HTML 原型，仅作视觉参考。

## 开发命令

```bash
# 服务器（默认 http://127.0.0.1:7666，PID 文件 .actor_server.{port}.pid，日志 logs/server.log）
python main.py --server start              # 后台守护启动，就绪探测后立即返回
python main.py --server start --server-foreground   # 前台阻塞（Ctrl+C 停止）
python main.py --server status
python main.py --server stop

# 前端开发服务器（web-ui/，Vite，默认 5173，/api 与 /health 代理到 7666；PID 文件 .web_ui.pid，日志 logs/web_ui.log）
python main.py --web start          # 首次需先 cd web-ui && npm install
python main.py --web status
python main.py --web stop
python main.py --web start --web-port 5180

# 发现
python main.py --actors                  # 能力清单（含各 actor 的 action 与参数 schema）
python main.py --actor twitter_user_actor
python main.py --profiles
python main.py --check-profile twitter   # CDP 探测 → online/offline

# 会话生命周期
python main.py --run twitter_user_actor --profile twitter --params '{"username": "elonmusk"}'
python main.py --run web_page_actor --profile twitter --url https://example.com/article   # 通用页面抽取才传 url
python main.py --run arxiv_actor --profile arxiv --params '{"query": "attention is all you need"}'   # api 免key
python main.py --run rss_actor --profile rss --url https://hnrss.org/frontpage   # 目标即任意 feed 地址
python main.py --session sess_xxx --action scroll_and_extract \
  --action-params '{"scroll_times": 20, "max": 100}'
python main.py --session sess_xxx --close
python main.py --sessions

# 数据
python main.py --resources --platform x --query ai --sort likes --limit 20
python main.py --resource 42             # 详情（含 analytics 增长历史）
python main.py --stats
```

注意：用 `.venv/bin/python` 运行（系统 python3 缺 playwright）。

## Actor 开发指南

```python
"""src/actors/my_platform/hunt.py"""
from typing import Any, Dict
from src.actors.base import BaseActor
from src.models import Resource

class MyPlatformActor(BaseActor):
    actor_name = "my_platform_actor"
    actor_description = "我的平台 Actor · 固定入口 https://myplatform.com/<username>"
    mode = "browser"                     # 或 "api"
    # 入口 URL 由 actor 构建：语义参数必填（url 键不出现；仅 web_page_actor / rss_actor 这类"目标即任意 URL"才声明）
    run_schema = {
        "params": [{"name": "username", "type": "string", "required": True,
                    "description": "用户名"}],
    }

    def setup_actions(self):
        self.username = ""               # 实例状态在这里初始化（init 写入）
        self.resources = []
        self.register_action(
            "extract_data", self.action_extract_data,
            description="提取数据",
            params_schema={"params": [{"name": "max", "type": "integer",
                                       "required": False, "default": 100}]},
        )

    async def init(self, session, params):
        """run 时调用：由语义参数构建固定入口并导航（必填已在 run 端点预检 400）"""
        self.username = (params.get("username") or "").strip().lstrip("@")
        url = f"https://myplatform.com/{self.username}"
        await session.page.goto(url)
        return {"status": "success", "url": session.page.url}

    async def cleanup(self, session):
        self.stop_flag = True            # 只设标志位，别关 page
        return {"status": "success"}

    async def action_extract_data(self, session, params):
        elements = await session.page.locator(".item").all()
        for el in elements[: params.get("max", 100)]:
            self.resources.append(Resource(...))
        # 数据即存即落库：立即 UPSERT 进 SQLite（含去重与增长快照）
        stats = await session.save_resources(self.resources)
        return {"status": "success", "total": len(self.resources), "storage_stats": stats}
```

约定：

1. 命名：类 `CamelCase`，文件 `snake_case`；新增 actor 放 `src/actors/<平台>/` 下即被自动发现
2. 所有 handler `async`，返回 `Dict[str, Any]` 且含 `"status"`
3. 抓取产物用 `await session.save_resources(resources)` 直接落库（返回 `{"total","added","updated","skipped"}`）
4. 文件落盘用 `session.get_data_dir()`（`data/sessions/{sid}/`）
5. 日志：`logger = logging.getLogger(__name__)`
6. api 模式 actor 用 `session.api_client`（httpx，自动带 profile 的代理配置）

## config.yaml

```yaml
server:
  host: "127.0.0.1"
  port: 7666

storage:
  path: "data/spider.db"
  dedup: { strategy: "both", url_normalize: true, ttl_days: 30 }   # none|id|url|both

profiles:
  - name: "twitter"
    mode: "browser"
    browser_host: "192.168.2.119"      # 远程浏览器 IP
    port: 9222
    browser_type: "msedge"
    max_sessions: 1                    # 可选：同 profile 并发上限（默认 3；1 = 互斥）

  - name: "product_hunt"
    mode: "api"
    params: { api_key: "..." }

  - name: "hackernews"          # 公开免key接口（Algolia HN / arXiv / 任意 RSS 同理）
    mode: "api"

  - name: "api_with_proxy"
    mode: "api"
    proxy: "http://127.0.0.1:20171"
    params: { token: "..." }
```

`tasks:` / `actors:` 段已删除 —— actor 目录自动发现，任务概念不存在。

## .env（服务器与前端开发服务器的 host/port）

仓库根目录的 `.env`（参考 `.env.example`，已 gitignore）统一配置前后端地址，改配置不用动代码：

```bash
INFO_SPIDER_SERVER_HOST=127.0.0.1     # 后端绑定地址（覆盖 config.yaml server.host）
INFO_SPIDER_SERVER_PORT=7666          # 后端端口
INFO_SPIDER_WEBUI_HOST=127.0.0.1      # Vite dev server 绑定地址
INFO_SPIDER_WEBUI_PORT=5173           # Vite dev server 端口
```

- 读取方：后端 CLI/uvicorn（`src/config.py load_env_file`，CLI 入口调用）、`web-ui/vite.config.ts`（loadEnv 读仓库根 .env，手动 `npm run dev` 也生效）
- 优先级：命令行标志（`--server-host/--web-port`）> `.env` > config.yaml > 内置默认
- 生产站点（`npm run build` 后 FastAPI 托管 dist）只受 SERVER_HOST/PORT 影响

## 去重、关系与增长历史

全局 `storage.dedup` 配置：`strategy` 为 `id`（平台资源 ID）/`url`（规范化 URL）/`both`（任一命中）/`none`。id 匹配三级：(platform, id) → 全局 id（仅 keyword/keyword_trend，词谱系跨平台）→ url_normalized。命中 → UPDATE（`capture_count+1`、`last_seen_at` 刷新，`output_ids`/`comment_ids` **永不覆盖**、只增量追加；tweet→article 允许升级、反向不降级；hashtags 抓到**空数组时不覆盖**——保护人工编辑的标签）并向 `analytics_history` 插入一条快照（comment 类型跳过快照）；未命中 → INSERT。`ttl_days` 清理过期快照。反向查询（谁产出我）用 `json_each` 扫描。

## 远程浏览器

```bash
# Windows 上启动（每个 profile 一个端口/实例目录）
msedge.exe --remote-debugging-port=9222 --user-data-dir=./profiles/twitter
```

```yaml
profiles:
  - name: "twitter"
    mode: "browser"
    browser_host: "192.168.2.119"
    port: 9222
    browser_type: "msedge"
```

同一 profile 默认最多 3 个并发 session（每个 session 独立 CDP 连接 + 独立 tab，登录态共享；profile 可用 `max_sessions` 覆盖，设 1 = 互斥），满载再 run → 409。
run 时对 browser profile 自动预检 CDP `/json/version`（不通 → 503 且不占名额）；手动探测与预检都记录 `checked_at` 时间戳（UI 显示"几分钟前检测"，内存态不持久化，重启回到未检测）。

## 项目根目录

```
main.py                  # 入口：setup_logging + src.cli.main
config.yaml
web-ui/                  # 正式 React 控制台（npm run build → dist/ 由 FastAPI 服务）
docs/                    # api-design.md（API 设计稿）+ content-taxonomy.md（内容类型与 actor 输入输出现状）+ schema-design.md（数据结构定稿，待实施）+ 各平台 actor 指南
designs/                 # info-spider-web-ui/（早期 HTML 原型，python3 serve.py 预览）
data/spider.db           # SQLite（resources/analytics_history/hashtags/action_runs；评论入 resources 主表）
logs/                    # 日志（7 天轮转）
```
