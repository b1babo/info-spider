"""
Hacker News Actor - 纯API模式（Algolia HN Search API，免key）

无需浏览器，直接调用 http://hn.algolia.com/api/v1/：
- front_page  首页热榜（story → post，points=likes、comments=replies）
- search      关键词搜索（query 建父 keyword，词谱系跨平台串联）
- fetch_item  单帖详情 + 评论树（顶层评论进 story 的 comment_ids，楼中楼递归）

数据模型：story → post（platform=hacker_news）；评论也是资源（comment），
HN 的 item id 全局唯一（story 与 comment 共用 id 空间），直接作平台 id。
"""
import logging
import re
from typing import Any, Dict, List
from urllib.parse import quote

from src.actors.base import BaseActor
from src.api_client import build_api_client
from src.models import Analytics, Resource, ResourceLink, keyword_id

logger = logging.getLogger(__name__)

# HN 评论正文是 HTML（<p> 段落），落库前剥掉标签
_TAG_RE = re.compile(r"<[^>]+>")
# 常见 HTML 实体（评论里 <>& 出现频繁，标准库够用就不引第三方）
_ENTITIES = {"&lt;": "<", "&gt;": ">", "&quot;": '"', "&#x27;": "'", "&#39;": "'",
             "&amp;": "&"}


def _strip_html(text: str) -> str:
    """剥掉 HN 评论 HTML：标签删除、实体还原、空段落折叠"""
    out = _TAG_RE.sub("\n", text or "")
    for k, v in _ENTITIES.items():
        out = out.replace(k, v)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


