"""
Web Page Actor - 任意网页正文抽取（通用，与站点无关）

访问指定 URL（run 时必填），抽取页面元数据（JSON-LD / og:* / citation_* → 作者、
发布时间、关键词）、正文全文（语义容器优先，段落密度兜底）、首个 H2 前引言与
H2 章节，保存为 Resource 记录（page + page_section，章节 pk 进 page 的 output_ids）。

搜索类 actor（google/bing）不再提供页面抽取——本 actor 是它的唯一入口。
"""
import asyncio
import logging
from typing import Any, Dict

from src.actors.base import BaseActor
from src.page_extract import extract_and_save

logger = logging.getLogger(__name__)


class WebPageActor(BaseActor):
    """任意网页正文抽取 Actor"""

    actor_name = "web_page_actor"
    actor_description = (
        "任意网页正文抽取（浏览器模式）：访问指定 URL，"
        "抽取元数据（作者/发布时间/关键词）+ 正文全文 + H2 章节 → page + page_section"
    )
    mode = "browser"
    # 入口即目标页面：url 必填（无固定入口，与搜索 actor 的 query 驱动不同）
    run_schema = {
        "url": {
            "required": True,
            "description": "要抽取的页面 URL（任意站点）",
            "example": "https://example.com/article",
        },
        "params": [],
    }
    # 重抓：库内 page 资源 → run(url=resource_url) + extract
    refetch = {"platform": "web", "resource_types": ["page"],
               "action": "extract", "url_to": "url"}

    def setup_actions(self):
        """注册所有业务 Actions（create/status/close 已并入生命周期）"""

        self.register_action(
            "extract",
            self.action_extract,
            description="抽取当前页面并落库（page + page_section：元数据作者/发布时间/关键词、全文进 page，引言与 H2 章节进 page 的 output_ids）",
            params_schema={
                "params": [
                    {"name": "max_sections", "type": "integer", "required": False, "default": 20}
                ]
            },
            result_schema={
                "status": {
                    "type": "string",
                    "description": "success | error"
                },
                "url": {
                    "type": "string",
                    "description": "抽取的页面 URL"
                },
                "title": {
                    "type": "string",
                    "description": "页面标题（og:title / JSON-LD headline 优先）"
                },
                "meta_description": {
                    "type": "string",
                    "description": "页面描述（og:description / meta description）"
                },
                "author": {
                    "type": "string",
                    "description": "作者（JSON-LD author / citation_author / article:author）"
                },
                "published_at": {
                    "type": "string",
                    "description": "发布时间（ISO 8601，来自 datePublished / article:published_time 等）"
                },
                "hashtags": {
                    "type": "array",
                    "description": "关键词标签（keywords / article:tag 拆分）"
                },
                "full_text_chars": {
                    "type": "integer",
                    "description": "正文全文长度（已入库 page 的 resource_content）"
                },
                "section_count": {
                    "type": "integer",
                    "description": "H2 章节数（引言 (lead) 与章节已入库为 page_section，挂在 page 的 output_ids 下）"
                },
                "storage_stats": {
                    "type": "object",
                    "description": "落库统计 {total, added, updated, skipped}"
                }
            },
        )

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：导航到目标页面（url 必填）"""
        url = params.get("url") or session.url or ""
        if not url:
            return {"status": "error", "message": "url is required"}

        logger.info(f"[init] 导航到: {url}")
        await session.page.goto(url, timeout=60000)
        await asyncio.sleep(1)

        return {
            "status": "success",
            "message": "Web Page actor initialized",
            "actor": self.actor_name,
            "url": session.page.url,
            "title": await session.page.title(),
        }

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾：无内部状态（页面/连接由 SessionManager 释放）"""
        logger.info(f"[cleanup] 清理 Web Page actor")
        return {"status": "success", "message": "Web Page actor cleaned up"}

    # ===== Actions =====

    async def action_extract(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """抽取当前已导航页面并落库（page + page_section，章节进 page 的 output_ids）"""
        max_sections = action_params.get("max_sections", 20)
        return await extract_and_save(session, "web", max_sections=max_sections)
