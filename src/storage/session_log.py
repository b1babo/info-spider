"""sessions 表：会话实体落库——run 建、close 收。

内存 Session 对象不持久化（重启即失效），这里存的是它的元数据轨迹；
resources.first_session_id / action_runs.session_id / analytics_history.session_id
都以 session_id 指向本表。"""
import json
import logging
from typing import Dict, Any, Optional

from src.storage.database import Database

logger = logging.getLogger(__name__)


class SessionLog:
    def __init__(self, db: Database):
        self.db = db

    def _open_sync(self, session_id: str, actor: str, profile: str, mode: str,
                   url: str, run_params: Dict[str, Any], created_at: str, status: str = "run"):
        with self.db.lock:
            cur = self.db.conn.cursor()
            cur.execute(
                "INSERT OR REPLACE INTO sessions "
                "(session_id, actor, profile, mode, url, run_params, created_at, closed_at, status) "
                "VALUES (?,?,?,?,?,?,?,?,NULL)",
                (session_id, actor, profile or "", mode or "", url or "",
                 json.dumps(run_params or {}, ensure_ascii=False), created_at, status)
            )
            self.db.conn.commit()
            cur.close()

    async def record_open(self, session_id: str, actor: str, profile: str, mode: str,
                          url: str, run_params: Dict[str, Any], created_at: str,
                          status: str = "run"):
        import asyncio
        await asyncio.to_thread(
            self._open_sync, session_id, actor, profile, mode, url, run_params, created_at, status
        )

    def _close_sync(self, session_id: str, closed_at: str, status: str):
        with self.db.lock:
            cur = self.db.conn.cursor()
            cur.execute(
                "UPDATE sessions SET closed_at=?, status=? WHERE session_id=?",
                (closed_at, status, session_id)
            )
            self.db.conn.commit()
            cur.close()

    async def record_close(self, session_id: str, closed_at: str, status: str = "closed"):
        import asyncio
        await asyncio.to_thread(self._close_sync, session_id, closed_at, status)

    def _history_sync(self, limit: int, offset: int) -> Dict[str, Any]:
        """会话清单（sessions 表实存行）+ LEFT JOIN action_runs 汇总执行统计。
        0-action 会话（run 后没调过 action）也有行：统计为 0、时间为 NULL。"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            rows = cur.execute(
                "SELECT s.session_id, s.actor, s.profile, s.mode, s.url, s.run_params, "
                "s.created_at, s.closed_at, s.status, "
                "COUNT(r.id) AS run_count, "
                "MIN(r.started_at) AS first_run_at, MAX(r.started_at) AS last_run_at, "
                "SUM(COALESCE(r.total, 0)) AS total_collected, "
                "SUM(COALESCE(r.added, 0)) AS total_added, "
                "SUM(COALESCE(r.skipped, 0)) AS total_skipped, "
                "SUM(CASE WHEN r.status = 'error' THEN 1 ELSE 0 END) AS error_count "
                "FROM sessions s LEFT JOIN action_runs r ON r.session_id = s.session_id "
                "GROUP BY s.session_id "
                "ORDER BY s.created_at DESC, s.session_id LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            total = cur.execute("SELECT COUNT(*) AS n FROM sessions").fetchone()["n"]
            cur.close()
        items = []
        for r in rows:
            d = dict(r)
            d["run_params"] = json.loads(d.pop("run_params") or "{}")
            items.append(d)
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    async def history(self, limit: int = 50, offset: int = 0):
        import asyncio
        return await asyncio.to_thread(self._history_sync, limit, offset)