class HackerNewsActor(BaseActor):
    """Hacker News Actor - 纯 API 模式（Algolia HN Search）"""

    actor_name = "hackernews_actor"
    actor_description = (
        "Hacker News 抓取（纯API模式，Algolia 免key）· 首页热榜 / "
        "关键词搜索（query 建父 keyword，词谱系跨平台串联）/ 帖子+评论树"
    )
    mode = "api"
    API_BASE = "http://hn.algolia.com/api/v1"

    # run 初始化：无参数（入口常量 / 由 action 参数驱动）
    run_schema = {"params": []}

    def setup_actions(self):
        """注册所有业务 Actions（create/status/close 已并入生命周期）"""

        self.register_action(
            "front_page",
            self.action_front_page,
            description="抓取 Hacker News 首页热榜（story → post，points=likes）",
            params_schema={
                "params": [
                    {"name": "max", "type": "integer", "required": False, "default": 50,
                     "description": "最多抓取条数（Algolia 单页上限 1000）"},
                ]
            },
            result_schema={
                "status": {"type": "string", "description": "success | error"},
                "count": {"type": "integer", "description": "实际抓取的帖子数"},
                "storage_stats": {"type": "object", "description": "落库统计 {total, added, updated, skipped}"},
            },
        )

        self.register_action(
            "search",
            self.action_search,
            description="按关键词搜索 HN 帖子（query 建父 keyword，结果 pk 进其 output_ids；rank=结果排位）",
            params_schema={
                "params": [
                    {"name": "query", "type": "string", "required": True, "description": "搜索关键词"},
                    {"name": "max", "type": "integer", "required": False, "default": 30,
                     "description": "最多抓取条数"},
                    {"name": "sort", "type": "string", "required": False, "default": "relevance",
                     "description": "排序：relevance（相关度）| date（最新，按投稿时间）"},
                ]
            },
            result_schema={
                "status": {"type": "string", "description": "success | error"},
                "query": {"type": "string", "description": "搜索关键词（父 keyword 资源内容）"},
                "count": {"type": "integer", "description": "实际抓取的帖子数"},
                "storage_stats": {"type": "object", "description": "落库统计 {total, added, updated, skipped}"},
            },
        )

        self.register_action(
            "fetch_item",
            self.action_fetch_item,
            description="抓取单个帖子详情 + 全量评论树（顶层评论进 story 的 comment_ids，楼中楼递归展开）",
            params_schema={
                "params": [
                    {"name": "item_id", "type": "string", "required": True,
                     "description": "HN item id（如 43686030），即 news.ycombinator.com/item?id=<item_id>"},
                    {"name": "max_comments", "type": "integer", "required": False, "default": 200,
                     "description": "最多展开的评论数（深楼递归，防大帖撑爆）"},
                ]
            },
            result_schema={
                "status": {"type": "string", "description": "success | error"},
                "item_id": {"type": "string", "description": "抓取的 item id"},
                "title": {"type": "string", "description": "帖子标题"},
                "comment_count": {"type": "integer", "description": "实际展开的评论数（含楼中楼）"},
                "storage_stats": {"type": "object", "description": "落库统计 {total, added, updated, skipped}"},
            },
        )

        # 状态变量
        self.story_count = 0

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：构建 api 客户端（httpx，带 profile 代理）"""
        session.api_client = build_api_client(session.profile)
        self.story_count = 0
        return {
            "status": "success",
            "message": "Hacker News actor initialized",
            "actor": self.actor_name,
        }

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾（api_client 由 SessionManager 统一关闭）"""
        logger.info("[cleanup] 清理 Hacker News actor")
        collected = self.story_count
        self.story_count = 0
        return {"status": "success", "message": "Hacker News actor cleaned up",
                "stories_collected": collected}

    # ===== 解析 =====

    def _parse_story(self, hit: Dict[str, Any], rank: int = 0,
                     conditions: Dict[str, Any] = None) -> Resource:
        """Algolia hit → post 资源（points=likes、num_comments=replies）。

        resource_url 恒指 HN 讨论页（帖子本体在 HN，与 reddit post 同构）；
        帖子指向的外部文章是"正文外链" → resource_links（twitter entities 同构归一）"""
        object_id = str(hit.get("objectID", ""))
        discussion_url = f"https://news.ycombinator.com/item?id={object_id}"
        ext_url = (hit.get("url") or "").strip()
        links = [ResourceLink(type="link", url=ext_url, expanded_url=ext_url)] if ext_url else []
        return Resource(
            id=object_id,
            resource_type="post",
            resource_url=discussion_url,
            resource_content=hit.get("title") or "",
            description=_strip_html(hit.get("story_text") or "")[:500],
            resource_author_name=hit.get("author") or "",
            resource_platform="Hacker News",
            resource_create_time=hit.get("created_at") or None,
            analytics=Analytics(
                like_count=int(hit.get("points") or 0),
                reply_count=int(hit.get("num_comments") or 0),
                rank=rank,  # 仅搜索结果有排位（SERP rank），热榜恒 0
            ),
            resource_links=links,
            conditions=conditions or {},
        )

    def _parse_comment(self, node: Dict[str, Any], budget: List[int]) -> Resource:
        """Algolia items/:id 的评论节点 → comment 资源（递归楼中楼：楼中楼走 output_ids）"""
        cid = str(node.get("id", ""))
        budget[0] -= 1
        kids = []
        if budget[0] > 0:
            for child in (node.get("children") or []):
                if budget[0] <= 0:
                    break
                kids.append(self._parse_comment(child, budget))
        return Resource(
            id=cid,
            resource_type="comment",
            resource_url=f"https://news.ycombinator.com/item?id={cid}",
            resource_content=_strip_html(node.get("text") or ""),
            resource_author_name=node.get("author") or "",
            resource_platform="Hacker News",
            resource_create_time=node.get("created_at") or None,
            comment_resource=kids,  # 本身是 comment → 嵌套的是楼中楼，落库走 output_ids
        )

    def _keyword_parent(self, query: str) -> Resource:
        """搜索词建档为父 keyword：id 用统一 kw_<hash> 规则，与 suggest/search/trends 命中同一行"""
        return Resource(
            id=keyword_id(query),
            resource_type="keyword",
            resource_url=f"https://hn.algolia.com/?q={quote(query)}",
            resource_content=query,
            description="Hacker News 搜索词",
            resource_platform="Hacker News",
            resource_author_name="Hacker News Search",
        )

    async def _get_json(self, session, path: str, params: Dict[str, str] = None) -> Dict[str, Any]:
        """GET {API_BASE}{path} → JSON（异常上抛由 action 统一兜底）"""
        resp = await session.api_client.get(f"{self.API_BASE}{path}", params=params or {})
        resp.raise_for_status()
        return resp.json()

    # ===== Actions =====

    async def action_front_page(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """抓取首页热榜：story → post（无输入语义，不建父资源）"""
        max_items = int(action_params.get("max", 50))
        data = await self._get_json(session, "/search", {
            "tags": "front_page",
            "hitsPerPage": str(max_items),
        })
        stories = [self._parse_story(h) for h in (data.get("hits") or [])]
        self.story_count += len(stories)

        stats = await session.save_resources(stories)
        logger.info(f"[front_page] 抓取 {len(stories)} 帖, added={stats.get('added')}")
        return {"status": "success", "count": len(stories), "storage_stats": stats}

    async def action_search(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """关键词搜索：query 建父 keyword，帖子 pk 进其 output_ids（rank=结果排位）"""
        query = (action_params.get("query") or "").strip()
        if not query:
            return {"status": "error", "message": "query is required"}
        max_items = int(action_params.get("max", 30))
        sort = action_params.get("sort", "relevance")

        params = {"query": query, "tags": "story",
                  "hitsPerPage": str(max_items)}
        # Algolia 按时间排序是独立端点（search_by_date），相关度用 /search
        path = "/search_by_date" if sort == "date" else "/search"
        data = await self._get_json(session, path, params)

        conditions = {"query": query, "sort": sort}
        stories = [
            self._parse_story(h, rank=i + 1, conditions=conditions)
            for i, h in enumerate(data.get("hits") or [])
        ]
        self.story_count += len(stories)

        stats = await session.save_resources(stories, parent_resource=self._keyword_parent(query))
        logger.info(f"[search] '{query}' 抓取 {len(stories)} 帖, added={stats.get('added')}")
        return {"status": "success", "query": query, "count": len(stories),
                "storage_stats": stats}

    async def action_fetch_item(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """单帖详情 + 评论树：顶层评论嵌 story.comment_resource（落库进 comment_ids），楼中楼递归"""
        item_id = (action_params.get("item_id") or "").strip()
        if not item_id:
            return {"status": "error", "message": "item_id is required"}
        max_comments = int(action_params.get("max_comments", 200))

        data = await self._get_json(session, f"/items/{item_id}")
        if not isinstance(data, dict) or data.get("id") is None:
            return {"status": "error", "message": f"item not found: {item_id}"}

        budget = [max_comments]
        comments = [
            self._parse_comment(c, budget)
            for c in (data.get("children") or [])
            if budget[0] > 0
        ]
        item_url = f"https://news.ycombinator.com/item?id={item_id}"
        ext_url = (data.get("url") or "").strip()
        links = [ResourceLink(type="link", url=ext_url, expanded_url=ext_url)] if ext_url else []
        story = Resource(
            id=str(data.get("id", item_id)),
            resource_type="post",
            resource_url=item_url,  # 帖子本体 = HN 讨论页；外部文章是正文外链 → resource_links
            resource_content=data.get("title") or "",
            description=_strip_html(data.get("text") or "")[:500],
            resource_author_name=data.get("author") or "",
            resource_platform="Hacker News",
            resource_create_time=data.get("created_at") or None,
            analytics=Analytics(
                like_count=int(data.get("points") or 0),
                reply_count=len(comments),
            ),
            resource_links=links,
            comment_resource=comments,
        )
        self.story_count += 1

        stats = await session.save_resources([story])
        expanded = max_comments - budget[0]
        logger.info(f"[fetch_item] item={item_id} 评论 {expanded} 条, added={stats.get('added')}")
        return {"status": "success", "item_id": item_id,
                "title": story.resource_content,
                "comment_count": expanded, "storage_stats": stats}
