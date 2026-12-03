"""
Twitter/X 搜索结果抓取 Actor

拦截 SearchTimeline GraphQL 响应，提取搜索命中的推文（与用户时间线同构的
tweet_results.result 结构），即存即落库；查询词建档为 keyword 父资源（词谱系）。

run 输入二选一：
- query：搜索关键词，actor 构建 https://x.com/search?q=<query>
- url：完整搜索 URL（可带高级筛选或 Tab，如 …&f=live / &min_faves=100 / f=user）
"""
import logging
import asyncio
from typing import List, Dict, Any, Optional
from urllib.parse import urlencode, urlparse, parse_qs
from playwright.async_api import Response

from src.actors.base import BaseActor
from src.models import Resource, Author, Analytics, ResourceLink, keyword_id
from src import utils
from src.utils import HumanUtils

import jmespath

logger = logging.getLogger(__name__)


class TwitterSearchActor(BaseActor):
    """Twitter/X 搜索页面 Actor"""

    actor_name = "twitter_search_actor"
    actor_description = (
        "Twitter/X 搜索抓取Actor · query 或完整搜索 URL 二选一"
        "（如 https://x.com/search?q=Hammond，可带 f=live / min_faves 等筛选）"
    )
    mode = "browser"
    # run 初始化：query / url 二选一（API 层预检 requires_any，缺省直接 400）
    run_schema = {
        "params": [
            {"name": "query", "type": "string", "required": False,
             "description": "搜索关键词（构建 x.com/search?q=…）"},
            {"name": "url", "type": "string", "required": False,
             "description": "完整搜索 URL（可带筛选：…&f=live 实时 / &f=user 用户 / &min_faves=100）"},
        ],
        "requires_any": ["query", "url"],
    }

    # X 搜索入口
    SEARCH_URL = "https://x.com/search"

    def setup_actions(self):
        """注册业务 Actions（create/status/close 已并入 init/cleanup 生命周期）"""
        self.register_action(
            "intercept_response",
            self.action_intercept_response,
            description="拦截API响应",
            params_schema={
                "params": [
                    {"name": "enable", "type": "boolean", "required": False, "default": True, "description": "是否启用拦截"}
                ]
            },
            result_schema={
                "status": {
                    "type": "string",
                    "description": "success | error"
                },
                "interception_enabled": {
                    "type": "boolean",
                    "description": "拦截器是否已启用"
                }
            },
        )

        self.register_action(
            "scroll_and_extract",
            self.action_scroll_and_extract,
            description="滚动搜索结果页并提取推文，立即保存并返回统计信息",
            params_schema={
                "params": [
                    {"name": "scroll_times", "type": "integer", "required": False, "default": 10, "description": "滚动次数"},
                    {"name": "max", "type": "integer", "required": False, "default": 100, "description": "最大提取数量"},
                    {"name": "time_range", "type": "integer", "required": False, "default": 0,
                     "description": "时间范围(小时)，0 = 不过滤；超范围连续 5 条自动停滚"},
                    {"name": "reset", "type": "boolean", "required": False, "default": False, "description": "是否重置已收集的数据"}
                ]
            },
            result_schema={
                "status": {
                    "type": "string",
                    "description": "success | error"
                },
                "page_type": {
                    "type": "string",
                    "description": "恒为 search"
                },
                "query": {
                    "type": "string",
                    "description": "当前搜索词（直接传 url 时从 q 参数解析）"
                },
                "total_collected": {
                    "type": "integer",
                    "description": "收集到的推文数"
                },
                "storage_stats": {
                    "type": "object",
                    "description": "落库统计 {total, added, updated, skipped}"
                }
            },
        )

        # 初始化内部状态
        self.query = ""          # 当前搜索词（输入建档 / 返回值用）
        self.current_url = ""    # 实际导航的搜索 URL
        self.resources: List[Resource] = []
        self._seen_ids: set = set()  # 会话内按推文 id 去重（cursor 翻页会重复投递）
        self._response_handler_registered = False
        self.out_time_time_number = 0
        self.out_time_max = 5
        self.stop_scroll = False
        self.time_range = 0
        self._is_closing = False

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：query / url 构建搜索入口并导航（拦截器必须在 goto 前注册，
        SearchTimeline 首屏响应在 goto 期间就返回，事后注册会错过）"""
        url_in = (params.get("url") or "").strip()
        query = (params.get("query") or "").strip()

        if url_in:
            target = url_in
            q = parse_qs(urlparse(target).query).get("q", [""])[0]
            self.query = q
        else:
            target = f"{self.SEARCH_URL}?{urlencode({'q': query})}"
            self.query = query
        self.current_url = target

        logger.info(f"[init] 导航到搜索页: {target}（词: {self.query!r}）")
        if not self._response_handler_registered:
            await self.action_intercept_response(session, {"enable": True})
        await session.page.goto(target, timeout=60000)
        await asyncio.sleep(3)

        return {
            "status": "success",
            "message": "Twitter search actor initialized",
            "actor": self.actor_name,
            "query": self.query,
            "url": session.page.url,
            "title": await session.page.title()
        }

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾：停止滚动（页面/连接由 SessionManager 释放，数据已在 scroll_and_extract 中保存）"""
        self._is_closing = True
        self.stop_scroll = True
        logger.info("[cleanup] 设置关闭标志，停止所有滚动操作")

        return {
            "status": "success",
            "message": "Twitter search actor 已清理",
            "resources_collected": len(self.resources)
        }

    # ===== Actions =====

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
        """滚动搜索结果页并提取推文，即存即落库"""
        scroll_times = action_params.get('scroll_times', 10)
        max = action_params.get('max', 100)
        time_range = action_params.get('time_range', 0)
        reset = action_params.get('reset', False)

        # 确保响应拦截已启用
        if not self._response_handler_registered:
            await self.action_intercept_response(session, {"enable": True})

        if reset:
            logger.info("[搜索] 重置收集器，开始新的抓取会话")
            self.resources = []
            self._seen_ids = set()
        else:
            logger.info(f"[搜索] 累加模式，当前已有 {len(self.resources)} 条数据")

        self.out_time_time_number = 0
        self.stop_scroll = False
        self.time_range = time_range

        for i in range(scroll_times):
            if self._is_closing:
                logger.info("[搜索] 检测到关闭标志，停止滚动")
                break
            if self.stop_scroll:
                logger.info("[搜索] 满足停止条件（超时范围/已达上限），停止滚动")
                break
            logger.info(f"[搜索] 第 {i + 1} 次滚动...")
            await HumanUtils.smart_scroll(session.page, 1, 3)

        # 宽限期：最后一个大响应体解析可能晚于滚动循环结束（同 twitter_user 的处理）
        if not self.stop_scroll and not self.resources:
            for _ in range(8):
                await asyncio.sleep(0.5)
                if self.resources:
                    await asyncio.sleep(0.5)
                    break

        tweet_count = min(len(self.resources), max)

        stats = None
        if self.resources:
            # 输入建档：查询词 → keyword 父资源（与 suggest/search/trends 同 id 规则，词谱系串联）；
            # 直接传 url 拿不到词时不建档
            stats = await session.save_resources(
                self.resources[:max], parent_resource=self._query_parent_resource()
            )
            logger.info(f"[搜索] 保存完成: added={stats['added']}, updated={stats['updated']}")

        return {
            "status": "success",
            "page_type": "search",
            "query": self.query,
            "total_collected": tweet_count,
            "storage_stats": stats
        }

    def _query_parent_resource(self) -> Optional[Resource]:
        """输入建档：当前查询词 → keyword 父资源（id 与 suggest 词同规则）"""
        query = (self.query or "").strip()
        if not query:
            return None
        return Resource(
            id=keyword_id(query),
            resource_type="keyword",
            resource_url=self.current_url or f"{self.SEARCH_URL}?{urlencode({'q': query})}",
            resource_content=query,
            description="搜索查询词",
            resource_platform="X Search",
            resource_author_name="X Search",
        )

    # ===== 响应拦截处理 =====

    async def _intercept_response(self, response: Response):
        """拦截搜索时间线 API 响应"""
        content_type = response.headers.get("content-type", "")

        if "application/json" in content_type and "SearchTimeline" in response.url:
            logger.info(f"[拦截] SearchTimeline {response.url[:100]}...")
            try:
                data = await response.json()
                resources = self.parse_search_timeline(data)
                logger.info(f"[拦截] 解析到 {len(resources)} 条推文")

                if not resources:
                    return

                in_range = 0
                out_range = 0
                for r in resources:
                    # 会话内按 id 去重（cursor 翻页重复投递）
                    if r.id in self._seen_ids:
                        continue
                    # time_range=0 不过滤（搜索结果本身就是相关性排序）
                    if self.time_range > 0 and not utils.time_within(r.resource_create_time, time_delta=self.time_range):
                        self.out_time_time_number += 1
                        out_range += 1
                        logger.info(f"[拦截] 超出时间范围: {r.resource_create_time}")
                        if self.out_time_time_number >= self.out_time_max:
                            self.stop_scroll = True
                            logger.info("[拦截] 达到超时数量限制，停止滚动")
                        continue
                    self._seen_ids.add(r.id)
                    self.resources.append(r)
                    in_range += 1

                if out_range > 0:
                    logger.info(f"[拦截] 时间范围过滤: {in_range} 条在范围内，{out_range} 条超出范围 ({self.time_range}h)")
            except Exception as e:
                logger.error(f"[拦截] 解析响应失败: {e}")

    # ===== 数据解析方法 =====

    def parse_search_timeline(self, data: dict) -> List[Resource]:
        """解析 SearchTimeline 响应为推文 Resource 列表"""
        instructions = jmespath.search(
            'data.search_by_raw_query.search_timeline.timeline.instructions', data)
        if not instructions:
            logger.info("No search timeline instructions found")
            return []

        tweets = []
        for instruction in instructions:
            if instruction.get('type') != 'TimelineAddEntries':
                continue
            for entry in instruction.get('entries', []):
                entry_id: str = entry.get("entryId", "")
                if not entry_id.startswith("tweet"):
                    continue  # search-*/cursor-* 为相关搜索模块与翻页游标
                tweet_result = jmespath.search('content.itemContent.tweet_results.result', entry)
                if not isinstance(tweet_result, dict):
                    continue
                # 转推 → 提取被转推原推（来源记入 resource_links）
                if tweet_result.get('legacy', {}).get("retweeted_status_result"):
                    tweets.append(self._extract_share_tweet_data(tweet_result))
                else:
                    tweets.append(self._extract_original_tweet_data(tweet_result))
        return tweets

    def _extract_common_tweet_data(self, tweet_result) -> Resource:
        """提取推文公共数据（与 twitter_user 同构）"""
        tweet_id = tweet_result.get('rest_id', '')

        user_result = tweet_result.get('core', {}).get('user_results', {}).get('result', {})
        author = self._extract_user_result(user_result)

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
        if note_tweet.get("text", ""):
            resource_content = note_tweet.get("text", "")
        else:
            resource_content = legacy.get("full_text", "")

        resource = Resource(
            resource_links=links,
            hashtags=hashtags,
            resource_type="tweet",
            id=tweet_id,
            resource_url=f"{author.author_url}/status/{tweet_id}",
            resource_content=resource_content,
            resource_platform="X/Twitter",
            resource_author_name=author.author_name,
            resource_author_display_name=author.author_display_name,
            resource_author_url=author.author_url,
            is_pinned=False,
            analytics=analytics,
            resource_create_time=legacy.get("created_at", "")
        )
        return resource

    def _extract_original_tweet_data(self, tweet_result) -> Resource:
        """提取原创推文数据（引用推文只记 URL 溯源进 resource_links）"""
        resource = self._extract_common_tweet_data(tweet_result)
        resource.resource_type = "tweet"

        quoted_status_result = tweet_result.get('quoted_status_result', {}).get("result", {})
        if quoted_status_result != {}:
            quoted = self._extract_common_tweet_data(quoted_status_result)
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
            resource.resource_links.append(ResourceLink(
                type="retweeted_tweet",
                url=shared_tweet.resource_url,
                author=shared_tweet.resource_author_name,
            ))

        return resource

    def _extract_user_result(self, user_result) -> Author:
        """提取用户数据"""
        user_legacy = user_result.get('legacy', {})
        user_core = user_result.get('core', {})
        name = user_core.get('screen_name', '')
        display_name = user_core.get('name', '')

        return Author(
            id=user_result.get('rest_id', ''),
            author_url=f"https://x.com/{name}",
            author_name=name,
            author_display_name=display_name,
            followers_count=user_legacy.get("followers_count", 0),
            following_count=user_legacy.get("following_count", 0),
            description=""
        )
