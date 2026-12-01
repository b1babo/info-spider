# Info-Spider

[English](README.md) | [中文文档](README.zh-CN.md)

<div align="center">

**A flexible web scraping framework for social media platforms**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

</div>

## 📖 Overview

Info-Spider is a C/S data collection system built with **Python** and **Playwright**. A resident server manages browser connections and SQLite storage; the CLI / HTTP API interactively drive operations through the **Actor × Session** model:

| Concept | What it is |
|---|---|
| **Actor** | Built-in capability pack that registers a set of actions (Playwright page operations / API calls) |
| **Profile** | Connection config: remote browser CDP endpoint, or API keys / proxy |
| **Session** | One running instance of an actor = actor + profile + init params |

Built-in actors cover:

- 🐦 **Twitter/X** - User tweets, trending topics, random reading, tweets, articles
- 📱 **Reddit** - Community posts and comments
- 🚀 **Product Hunt** - Daily posts (GraphQL API)
- 📈 **Google Trends** - Trend analysis data
- 🔍 **Google Suggest / Search & Bing Search** - Search results scraping

**No task, no template, no scheduling.** Workflow: `run` (get session_id) → invoke actions repeatedly → `close`.

## ✨ Features

- **AI-Native CLI** - Designed for AI agents (Claude, GPT, etc.) to control browsers autonomously
- **Persistent Browser Sessions** - Maintain logged-in state across multiple invocations
- **Modular Design** - Drop an actor into `src/actors/<platform>/` and it is discovered automatically
- **Server-Client Model** - Long-running server keeps browser connections alive
- **Remote Browser Support** - Connect to browsers on remote machines (Windows/Linux)
- **REST API** - Control actors via HTTP API (`/api/...`)
- **Storage Out of the Box** - Every extract upserts into SQLite with global dedup and analytics growth history

## 🚀 Quick Start

### Installation

```bash
# Clone the repository
git clone https://github.com/b1babo/info-spider.git
cd info-spider

# Install dependencies (requires Python 3.13+)
pip install -e .

# Install Playwright browsers
playwright install
```

### Configuration

Edit `config.yaml` (see `config.yaml.example`): a `server` section, a `storage` section with dedup settings, and your `profiles`:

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
    browser_host: "192.168.2.119"      # remote browser IP
    port: 9222
    browser_type: "msedge"

  - name: "product_hunt"
    mode: "api"
    params: { api_key: "..." }
```

### Usage

```bash
# Server
python main.py --server start
python main.py --server status
python main.py --server stop

# Discovery
python main.py --actors                  # capability list (actions + param schemas)
python main.py --actor twitter_user_actor
python main.py --profiles
python main.py --check-profile twitter   # CDP probe → online/offline

# Session lifecycle
python main.py --run twitter_user_actor --profile twitter --url https://x.com/elonmusk
python main.py --session sess_xxx --action scroll_and_extract \
  --action-params '{"scroll_times": 20, "max": 100}'
python main.py --session sess_xxx --close

# Data
python main.py --resources --platform x --query ai --sort likes --limit 20
python main.py --resource 42             # detail with analytics growth history
python main.py --stats
```

Same flow over HTTP:

```
POST /api/actors/{actor}/run        {profile, url, params} → 201 session_id
POST /api/sessions/{sid}/actions/{action}   {params}      → 200 {status, ...}
POST /api/sessions/{sid}/close                                # release profile
GET  /api/resources | /api/resources/{pk} | /api/stats | /api/actions-log
```

Error semantics: unknown actor/action/session → 404; closed session → 410; profile missing/mode mismatch → 400; busy → 409; upstream unreachable → 503. A failed extraction inside an action is **200 + `{"status": "error"}`** (business errors don't occupy 5xx).

### Remote Browser Setup

**Windows:**
```bash
msedge.exe --remote-debugging-port=9222 --user-data-dir=./profiles/twitter
```

**Linux:**
```bash
chromium --remote-debugging-port=9222 --user-data-dir=./profiles/twitter
```

One profile serves one session at a time (CDP single connection); running a second session on a busy profile returns 409.

## 📁 Project Structure

```
info-spider/
├── main.py                 # CLI entry (src.cli.main)
├── config.yaml             # Configuration (server / storage / profiles)
├── src/
│   ├── models.py           # Pydantic domain models
│   ├── cli.py              # argparse CLI
│   ├── actors/             # Auto-discovered platform actors
│   │   ├── base.py         # BaseActor: register_action / init / cleanup
│   │   ├── registry.py     # pkgutil auto-discovery
│   │   └── twitter|reddit|google|bing|product_hunt/
│   ├── browser/            # CDP connection + context/page lifecycle
│   ├── profiles/           # Occupancy lock (409) / health probe
│   ├── sessions/           # run → invoke → close, tombstone (410)
│   ├── storage/            # SQLite WAL: resources / analytics_history / action_runs
│   └── server/             # FastAPI: routes / schemas / errors
├── docs/                   # api-design.md + platform guides
├── designs/                # Web UI prototype (python3 serve.py)
├── data/                   # SQLite db + per-session files
└── logs/                   # Log files (7-day rotation)
```

Dependency direction (iron rule): `server → sessions → actors → browser/profiles → storage`.

## 🔌 Creating Custom Actors

Create `src/actors/my_platform/hunt.py` — it is discovered automatically:

```python
from typing import Any, Dict
from src.actors.base import BaseActor
from src.models import Resource

