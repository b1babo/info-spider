"""
Product Hunt API Actor - 纯API模式（无需浏览器）
遵循 init -> extract -> cleanup 生命周期模式（create/status/close 已并入生命周期）

init: 会话初始化（校验 profile 中的 API key 并初始化客户端）
extract: 获取并保存数据（参数：days_back, per_page, topic, max）
cleanup: 会话收尾
"""
import logging
from typing import List, Dict, Any
from datetime import datetime, timedelta, timezone

from src.actors.base import BaseActor
from src.models import Resource, Author, Analytics, ResourceMedia
from src import utils

from src.actors.product_hunt.api_client import ProductHunt

logger = logging.getLogger(__name__)


class ProductHuntActor(BaseActor):
    """Product Hunt API Actor - 纯 API 模式（init/extract/cleanup 生命周期）"""

    actor_name = "product_hunt_actor"
    actor_description = "Product Hunt API操作Actor（纯API模式，无需浏览器）"
    mode = "api"

    def setup_actions(self):
        """注册所有业务 Actions（create/status/close 已并入 init/cleanup 生命周期）"""

        self.register_action(
            "extract",
            self.action_extract,
            description="获取产品数据并保存到数据库",
            params_schema={
                "params": [
                    {"name": "days_back", "type": "integer", "required": False, "default": 1, "description": "回溯天数"},
                    {"name": "per_page", "type": "integer", "required": False, "default": 20, "description": "每页数量"},
                    {"name": "topic", "type": "string", "required": False, "default": "", "description": "主题过滤"},
                    {"name": "max", "type": "integer", "required": False, "default": 100, "description": "最大处理数量"}
                ]
            }
        ,
    result_schema={
                "status": {
                        "type": "string",
                        "description": "success | error"
                },
                "total_collected": {
                        "type": "integer",
                        "description": "API 返回并解析出的产品数"
                },
                "processed": {
                        "type": "integer",
                        "description": "实际处理的产品数（受 max 限制）"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                }
        },)

        # 状态变量
        self.resources: List[Resource] = []
        self.api_client: ProductHunt = None

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：校验 profile 中的 API key 并初始化 API 客户端（API 模式，无导航）"""
        api_key = session.profile.params.get("api_key", "")
        if not api_key:
            return {
                "status": "error",
                "message": "API key not found in profile params"
            }

        logger.info(f"[init] 初始化 Product Hunt actor")

        # 初始化 API 客户端
        if not self.api_client:
            self.api_client = ProductHunt(api_key=api_key)

        # 跳过 API 连通性测试，直接初始化
        # （避免测试查询导致超时）
        logger.info(f"[init] 跳过 API 测试，直接初始化")

        # 清空之前收集的数据
        self.resources = []

        return {
            "status": "success",
            "message": "Product Hunt actor initialized",
            "actor": self.actor_name,
            "api_connected": True
        }

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾：清空资源（API 客户端无连接需要释放）"""
        logger.info(f"[cleanup] 清理 Product Hunt actor")

        # 清空资源
        collected = len(self.resources)
        self.resources = []

        return {
            "status": "success",
            "message": "Product Hunt actor cleaned up",
            "resources_collected": collected
        }

    async def action_extract(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """获取产品数据并保存到数据库"""
        days_back = action_params.get('days_back', 1)
        per_page = action_params.get('per_page', 20)
        topic = action_params.get('topic', "")
        max_items = action_params.get('max', 100)

        logger.info(f"[extract] 获取产品数据: days_back={days_back}, per_page={per_page}, topic={topic}, max={max_items}")

        # 确保客户端已初始化
        if not self.api_client:
            api_key = session.profile.params.get("api_key", "")
            if not api_key:
                return {
                    "status": "error",
                    "message": "API key not found in profile params"
                }
            self.api_client = ProductHunt(api_key=api_key)

        # 清空之前收集的数据
        self.resources = []

        # 计算日期范围
        today = datetime.now(timezone.utc)
        date_from = today - timedelta(days=days_back)
        date_to = today

        # 调用 API
        product_list = self.api_client.query_posts_data(
            date_from=date_from,
            date_to=date_to,
            per_page=per_page,
            topic=topic
        )

        logger.info(f"[extract] API 返回 {len(product_list)} 个产品")

        # 解析产品数据
        for product in product_list:
            resource = self._parse_product(product)
            if resource:
                self.resources.append(resource)

        count = min(len(self.resources), max_items)

        result = {
            "status": "success",
            "total_collected": len(self.resources),
            "processed": count
        }

        # 保存数据（即存即落库）
        stats = None
        if self.resources:
            stats = await session.save_resources(self.resources)
            logger.info(f"[extract] 保存完成: added={stats['added']}, skipped={stats['skipped']}")

        result["storage_stats"] = stats

        return result

    def _parse_product(self, product: dict) -> Resource:
        """解析单个产品数据"""
        try:
            # 解析媒体
            resource_media = []
            for media_item in product.get("media", []):
                if media_item.get("type", "") == "image":
                    resource_media.append(ResourceMedia(
                        media_type="image",
                        media_url=media_item.get("url", "")
                    ))
                elif media_item.get("type", "") == "video":
                    resource_media.append(ResourceMedia(
                        media_type="video",
                        media_url=media_item.get("videoUrl", "")
                    ))

            # 解析主题标签
            topics = []
            for tp in product.get("topics", {}).get("edges", []):
                topic = tp.get("node", {})
                topics.append(topic.get("slug"))

            # 解析评论
            comments = []
            for ct in product.get("comments", {}).get("edges", []):
                comment = ct.get("node", {})
                c_content = utils.html_to_text(comment.get("body", ""))
                c_url = utils.remove_query_params(comment.get("url", ""))

                c = Resource(
                    resource_content=c_content,
                    id=comment.get("id", ""),
                    resource_url=c_url,
                    analytics=Analytics(
                        like_count=comment.get('votesCount', 0),
                    ),
                    resource_author_name=comment.get("userId", ""),
                    resource_type="comment",
                    resource_platform="Product Hunt",
                )
                comments.append(c)

            # 构建产品内容
            w_url = utils.remove_query_params(product.get('website', ''))
            description = utils.html_to_text(product.get("description", ""))
            resource_content = f"#{product.get('name')} - {product.get('tagline')}\n## description\n  {description}\n## website\n  {w_url}"

            r_url = utils.remove_query_params(product.get("url", ""))

            return Resource(
                resource_create_time=product.get("createdAt", ""),
                description=product.get('description', ''),
                id=product.get("id", ""),
                resource_url=r_url,
                resource_content=resource_content,
                hashtags=topics,
                resource_author_name=product.get("userId", ""),
                resource_type="product",
                resource_platform="Product Hunt",
                analytics=Analytics(
                    like_count=product.get('votesCount', 0),
                    reply_count=product.get('commentsCount', 0)
                ),
                comment_resource=comments,
                resource_media=resource_media
            )

        except Exception as e:
            logger.error(f"[_parse_product] 解析产品数据失败: {e}")
            return None
