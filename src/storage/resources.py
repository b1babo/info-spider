"""
resources 表：全局去重 UPSERT（即存即落库）+ 查询 + 谱系。

关系模型（docs/schema-design.md）：资源间的全部联系 = 两个正向 id 数组
- output_ids  关系①：本资源产出过的资源 pk（词生词、查询→结果、页→章节、推文→回复、楼中楼）
- comment_ids 关系②：评论资源的 pk（评论也是资源，直接入主表）
数组永不覆盖、只增量追加；反向查询（谁产出我）用 json_each 扫描。

去重策略（config.storage.dedup.strategy），三级匹配：
- none: 总是插入新行
- id:   (id, platform) → 全局 id（关键词 kw_<hash> 跨平台命中，词谱系串联）
- url:  url_normalized 命中即更新
- both: id 或 url 任一命中即更新（默认）

每次命中/插入都会：更新最新互动数据列、capture_count+1（首抓=1）、
追加一条 analytics_history 快照（comment 类型跳过，以免刷屏）、刷新真标签。
"""
import html
import json
import logging
import re
from collections import Counter
from typing import Dict, Any, List, Optional

from src.models import Resource, Analytics, utc_now_iso, platform_slug
from src.url_normalizer import normalize_url
from src.storage.database import Database

logger = logging.getLogger(__name__)

# UPDATE 分支逐列覆盖（见 _upsert_one 的 update_values）；output_ids / comment_ids
# 不在其中 —— 数组只通过 _append_ids 增量追加，重复抓取永不覆盖既有关系；
# hashtags 抓到空数组时也跳过（保留人工编辑）

# —— 关键词词频（词云）分词器：英文单词 + 中文 bigram，共用一份停用词 ——
_KW_WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9+#./_-]*")
_KW_CJK_RE = re.compile(r"[一-鿿]+")
# 中文 bigram 内含虚词字即丢弃（词云去噪：的/了/是/在/和…）
_KW_CJK_STOP = set("的了是在和与或你就也都个上下里中把被到又且然后从所以因为但是要不想没我们她它这那很太")
_KW_EN_STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "be",
    "with", "as", "by", "at", "from", "this", "that", "it", "its", "you", "your",
    "we", "our", "not", "how", "what", "why", "will", "can", "all", "more", "most",
    "other", "than", "then", "use", "used", "using", "was", "were", "been", "they",
    "them", "their", "he", "she", "his", "her", "has", "have", "had", "do", "does",
    "did", "about", "up", "out", "if", "no", "so", "but", "just", "into", "over",
    "after", "before", "when", "who", "which", "there", "here", "get", "got",
    "these", "those", "any", "each", "such", "also", "new", "now", "some",
    "don", "doesn", "didn", "won", "couldn", "shouldn", "ll", "ve", "would",
    # 采集语境高频噪声
    "http", "https", "www", "com", "html", "amp", "one", "two", "s", "t", "re",
}


