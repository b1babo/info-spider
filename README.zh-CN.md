# Info-Spider

[English](README.md) | [中文文档](README.zh-CN.md)

<div align="center">

**一个灵活的模块化社交媒体平台爬虫框架**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

</div>

## 📖 简介

Info-Spider 是一个基于 **Python** 和 **Playwright** 构建的 C/S 架构数据采集系统。常驻服务器进程管理浏览器连接与 SQLite 存储，CLI / HTTP API 通过 **Actor × Session** 模型交互式执行操作：

| 概念 | 是什么 |
|---|---|
| **Actor** | 内置能力包，注册一组 action（封装好的 Playwright 页面操作 / API 调用） |
| **Profile** | 连接配置：远程浏览器 CDP 端口，或 API 密钥/代理 |
| **Session** | actor 的一次运行实例 = actor + profile + 初始化参数 |

内置 Actor 覆盖：

- 🐦 **Twitter/X** - 用户推文、热门话题、随机阅读、推文详情、文章
- 📱 **Reddit** - 社区帖子和评论
- 🚀 **Product Hunt** - 每日产品（GraphQL API）
- 📈 **Google Trends** - 趋势分析数据
- 🔍 **Google Suggest / 搜索 & Bing 搜索** - 搜索结果抓取

**没有 task、没有任务模板、没有调度。** 使用流程：`run`（拿 session_id）→ 反复调 action → `close`。

## ✨ 特性

- **AI 原生 CLI** - 为 AI 智能体（Claude、GPT 等）设计，可自主控制浏览器
- **持久化浏览器会话** - 跨多次调用保持登录状态
- **模块化设计** - actor 放进 `src/actors/<平台>/` 即被自动发现
- **C/S 架构** - 长运行的服务器保持浏览器连接活跃
- **远程浏览器支持** - 连接到远程机器（Windows/Linux）上的浏览器
- **REST API** - 通过 HTTP API（`/api/...`）控制 Actor
- **存储开箱即用** - 每次抓取直接 UPSERT 进 SQLite，带全局去重与增长历史

## 🚀 快速开始

### 安装

```bash
# 克隆仓库
git clone https://github.com/b1babo/info-spider.git
cd info-spider

# 安装依赖（需要 Python 3.13+）
pip install -e .

# 安装 Playwright 浏览器
playwright install
```

### 配置

编辑 `config.yaml`（参见 `config.yaml.example`）：`server` 段、`storage` 去重段、`profiles` 列表：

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

  - name: "product_hunt"
    mode: "api"
    params: { api_key: "..." }
```

### 使用

```bash
# 服务器
python main.py --server start
python main.py --server status
python main.py --server stop

# 发现
python main.py --actors                  # 能力清单（含各 actor 的 action 与参数 schema）
python main.py --actor twitter_user_actor
python main.py --profiles
python main.py --check-profile twitter   # CDP 探测 → online/offline

# 会话生命周期
python main.py --run twitter_user_actor --profile twitter --url https://x.com/elonmusk
python main.py --session sess_xxx --action scroll_and_extract \
  --action-params '{"scroll_times": 20, "max": 100}'
python main.py --session sess_xxx --close

# 数据
python main.py --resources --platform x --query ai --sort likes --limit 20
python main.py --resource 42             # 详情（含 analytics 增长历史）
python main.py --stats
```

同样的流程也可以走 HTTP：

```
POST /api/actors/{actor}/run        {profile, url, params} → 201 session_id
POST /api/sessions/{sid}/actions/{action}   {params}      → 200 {status, ...}
POST /api/sessions/{sid}/close                                # 释放 profile
GET  /api/resources | /api/resources/{pk} | /api/stats | /api/actions-log
```

错误语义：未知 actor/action/session → 404；已关闭 session → 410；profile 缺失/模式不匹配 → 400；被占用 → 409；上游连不上 → 503。action 执行了但抓取失败 → **200 + `{"status": "error"}`**（业务错误不占 5xx）。

### 远程浏览器

**Windows：**
```bash
msedge.exe --remote-debugging-port=9222 --user-data-dir=./profiles/twitter
```

**Linux：**
```bash
chromium --remote-debugging-port=9222 --user-data-dir=./profiles/twitter
```

同一 profile 同时只服务一个 session（CDP 单连接），占用中再 run → 409。

## 📁 项目结构

```
info-spider/
├── main.py                 # CLI 入口（src.cli.main）
├── config.yaml             # 配置（server / storage / profiles）
├── src/
│   ├── models.py           # Pydantic 领域模型
│   ├── cli.py              # argparse CLI
│   ├── actors/             # 自动发现的平台 actor
│   │   ├── base.py         # BaseActor：register_action / init / cleanup
│   │   ├── registry.py     # pkgutil 自动发现
│   │   └── twitter|reddit|google|bing|product_hunt/
│   ├── browser/            # CDP 连接 + context/page 生命周期
│   ├── profiles/           # 占用锁（409）/ 健康探测
│   ├── sessions/           # run → invoke → close，tombstone（410）
│   ├── storage/            # SQLite WAL：resources / analytics_history / action_runs
│   └── server/             # FastAPI：routes / schemas / errors
├── docs/                   # api-design.md + 各平台指南
├── designs/                # Web UI 原型（python3 serve.py 预览）
├── data/                   # SQLite 数据库 + 会话文件
└── logs/                   # 日志（7 天轮转）
```

依赖方向（铁律）：`server → sessions → actors → browser/profiles → storage`。

## 🔌 开发自定义 Actor

创建 `src/actors/my_platform/hunt.py` —— 即被自动发现：

```python
from typing import Any, Dict
from src.actors.base import BaseActor
from src.models import Resource

