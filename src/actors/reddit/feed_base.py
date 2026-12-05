"""Reddit feed 型 actor 公共基类（home / popular / search 共用）。

发现型场景：列表页 shreddit-post 卡片属性直接建档（与详情页同构：
id/post-title/author/score/comment-count/created-timestamp/permalink），
不进详情页、不抓评论树——评论由 reddit_post_actor 配合资源详情页
"重新获取"按钮按需补全。rank 记本次抓取的 feed 位置（从 1 起）。"""
import logging
import asyncio
from typing import List, Dict, Any, Optional

from playwright.async_api import Locator

from src.actors.base import BaseActor
from src.models import Resource, Analytics, ResourceLink
from src import utils
from src.utils import HumanUtils

logger = logging.getLogger(__name__)


class RedditFeedActorBase(BaseActor):
    """Reddit feed 列表抓取基类：子类只声明入口与标识"""

    mode = "browser"
    # 固定入口 URL（子类给常量；search 由 init 用 query 拼接，置空并在 init 覆写）
    entry_url: str = ""
    # 日志/描述用标识（home feed / r/popular / 搜索结果）
    feed_label: str = "feed"

    def setup_actions(self):
        """子类无额外状态时直接继承；有额外状态的子类（如 search）自行覆写并调用 setup_feed_action()"""
        self.setup_feed_action()

    def parent_resource(self) -> Optional[Any]:
        """输入建档：本次 feed 采集的父资源（产出的 output_ids 挂它）。
        纯 feed（home/popular）无输入，返回 None；search 子类覆写返回 query 建的 keyword"""
        return None

    def setup_feed_action(self):
        """注册 feed 型唯一的业务 action（子类 setup_actions 里调用）"""
        self.register_action(
            "scroll_and_extract",
            self.action_scroll_and_extract,
            description=(
                f"滚动 {self.feed_label} 列表并提取帖子（卡片属性直接建档；"
                "评论树与正文全文用 reddit_post_actor 配合详情页重新获取补全）"
            ),
            params_schema={
                "params": [
                    {"name": "scroll_times", "type": "integer", "required": False, "default": 10},
                    {"name": "max", "type": "integer", "required": False, "default": 50},
                    {"name": "reset", "type": "boolean", "required": False, "default": True},
                ]
            },
            result_schema={
                "status": {"type": "string", "description": "success | error"},
                "total_collected": {"type": "integer", "description": "本次收集到的帖子数"},
                "storage_stats": {"type": "object", "description": "落库统计 {total, added, updated, skipped}"},
            },
        )
        # 实例状态（与 reddit_post_actor 一致：落库后清空，防 cleanup 重复保存）
        self.resources: List[Resource] = []
        self.processed_ids = set()

    async def action_scroll_and_extract(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """滚动列表并提取帖子，即存即落库"""
        scroll_times = action_params.get("scroll_times", 10)
        max_items = action_params.get("max", 50)
        reset = action_params.get("reset", True)

        if reset:
            self.resources = []
            self.processed_ids = set()

        for i in range(scroll_times):
            if len(self.resources) >= max_items:
                logger.info(f"[{self.actor_name}] 已达最大采集数量 {max_items}，停止滚动")
                break
            logger.info(f"[{self.actor_name}] Scroll {i + 1}/{scroll_times}")
            await self._collect_visible_posts(session, max_items)
            if len(self.resources) < max_items:
                await HumanUtils.smart_scroll(session.page, 1, 2)
                await asyncio.sleep(2)

        # 保存数据（即存即落库；search 子类带父 keyword，产出 pk 进其 output_ids）；
        # 落库后清空——cleanup 不再重复保存
        stats = None
        if self.resources:
            stats = await session.save_resources(self.resources, parent_resource=self.parent_resource())
            self.resources = []
            logger.info(
                f"[{self.actor_name}] 保存完成: added={stats['added']}, "
                f"updated={stats['updated']}, skipped={stats['skipped']}"
            )

        return {
            "status": "success",
            "total_collected": stats["total"] if stats else 0,
            "storage_stats": stats,
        }

    async def _collect_visible_posts(self, session, max_items: int):
        """解析当前可见的 shreddit-post 卡片（列表页属性与详情页同构，直接建档）"""
        try:
            cards = await session.page.locator("shreddit-post").all()
            for card in cards:
                if len(self.resources) >= max_items:
                    return
                try:
                    p_id = await card.get_attribute("id")
                    if not p_id or p_id in self.processed_ids:
                        continue
                    resource = await self._parse_post_card(card, rank=len(self.resources) + 1)
                    if resource:
                        self.resources.append(resource)
                        self.processed_ids.add(p_id)
                except Exception as e:
                    logger.warning(f"[{self.actor_name}] 处理卡片失败: {e}")
                    continue
        except Exception as e:
            logger.error(f"[{self.actor_name}] 扫描列表失败: {e}")

    async def _parse_post_card(self, card: Locator, rank: int) -> Optional[Resource]:
        """卡片 → Resource（广告/无 permalink 的卡片跳过）"""
        p_id = await card.get_attribute("id") or ""
        permalink = await card.get_attribute("permalink") or ""
        if not p_id or not permalink:
            return None
        if await card.locator("shreddit-ad-post").count() > 0:  # 广告卡不建档
            return None

        title = await card.get_attribute("post-title") or ""
        author_name = await card.get_attribute("author") or ""
        score = await card.get_attribute("score") or "0"
        comment_count = await card.get_attribute("comment-count") or "0"
        created_at = await card.get_attribute("created-timestamp") or ""
        content_href = await card.get_attribute("content-href") or ""

        # 正文：feed 卡片的文本槽（缺失时只有标题，全文走 reddit_post_actor 补全）
        content_body = ""
        try:
            body_elem = card.locator("div[slot='text-body']")
            if await body_elem.count() > 0:
                content_body = await body_elem.inner_text()
        except Exception:
            pass

        full_content = f"{title}\n\n{content_body}".strip()
        if not full_content:
            return None

        return Resource(
            id=p_id,
            resource_url=f"https://www.reddit.com{permalink}",
            resource_content=full_content,
            description=title,
            resource_type="post",
            resource_platform="Reddit",
            resource_author_name=author_name,
            resource_author_display_name=author_name,
            resource_author_url=f"https://www.reddit.com/user/{author_name}/" if author_name else "",
            analytics=Analytics(
                like_count=utils.convert_to_number(score),
                reply_count=utils.convert_to_number(comment_count),
                rank=rank,
            ),
            hashtags=await self._extract_flair(card),
            resource_links=await self._extract_media(card, content_href),
            resource_create_time=created_at,
            conditions=self.feed_conditions(),
        )

    def feed_conditions(self) -> Dict[str, Any]:
        """生我时的条件（search 子类覆写返回 {"query": q}；无查询条件的 feed 返回空）"""
        return {}

    async def _extract_media(self, card: Locator, content_href: str) -> List[ResourceLink]:
        """卡片媒体（图片预览 / 视频 content-href），与 community actor 同选择器"""
        media: List[ResourceLink] = []
        try:
            for img in await card.locator("img.preview-img, img[alt='Post image']").all():
                src = await img.get_attribute("src")
                if src:
                    media.append(ResourceLink(type="image", url=src))
            if (await card.get_attribute("post-type") or "") == "video" and content_href:
                media.append(ResourceLink(type="video", url=content_href))
            if content_href and content_href.startswith("http"):
                media.append(ResourceLink(type="link", url=content_href, expanded_url=content_href))
        except Exception as e:
            logger.debug(f"[{self.actor_name}] 提取媒体失败: {e}")
        return media

    async def _extract_flair(self, card: Locator) -> List[str]:
        """Flair 作为标签（与 community actor 同选择器）"""
        tags: List[str] = []
        try:
            flair_elem = card.locator("shreddit-post-flair[slot='post-flair']")
            if await flair_elem.count() > 0:
                flair_text = (await flair_elem.inner_text()).strip()
                if flair_text:
                    tags.append(flair_text)
        except Exception as e:
            logger.debug(f"[{self.actor_name}] 提取 Flair 失败: {e}")
        return tags

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾（数据已在 scroll_and_extract 落库；页面/连接由 SessionManager 释放）"""
        return {
            "status": "success",
            "message": f"{self.actor_name} 已清理",
            "resources_collected": len(self.resources),
        }