class MyPlatformActor(BaseActor):
    actor_name = "my_platform_actor"
    actor_description = "My platform Actor"
    mode = "browser"                     # or "api"

    def setup_actions(self):
        self.register_action(
            "extract_data", self.action_extract_data,
            description="Extract data",
            params_schema={"params": [{"name": "max", "type": "integer",
                                       "required": False, "default": 100}]},
        )

    async def init(self, session, params):
        """Called on run: navigate / verify. url is in session.url"""
        url = params.get("url") or session.url
        await session.page.goto(url)
        return {"status": "success", "url": session.page.url}

    async def cleanup(self, session):
        self.stop_flag = True            # set flags only; SessionManager closes the page
        return {"status": "success"}

    async def action_extract_data(self, session, params):
        elements = await session.page.locator(".item").all()
        resources = []                    # build Resource(...) objects
        stats = await session.save_resources(resources)   # upsert + dedup + growth snapshot
        return {"status": "success", "total": len(resources), "storage_stats": stats}
```

`create` / `status` / `close` are **not** actions: `run` creates the session, `GET /api/sessions/{sid}` is status, the close endpoint is close.

## 📊 Data Models

All scraped data uses Pydantic models in `src/models.py`:

- **Resource** - content, author, analytics, hashtags, platform slug
- **Comment** - comment resource
- **Author** - author information
- **Analytics** - engagement metrics (likes, replies, views, shares, bookmarks, references)

## 🗄️ Data Storage

Every extract action upserts directly into **SQLite** (`data/spider.db`, WAL mode):

- Global dedup by platform id / normalized URL (configurable, `both` by default)
- Each re-capture refreshes `last_seen_at`, bumps `capture_count`, and appends an `analytics_history` snapshot
- `action_runs` records every action execution

```bash
sqlite3 data/spider.db "SELECT pk, platform_name, like_count FROM resources ORDER BY pk DESC LIMIT 10;"
```

## 🛠️ Development

```bash
# Format code
black .

# Type checking
mypy .
```

## 📝 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🤝 Contributing

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

## ⚠️ Disclaimer

This tool is for educational and research purposes only. Please respect the terms of service of the platforms you are scraping.

## 🆚 Comparison with Browser-Use

| Feature | Info-Spider | Browser-Use |
|---------|-------------|-------------|
| **Design Philosophy** | Data scraping framework | AI agent browser automation |
| **Architecture** | C/S model, resident server | Agent mode, one-time tasks |
| **Operation Method** | Predefined Actions per Actor | AI autonomous decision-making |
| **Invocation** | run → invoke actions → close | Python code/CLI |
| **Use Cases** | Continuous data collection | One-time automation tasks |
| **Data Storage** | Built-in SQLite with dedup | No built-in storage |
| **Platform Support** | Twitter, Reddit, PH, Google, Bing | Any website |
| **Cloud Service** | None | Browser Use Cloud |

**Info-Spider** is a **data scraping tool**: optimized for specific social platforms, predefined extraction logic, persistent storage and deduplication, and **Actions constrain the operation space** — results come back structured.

**Browser-Use** is an **AI automation assistant**: universal browser operations with fully autonomous planning, suited to forms, shopping, and one-off automation.

## 🙏 Acknowledgments

- [Playwright](https://playwright.dev/) - Browser automation
- [FastAPI](https://fastapi.tiangolo.com/) - API framework
- [Pydantic](https://pydantic-docs.helpmanual.io/) - Data validation
