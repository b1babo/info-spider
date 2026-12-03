"""SQLite 连接与 schema 初始化（WAL 模式，单连接 + 锁）"""
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS resources (
    pk                    INTEGER PRIMARY KEY AUTOINCREMENT,
    id                    TEXT NOT NULL DEFAULT '',        -- 平台原生 id / 库内派生 id（kw_<hash> 等），去重键①
    platform              TEXT NOT NULL DEFAULT '',        -- slug: x / reddit / product_hunt ...
    resource_type         TEXT NOT NULL,                   -- 必填枚举，无默认值（见 docs/schema-design.md）
    resource_url          TEXT NOT NULL DEFAULT '',
    url_normalized        TEXT NOT NULL DEFAULT '',        -- 去重键②
    resource_content      TEXT NOT NULL DEFAULT '',
    description           TEXT NOT NULL DEFAULT '',
    author_name           TEXT NOT NULL DEFAULT '',
    author_display_name   TEXT NOT NULL DEFAULT '',
    author_url            TEXT NOT NULL DEFAULT '',
    resource_create_time  TEXT,
    hashtags              TEXT NOT NULL DEFAULT '',        -- json array（只装真标签：Flair/topics）
    -- 关系（正向 id 数组，指向本表 pk；UPDATE 永不覆盖，只能增量追加）
    output_ids            TEXT NOT NULL DEFAULT '[]',      -- 关系①：本资源产出过的资源 pk
    comment_ids           TEXT NOT NULL DEFAULT '[]',      -- 关系②：评论资源的 pk
    conditions            TEXT NOT NULL DEFAULT '{}',      -- 生我时的搜索条件 json
    -- 最新互动数据（每次抓取覆盖，快照在 analytics_history）
    view_count            INTEGER NOT NULL DEFAULT 0,
    like_count            INTEGER NOT NULL DEFAULT 0,
    reply_count           INTEGER NOT NULL DEFAULT 0,
    share_count           INTEGER NOT NULL DEFAULT 0,
    bookmark_count        INTEGER NOT NULL DEFAULT 0,
    referenced_count      INTEGER NOT NULL DEFAULT 0,
    rank                  INTEGER NOT NULL DEFAULT 0,        -- 搜索结果位置（SERP rank），非搜索类恒 0
    -- 抓取轨迹
    first_seen_at         TEXT NOT NULL,
    last_seen_at          TEXT NOT NULL,
    capture_count         INTEGER NOT NULL DEFAULT 1,
    last_session_id       TEXT NOT NULL DEFAULT '',
    last_actor            TEXT NOT NULL DEFAULT '',
    raw_json              TEXT NOT NULL                    -- 完整 Resource（resource_links/is_pinned 等只存这里，不设列）
);
-- id 不设 UNIQUE：关键词 kw_<hash> 需要跨 platform 命中同一条（词谱系），
-- 去重由代码按 (platform,id) → 全局 id → url 三级匹配负责
CREATE INDEX IF NOT EXISTS idx_resources_id        ON resources(id);
CREATE INDEX IF NOT EXISTS idx_resources_platform  ON resources(platform);
CREATE INDEX IF NOT EXISTS idx_resources_url_norm  ON resources(url_normalized);
CREATE INDEX IF NOT EXISTS idx_resources_last_seen ON resources(last_seen_at);
CREATE INDEX IF NOT EXISTS idx_resources_likes     ON resources(like_count);
CREATE INDEX IF NOT EXISTS idx_resources_type      ON resources(resource_type);

CREATE TABLE IF NOT EXISTS analytics_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_pk  INTEGER NOT NULL REFERENCES resources(pk) ON DELETE CASCADE,
    captured_at  TEXT NOT NULL,
    session_id   TEXT NOT NULL DEFAULT '',
    view_count   INTEGER NOT NULL DEFAULT 0,
    like_count   INTEGER NOT NULL DEFAULT 0,
    reply_count  INTEGER NOT NULL DEFAULT 0,
    share_count  INTEGER NOT NULL DEFAULT 0,
    bookmark_count INTEGER NOT NULL DEFAULT 0,
    referenced_count INTEGER NOT NULL DEFAULT 0,
    rank         INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_history_resource ON analytics_history(resource_pk);
CREATE INDEX IF NOT EXISTS idx_history_captured ON analytics_history(captured_at);

-- comments 表已废除（2026-12 schema 定稿）：评论也是资源，直接入 resources 主表
-- （resource_type='comment'），父资源用 comment_ids 数组引用；楼中楼走评论自身 output_ids

CREATE TABLE IF NOT EXISTS hashtags (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_pk  INTEGER NOT NULL REFERENCES resources(pk) ON DELETE CASCADE,
    tag          TEXT NOT NULL,
    UNIQUE(resource_pk, tag)
);
CREATE INDEX IF NOT EXISTS idx_hashtags_tag ON hashtags(tag);

CREATE TABLE IF NOT EXISTS action_runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT NOT NULL,
    actor        TEXT NOT NULL,
    action       TEXT NOT NULL,
    params_json  TEXT NOT NULL DEFAULT '{}',
    started_at   TEXT NOT NULL,
    duration_ms  INTEGER NOT NULL DEFAULT 0,
    total        INTEGER,
    added        INTEGER,
    skipped      INTEGER,
    status       TEXT NOT NULL DEFAULT 'success',
    error        TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_session ON action_runs(session_id);
CREATE INDEX IF NOT EXISTS idx_runs_started ON action_runs(started_at);
"""


class Database:
    """进程内单连接 SQLite（WAL）。阻塞操作由上层用 asyncio.to_thread 包裹。"""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    @property
    def lock(self) -> threading.Lock:
        return self._lock

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    def close(self):
        with self._lock:
            try:
                self._conn.commit()
                self._conn.close()
            except Exception:
                pass
