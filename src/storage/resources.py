"""
resources 表：全局去重 UPSERT（即存即落库）+ 查询。

去重策略（config.storage.dedup.strategy）：
- none: 总是插入新行
- id:   (id, platform) 命中即更新
- url:  url_normalized 命中即更新
- both: id 或 url 任一命中即更新（默认）

每次命中/插入都会：更新最新互动数据列、capture_count+1（首_capture=1）、
追加一条 analytics_history 快照、用最新评论/话题标签替换旧值。
"""
import json
import logging
from typing import Dict, Any, List, Optional

from src.models import Resource, Analytics, utc_now_iso, platform_slug
from src.url_normalizer import normalize_url
from src.storage.database import Database

logger = logging.getLogger(__name__)

_ANALYTICS_FIELDS = [
    "view_count", "like_count", "reply_count",
    "share_count", "bookmark_count", "referenced_count",
]

_UPDATABLE_COLUMNS = [
    "resource_type", "resource_url", "url_normalized", "resource_content", "description",
    "author_id", "author_name", "author_display_name", "author_url",
    "resource_create_time", "hashtags",
    "view_count", "like_count", "reply_count", "share_count", "bookmark_count", "referenced_count",
    "last_seen_at", "capture_count", "last_session_id", "last_actor", "raw_json",
]


