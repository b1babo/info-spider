"""
Twitter/X 趋势页面 Actor
"""
import logging
import asyncio
from pathlib import Path
from typing import List, Dict, Any, Optional
from playwright.async_api import Response

from src.actors.base import BaseActor
from src.models import Resource, Author, Analytics
from src import utils

import jmespath

logger = logging.getLogger(__name__)


class TwitterTrendingActor(BaseActor):
    """Twitter/X趋势页面Actor"""

    actor_name = "twitter_trending_actor"
    actor_description = (
        "Twitter/X 热门话题（Trending）抓取Actor · 固定入口 "
        "https://x.com/explore/tabs/trending"
    )
    mode = "browser"
    # run 初始化：无参数（入口 URL 固定，不对外暴露）
    run_schema = {
        "params": [],
    }

    # 固定趋势页入口（2026-12 验证：旧 /explore/trending 被重定向到空白的 /explore，
    # 新规范路径为 /explore/tabs/trending，GenericTimelineById 端点与解析结构未变）
    TRENDING_URL = "https://x.com/explore/tabs/trending"

    def setup_actions(self):
        """注册所有Twitter业务 Actions（create/status/close 已并入 init/cleanup 生命周期）"""

        self.register_action(
            "intercept_response",
            self.action_intercept_response,
            description="拦截API响应",
            params_schema={
                "params": [
                    {"name": "enable", "type": "boolean", "required": False, "default": True, "description": "是否启用拦截"}
                ]
            }
        ,
    result_schema={
                "status": {
                        "type": "string",
                        "description": "success | error"
                },
                "interception_enabled": {
                        "type": "boolean",
                        "description": "拦截器是否已启用"
                }
        },)

        self.register_action(
            "scroll_and_extract",
            self.action_scroll_and_extract,
            description="滚动页面并提取趋势，立即保存并返回统计信息",
            params_schema={
                "params": [
                    {"name": "scroll_times", "type": "integer", "required": False, "default": 10, "description": "滚动次数"},
                    {"name": "max", "type": "integer", "required": False, "default": 50, "description": "最大提取数量"},
                    {"name": "reset", "type": "boolean", "required": False, "default": True, "description": "是否重置已收集的数据"}
                ]
            }
        ,
    result_schema={
                "status": {
                        "type": "string",
                        "description": "success | error"
                },
                "page_type": {
                        "type": "string",
                        "description": "恒为 trending"
                },
                "total_collected": {
                        "type": "integer",
                        "description": "收集到的趋势条目数"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                }
        },)

        # 初始化内部状态
        self.resources: List[Resource] = []
        self._response_handler_registered = False
        self.stop_scroll = False

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：导航到固定入口的趋势页"""
        url = self.TRENDING_URL

        # 先启用响应拦截（在导航之前）
        self._response_handler_registered = False
        await self.action_intercept_response(session, {"enable": True})

        logger.info(f"Navigating to: {url}")
        await session.page.goto(url)
        await asyncio.sleep(3)

        return {
            "status": "success",
            "message": "Twitter trending actor initialized",
            "actor": self.actor_name,
            "url": session.page.url,
            "title": await session.page.title()
        }

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾：停止滚动（页面/连接由 SessionManager 释放，数据已在 scroll_and_extract 中保存）"""
        self.stop_scroll = True
        logger.info(f"[cleanup] 设置停止滚动标志")

        return {
            "status": "success",
            "message": "Twitter trending actor 已清理",
            "resources_collected": len(self.resources)
        }

    # ===== Twitter特定Actions =====

    async def action_intercept_response(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """启用/禁用响应拦截"""
        enable = action_params.get('enable', True)
        if enable:
            if not self._response_handler_registered:
                session.page.on("response", self._intercept_response)
                self._response_handler_registered = True
                logger.info("Response interception enabled")
        else:
            if self._response_handler_registered:
                session.page.remove_listener("response", self._intercept_response)
                self._response_handler_registered = False
                logger.info("Response interception disabled")

        return {
            "status": "success",
            "interception_enabled": enable
        }

    async def action_scroll_and_extract(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """滚动页面并提取趋势，立即保存并返回统计信息"""
        scroll_times = action_params.get('scroll_times', 10)
        max = action_params.get('max', 50)
        # 默认不重置：init() 导航时拦截器往往已收到趋势数据（一次请求全量返回），
        # reset=True 会把它清掉且滚动不会再触发新请求 → 永远 0 条。要全新数据请开新 session。
        reset = action_params.get('reset', False)

        # 确保响应拦截已启用
        if not self._response_handler_registered:
            await self.action_intercept_response(session, {"enable": True})

        # 根据 reset 参数决定是否重置收集器
        if reset:
            logger.info("[趋势] 重置收集器，开始新的抓取会话")
            self.resources = []
            self.stop_scroll = False
        else:
            logger.info(f"[趋势] 累加模式，当前已有 {len(self.resources)} 条数据")

        # 滚动
        for i in range(scroll_times):
            if self.stop_scroll:
                logger.info("[趋势] 已获取趋势数据，停止滚动")
                break

            logger.info(f"[趋势] 第 {i + 1} 次滚动...")
            from src.utils import HumanUtils
            await HumanUtils.smart_scroll(session.page, 1, 3)

        # 保存数据并返回统计信息
        count = min(len(self.resources), max)

        # 保存数据（即存即落库）
        stats = None
        if self.resources:
            stats = await session.save_resources(self.resources)
            logger.info(f"[趋势] 保存完成: added={stats['added']}, updated={stats['updated']}")

        return {
            "status": "success",
            "page_type": "trending",
            "total_collected": count,
            "storage_stats": stats
        }

    # ===== 响应拦截处理 =====

    async def _intercept_response(self, response: Response):
        """拦截API响应"""
        content_type = response.headers.get("content-type", "")

        if "application/json" in content_type:
            if "GenericTimelineById" in response.url:
                logger.info(f"[拦截] GenericTimelineById {response.url[:100]}...")
                try:
                    data = await response.json()
                    resources = self.parse_trending_data(data)
                    logger.info(f"[拦截] 解析到 {len(resources)} 条趋势")

                    for r in resources:
                        self.resources.append(r)

                    # 趋势页面一次请求就返回所有数据，可以停止滚动
                    self.stop_scroll = True
                    logger.info(f"[拦截] 趋势数据已获取完整，停止滚动")

                except Exception as e:
                    logger.error(f"[拦截] 解析响应失败: {e}")

    # ===== 数据解析方法 =====

    def parse_trending_data(self, data: dict) -> List[Resource]:
        """解析趋势数据"""
        instructions = jmespath.search('data.timeline.timeline.instructions', data)
        if not instructions:
            logger.info("No timeline instructions found")
            return []

        trends = []
        for instruction in instructions:
            instruction_type = instruction.get('type')

            if instruction_type == 'TimelineAddEntries':
                entries = instruction.get('entries', [])

                for entry in entries:
                    entry_id: str = entry.get("entryId", "")
                    item_content = entry.get("content", {}).get("itemContent", {})

                    # 跳过推广内容
                    promoted_metadata = item_content.get("promoted_metadata", {})
                    if promoted_metadata:
                        continue

                    trend = self._extract_trend_data(item_content)
                    if trend:
                        trends.append(trend)

        return trends

    def _extract_trend_data(self, item_content: dict) -> Optional[Resource]:
        """提取单条趋势数据"""
        resource_content = item_content.get("name", "")
        if not resource_content:
            return None  # 空条目（占位/尾部项）不入库
        trend_url = item_content.get("trend_url", {})
        resource_url = trend_url.get("url", "")

        # 转换 URL 格式
        if resource_url.startswith("twitter://search/?query="):
            resource_url = "https://x.com/search/?q=" + resource_url[len("twitter://search/?query="):]

        trend_metadata = item_content.get("trend_metadata", {})
        description = trend_metadata.get("domain_context", "")

        # 解析推文数量
        analytics = Analytics()
        meta_description = trend_metadata.get("meta_description", "").split(" ")
        if len(meta_description) == 2:
            number = meta_description[0]
            analytics.reply_count = utils.convert_to_number(number)

        resource = Resource(
            description=description,
            resource_type="hot_topic",
            resource_url=resource_url,
            resource_content=resource_content,
            resource_platform="X/Twitter",
            is_pinned=False,
            analytics=analytics,
        )

        return resource

    # ===== 数据保存 =====
    # 数据保存已移至 scroll_and_extract 中进行
