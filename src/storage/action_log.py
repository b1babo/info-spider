"""action_runs 表：每次 action 执行的记录（原 task_runs 概念，跟着 session 走）"""
import json
import logging
from typing import Dict, Any, Optional

from src.storage.database import Database

logger = logging.getLogger(__name__)


class ActionLog:
    def __init__(self, db: Database):
        self.db = db

    def _record_sync(self, session_id, actor, action, params, started_at, duration_ms,
                     status, error, storage_stats):
        stats = storage_stats or {}
        with self.db.lock:
            cur = self.db.conn.cursor()
            cur.execute(
                "INSERT INTO action_runs (session_id, actor, action, params_json, started_at, "
                "duration_ms, total, added, skipped, status, error) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (session_id, actor, action, json.dumps(params or {}, ensure_ascii=False),
                 started_at, duration_ms,
                 stats.get("total"), stats.get("added"), stats.get("skipped"),
                 status, error)
            )
            self.db.conn.commit()
            cur.close()

    async def record(self, session_id: str, actor: str, action: str, params: Dict[str, Any],
                     started_at: str, duration_ms: int, status: str = "success",
                     error: Optional[str] = None, storage_stats: Optional[Dict] = None):
        import asyncio
        await asyncio.to_thread(
            self._record_sync, session_id, actor, action, params, started_at,
            duration_ms, status, error, storage_stats
        )

    def _query_sync(self, session_id, actor, action, limit, offset):
        where, args = [], []
        if session_id:
            where.append("session_id=?"); args.append(session_id)
        if actor:
            where.append("actor=?"); args.append(actor)
        if action:
            where.append("action=?"); args.append(action)
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        with self.db.lock:
            cur = self.db.conn.cursor()
            rows = cur.execute(
                f"SELECT * FROM action_runs {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
                (*args, limit, offset)
            ).fetchall()
            cur.close()
        out = []
        for r in rows:
            d = dict(r)
            d["params"] = json.loads(d.pop("params_json") or "{}")
            out.append(d)
        return {"items": out, "limit": limit, "offset": offset}

    async def query(self, session_id: Optional[str] = None, actor: Optional[str] = None,
                    action: Optional[str] = None, limit: int = 50, offset: int = 0):
        import asyncio
        return await asyncio.to_thread(
            self._query_sync, session_id, actor, action, limit, offset
        )

    def _history_sync(self, limit, offset):
        """按 session_id 聚合的历史会话视图（session 本身不持久化，执行记录在）"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            rows = cur.execute(
                "SELECT session_id, MAX(actor) AS actor, COUNT(*) AS run_count, "
                "MIN(started_at) AS first_run_at, MAX(started_at) AS last_run_at, "
                "SUM(COALESCE(total, 0)) AS total_collected, "
                "SUM(COALESCE(added, 0)) AS total_added, "
                "SUM(COALESCE(skipped, 0)) AS total_skipped, "
                "SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS error_count "
                "FROM action_runs GROUP BY session_id "
                "ORDER BY MAX(started_at) DESC, session_id LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            total = cur.execute(
                "SELECT COUNT(DISTINCT session_id) AS n FROM action_runs"
            ).fetchone()["n"]
            cur.close()
        return {"items": [dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}

    async def history(self, limit: int = 50, offset: int = 0):
        import asyncio
        return await asyncio.to_thread(self._history_sync, limit, offset)

    def actor_stats_sync(self) -> Dict[str, Any]:
        """能力健康度：按 actor 聚合执行次数/失败/耗时/抓取·入库·去重量"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            rows = cur.execute(
                "SELECT actor, COUNT(*) runs, "
                "SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) errors, "
                "CAST(AVG(duration_ms) AS INTEGER) avg_ms, "
                "SUM(COALESCE(total, 0)) total, SUM(COALESCE(added, 0)) added, "
                "SUM(COALESCE(skipped, 0)) skipped, "
                "MIN(started_at) first_at, MAX(started_at) last_at "
                "FROM action_runs GROUP BY actor ORDER BY runs DESC"
            ).fetchall()
            cur.close()
        return {"items": [dict(r) for r in rows]}

    async def actor_stats(self) -> Dict[str, Any]:
        import asyncio
        return await asyncio.to_thread(self.actor_stats_sync)
