"""
Twitter/X 随机阅读（首页推荐）Actor
"""
import logging
import asyncio
from typing import List, Dict, Any
from playwright.async_api import Response

from src.actors.base import BaseActor
from src.models import Resource, Author, Analytics, ResourceLink
from src import utils

import jmespath

logger = logging.getLogger(__name__)


class TwitterRandomReadingActor(BaseActor):
    """Twitter/X首页随机推荐Actor"""

    actor_name = "twitter_random_reading_actor"
    actor_description = (
        "Twitter/X 首页随机推荐流抓取Actor · 固定入口 "
        "https://x.com/home（任意页面正文抽取用 web_page_actor）"
    )
    mode = "browser"
    # run 初始化：无参数（入口 URL 固定，不对外暴露）
    run_schema = {
        "params": [],
    }

    def setup_actions(self):
        """注册所有业务 Actions（create/status/close 已并入 init/cleanup 生命周期）"""

        self.register_action(
            "scroll_and_extract",
            self.action_scroll_and_extract,
            description="滚动页面并提取内容（推文+文章），立即保存并返回统计信息",
            params_schema={
                "params": [
                    {"name": "scroll_times", "type": "integer", "required": False, "default": 10},
                    {"name": "max", "type": "integer", "required": False, "default": 100},
                    {"name": "time_range", "type": "integer", "required": False, "default": 24},
                    {"name": "reset", "type": "boolean", "required": False, "default": True}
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
                        "description": "恒为 home_timeline"
                },
                "total_collected": {
                        "type": "integer",
                        "description": "收集到的资源总数"
                },
                "tweets": {
                        "type": "integer",
                        "description": "其中推文数"
                },
                "articles": {
                        "type": "integer",
                        "description": "其中文章数"
                },
                "time_range_hours": {
                        "type": "integer",
                        "description": "生效的时间范围（小时）"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                }
        },)

        self.resources: List[Resource] = []
        self._response_handler_registered = False
        self.out_time_time_number = 0
        self.out_time_max = 5
        self.stop_scroll = False
        self.time_range = 24

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：导航到固定入口的首页时间线"""
        url = "https://x.com/home"
        await self.action_intercept_response(session, {"enable": True})

        logger.info(f"Navigating to: {url}")
        await session.page.goto(url)
        await asyncio.sleep(3)

        return {
            "status": "success",
            "url": session.page.url,
            "title": await session.page.title()
        }

    async def action_scroll_and_extract(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """滚动页面并提取内容（推文+文章），立即保存并返回统计信息"""
        scroll_times = action_params.get('scroll_times', 10)
        max = action_params.get('max', 100)
        time_range = action_params.get('time_range', 24)
        # 默认不重置：init() 导航期间拦截器已在收数据；要全新数据请开新 session
        reset = action_params.get('reset', False)

        if reset:
            self.resources = []
        self.out_time_time_number = 0
        self.stop_scroll = False
        self.time_range = time_range

        from src.utils import HumanUtils
        for i in range(scroll_times):
            if self.stop_scroll:
                break
            logger.info(f"[首页推荐] Scroll {i + 1}")
            await HumanUtils.smart_scroll(session.page, 1, 3)

        # 宽限期：拦截器解析大响应体（~1MB）需 1-2s，滚动循环可能先结束；
        # 不等的话 action 返回 0 条且 close 会拔掉监听器，数据永远丢
        for _ in range(8):
            if self.stop_scroll:
                break
            await asyncio.sleep(0.5)
            if not self.resources:
                continue
            # 数据已到，再给在途解析 0.5s 收尾
            await asyncio.sleep(0.5)
            break

        # 保存数据并返回统计信息
        count = min(len(self.resources), max)

        # 保存数据（即存即落库）
        stats = None
        if self.resources:
            stats = await session.save_resources(self.resources)
            logger.info(f"[首页推荐] 保存完成: added={stats['added']}, updated={stats['updated']}")

        # 统计类型
        tweet_count = len([r for r in self.resources if r.resource_type == "tweet"])
        article_count = len([r for r in self.resources if r.resource_type == "article"])

        return {
            "status": "success",
            "page_type": "home_timeline",
            "total_collected": count,
            "tweets": tweet_count,
            "articles": article_count,
            "time_range_hours": time_range,
            "storage_stats": stats
        }

    async def action_intercept_response(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """拦截响应"""
        enable = action_params.get('enable', True)
        if enable:
            if not self._response_handler_registered:
                session.page.on("response", self._intercept_response)
                self._response_handler_registered = True
        return {"status": "success", "interception_enabled": enable}

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾：停止滚动（页面/连接由 SessionManager 释放，数据已在 scroll_and_extract 中保存）"""
        self.stop_scroll = True
        logger.info(f"[cleanup] 设置停止滚动标志")

        return {
            "status": "success",
            "message": "Twitter random reading actor 已清理",
            "resources_collected": len(self.resources)
        }

    async def _intercept_response(self, response: Response):
        """拦截API响应"""
        content_type = response.headers.get("content-type", "")
        if "application/json" in content_type:
            if "/HomeTimeline" in response.url or "/HomeLatestTimeline" in response.url:
                logger.info(f"[Intercept] {response.url[:80]}...")
                try:
                    data = await response.json()
                    resources = self.parse_home_timeline(data)
                    logger.info(f"[Intercept] 解析到 {len(resources)} 条（过滤前）")
                    self._process_resources(resources)
                except Exception as e:
                    logger.error(f"[Intercept] Parse failed: {e}")

    def _process_resources(self, resources: List[Resource]):
        """处理资源"""
        for r in resources:
            if utils.time_within(r.resource_create_time, time_delta=self.time_range):
                self.resources.append(r)
            else:
                self.out_time_time_number += 1
                logger.info(f"[Intercept] 超出时间范围: {r.resource_create_time} (>{self.time_range}h)")
                if self.out_time_time_number >= self.out_time_max:
                    self.stop_scroll = True

    def parse_home_timeline(self, data: dict) -> List[Resource]:
        """解析时间线"""
        instructions = jmespath.search('data.home.home_timeline_urt.instructions', data)
        if not instructions:
            return []

        tweets = []
        for instruction in instructions:
            if instruction.get('type') == 'TimelineAddEntries':
                for entry in instruction.get('entries', []):
                    entry_id = entry.get("entryId", "")
                    if entry_id.startswith("tweet"):
                        tweet_result = jmespath.search('content.itemContent.tweet_results.result', entry)
                        if not tweet_result:
                            continue
                        # 转推 wrapper：legacy.retweeted_status_result 指向原推文，记 retweeted_tweet 溯源
                        if tweet_result.get('legacy', {}).get("retweeted_status_result", {}):
                            tweets.append(self._extract_share_tweet_data(tweet_result))
                        else:
                            tweets.append(self._extract_tweet_data(tweet_result))
        return tweets

    def _extract_tweet_data(self, tweet_result) -> Resource:
        """提取推文/文章数据（自动判断类型）"""
        if not tweet_result:
            return None

        # 检查是否为文章
        if 'article' in tweet_result:
            return self._extract_article_data(tweet_result)
        else:
            return self._extract_original_tweet_data(tweet_result)

    def _extract_article_data(self, tweet_result) -> Resource:
        """提取文章数据"""
        try:
            article = jmespath.search('article.article_results.result', tweet_result)
            if not article:
                # 回退到推文处理
                return self._extract_original_tweet_data(tweet_result)

            # 提取用户信息
            user_result = tweet_result.get('core', {}).get('user_results', {}).get('result', {})
            user_legacy = user_result.get('legacy', {})
            user_core = user_result.get('core', {})
            screen_name = user_core.get('screen_name', '')

            author = Author(
                id=user_result.get('rest_id', ''),
                author_url=f"https://x.com/{screen_name}",
                author_name=screen_name,
                author_display_name=user_core.get('name', ''),
                followers_count=user_legacy.get("followers_count", 0),
                following_count=user_legacy.get("following_count", 0)
            )

            # 提取文章内容
            legacy = tweet_result.get('legacy', {})
            views = tweet_result.get('views', {})

            analytics = Analytics(
                view_count=int(views.get("count", "0") or 0),
                like_count=legacy.get("favorite_count", 0),
                reply_count=legacy.get("reply_count", 0),
                share_count=legacy.get("retweet_count", 0)
            )

            title = article.get('title', '') or ''
            summary = article.get('summary_text', '') or ''

            # 封面图（与 twitter_article_actor 的列表提取一致）
            links: List[ResourceLink] = []
            cover_url = jmespath.search('cover_media.media_info.original_img_url', article)
            if cover_url:
                links.append(ResourceLink(type="image", url=cover_url))

            # 简化版文章内容提取（完整解析需要 Draft.js 处理）
            content_state = article.get('content_state', {})
            if content_state.get('blocks'):
                blocks = content_state.get('blocks', [])
                texts = [block.get('text', '') for block in blocks if block.get('text')]
                body_content = "\n\n".join(texts)
            else:
                body_content = legacy.get("full_text", "")

            # 拼接完整内容
            parts = []
            if title:
                parts.append(f"# {title}")
            if summary:
                parts.append(f"> {summary}".replace("\n", "\n> "))
            if body_content:
                parts.append(body_content)
            content = "\n\n".join(parts).strip()

            return Resource(
                id=tweet_result.get('rest_id', ''),
                resource_url=f"https://x.com/{screen_name}/status/{tweet_result.get('rest_id', '')}",
                resource_content=content,  # 正文不截断
                resource_type="article",
                description=title,
                resource_platform="X/Twitter",
                resource_author_name=screen_name,
                resource_author_display_name=user_core.get('name', ''),
                resource_links=links,
                is_pinned=False,
                analytics=analytics,
                resource_create_time=legacy.get("created_at", "")
            )
        except Exception as e:
            logger.error(f"[提取文章数据失败: {e}")
            return self._extract_original_tweet_data(tweet_result)

    def _extract_common_tweet_data(self, tweet_result) -> Resource:
        """提取推文公共数据（作者/分析指标/媒体·外链/标签，正文不截断）"""
        tweet_id = tweet_result.get('rest_id', '')

        user_result = tweet_result.get('core', {}).get('user_results', {}).get('result', {})
        user_legacy = user_result.get('legacy', {})
        user_core = user_result.get('core', {})
        screen_name = user_core.get('screen_name', '')

        author = Author(
            id=user_result.get('rest_id', ''),
            author_url=f"https://x.com/{screen_name}",
            author_name=screen_name,
            author_display_name=user_core.get('name', ''),
            followers_count=user_legacy.get("followers_count", 0),
            following_count=user_legacy.get("following_count", 0)
        )

        legacy = tweet_result.get('legacy', {})
        views = tweet_result.get('views', {})

        analytics = Analytics(
            view_count=int(views.get("count", "0") or 0),
            like_count=legacy.get("favorite_count", 0),
            reply_count=legacy.get("reply_count", 0),
            share_count=legacy.get("retweet_count", 0),
            bookmark_count=legacy.get("bookmark_count", 0),
            referenced_count=legacy.get("quote_count", 0)
        )

        links: List[ResourceLink] = []
        extended_entities = legacy.get('extended_entities', {})
        for media_item in extended_entities.get('media', []):
            # photo/animated_gif → image（画廊同渲染），video → 最高码率 mp4 直链
            mtype = "video" if media_item.get('type') == 'video' else "image"
            murl = media_item.get('media_url_https', '')
            if mtype == "video":
                variants = media_item.get('video_info', {}).get('variants', [])
                video_variants = [v for v in variants if v.get('content_type') == 'video/mp4']
                if video_variants:
                    murl = max(video_variants, key=lambda x: x.get('bitrate', 0))['url']
            links.append(ResourceLink(type=mtype, url=murl))

        hashtags = [ht.get('text', '') for ht in legacy.get('entities', {}).get('hashtags', [])]

        for url_entity in legacy.get('entities', {}).get('urls', []):
            links.append(ResourceLink(
                type="link",
                url=url_entity.get('url', ''),
                expanded_url=url_entity.get('expanded_url', ''),
            ))

        note_tweet = tweet_result.get('note_tweet', {}).get('note_tweet_results', {}).get('result', {})
        content = note_tweet.get("text", "") if note_tweet.get("text", "") else legacy.get("full_text", "")

        return Resource(
            id=tweet_id,
            resource_url=f"https://x.com/{screen_name}/status/{tweet_id}",
            resource_content=content,
            resource_type="tweet",
            resource_platform="X/Twitter",
            resource_author_name=author.author_name,
            resource_author_display_name=author.author_display_name,
            resource_author_url=author.author_url,
            resource_links=links,
            hashtags=hashtags,
            is_pinned=False,
            analytics=analytics,
            resource_create_time=legacy.get("created_at", "")
        )

    def _extract_original_tweet_data(self, tweet_result) -> Resource:
        """提取原创推文数据（引用推文只记 URL 溯源进 resource_links，不建嵌套资源）"""
        resource = self._extract_common_tweet_data(tweet_result)
        resource.resource_type = "tweet"

        quoted_status_result = tweet_result.get('quoted_status_result', {}).get("result", {})
        if quoted_status_result != {}:
            quoted = self._extract_common_tweet_data(quoted_status_result)
            if quoted.id:
                resource.resource_links.append(ResourceLink(
                    type="quoted_tweet",
                    url=quoted.resource_url,
                    author=quoted.resource_author_name,
                ))

        return resource

    def _extract_share_tweet_data(self, tweet_result) -> Resource:
        """提取转推推文数据（类型统一为 tweet，转推来源记入 resource_links）"""
        resource = self._extract_common_tweet_data(tweet_result)
        resource.resource_type = "tweet"

        retweeted_status_result = tweet_result.get('legacy', {}).get("retweeted_status_result", {}).get("result", {})
        if retweeted_status_result != {}:
            shared_tweet = self._extract_common_tweet_data(retweeted_status_result)
            if shared_tweet.id:
                resource.resource_links.append(ResourceLink(
                    type="retweeted_tweet",
                    url=shared_tweet.resource_url,
                    author=shared_tweet.resource_author_name,
                ))

        return resource
