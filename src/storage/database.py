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
    first_session_id      TEXT NOT NULL DEFAULT '',        -- 建档会话（仅 INSERT 写入，UPDATE 永不覆盖）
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

-- 会话实体：内存 Session 对象依旧不持久化（重启即失效），这里落的是它的
-- 元数据轨迹——run 时 INSERT，close 时 UPDATE 收口；resources.first_session_id /
-- action_runs.session_id / analytics_history.session_id 都指向本表 session_id
CREATE TABLE IF NOT EXISTS sessions (
    session_id   TEXT PRIMARY KEY,
    actor        TEXT NOT NULL,
    profile      TEXT NOT NULL DEFAULT '',
    mode         TEXT NOT NULL DEFAULT '',
    url          TEXT NOT NULL DEFAULT '',     -- run 入口 URL（api 模式常为空）
    run_params   TEXT NOT NULL DEFAULT '{}',   -- run 初始化参数 json
    created_at   TEXT NOT NULL,
    closed_at    TEXT,
    status       TEXT NOT NULL DEFAULT 'run'   -- run | closed | error
);
CREATE INDEX IF NOT EXISTS idx_sessions_created ON sessions(created_at);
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
            self._migrate()
            self._conn.commit()

    def _migrate(self):
        """存量库升级（幂等）：resources 补 first_session_id 列；从
        analytics_history 最早一条快照回填建档会话（INSERT 必写快照，其
        session_id 即建档会话；comment 类型无快照，COALESCE 兜底保持空 =
        归属未知）。回填与索引无条件执行：只补空值行，重复启动无副作用。
        （索引不能放 SCHEMA——老库补列前建索引会报 no such column。）"""
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(resources)").fetchall()}
        if "first_session_id" not in cols:
            self._conn.execute(
                "ALTER TABLE resources ADD COLUMN first_session_id TEXT NOT NULL DEFAULT ''"
            )
        self._conn.execute(
            "UPDATE resources SET first_session_id = COALESCE("
            "(SELECT h.session_id FROM analytics_history h WHERE h.resource_pk = resources.pk "
            " ORDER BY h.id ASC LIMIT 1), '') "
            "WHERE first_session_id = ''"
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_resources_1st_sess ON resources(first_session_id)"
        )
        # 老会话回填：action_runs 有痕迹但 sessions 表没行的（建表前的历史）——
        # run 参数 / profile / 入口 URL 推不回来，留空；结束时间未知，状态记 closed
        self._conn.execute(
            "INSERT OR IGNORE INTO sessions (session_id, actor, profile, mode, url, run_params, created_at, closed_at, status) "
            "SELECT session_id, MAX(actor), '', '', '', '{}', MIN(started_at), NULL, 'closed' "
            "FROM action_runs GROUP BY session_id"
        )
        # 重启即全部失效：收口上次进程遗留的 run 状态行（error 是终态，不动）
        self._conn.execute("UPDATE sessions SET status='closed' WHERE status='run'")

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