class MyPlatformActor(BaseActor):
    actor_name = "my_platform_actor"
    actor_description = "我的平台 Actor"
    mode = "browser"                     # 或 "api"

    def setup_actions(self):
        self.register_action(
            "extract_data", self.action_extract_data,
            description="提取数据",
            params_schema={"params": [{"name": "max", "type": "integer",
                                       "required": False, "default": 100}]},
        )

    async def init(self, session, params):
        """run 时调用：导航/校验。url 已在 session.url"""
        url = params.get("url") or session.url
        await session.page.goto(url)
        return {"status": "success", "url": session.page.url}

    async def cleanup(self, session):
        self.stop_flag = True            # 只设标志位；page 由 SessionManager 收
        return {"status": "success"}

    async def action_extract_data(self, session, params):
        elements = await session.page.locator(".item").all()
        resources = []                    # 构造 Resource(...)
        stats = await session.save_resources(resources)   # upsert + 去重 + 增长快照
        return {"status": "success", "total": len(resources), "storage_stats": stats}
```

`create` / `status` / `close` **不是** action：`run` 即 create，`GET /api/sessions/{sid}` 即 status，close 端点即 close。

## 📊 数据模型

所有抓取数据使用 `src/models.py` 中的 Pydantic 模型：

- **Resource** - 内容、作者、analytics、话题标签、平台 slug
- **Comment** - 评论资源
- **Author** - 作者信息
- **Analytics** - 互动指标（点赞、回复、浏览、分享、收藏、引用）

## 🗄️ 数据存储

每次抓取直接 UPSERT 进 **SQLite**（`data/spider.db`，WAL 模式）：

- 按平台 ID / 规范化 URL 全局去重（可配置，默认 `both`）
- 重复抓取刷新 `last_seen_at`、累加 `capture_count`，并向 `analytics_history` 追加增长快照
- `action_runs` 记录每次 action 执行

```bash
sqlite3 data/spider.db "SELECT pk, platform_name, like_count FROM resources ORDER BY pk DESC LIMIT 10;"
```

## 🛠️ 开发

```bash
# 格式化代码
black .

# 类型检查
mypy .
```

## 📝 许可证

MIT License - 详见 [LICENSE](LICENSE)。

## 🤝 贡献

1. Fork 仓库
2. 创建功能分支（`git checkout -b feature/AmazingFeature`）
3. 提交改动（`git commit -m 'Add some AmazingFeature'`）
4. 推送分支（`git push origin feature/AmazingFeature`）
5. 发起 Pull Request

## ⚠️ 免责声明

本工具仅用于教育和研究目的。请遵守你所用平台的服务条款。

## 🆚 与 Browser-Use 的对比

| 特性 | Info-Spider | Browser-Use |
|---------|-------------|-------------|
| **设计理念** | 数据采集框架 | AI 智能体浏览器自动化 |
| **架构** | C/S 模型，常驻服务器 | Agent 模式，一次性任务 |
| **操作方式** | 每个 Actor 预定义 Action | AI 自主决策 |
| **调用方式** | run → 调 action → close | Python 代码/CLI |
| **适用场景** | 持续数据采集 | 一次性自动化任务 |
| **数据存储** | 内置 SQLite + 去重 | 无内置存储 |
| **平台支持** | Twitter、Reddit、PH、Google、Bing | 任意网站 |
| **云服务** | 无 | Browser Use Cloud |

**Info-Spider** 是**数据采集工具**：针对特定社交平台优化、预定义抓取逻辑、持久化存储与去重，**Action 约束操作空间** —— 返回结构化数据。

**Browser-Use** 是 **AI 自动化助手**：通用浏览器操作、完全自主规划，适合表单、购物等一次性自动化。

## 🙏 致谢

- [Playwright](https://playwright.dev/) - 浏览器自动化
- [FastAPI](https://fastapi.tiangolo.com/) - API 框架
- [Pydantic](https://pydantic-docs.helpmanual.io/) - 数据校验