class ResourceStorage:
    def __init__(self, db: Database, dedup_config):
        self.db = db
        self.dedup = dedup_config

    # ---------- 写入 ----------

    def _match_existing_pk(self, cur, r: Resource, platform: str, url_norm: str) -> Optional[int]:
        """三级匹配：(platform,id) → 全局 id → url_normalized"""
        strategy = self.dedup.strategy
        if strategy == "none":
            return None
        if strategy in ("id", "both") and r.id:
            row = cur.execute(
                "SELECT pk FROM resources WHERE id=? AND platform=?", (r.id, platform)
            ).fetchone()
            if row:
                return row["pk"]
            # 全局 id 兜底：同一关键词在 suggest/search/trends 建档命中同一条
            row = cur.execute(
                "SELECT pk FROM resources WHERE id=? AND id != '' AND "
                "resource_type IN ('keyword','keyword_trend') LIMIT 1", (r.id,)
            ).fetchone()
            if row:
                return row["pk"]
        # url 兜底只对无 id 的资源开放（如 hot_topic 靠 URL 去重）。
        # 有 id 的资源禁走 url 层：page/page_section 故意共享页面 URL、
        # reddit 评论用作者主页当 URL——按 url 合并会把不同资源错并成一行
        if strategy in ("url", "both") and url_norm and not r.id:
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
            "view_count, like_count, reply_count, share_count, bookmark_count, referenced_count, rank) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (pk, now, session_id,
             a.view_count, a.like_count, a.reply_count,
             a.share_count, a.bookmark_count, a.referenced_count, a.rank)
        )

    def _append_ids(self, cur, pk: int, column: str, new_pks: List[int]):
        """向 output_ids / comment_ids 追加 pk（已含则跳过；数组永不覆盖）"""
        new_pks = [p for p in new_pks if p]
        if not new_pks:
            return
        row = cur.execute(f"SELECT {column} FROM resources WHERE pk=?", (pk,)).fetchone()
        existing = json.loads(row[0] or "[]") if row else []
        merged = existing + [p for p in new_pks if p not in existing]
        if merged != existing:
            cur.execute(f"UPDATE resources SET {column}=? WHERE pk=?", (json.dumps(merged), pk))

    def _replace_hashtags(self, cur, pk: int, r: Resource, is_new: bool = True):
        """重建 hashtag 索引行。抓到空标签且非新增时跳过——保留现值（可能是人工编辑）"""
        if not is_new and not r.hashtags:
            return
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

    def _upsert_sync(self, resources: List[Resource], session_id: str, actor: str,
                     parent_resource=None, relation: Optional[str] = None) -> Dict[str, Any]:
        """写入编排（docs/schema-design.md 第六节）：
        1. 输入建档（若采集的输入是"内容"）：先 upsert 父资源 → 得父 pk（可多个，如 compare_keywords）
        2. 产出行逐条 upsert（嵌套评论在 _upsert_one 内递归展开）
        3. 每个父资源的关系数组追加全部子项 pk（已含则跳过）；
           relation="comment" 显式声明对话关系（X 回复），缺省按子项类型路由"""
        now = utc_now_iso()
        skipped = 0
        parents: List[Resource] = []
        if parent_resource is None:
            parents = []
        elif isinstance(parent_resource, list):
            parents = list(parent_resource)
        else:
            parents = [parent_resource]

        with self.db.lock:
            cur = self.db.conn.cursor()
            try:
                counts = {"added": 0, "updated": 0}
                parent_pks: List[int] = []
                for p in parents:
                    parent_pks.append(self._upsert_one(cur, p, session_id, actor, now, counts))

                child_pks: List[int] = []
                for r in resources:
                    child_pks.append(self._upsert_one(cur, r, session_id, actor, now, counts))

                related_col = "comment_ids" if relation == "comment" else "output_ids"
                for parent_pk in parent_pks:
                    self._append_ids(cur, parent_pk, related_col,
                                     [p for p in child_pks if p != parent_pk])

                added, updated = counts["added"], counts["updated"]
                self._prune_history(cur, self.dedup.ttl_days)
                self.db.conn.commit()
            except Exception:
                self.db.conn.rollback()
                raise
            finally:
                cur.close()

        logger.info(f"[storage] save_resources: added={added}, updated={updated}, skipped={skipped}")
        return {"total": len(resources), "added": added, "updated": updated, "skipped": skipped}

    def _upsert_one(self, cur, r: Resource, session_id: str, actor: str, now: str,
                    counts: Dict[str, int]) -> int:
        """单个资源 upsert（含嵌套评论递归展开），返回该资源的 pk；
        新插入/更新计数累加进 counts（嵌套行也计入）。

        嵌套 comment_resource 先递归展开入库（评论也是资源）：
        - 本资源自身是 comment → 嵌套的是楼中楼，子 pk 进其 output_ids
        - 其他类型 → 嵌套的是评论，子 pk 进其 comment_ids"""
        related_col = "output_ids" if r.resource_type == "comment" else "comment_ids"
        seen_pks: set = set()
        ordered_pks: List[int] = []
        for c in (r.comment_resource or []):
            cpk = self._upsert_one(cur, c, session_id, actor, now, counts)
            # actor 侧的树可能含重复/自引用节点（如同一评论出现在多处）：
            # 顺序去重，pk 落定后统一滤自身
            if cpk and cpk not in seen_pks:
                seen_pks.add(cpk)
                ordered_pks.append(cpk)

        platform = platform_slug(r.resource_platform)
        url_norm = ""
        if self.dedup.url_normalize and r.resource_url:
            url_norm = normalize_url(r.resource_url) or ""

        pk = self._match_existing_pk(cur, r, platform, url_norm)
        if pk is not None:
            # 更新已有资源（最新值覆盖 + capture_count+1；数组不动）
            row = cur.execute(
                "SELECT capture_count, resource_type, length(resource_content) AS content_len "
                "FROM resources WHERE pk=?", (pk,)
            ).fetchone()
            new_type = r.resource_type
            old_type = row["resource_type"] if row else ""
            # tweet → article 允许升级覆盖，反向不降级（二者同源，id 相同）
            if old_type == "article" and new_type == "tweet":
                new_type = "article"
            # 内容防降级：article 行不被更短正文覆盖——列表/时间线里的文章卡片只有
            # 标题+摘要壳（推文壳更是只剩 t.co 链接），全文靠详情接口逐篇抓；
            # 更长正文（逐篇重抓/补抓全文）照常覆盖
            keep_old_content = (old_type == "article"
                                and len(r.resource_content or "") <= (row["content_len"] if row else 0))
            if keep_old_content:
                logger.info(f"[storage] article pk={pk} 新正文不比现文长，跳过内容覆盖"
                            f"（现 {row['content_len']} 字符，新 {len(r.resource_content or '')} 字符）")
            update_values = [
                ("resource_type", new_type),
                ("resource_url", r.resource_url),
                ("url_normalized", url_norm),
                *([] if keep_old_content else [
                    ("resource_content", r.resource_content),
                    ("description", r.description),
                ]),
                ("author_name", r.resource_author_name),
                ("author_display_name", r.resource_author_display_name),
                ("author_url", r.resource_author_url),
                ("resource_create_time", r.resource_create_time),
                # 抓到空标签不覆盖 hashtags：保留现值（可能是人工编辑）
                *([] if not r.hashtags else
                  [("hashtags", json.dumps(r.hashtags, ensure_ascii=False))]),
                ("conditions", json.dumps(r.conditions or {}, ensure_ascii=False)),
                ("view_count", r.analytics.view_count),
                ("like_count", r.analytics.like_count),
                ("reply_count", r.analytics.reply_count),
                ("share_count", r.analytics.share_count),
                ("bookmark_count", r.analytics.bookmark_count),
                ("referenced_count", r.analytics.referenced_count),
                ("rank", r.analytics.rank),
                ("last_seen_at", now),
                ("capture_count", (row["capture_count"] if row else 0) + 1),
                ("last_session_id", session_id),
                ("last_actor", actor),
                ("raw_json", r.model_dump_json()),
            ]
            sets = ", ".join(f"{c}=?" for c, _ in update_values)
            cur.execute(
                f"UPDATE resources SET {sets} WHERE pk=?",
                (*[v for _, v in update_values], pk),
            )
            self._append_ids(cur, pk, related_col,
                             [p for p in ordered_pks if p != pk])
            self._replace_hashtags(cur, pk, r, is_new=False)
            if new_type != "comment":
                self._snapshot(cur, pk, r, now, session_id)
            counts["updated"] += 1
            return pk

        related_json = json.dumps([p for p in ordered_pks if p is not None])
        cur.execute(
            "INSERT INTO resources (id, platform, resource_type, "
            "resource_url, url_normalized, resource_content, description, "
            "author_name, author_display_name, author_url, "
            "resource_create_time, hashtags, output_ids, comment_ids, conditions, "
            "view_count, like_count, reply_count, share_count, bookmark_count, referenced_count, rank, "
            "first_seen_at, last_seen_at, capture_count, first_session_id, last_session_id, last_actor, raw_json) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                r.id, platform, r.resource_type,
                r.resource_url, url_norm, r.resource_content, r.description,
                r.resource_author_name, r.resource_author_display_name, r.resource_author_url,
                r.resource_create_time,
                json.dumps(r.hashtags, ensure_ascii=False),
                related_json if related_col == "output_ids" else "[]",
                related_json if related_col == "comment_ids" else "[]",
                json.dumps(r.conditions or {}, ensure_ascii=False),
                r.analytics.view_count, r.analytics.like_count, r.analytics.reply_count,
                r.analytics.share_count, r.analytics.bookmark_count, r.analytics.referenced_count,
                r.analytics.rank,
                now, now, 1, session_id, session_id, actor,
                r.model_dump_json(),
            )
        )
        pk = cur.lastrowid
        self._replace_hashtags(cur, pk, r)
        if r.resource_type != "comment":
            self._snapshot(cur, pk, r, now, session_id)
        counts["added"] += 1
        return pk

    async def save_resources(self, resources: List[Resource], session_id: str, actor: str,
                             parent_resource=None, relation: Optional[str] = None) -> Dict[str, Any]:
        """落库入口（即存即落库：actor 每次 extract 后调用）。

        parent_resource：本次采集的输入建档（keyword/page/主推文），单父或父列表——
        先落库，产出 pk 追加进其关系数组（词谱系/查询谱系由此串联）。

        relation：子项与父的关系显式声明，缺省按子项类型自动路由
        （comment → comment_ids，其他 → output_ids）。"comment" = 对话类子节点
        （X 回复本体是 tweet 但属对话，挂 comment_ids 而非 output_ids）。"""
        import asyncio
        if not resources and parent_resource is None:
            return {"total": 0, "added": 0, "updated": 0, "skipped": 0}
        return await asyncio.to_thread(
            self._upsert_sync, resources, session_id, actor, parent_resource, relation
        )

    # ---------- 删除 ----------

    def _delete_sync(self, pk: int, cascade: bool) -> Optional[Dict[str, Any]]:
        """删除资源：行 + analytics_history 快照 + hashtags；并把被删 pk 从
        剩余资源的 output_ids / comment_ids 数组中移除（保持数组无死引用）。

        cascade：连同产出与评论（output_ids + comment_ids 的传递闭包）一起删。
        资源不存在返回 None（路由层转 404）。"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            try:
                if not cur.execute("SELECT 1 FROM resources WHERE pk=?", (pk,)).fetchone():
                    return None

                doomed = {pk}
                if cascade:
                    frontier = [pk]
                    while frontier:
                        ph = ",".join("?" * len(frontier))
                        rows = cur.execute(
                            f"SELECT output_ids, comment_ids FROM resources WHERE pk IN ({ph})",
                            frontier,
                        ).fetchall()
                        nxt = set()
                        for row in rows:
                            for col in ("output_ids", "comment_ids"):
                                for p in json.loads(row[col] or "[]"):
                                    if p and p not in doomed:
                                        nxt.add(p)
                        frontier = list(nxt)
                        doomed |= nxt

                ph = ",".join("?" * len(doomed))
                pks = list(doomed)
                cur.execute(f"DELETE FROM resources WHERE pk IN ({ph})", pks)
                cur.execute(f"DELETE FROM analytics_history WHERE resource_pk IN ({ph})", pks)
                cur.execute(f"DELETE FROM hashtags WHERE resource_pk IN ({ph})", pks)

                # 清引用：剩余行的两个数组去掉被删 pk（json_each 定位含引用的行）
                for col in ("output_ids", "comment_ids"):
                    rows = cur.execute(
                        f"SELECT pk, {col} FROM resources WHERE pk IN "
                        f"(SELECT r.pk FROM resources r, json_each(r.{col}) je "
                        f"WHERE je.value IN ({ph}))",
                        pks,
                    ).fetchall()
                    for row in rows:
                        kept = [p for p in json.loads(row[col] or "[]") if p not in doomed]
                        cur.execute(
                            f"UPDATE resources SET {col}=? WHERE pk=?",
                            (json.dumps(kept), row["pk"]),
                        )

                self.db.conn.commit()
                return {"deleted": sorted(doomed), "count": len(doomed)}
            except Exception:
                self.db.conn.rollback()
                raise
            finally:
                cur.close()

    async def delete_resource(self, pk: int, cascade: bool = False) -> Optional[Dict[str, Any]]:
        import asyncio
        return await asyncio.to_thread(self._delete_sync, pk, cascade)

    # ---------- 编辑 ----------

    def _set_hashtags_sync(self, pk: int, tags: List[str]) -> Optional[Dict[str, Any]]:
        """人工编辑标签：写 hashtags 列 + 重建 hashtags 索引表（同一事务）。
        空列表 = 显式清空。抓取侧配合：actor 抓到空标签不会覆盖现值（见 _upsert_one）。"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            try:
                if not cur.execute("SELECT 1 FROM resources WHERE pk=?", (pk,)).fetchone():
                    return None
                cleaned: List[str] = []
                for t in tags:
                    t = (t or "").strip().lstrip("#")
                    if t and t not in cleaned:
                        cleaned.append(t)
                cur.execute("UPDATE resources SET hashtags=? WHERE pk=?", (json.dumps(cleaned), pk))
                cur.execute("DELETE FROM hashtags WHERE resource_pk=?", (pk,))
                for t in cleaned:
                    cur.execute("INSERT OR IGNORE INTO hashtags (resource_pk, tag) VALUES (?,?)", (pk, t))
                self.db.conn.commit()
                return {"pk": pk, "hashtags": cleaned}
            except Exception:
                self.db.conn.rollback()
                raise
            finally:
                cur.close()

    async def set_hashtags(self, pk: int, tags: List[str]) -> Optional[Dict[str, Any]]:
        import asyncio
        return await asyncio.to_thread(self._set_hashtags_sync, pk, tags)

    # ---------- 查询 ----------

    def _row_to_summary(self, row) -> Dict[str, Any]:
        return {
            "pk": row["pk"],
            "id": row["id"],
            "platform": row["platform"],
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
            "output_count": len(json.loads(row["output_ids"] or "[]")),
            "comment_count": len(json.loads(row["comment_ids"] or "[]")),
            "created": row["resource_create_time"],
            "first_seen_at": row["first_seen_at"],
            "last_seen_at": row["last_seen_at"],
            "capture_count": row["capture_count"],
            "first_session_id": row["first_session_id"],
            "analytics": {
                "views": row["view_count"], "likes": row["like_count"],
                "replies": row["reply_count"], "shares": row["share_count"],
                "bookmarks": row["bookmark_count"], "references": row["referenced_count"],
                "rank": row["rank"],
            },
        }

    def _summaries_by_pks(self, cur, pks: List[int]) -> List[Dict[str, Any]]:
        """按给定 pk 顺序取摘要（缺失的跳过）"""
        if not pks:
            return []
        placeholders = ",".join("?" * len(pks))
        rows = cur.execute(
            f"SELECT * FROM resources WHERE pk IN ({placeholders})", pks
        ).fetchall()
        by_pk = {r["pk"]: r for r in rows}
        return [self._row_to_summary(by_pk[pk]) for pk in pks if pk in by_pk]

    def _parent_pks(self, cur, pk: int) -> List[Dict[str, Any]]:
        """反查一跳：谁的 output_ids / comment_ids 里含有我。

        返回 [{"pk": …, "via": "output"|"comment"}]——via 标记关系来源
        （output=派生产出、comment=对话类），UI 据此给父块起正确标题
        （"由以下资源产出" vs "被回复的推文/所属帖子"）。"""
        try:
            rows = cur.execute(
                "SELECT r.pk, 'output' AS via FROM resources r, json_each(r.output_ids) je WHERE je.value=? "
                " UNION "
                " SELECT r.pk, 'comment' AS via FROM resources r, json_each(r.comment_ids) je WHERE je.value=?",
                (pk, pk),
            ).fetchall()
            return [{"pk": r["pk"], "via": r["via"]} for r in rows]
        except Exception:
            # 老版本 SQLite 无 json_each 时退化为空（谱系父块隐藏）
            logger.warning("[storage] json_each 反查失败（SQLite 版本过低？）")
            return []

    async def query(self, platform: Optional[str] = None, actor: Optional[str] = None,
                    q: Optional[str] = None, sort: str = "last_seen",
                    resource_type: Optional[str] = None, author: Optional[str] = None,
                    first_seen_after: Optional[str] = None, first_seen_before: Optional[str] = None,
                    created_after: Optional[str] = None, created_before: Optional[str] = None,
                    min_likes: Optional[int] = None, min_views: Optional[int] = None,
                    min_captures: Optional[int] = None,
                    has_comments: Optional[bool] = None, has_outputs: Optional[bool] = None,
                    session: Optional[str] = None,
                    limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        import asyncio
        return await asyncio.to_thread(
            self._query_sync,
            platform=platform, actor=actor, q=q, sort=sort,
            resource_type=resource_type, author=author,
            first_seen_after=first_seen_after, first_seen_before=first_seen_before,
            created_after=created_after, created_before=created_before,
            min_likes=min_likes, min_views=min_views, min_captures=min_captures,
            has_comments=has_comments, has_outputs=has_outputs,
            session=session,
            limit=limit, offset=offset,
        )

    @staticmethod
    def _time_bound(value: Optional[str], is_before: bool) -> Optional[str]:
        """时间边界归一：纯日期（YYYY-MM-DD）作上界时补到当天末尾，闭区间覆盖全天
        （'...T10:00:00Z' <= '2026-12-03' 字符串比较为假，会漏掉当天数据）"""
        if value and is_before and len(value) == 10:
            return value + "T23:59:59Z"
        return value

    def _query_sync(self, platform, actor, q, sort, resource_type, author,
                    first_seen_after, first_seen_before, created_after, created_before,
                    min_likes, min_views, min_captures, has_comments, has_outputs,
                    session, limit, offset) -> Dict[str, Any]:
        where, args = [], []
        if platform:
            where.append("platform=?"); args.append(platform)
        if actor:
            where.append("last_actor=?"); args.append(actor)
        if session:
            # 会话归属：建档（first，INSERT 写入后不再变）或触达（last，每次覆盖）
            where.append("(first_session_id=? OR last_session_id=?)")
            args.extend([session, session])
        if resource_type:
            # 支持逗号分隔多选：resource_type=keyword,post → IN
            types = [t.strip() for t in resource_type.split(",") if t.strip()]
            if types:
                where.append(f"resource_type IN ({','.join('?' * len(types))})")
                args.extend(types)
        if q:
            where.append("(resource_content LIKE ? OR description LIKE ? OR author_name LIKE ? "
                         "OR author_display_name LIKE ? OR hashtags LIKE ? OR resource_url LIKE ?)")
            args.extend([f"%{q}%"] * 6)
        if author:
            where.append("(author_name LIKE ? OR author_display_name LIKE ?)")
            args.extend([f"%{author}%"] * 2)
        fs_after = self._time_bound(first_seen_after, False)
        fs_before = self._time_bound(first_seen_before, True)
        if fs_after:
            where.append("first_seen_at >= ?"); args.append(fs_after)
        if fs_before:
            where.append("first_seen_at <= ?"); args.append(fs_before)
        cr_after = self._time_bound(created_after, False)
        cr_before = self._time_bound(created_before, True)
        if cr_after:
            where.append("resource_create_time >= ?"); args.append(cr_after)
        if cr_before:
            where.append("resource_create_time <= ?"); args.append(cr_before)
        if min_likes is not None:
            where.append("like_count >= ?"); args.append(min_likes)
        if min_views is not None:
            where.append("view_count >= ?"); args.append(min_views)
        if min_captures is not None:
            where.append("capture_count >= ?"); args.append(min_captures)
        if has_comments is not None:
            where.append("json_array_length(COALESCE(comment_ids, '[]')) > 0" if has_comments
                         else "json_array_length(COALESCE(comment_ids, '[]')) = 0")
        if has_outputs is not None:
            where.append("json_array_length(COALESCE(output_ids, '[]')) > 0" if has_outputs
                         else "json_array_length(COALESCE(output_ids, '[]')) = 0")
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
            # 批量取本页资源的点赞快照序列（时间升序）——列表行 sparkline 用，
            # 不进 _row_to_summary（谱系等其余摘要不携带）
            likes_hist: Dict[int, List[int]] = {}
            pks = [r["pk"] for r in rows]
            if pks:
                ph = ",".join("?" * len(pks))
                for h in cur.execute(
                    f"SELECT resource_pk, like_count FROM analytics_history "
                    f"WHERE resource_pk IN ({ph}) ORDER BY resource_pk, id",
                    pks,
                ).fetchall():
                    likes_hist.setdefault(h["resource_pk"], []).append(h["like_count"])
            cur.close()

        items = [self._row_to_summary(r) for r in rows]
        for s in items:
            s["likes_history"] = (likes_hist.get(s["pk"]) or [])[-12:]

        return {
            "total": total,
            "items": items,
            "limit": limit, "offset": offset,
        }

    async def get_detail(self, pk: int) -> Optional[Dict[str, Any]]:
        import asyncio
        return await asyncio.to_thread(self._detail_sync, pk)

    def _refetch_source_sync(self, pk: int) -> Optional[Dict[str, Any]]:
        """重抓解析用的资源元数据（platform/resource_type/url）。
        comment 行无独立入口：自动上溯到所属父资源（帖子详情页天然含评论），返回父的元数据。"""
        cols = "pk, platform, resource_type, resource_url"
        with self.db.lock:
            cur = self.db.conn.cursor()
            row = cur.execute(f"SELECT {cols} FROM resources WHERE pk=?", (pk,)).fetchone()
            if not row:
                cur.close()
                return None
            result = dict(row)
            if row["resource_type"] == "comment":
                parents = self._parent_pks(cur, pk)
                comment_parents = [p["pk"] for p in parents if p["via"] == "comment"]
                if comment_parents:
                    prow = cur.execute(
                        f"SELECT {cols} FROM resources WHERE pk=?", (comment_parents[0],)
                    ).fetchone()
                    if prow:
                        result = dict(prow)
            cur.close()
        return result

    async def get_refetch_source(self, pk: int) -> Optional[Dict[str, Any]]:
        import asyncio
        return await asyncio.to_thread(self._refetch_source_sync, pk)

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
                "share_count, bookmark_count, referenced_count, rank "
                "FROM analytics_history WHERE resource_pk=? ORDER BY captured_at ASC", (pk,)
            ).fetchall()
            output_ids = json.loads(row["output_ids"] or "[]")
            comment_ids = json.loads(row["comment_ids"] or "[]")
            parent_rows = self._parent_pks(cur, pk)
            outputs = self._summaries_by_pks(cur, output_ids)
            comments = self._summaries_by_pks(cur, comment_ids)
            parents = self._summaries_by_pks(cur, [p["pk"] for p in parent_rows])
            for s, p in zip(parents, parent_rows):
                s["via"] = p["via"]
            cur.close()

        detail = self._row_to_summary(row)
        detail["raw"] = json.loads(row["raw_json"])
        detail["conditions"] = json.loads(row["conditions"] or "{}")
        detail["output_ids"] = output_ids
        detail["comment_ids"] = comment_ids
        detail["history"] = [dict(h) for h in history]
        # 谱系区块：父（反查一跳）→ 本资源 → 产出 → 评论
        detail["parents"] = parents
        detail["outputs"] = outputs
        detail["comments"] = comments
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

    def composition_sync(self) -> Dict[str, Any]:
        """内容构成画像：类型分布 / 作者榜（按条数）/ 标签榜 / 发布新鲜度直方图（近 90 天）"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            by_type = [
                {"type": r["t"], "count": r["n"]}
                for r in cur.execute(
                    "SELECT resource_type t, COUNT(*) n FROM resources "
                    "GROUP BY resource_type ORDER BY n DESC"
                ).fetchall()
            ]
            top_authors = [
                {"name": r["a"], "count": r["n"], "likes": r["likes"] or 0}
                for r in cur.execute(
                    "SELECT CASE WHEN author_display_name != '' THEN author_display_name "
                    "ELSE author_name END a, COUNT(*) n, SUM(like_count) likes "
                    "FROM resources WHERE author_name != '' OR author_display_name != '' "
                    "GROUP BY a ORDER BY n DESC, likes DESC LIMIT 12"
                ).fetchall()
            ]
            top_hashtags = [
                {"tag": r["tag"], "count": r["n"]}
                for r in cur.execute(
                    "SELECT je.value tag, COUNT(*) n FROM resources r, json_each(r.hashtags) je "
                    "GROUP BY tag ORDER BY n DESC, tag LIMIT 15"
                ).fetchall()
            ]
            created_hist = {
                r["d"]: r["n"]
                for r in cur.execute(
                    "SELECT substr(resource_create_time, 1, 10) d, COUNT(*) n FROM resources "
                    "WHERE resource_create_time IS NOT NULL "
                    "AND resource_create_time >= date('now', '-90 day') "
                    "GROUP BY d ORDER BY d"
                ).fetchall()
            }
            cur.close()
        return {
            "by_type": by_type,
            "top_authors": top_authors,
            "top_hashtags": top_hashtags,
            "created_hist": created_hist,
        }

    async def composition(self) -> Dict[str, Any]:
        import asyncio
        return await asyncio.to_thread(self.composition_sync)

    def growth_sync(self, movers: int = 10) -> Dict[str, Any]:
        """增长追踪：相邻快照配对求 Δ。movers = 全窗口 Δlikes 最大（且 >0）的资源；
        daily_delta = 每日新增互动量（各资源相邻快照差值按天合计，负值如实计入）"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            snaps = cur.execute(
                "SELECT resource_pk, like_count, view_count, reply_count, captured_at "
                "FROM analytics_history ORDER BY resource_pk, id"
            ).fetchall()
            by_res: Dict[int, list] = {}
            for s in snaps:
                by_res.setdefault(s["resource_pk"], []).append(s)
            # 每日 Δ（配对计入后一次快照的日期）
            daily: Dict[str, Dict[str, int]] = {}
            span: Dict[int, Dict[str, int]] = {}  # pk → 全窗口首尾差值
            for pk, ss in by_res.items():
                first, last = ss[0], ss[-1]
                span[pk] = {
                    "likes": (last["like_count"] or 0) - (first["like_count"] or 0),
                    "views": (last["view_count"] or 0) - (first["view_count"] or 0),
                    "replies": (last["reply_count"] or 0) - (first["reply_count"] or 0),
                }
                for a, b in zip(ss, ss[1:]):
                    day = (b["captured_at"] or "")[:10]
                    if not day:
                        continue
                    cell = daily.setdefault(day, {"likes": 0, "views": 0, "replies": 0})
                    cell["likes"] += (b["like_count"] or 0) - (a["like_count"] or 0)
                    cell["views"] += (b["view_count"] or 0) - (a["view_count"] or 0)
                    cell["replies"] += (b["reply_count"] or 0) - (a["reply_count"] or 0)
            # 增长最快榜：Δlikes > 0 的 Top N，补资源摘要
            up = [(pk, d) for pk, d in span.items() if d["likes"] > 0]
            up.sort(key=lambda x: -x[1]["likes"])
            movers_rows = []
            if up:
                top_pks = [pk for pk, _ in up[:movers]]
                ph = ",".join("?" * len(top_pks))
                summary = {
                    r["pk"]: r for r in cur.execute(
                        f"SELECT pk, platform, resource_type, resource_content, description, "
                        f"author_name, author_display_name, like_count FROM resources WHERE pk IN ({ph})",
                        top_pks,
                    ).fetchall()
                }
                for pk, d in up[:movers]:
                    s = summary.get(pk)
                    if not s:
                        continue
                    movers_rows.append({
                        "pk": pk, "platform": s["platform"], "resource_type": s["resource_type"],
                        "content": (s["resource_content"] or s["description"] or "")[:90],
                        "author": s["author_display_name"] or s["author_name"] or "",
                        "likes_now": s["like_count"] or 0,
                        "delta_likes": d["likes"], "delta_views": d["views"],
                        "delta_replies": d["replies"],
                    })
            cur.close()
        return {"movers": movers_rows, "daily_delta": daily}

    async def growth(self, movers: int = 10) -> Dict[str, Any]:
        import asyncio
        return await asyncio.to_thread(self.growth_sync, movers)

    def lineage_sync(self, limit: int = 15) -> Dict[str, Any]:
        """词谱系产出力榜：产出最多的父资源（keyword/page/主帖），分平台计数。
        排除 comment —— 楼中楼的父级是评论，属评论树而非词谱系产出"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            parents = cur.execute(
                "SELECT pk, platform, resource_type, resource_content, author_name, "
                "author_display_name, json_array_length(COALESCE(output_ids, '[]')) n "
                "FROM resources WHERE json_array_length(COALESCE(output_ids, '[]')) > 0 "
                "AND resource_type != 'comment' "
                "ORDER BY n DESC, pk LIMIT ?",
                (limit,),
            ).fetchall()
            items = []
            if parents:
                pks = [p["pk"] for p in parents]
                ph = ",".join("?" * len(pks))
                dist = cur.execute(
                    f"SELECT p.pk pp, c.platform, COUNT(*) n FROM resources p, "
                    f"json_each(p.output_ids) je, resources c "
                    f"WHERE c.pk = je.value AND p.pk IN ({ph}) GROUP BY pp, c.platform",
                    pks,
                ).fetchall()
                by_parent: Dict[int, Dict[str, int]] = {}
                for d in dist:
                    by_parent.setdefault(d["pp"], {})[d["platform"]] = d["n"]
                for p in parents:
                    items.append({
                        "pk": p["pk"], "platform": p["platform"],
                        "resource_type": p["resource_type"],
                        "content": (p["resource_content"] or "")[:60],
                        "author": p["author_display_name"] or p["author_name"] or "",
                        "total": p["n"],
                        "by_platform": by_parent.get(p["pk"], {}),
                    })
            cur.close()
        return {"items": items}

    async def lineage(self, limit: int = 15) -> Dict[str, Any]:
        import asyncio
        return await asyncio.to_thread(self.lineage_sync, limit)

    def keywords_sync(self, limit: int = 60) -> Dict[str, Any]:
        """关键词分布（词云语料）：全库 content+description 分词计频。
        英文按单词（小写化、≥2 字符），中文按 bigram（含虚词字的丢弃——无分词库的轻量去噪）"""
        with self.db.lock:
            cur = self.db.conn.cursor()
            rows = cur.execute(
                "SELECT resource_content, description FROM resources"
            ).fetchall()
            cur.close()
        counter: Counter = Counter()
        for r in rows:
            # unescape 兜底：早期入库的实体残留（&amp;#x2F; 等）不进词频
            text = html.unescape(f"{r['resource_content'] or ''} {r['description'] or ''}").lower()
            for w in _KW_WORD_RE.findall(text):
                w = w.strip("./_-")
                if len(w) >= 2 and w not in _KW_EN_STOP and not w.isdigit():
                    counter[w] += 1
            for seg in _KW_CJK_RE.findall(text):
                for i in range(len(seg) - 1):
                    bg = seg[i:i + 2]
                    if not any(c in _KW_CJK_STOP for c in bg):
                        counter[bg] += 1
        return {"items": [{"word": w, "count": c} for w, c in counter.most_common(limit)]}

    async def keywords(self, limit: int = 60) -> Dict[str, Any]:
        import asyncio
        return await asyncio.to_thread(self.keywords_sync, limit)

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
