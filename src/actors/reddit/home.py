"""Reddit 首页 feed Actor（登录态推荐流）"""
import logging
from typing import Dict, Any

from src.actors.reddit.feed_base import RedditFeedActorBase

logger = logging.getLogger(__name__)


class RedditHomeActor(RedditFeedActorBase):
    """Reddit 登录首页 feed：/?feed=home（需要 reddit profile 浏览器有登录态）"""

    actor_name = "reddit_home_actor"
    actor_description = (
        "Reddit 登录态首页 feed 抓取Actor · 固定入口 https://www.reddit.com/?feed=home "
        "（需连接已登录 Reddit 的浏览器；匿名访问会被重定向，抓到的实际是匿名首页流）"
    )
    entry_url = "https://www.reddit.com/?feed=home"
    feed_label = "home feed"

    run_schema = {"params": []}  # 入口固定，无语义参数

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：导航到固定入口的首页 feed"""
        logger.info(f"[{self.actor_name}] Navigating to: {self.entry_url}")
        await session.page.goto(self.entry_url, timeout=60000)
        import asyncio
        await asyncio.sleep(3)
        return {
            "status": "success",
            "url": session.page.url,
            "title": await session.page.title(),
        }
