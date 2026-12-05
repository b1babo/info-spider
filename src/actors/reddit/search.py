"""Reddit 搜索结果 Actor（query 驱动，免登录）"""
import logging
import asyncio
import re
import urllib.parse
from typing import Dict, Any, Optional

from src.actors.reddit.feed_base import RedditFeedActorBase
from src.models import Resource, Analytics, keyword_id

logger = logging.getLogger(__name__)

_POST_HREF = re.compile(r"^/r/[^/]+/comments/[^/]+/")


class RedditSearchActor(RedditFeedActorBase):
    """Reddit 全站搜索：query 建父 keyword（词谱系跨平台串联），
    结果帖子挂其 output_ids 并记 feed 排名"""

    actor_name = "reddit_search_actor"
    actor_description = (
        "Reddit 全站搜索结果抓取Actor · 固定入口 "
        "https://www.reddit.com/search/?q=<query>（免登录；query 建父 keyword——"
        "与 Google suggest/search/trends 同词同行，帖子 pk 进其 output_ids，"
        "rank 记结果排位，query 同时存进资源 conditions 供回溯）"
    )
    feed_label = "搜索结果"

    # run 初始化：query 必填（入口 URL 由 actor 构建，不是输入项）
    run_schema = {
        "params": [
            {"name": "query", "type": "string", "required": True,
             "description": "搜索词，如 claude"},
        ],
    }

    def setup_actions(self):
        self.query = ""  # run 时由 init 写入，feed_conditions / keyword 父资源用
        self.setup_feed_action()

    def parent_resource(self) -> Optional[Resource]:
        """输入建档：query → keyword 父资源（kw_<hash> 统一 id，同词跨平台命中同一行）"""
        if not self.query:
            return None
        return Resource(
            id=keyword_id(self.query),
            resource_type="keyword",
            resource_url="https://www.reddit.com/search/?q=" + urllib.parse.quote_plus(self.query),
            resource_content=self.query,
            description="Reddit 搜索词",
            resource_platform="Reddit",
            resource_author_name="Reddit Search",
        )

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：由 query 构建搜索入口并导航"""
        query = (params.get("query") or "").strip()
        if not query:
            return {"status": "error", "message": "query is required"}
        self.query = query
        url = "https://www.reddit.com/search/?q=" + urllib.parse.quote_plus(query)

        logger.info(f"[{self.actor_name}] Navigating to: {url}")
        await session.page.goto(url, timeout=60000)
        await asyncio.sleep(4)
        return {
            "status": "success",
            "url": session.page.url,
            "title": await session.page.title(),
        }

    async def _collect_visible_posts(self, session, max_items: int):
        """搜索结果页不是 shreddit-post 组件，是轻量链接卡片（a[href=/r/<sub>/comments/<id>/…]）。

        卡片只有 标题 + 社区名 + 预览文本，无结构化分数/评论数——按发现型记录建档
        （互动数据为 0，详情与评论由 reddit_post_actor 配合"重新获取"补全）；
        同一帖子的标题/预览/图块是多个同 href 锚点，按 href 去重取文本最长者。"""
        try:
            anchors = await session.page.locator("a[href*='/comments/']").all()
            best: Dict[str, str] = {}  # href → 最长锚点文本
            order: list = []
            for a in anchors:
                try:
                    href = await a.get_attribute("href") or ""
                    if not _POST_HREF.match(href):
                        continue
                    text = (await a.inner_text()).strip()
                    if href not in best:
                        best[href] = text
                        order.append(href)
                    elif len(text) > len(best[href]):
                        best[href] = text
                except Exception:
                    continue

            for href in order:
                if len(self.resources) >= max_items:
                    return
                if href in self.processed_ids:
                    continue
                resource = self._parse_result_card(href, best[href], rank=len(self.resources) + 1)
                if resource:
                    self.resources.append(resource)
                    self.processed_ids.add(href)
        except Exception as e:
            logger.error(f"[{self.actor_name}] 扫描搜索结果失败: {e}")

    def _parse_result_card(self, href: str, text: str, rank: int) -> Optional[Resource]:
        """链接卡片 → Resource（纯文本建档：首行为标题，余为预览）"""
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if not lines:
            return None
        # 首行是标题；其余与标题重复的行去掉，剩下的当预览
        title = lines[0]
        preview = " ".join(l for l in lines[1:] if l != title)[:500]
        content = f"{title}\n\n{preview}".strip() if preview else title
        # permalink 第三段即平台原生帖子 id（base36），加 t3_ 前缀对齐 community/post actor
        # 的 id 约定 → 后续 reddit_post_actor 重抓详情时 (platform, id) 直接命中同一行
        m2 = re.match(r"^/r/[^/]+/comments/([^/]+)/", href)
        p_id = f"t3_{m2.group(1)}" if m2 else f"sr_{href}"

        return Resource(
            id=p_id,
            resource_url=f"https://www.reddit.com{href}",
            resource_content=content,
            description=title,
            resource_type="post",
            resource_platform="Reddit",
            analytics=Analytics(rank=rank),
            conditions={"query": self.query},
        )
