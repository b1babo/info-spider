"""Reddit r/popular 热门 feed Actor（免登录）"""
import logging
from typing import Dict, Any

from src.actors.reddit.feed_base import RedditFeedActorBase

logger = logging.getLogger(__name__)


class RedditPopularActor(RedditFeedActorBase):
    """Reddit r/popular 热门帖子流：全站热门排行，免登录"""

    actor_name = "reddit_popular_actor"
    actor_description = (
        "Reddit 全站热门 feed 抓取Actor · 固定入口 https://www.reddit.com/r/popular/（免登录）"
    )
    entry_url = "https://www.reddit.com/r/popular/"
    feed_label = "r/popular"

    run_schema = {"params": []}  # 入口固定，无语义参数

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：导航到固定入口的 popular 列表"""
        logger.info(f"[{self.actor_name}] Navigating to: {self.entry_url}")
        await session.page.goto(self.entry_url, timeout=60000)
        import asyncio
        await asyncio.sleep(3)
        return {
            "status": "success",
            "url": session.page.url,
            "title": await session.page.title(),
        }