class ResourceStorage:
    def __init__(self, db: Database, dedup_config):
        self.db = db
        self.dedup = dedup_config

    # ---------- 写入 ----------

    def _match_existing_pk(self, cur, r: Resource, platform: str, url_norm: str) -> Optional[int]:
        strategy = self.dedup.strategy
        if strategy == "none":
            return None
        if strategy in ("id", "both") and r.id:
            row = cur.execute(
                "SELECT pk FROM resources WHERE id=? AND platform=?", (r.id, platform)
            ).fetchone()
            if row:
                return row["pk"]
        if strategy in ("url", "both") and url_norm:
            row = cur.execute(
                "SELECT pk FROM resources WHERE url_normalized=? AND url_normalized != ''",
                (url_norm,)
            ).fetchone()
            if row:
                return row["pk"]
        return None

    def _snapshot(self, cur, pk: int, r: Resource, now: str, session_id: str):
        a: Analytics = r.analytics
        cur.execute(
            "INSERT INTO analytics_history (resource_pk, captured_at, session_id, "
            "view_count, like_count, reply_count, share_count, bookmark_count, referenced_count) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (pk, now, session_id,
             a.view_count, a.like_count, a.reply_count,
             a.share_count, a.bookmark_count, a.referenced_count)
        )

    def _replace_comments(self, cur, pk: int, r: Resource):
        cur.execute("DELETE FROM comments WHERE resource_pk=?", (pk,))
        for c in r.comment_resource:
            cur.execute(
                "INSERT OR IGNORE INTO comments (resource_pk, comment_id, author_name, content, "
                "like_count, created_time, raw_json) VALUES (?,?,?,?,?,?,?)",
                (pk, c.id, c.resource_author_name, c.resource_content,
                 c.analytics.like_count, c.resource_create_time, c.model_dump_json())
            )

    def _replace_hashtags(self, cur, pk: int, r: Resource):
        cur.execute("DELETE FROM hashtags WHERE resource_pk=?", (pk,))
        for tag in r.hashtags:
            if tag:
                cur.execute(
                    "INSERT OR IGNORE INTO hashtags (resource_pk, tag) VALUES (?,?)", (pk, tag)
                )

    def _prune_history(self, cur, ttl_days: int):
        if ttl_days <= 0:
            return
        cur.execute(
            "DELETE FROM analytics_history WHERE captured_at < "
            "datetime('now', ?)",
            (f"-{ttl_days} days",)
        )

    def _upsert_sync(self, resources: List[Resource], session_id: str, actor: str) -> Dict[str, Any]:
        now = utc_now_iso()
        added = updated = skipped = 0
        with self.db.lock:
            cur = self.db.conn.cursor()
            try:
                for r in resources:
                    platform = platform_slug(r.resource_platform)
                    url_norm = ""
                    if self.dedup.url_normalize and r.resource_url:
                        url_norm = normalize_url(r.resource_url) or ""

                    pk = self._match_existing_pk(cur, r, platform, url_norm)
                    if pk is not None:
                        # 更新已有资源（最新值覆盖 + capture_count+1）
                        row = cur.execute(
                            "SELECT capture_count FROM resources WHERE pk=?", (pk,)
                        ).fetchone()
                        sets = ", ".join(f"{c}=?" for c in _UPDATABLE_COLUMNS)
                        values = [
                            r.resource_type, r.resource_url, url_norm, r.resource_content, r.description,
                            "",  # author_id 在 Resource 上没有独立字段（完整作者信息在 raw_json）
                            r.resource_author_name, r.resource_author_display_name, r.resource_author_url,
                            r.resource_create_time,
                            json.dumps(r.hashtags, ensure_ascii=False),
                            r.analytics.view_count, r.analytics.like_count, r.analytics.reply_count,
                            r.analytics.share_count, r.analytics.bookmark_count, r.analytics.referenced_count,
                            now, (row["capture_count"] if row else 0) + 1, session_id, actor,
                            r.model_dump_json(),
                        ]
                        cur.execute(f"UPDATE resources SET {sets} WHERE pk=?", (*values, pk))
                        self._snapshot(cur, pk, r, now, session_id)
                        self._replace_comments(cur, pk, r)
                        self._replace_hashtags(cur, pk, r)
                        updated += 1
                    else:
                        cur.execute(
                            "INSERT INTO resources (id, platform, platform_name, resource_type, "
                            "resource_url, url_normalized, resource_content, description, "
                            "author_id, author_name, author_display_name, author_url, "
                            "resource_create_time, hashtags, "
                            "view_count, like_count, reply_count, share_count, bookmark_count, referenced_count, "
                            "first_seen_at, last_seen_at, capture_count, last_session_id, last_actor, raw_json) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (
                                r.id, platform, r.resource_platform, r.resource_type,
                                r.resource_url, url_norm, r.resource_content, r.description,
                                "", r.resource_author_name, r.resource_author_display_name, r.resource_author_url,
                                r.resource_create_time,
                                json.dumps(r.hashtags, ensure_ascii=False),
                                r.analytics.view_count, r.analytics.like_count, r.analytics.reply_count,
                                r.analytics.share_count, r.analytics.bookmark_count, r.analytics.referenced_count,
                                now, now, 1, session_id, actor,
                                r.model_dump_json(),
                            )
                        )
                        pk = cur.lastrowid
                        self._snapshot(cur, pk, r, now, session_id)
                        self._replace_comments(cur, pk, r)
                        self._replace_hashtags(cur, pk, r)
                        added += 1

                self._prune_history(cur, self.dedup.ttl_days)
                self.db.conn.commit()
            except Exception:
                self.db.conn.rollback()
                raise
            finally:
                cur.close()

        logger.info(f"[storage] save_resources: added={added}, updated={updated}, skipped={skipped}")
        return {"total": len(resources), "added": added, "updated": updated, "skipped": skipped}

    async def save_resources(self, resources: List[Resource], session_id: str, actor: str) -> Dict[str, Any]:
        """落库入口（即存即落库：actor 每次 extract 后调用）"""
        import asyncio
        if not resources:
            return {"total": 0, "added": 0, "updated": 0, "skipped": 0}
        return await asyncio.to_thread(self._upsert_sync, resources, session_id, actor)

    # ---------- 查询 ----------

    def _row_to_summary(self, row) -> Dict[str, Any]:
        return {
            "pk": row["pk"],
            "id": row["id"],
            "platform": row["platform"],
            "platform_name": row["platform_name"],
            "resource_type": row["resource_type"],
            "url": row["resource_url"],
            "content": row["resource_content"],
            "description": row["description"],
            "author": {
                "name": row["author_name"],
                "display_name": row["author_display_name"],
                "url": row["author_url"],
            },
            "hashtags": json.loads(row["hashtags"] or "[]"),
            "created": row["resource_create_time"],
            "first_seen_at": row["first_seen_at"],
            "last_seen_at": row["last_seen_at"],
            "capture_count": row["capture_count"],
            "analytics": {
                "views": row["view_count"], "likes": row["like_count"],
                "replies": row["reply_count"], "shares": row["share_count"],
                "bookmarks": row["bookmark_count"], "references": row["referenced_count"],
            },
        }

    async def query(self, platform: Optional[str] = None, actor: Optional[str] = None,
                    q: Optional[str] = None, sort: str = "last_seen",
                    resource_type: Optional[str] = None,
                    limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        import asyncio
        return await asyncio.to_thread(
            self._query_sync, platform, actor, q, sort, resource_type, limit, offset
        )

    def _query_sync(self, platform, actor, q, sort, resource_type, limit, offset) -> Dict[str, Any]:
        where, args = [], []
        if platform:
            where.append("platform=?"); args.append(platform)
        if actor:
            where.append("last_actor=?"); args.append(actor)
        if resource_type:
            where.append("resource_type=?"); args.append(resource_type)
        if q:
            where.append("(resource_content LIKE ? OR description LIKE ? OR author_name LIKE ?)")
            args.extend([f"%{q}%"] * 3)
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""

        order = {
            "last_seen": "last_seen_at DESC",
            "created": "resource_create_time DESC",
            "likes": "like_count DESC",
            "views": "view_count DESC",
        }.get(sort, "last_seen_at DESC")

        with self.db.lock:
            cur = self.db.conn.cursor()
            total = cur.execute(f"SELECT COUNT(*) c FROM resources {where_sql}", args).fetchone()["c"]
            rows = cur.execute(
                f"SELECT * FROM resources {where_sql} ORDER BY {order} LIMIT ? OFFSET ?",
                (*args, limit, offset)
            ).fetchall()
            cur.close()

        return {
            "total": total,
            "items": [self._row_to_summary(r) for r in rows],
            "limit": limit, "offset": offset,
        }

    async def get_detail(self, pk: int) -> Optional[Dict[str, Any]]:
        import asyncio
        return await asyncio.to_thread(self._detail_sync, pk)

    async def daily(self, days: int = 30) -> Dict[str, Any]:
        import asyncio
        return await asyncio.to_thread(self.daily_sync, days)

    def _detail_sync(self, pk: int) -> Optional[Dict[str, Any]]:
        with self.db.lock:
            cur = self.db.conn.cursor()
            row = cur.execute("SELECT * FROM resources WHERE pk=?", (pk,)).fetchone()
            if not row:
                cur.close()
                return None
            history = cur.execute(
                "SELECT captured_at, session_id, view_count, like_count, reply_count, "
                "share_count, bookmark_count, referenced_count "
                "FROM analytics_history WHERE resource_pk=? ORDER BY captured_at ASC", (pk,)
            ).fetchall()
            comments = cur.execute(
                "SELECT comment_id, author_name, content, like_count, created_time "
                "FROM comments WHERE resource_pk=? ORDER BY id ASC", (pk,)
            ).fetchall()
            cur.close()

        detail = self._row_to_summary(row)
        detail["raw"] = json.loads(row["raw_json"])
        detail["history"] = [dict(h) for h in history]
        detail["comments"] = [dict(c) for c in comments]
        return detail

    def daily_sync(self, days: int = 30) -> Dict[str, Any]:
        """近 N 天按平台分组的每日入库量：{date: {platform: count}}（给 Web UI 趋势图）"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            rows = cur.execute(
                "SELECT date(first_seen_at) d, platform, COUNT(*) c FROM resources "
                "WHERE first_seen_at >= date('now', ?) GROUP BY d, platform",
                (f"-{days - 1} days",),
            ).fetchall()
            cur.close()
        daily: Dict[str, Dict[str, int]] = {}
        for r in rows:
            daily.setdefault(r["d"], {})[r["platform"]] = r["c"]
        return {"days": days, "daily": daily}

    def stats_sync(self) -> Dict[str, Any]:
        with self.db.lock:
            cur = self.db.conn.cursor()
            total = cur.execute("SELECT COUNT(*) c FROM resources").fetchone()["c"]
            by_platform = {
                r["platform"]: r["c"]
                for r in cur.execute(
                    "SELECT platform, COUNT(*) c FROM resources GROUP BY platform ORDER BY c DESC"
                ).fetchall()
            }
            by_actor = {
                r["last_actor"]: r["c"]
                for r in cur.execute(
                    "SELECT last_actor, COUNT(*) c FROM resources GROUP BY last_actor ORDER BY c DESC"
                ).fetchall()
            }
            week = cur.execute(
                "SELECT COUNT(*) c FROM resources WHERE first_seen_at >= datetime('now', '-7 days')"
            ).fetchone()["c"]
            prev_week = cur.execute(
                "SELECT COUNT(*) c FROM resources WHERE first_seen_at >= datetime('now', '-14 days') "
                "AND first_seen_at < datetime('now', '-7 days')"
            ).fetchone()["c"]
            likes = cur.execute("SELECT COALESCE(SUM(like_count),0) s FROM resources").fetchone()["s"]
            runs_today = cur.execute(
                "SELECT COUNT(*) c FROM action_runs WHERE started_at >= datetime('now', '-1 days')"
            ).fetchone()["c"]
            cur.close()

        return {
            "total": total,
            "by_platform": by_platform,
            "by_actor": by_actor,
            "this_week": week,
            "prev_week": prev_week,
            "total_likes": likes,
            "runs_recent": runs_today,
        }
