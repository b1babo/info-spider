"""Twitter/X 单条推文 Actor。

自动判断推文URL是普通推文还是文章，然后提取相应内容。
推文和文章使用相同的URL格式（/status/{id}），需要通过API响应检测。
"""
import asyncio
import logging
from typing import List, Dict, Any, Optional

import jmespath
from playwright.async_api import Response

from src.actors.base import BaseActor
from src.actors.twitter.article import draftjs_to_markdown
from src.models import Resource, Author, Analytics, ResourceLink
from src.utils import HumanUtils

logger = logging.getLogger(__name__)


def _parse_metric(text: str) -> int:
    """解析 X 界面计数文本（支持 K/M/B 单位与千分位逗号）"""
    import re
    numbers = re.findall(r'[\d.]+[KMB]?', (text or "").strip())
    if not numbers:
        return 0
    num_str = numbers[0].upper()
    try:
        if 'K' in num_str:
            return int(float(num_str.replace('K', '')) * 1000)
        if 'M' in num_str:
            return int(float(num_str.replace('M', '')) * 1000000)
        if 'B' in num_str:
            return int(float(num_str.replace('B', '')) * 1000000000)
        return int(float(num_str))
    except ValueError:
        return 0


class TwitterTweetActor(BaseActor):
    """Twitter/X 单条推文 Actor"""

    actor_name = "twitter_tweet_actor"
    actor_description = (
        "Twitter/X 单条推文操作Actor，自动判断推文或文章类型 · "
        "入口即推文 status 页 https://x.com/<user>/status/<id> · "
        "visit 默认连回复一起抓取：回复是对话类子节点挂主推文 comment_ids（行仍是 tweet 类型），"
        "带 reply_to 溯源链接（推荐/推广推文自动排除）"
    )
    mode = "browser"
    # run 初始化：tweet_url 必填（目标推文/文章的 status 页 URL）
    run_schema = {
        "params": [
            {"name": "tweet_url", "type": "string", "required": True,
             "description": "推文/文章 URL，如 https://x.com/Kristof_Poland/status/2075539011502817493"},
        ],
    }
    # 重抓：库内 tweet/article 资源 → run(tweet_url=resource_url) + visit
    refetch = {"platform": "x", "resource_types": ["tweet", "article"],
               "action": "visit", "url_to": "tweet_url"}

    def setup_actions(self):
        """注册所有单条推文业务 Actions（close 已并入 cleanup 生命周期）"""

        self.register_action(
            "visit",
            self.action_visit,
            description="访问单条推文URL并自动判断类型（推文/文章），默认连回复一起抓取入库",
            params_schema={
                "params": [
                    {"name": "tweet_url", "type": "string", "required": False,
                     "description": "推文URL（缺省用 run 时传入的），如 https://x.com/Kristof_Poland/status/2075539011502817493"},
                    {"name": "extract_replies", "type": "boolean", "required": False, "default": True,
                     "description": "是否提取回复（默认开启，与 reddit_post_actor 的 visit 保持一致）；"
                                    "语义过滤：只收 reply_to 指向主推文或已收回复的推文（楼中楼），"
                                    "'发现更多'推荐与推广注入自动排除"},
                    {"name": "max_replies", "type": "integer", "required": False, "default": 20,
                     "description": "最大回复数量"}
                ]
            }
        ,
    result_schema={
                "status": {
                        "type": "string",
                        "description": "success | warning（页面加载但提取失败） | error"
                },
                "type": {
                        "type": "string",
                        "description": "内容类型：tweet | article"
                },
                "tweet": {
                        "type": "object",
                        "description": "type=tweet 时：{id, content, author, url, likes, replies, retweets, created_at}"
                },
                "article": {
                        "type": "object",
                        "description": "type=article 时：{id, title, content, author, url, views, likes, created_at}"
                },
                "replies_count": {
                        "type": "integer",
                        "description": "抓到的回复总数（全量已入库）"
                },
                "replies": {
                        "type": "array",
                        "description": "回复预览（前 5 条，{author, content}）"
                },
                "message": {
                        "type": "string",
                        "description": "warning / error 时的说明"
                },
                "url": {
                        "type": "string",
                        "description": "访问的推文 URL"
                }
        },)

        # 初始化内部状态
        self.current_tweet_url = ""  # run 时由 init 从参数写入
        self.resources: List[Resource] = []
        self.reply_resources: List[Resource] = []  # 回复推文（visit 时以主推文为父入库）
        self._reply_payloads: List[dict] = []  # 导航期间收集的 TweetDetail 原始响应（init 挂收集器，init/visit 共用）
        self._collector_attached = False  # TweetDetail 收集器是否已挂（每 session 挂一次，跨 invoke 复用）
        self.detected_type: Optional[str] = None  # 'tweet' 或 'article'

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：导航到 run 传入的推文 status 页（visit 可零参数直接抽取）。

        TweetDetail 收集器必须先于导航挂上——这样 init 这次加载的首屏 payload 直接有效，
        visit 无需重复导航（省一次页面加载，也不虚增目标推文的 view_count）"""
        tweet_url = (params.get("tweet_url") or "").strip()
        if not tweet_url:
            return {"status": "error", "message": "tweet_url is required"}

        self.current_tweet_url = tweet_url
        self._attach_detail_collector(session)
        logger.info(f"[init] 导航到推文页: {tweet_url}")
        await session.page.goto(tweet_url, timeout=60000)
        await asyncio.sleep(2)
        return {
            "status": "success",
            "message": "Twitter tweet actor initialized",
            "actor": self.actor_name,
            "url": session.page.url,
            "title": await session.page.title(),
        }

    async def action_visit(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """访问单条推文URL并自动判断类型"""
        tweet_url = (action_params.get('tweet_url') or self.current_tweet_url or "").strip()
        extract_replies = action_params.get('extract_replies', True)
        max_replies = action_params.get('max_replies', 20)

        if not tweet_url:
            return {
                "status": "error",
                "message": "tweet_url is required（run 时未传且 visit 未指定）"
            }

        logger.info(f"[TwitterTweetActor] Visiting: {tweet_url}")

        # 重置状态
        self.resources = []
        self.reply_resources: List[Resource] = []
        self.detected_type = None

        # 复用判定：同一 tab 已在目标推文页且 init 导航期间首屏 payload 已到手 → 不再重复导航
        # （TweetDetail 响应在导航期间就返回，收集器已在 init 挂上，init 那次加载即是有效数据）
        target_id = tweet_url.rstrip('/').split('/')[-1].split('?')[0]
        on_target = bool(target_id) and target_id in (session.page.url or "")
        reuse_payloads = on_target and bool(self._reply_payloads)
        if not reuse_payloads:
            # 换目标或无 payload：重置收集数据，重新导航（收集器幂等挂载）
            self._reply_payloads = []
            self._attach_detail_collector(session)

        try:
            if reuse_payloads:
                logger.info("[TwitterTweetActor] 页面已在目标推文且首屏 payload 已收集，跳过重复导航")
                # 类型直接从 payload 判定（文章优先，判据与 _scan_payloads_for_type 一致）
                self.detected_type = self._scan_payloads_for_type(target_id) or "tweet"
            else:
                # 1. 访问页面（收集器已在上方挂好，TweetDetail 响应在导航期间返回）
                await session.page.goto(tweet_url, timeout=60000)

                # 2. 轮询等待 payload 到手后按其判型（bounded，最长 12s）。
                #    旧实现在响应到达前就快照检测结果，文章页必然误判成推文（正文只剩 t.co 链接）
                self.detected_type = await self._detect_type_from_payloads(target_id)

                # 3. 推文页等首屏元素；文章页没有 tweetText，不傻等
                if self.detected_type != "article":
                    try:
                        await session.page.wait_for_selector('[data-testid="tweet"]', timeout=5000)
                    except Exception:
                        logger.warning("Tweet selector not found, page may have loaded differently")

            # 3. 根据检测到的类型提取内容
            if self.detected_type == "article":
                logger.info(f"[TwitterTweetActor] Detected as ARTICLE, using article extraction")
                result = await self._extract_article(session, tweet_url)
            else:
                logger.info(f"[TwitterTweetActor] Detected as TWEET, using tweet extraction")
                result = await self._extract_tweet(session, tweet_url, extract_replies, max_replies)

            # 4. 保存数据并返回结果（即存即落库）：回复以主推文为父入库
            storage_stats = await self._persist(session)
            self.resources = []      # 已落库，清空避免 cleanup 重复保存（重复 UPDATE 会虚增 capture_count 与快照）
            self.reply_resources = []
            if storage_stats:
                logger.info(f"[TwitterTweetActor] 保存完成: added={storage_stats['added']}, updated={storage_stats['updated']}")

            # 添加保存信息到结果中
            result["storage_stats"] = storage_stats

            return result

        except Exception as e:
            logger.error(f"[TwitterTweetActor] Error visiting {tweet_url}: {e}")
            return {
                "status": "error",
                "message": str(e),
                "url": tweet_url
            }
        # 收集器不摘除：跨 invoke 复用（再次 visit 直接用已有 payload），session 关闭时随 page 释放

    def _attach_detail_collector(self, session):
        """注册 TweetDetail 响应收集器（每 session 幂等挂一次）。

        必须在 goto 前注册——首屏 TweetDetail 响应在导航期间就返回，
        事后注册会错过（与 twitter_user/search actor 同一教训）"""
        if self._collector_attached:
            return

        async def collect_reply_payload(response: Response):
            if "/graphql/" not in response.url:
                return
            if "application/json" not in response.headers.get("content-type", ""):
                return
            try:
                data = await response.json()
            except Exception:
                return
            # 文章详情可能不在 TweetDetail op 里（TweetResultByRestId 等同样带 tweetResult）：
            # 凡带 tweetResult / threaded 结构的 payload 都收集，判型与正文共用；
            # _collect_detail_tweets 只认 threaded 结构，多余形状不影响回复提取
            if ("TweetDetail" in response.url
                    or jmespath.search('data.tweetResult.result', data) is not None
                    or jmespath.search('data.threaded_conversation_with_injections_v2', data) is not None):
                self._reply_payloads.append(data)

        session.page.on("response", collect_reply_payload)
        self._collector_attached = True

    def _scan_payloads_for_type(self, focal_id: str) -> Optional[str]:
        """单轮扫描已收集 payload 判型。

        文章优先（article 命中任何 payload 即判文章——文章详情可能晚于推文壳到达，
        不能先到先判）；焦点推文结构齐备且无 article → tweet；证据不足 → None"""
        article_hit = False
        tweet_hit = False
        for p in self._reply_payloads:
            result = jmespath.search('data.tweetResult.result', p)
            if isinstance(result, dict):
                if 'article' in result:
                    article_hit = True
                elif result.get('rest_id') == focal_id:
                    tweet_hit = True
            threaded_results = jmespath.search(
                'data.threaded_conversation_with_injections_v2.instructions[].entries[].'
                'content.itemContent.tweet_results.result', p) or []
            for r in threaded_results:
                if isinstance(r, dict) and r.get('rest_id') == focal_id:
                    if 'article' in r:
                        article_hit = True
                    else:
                        tweet_hit = True
        if article_hit:
            return "article"
        if tweet_hit:
            return "tweet"
        return None

    async def _detect_type_from_payloads(self, focal_id: str, timeout: float = 12.0) -> str:
        """轮询扫描 payload 判型（bounded）。

        超时按 tweet 兜底（推文提取链路自己还会从 payload/DOM 补抓）"""
        loop = asyncio.get_event_loop()
        deadline = loop.time() + timeout
        while True:
            t = self._scan_payloads_for_type(focal_id)
            if t:
                return t
            if loop.time() >= deadline:
                logger.warning(f"[TwitterTweetActor] 判型超时（{timeout}s），按推文处理")
                return "tweet"
            await asyncio.sleep(0.5)

    async def _extract_tweet(self, session, url: str, extract_replies: bool = False,
                           max_replies: int = 20) -> Dict[str, Any]:
        """提取普通推文内容"""
        try:
            tweet_data = await self._extract_tweet_from_page(session, url)

            if tweet_data:
                self.resources.append(tweet_data)

                # 推文本体若是回复（in_reply_to_*），补 reply_to 溯源链接指向上文推文
                await self._attach_reply_to_link(tweet_data)

                # 提取回复（真正入库：type=tweet，pk 声明对话关系进主推文 comment_ids）
                replies: List[Resource] = []
                if extract_replies:
                    replies = await self._extract_replies_from_page(session, max_replies)
                self.reply_resources = replies

                return {
                    "status": "success",
                    "type": "tweet",
                    "tweet": {
                        "id": tweet_data.id,
                        "content": tweet_data.resource_content,
                        "author": tweet_data.resource_author_name,
                        "url": tweet_data.resource_url,
                        "likes": tweet_data.analytics.like_count if tweet_data.analytics else 0,
                        "replies": tweet_data.analytics.reply_count if tweet_data.analytics else 0,
                        "retweets": tweet_data.analytics.share_count if tweet_data.analytics else 0,
                        "created_at": tweet_data.resource_create_time
                    },
                    "replies_count": len(replies),
                    "replies": [  # 只返回前5条作为预览（全量已入库）
                        {
                            "author": r.resource_author_name or r.resource_author_display_name,
                            "content": (r.resource_content or "")[:200],
                            "url": r.resource_url,
                        }
                        for r in replies[:5]
                    ]
                }
            else:
                return {
                    "status": "warning",
                    "message": "Tweet page loaded but content extraction failed",
                    "url": url
                }
        except Exception as e:
            logger.error(f"[TwitterTweetActor] Error extracting tweet: {e}")
            return {
                "status": "error",
                "message": str(e),
                "url": url
            }

    async def _extract_article(self, session, url: str) -> Dict[str, Any]:
        """提取文章内容"""
        try:
            # 使用文章特定的提取逻辑
            article_data = await self._extract_article_from_page(session, url)

            if article_data:
                self.resources.append(article_data)

                return {
                    "status": "success",
                    "type": "article",
                    "article": {
                        "id": article_data.id,
                        "title": article_data.description,  # 文章标题存储在 description 中
                        "content": article_data.resource_content,
                        "author": article_data.resource_author_name,
                        "url": article_data.resource_url,
                        "views": article_data.analytics.view_count if article_data.analytics else 0,
                        "likes": article_data.analytics.like_count if article_data.analytics else 0,
                        "created_at": article_data.resource_create_time
                    }
                }
            else:
                return {
                    "status": "warning",
                    "message": "Article page loaded but content extraction failed",
                    "url": url
                }
        except Exception as e:
            logger.error(f"[TwitterTweetActor] Error extracting article: {e}")
            return {
                "status": "error",
                "message": str(e),
                "url": url
            }

    async def _extract_tweet_from_page(self, session, url: str) -> Optional[Resource]:
        """提取焦点推文：优先 TweetDetail GraphQL payload（已在 visit 导航期间收集，
        note_tweet 长文全文 + 精确计数），payload 未到手再回退 DOM 提取"""
        focal_id = url.rstrip('/').split('/')[-1].split('?')[0]

        # 宽限等待：TweetDetail 可能晚于 goto 返回
        for _ in range(8):
            if self._reply_payloads:
                break
            await asyncio.sleep(0.5)

        for tr in self._collect_detail_tweets(self._reply_payloads):
            if tr.get('rest_id') == focal_id:
                logger.info("[TwitterTweetActor] 焦点推文走 TweetDetail payload 提取")
                return self._build_tweet_resource(tr)

        logger.info("[TwitterTweetActor] payload 中未找到焦点推文，回退 DOM 提取")
        return await self._extract_tweet_from_dom(session, url)

    async def _extract_tweet_from_dom(self, session, url: str) -> Optional[Resource]:
        """回退：从页面元素提取推文内容（payload 不可用时）"""
        try:
            # 获取推文文本
            selectors = [
                '[data-testid="tweetText"]',
                '[data-testid="tweet"] div[lang]',
            ]

            content = ""
            for selector in selectors:
                try:
                    element = await session.page.query_selector(selector)
                    if element:
                        content = await element.inner_text()
                        break
                except:
                    continue

            # 获取作者信息
            author_name = ""
            author_display_name = ""
            author_url = ""
            try:
                author_elem = await session.page.query_selector('[data-testid="User-Name"] a')
                if author_elem:
                    author_url = await author_elem.get_attribute('href')
                    author_text = await author_elem.inner_text()
                    author_name = author_text.strip().lstrip('@')
            except:
                pass

            # 获取显示名称
            try:
                display_elem = await session.page.query_selector('[data-testid="User-Name"] span span')
                if display_elem:
                    author_display_name = await display_elem.inner_text()
            except:
                pass

            # 获取时间戳
            create_time = ""
            try:
                time_elem = await session.page.query_selector('time')
                if time_elem:
                    create_time = await time_elem.get_attribute('datetime')
            except:
                pass

            # 提取 analytics（点赞、转发等）
            analytics = Analytics()
            try:
                analytics_selectors = {
                    'reply_count': '[data-testid="reply"] span',
                    'retweet_count': '[data-testid="retweet"] span',
                    'like_count': '[data-testid="like"] span',
                }

                for key, selector in analytics_selectors.items():
                    try:
                        elem = await session.page.query_selector(selector)
                        if elem:
                            text = await elem.inner_text()
                            # 解析数字（支持 K, M 等单位）
                            import re
                            numbers = re.findall(r'[\d.]+[KMB]?', text)
                            if numbers:
                                num_str = numbers[0].upper()
                                if 'K' in num_str:
                                    value = float(num_str.replace('K', '')) * 1000
                                elif 'M' in num_str:
                                    value = float(num_str.replace('M', '')) * 1000000
                                elif 'B' in num_str:
                                    value = float(num_str.replace('B', '')) * 1000000000
                                else:
                                    value = float(num_str)
                                setattr(analytics, key, int(value))
                    except:
                        continue
            except:
                pass

            # 提取 URL
            links = []
            try:
                link_elems = await session.page.query_selector_all('[data-testid="tweet"] a')
                for link in link_elems[:10]:
                    href = await link.get_attribute('href')
                    if href and href.startswith('http'):
                        links.append(ResourceLink(type="link", url=href, expanded_url=href))
            except:
                pass

            # 提取 hashtags
            hashtags = []
            try:
                hashtag_elems = await session.page.query_selector_all('a[href*="/hashtag/"]')
                for tag in hashtag_elems:
                    text = await tag.inner_text()
                    if text:
                        hashtags.append(text.lstrip('#'))
            except:
                pass

            # 从 URL 提取 tweet ID
            tweet_id = url.rstrip('/').split('/')[-1]

            resource = Resource(
                id=tweet_id,
                resource_url=url,
                resource_content=content,
                resource_author_name=author_name,
                resource_author_display_name=author_display_name,
                resource_author_url=author_url,
                resource_platform="X/Twitter",
                resource_type="tweet",
                resource_create_time=create_time,
                analytics=analytics,
                resource_links=links,
                hashtags=hashtags
            )

            return resource

        except Exception as e:
            logger.error(f"[TwitterTweetActor] Error extracting tweet from page: {e}")
            return None

    async def _extract_article_from_page(self, session, url: str) -> Optional[Resource]:
        """从页面元素提取文章内容（使用API拦截）"""
        try:
            # 使用API拦截获取完整文章内容
            article_data = await self._fetch_article_data_via_api(session, url)
            if article_data:
                return self._build_article_resource_from_api(article_data, url)

            # 如果API拦截失败，回退到DOM提取
            return await self._extract_article_from_dom(session, url)

        except Exception as e:
            logger.error(f"[TwitterTweetActor] Error extracting article: {e}")
            return None

    def _find_article_result_with_body(self, data: dict) -> Optional[dict]:
        """从 payload 中定位含完整正文（content_state.blocks 非空）的 article tweet result"""
        candidates = []
        result = jmespath.search('data.tweetResult.result', data)
        if isinstance(result, dict):
            candidates.append(result)
        candidates.extend(jmespath.search(
            'data.threaded_conversation_with_injections_v2.instructions[].entries[].'
            'content.itemContent.tweet_results.result', data) or [])
        for r in candidates:
            if isinstance(r, dict) and 'article' in r:
                blocks = jmespath.search('article.article_results.result.content_state.blocks', r)
                if blocks:
                    return r
        return None

    async def _fetch_article_data_via_api(self, session, url: str) -> Optional[dict]:
        """通过API拦截获取文章数据"""
        # visit 导航期间的 TweetDetail 响应大概率已带完整正文，先复用，避免二次导航
        for p in self._reply_payloads:
            result = self._find_article_result_with_body(p)
            if result:
                logger.info("[TwitterTweetActor] 复用已收集 payload 中的完整文章数据")
                return result

        article_result = None
        api_event = asyncio.Event()

        async def on_response(response):
            nonlocal article_result
            content_type = response.headers.get("content-type", "")
            if "application/json" not in content_type:
                return
            if "/graphql/" not in response.url:
                return

            try:
                data = await response.json()
                # 查找包含article的tweet result
                result = jmespath.search('data.tweetResult.result', data)
                if result and 'article' in result:
                    # 检查是否有完整的内容
                    article = jmespath.search('article.article_results.result', result)
                    if article and article.get('content_state', {}).get('blocks'):
                        article_result = result
                        api_event.set()
                        logger.info("[TwitterTweetActor] 通过API获取到完整文章数据")
            except Exception as e:
                logger.debug(f"[TwitterTweetActor] API响应解析错误: {e}")

        session.page.on("response", on_response)

        try:
            # 导航到页面
            await session.page.goto(url, wait_until="domcontentloaded", timeout=30000)

            # 等待API响应（最多15秒）
            try:
                await asyncio.wait_for(api_event.wait(), timeout=15)
            except asyncio.TimeoutError:
                logger.warning("[TwitterTweetActor] 文章API响应超时")

            # 额外等待确保数据完整
            await asyncio.sleep(1)

        except Exception as e:
            logger.error(f"[TwitterTweetActor] 获取文章API数据时出错: {e}")
        finally:
            try:
                session.page.remove_listener("response", on_response)
            except Exception:
                pass

        return article_result

    def _build_article_resource_from_api(self, tweet_result: dict, url: str) -> Optional[Resource]:
        """从API数据构建文章Resource"""
        try:
            article = jmespath.search('article.article_results.result', tweet_result)
            if not article:
                return None

            tweet_rest_id = tweet_result.get('rest_id', '')
            user_result = tweet_result.get('core', {}).get('user_results', {}).get('result', {})

            # 提取作者信息
            author_info = self._extract_author_from_api(user_result)

            # 提取analytics
            legacy = tweet_result.get('legacy', {})
            views = tweet_result.get('views', {})

            analytics = Analytics(
                view_count=int(views.get("count", "0") or 0),
                like_count=legacy.get("favorite_count", 0),
                reply_count=legacy.get("reply_count", 0),
                share_count=legacy.get("retweet_count", 0),
                bookmark_count=legacy.get("bookmark_count", 0),
                referenced_count=legacy.get("quote_count", 0),
            )

            # 提取文章元数据
            title = article.get('title', '') or ''
            preview = article.get('preview_text', '') or ''
            summary = article.get('summary_text', '') or ''

            # 提取正文内容
            content_state = article.get('content_state', {}) or {}
            media_entities = article.get('media_entities', []) or []

            # 重建正文 Markdown（与 twitter_article_actor 同一 Draft.js 重建器：
            # 标题/列表/代码块/内联链接图片，比纯文本拼接保真）
            body_md = ""
            inline_media: List[ResourceLink] = []
            if content_state.get('blocks'):
                body_md, inline_media = draftjs_to_markdown(content_state, media_entities)

            # 拼接完整内容
            parts = []
            if title:
                parts.append(f"# {title}")
            if summary:
                parts.append(f"> {summary}".replace("\n", "\n> "))
            if body_md:
                parts.append(body_md)

            resource_content = "\n\n".join(parts).strip()

            # 提取媒体（封面图 + 正文内联图片）
            links = []
            cover_url = jmespath.search('cover_media.media_info.original_img_url', article)
            if cover_url:
                links.append(ResourceLink(type="image", url=cover_url))
            links.extend(inline_media)

            resource = Resource(
                id=tweet_rest_id,
                resource_type="article",
                resource_url=url,
                resource_content=resource_content,
                description=preview,
                resource_platform="X/Twitter",
                resource_author_name=author_info.get('author_name', ''),
                resource_author_display_name=author_info.get('author_display_name', ''),
                resource_author_url=author_info.get('author_url', ''),
                resource_links=links,
                analytics=analytics,
                resource_create_time=legacy.get("created_at", ""),
            )
            return resource

        except Exception as e:
            logger.error(f"[TwitterTweetActor] 构建文章Resource失败: {e}")
            return None

    def _extract_author_from_api(self, user_result: dict) -> dict:
        """从API数据提取作者信息"""
        user_legacy = user_result.get('legacy', {})
        user_core = user_result.get('core', {})
        name = user_core.get('screen_name', '')
        return {
            'author_name': name,
            'author_display_name': user_core.get('name', ''),
            'author_url': f"https://x.com/{name}" if name else ''
        }

    async def _extract_article_from_dom(self, session, url: str) -> Optional[Resource]:
        """回退方法：从DOM提取文章内容（简化版）"""
        try:
            # 获取文章标题
            title = ""
            try:
                # 文章标题可能在不同的位置
                title_selectors = [
                    '[data-testid="tweetText"]',  # 某些情况下
                    'h1',
                    'h2',
                ]
                for selector in title_selectors:
                    try:
                        element = await session.page.query_selector(selector)
                        if element:
                            title = await element.inner_text()
                            if len(title) > 10:  # 确保是有效标题
                                break
                    except:
                        continue
            except:
                pass

            # 获取文章内容
            content = ""
            try:
                # 尝试获取完整的文章内容
                content_elem = await session.page.query_selector('[data-testid="tweetText"]')
                if content_elem:
                    content = await content_elem.inner_text()
            except:
                pass

            # 获取作者信息
            author_name = ""
            author_display_name = ""
            author_url = ""
            try:
                author_elem = await session.page.query_selector('[data-testid="User-Name"] a')
                if author_elem:
                    author_url = await author_elem.get_attribute('href')
                    author_text = await author_elem.inner_text()
                    author_name = author_text.strip().lstrip('@')
            except:
                pass

            # 获取显示名称
            try:
                display_elem = await session.page.query_selector('[data-testid="User-Name"] span span')
                if display_elem:
                    author_display_name = await display_elem.inner_text()
            except:
                pass

            # 获取时间戳
            create_time = ""
            try:
                time_elem = await session.page.query_selector('time')
                if time_elem:
                    create_time = await time_elem.get_attribute('datetime')
            except:
                pass

            # 提取 analytics
            analytics = Analytics()
            try:
                # 文章可能显示阅读量
                view_elem = await session.page.query_selector('[data-testid="view"] span')
                if view_elem:
                    analytics.view_count = _parse_metric(await view_elem.inner_text())
            except:
                pass

            # 从 URL 提取 article ID
            article_id = url.rstrip('/').split('/')[-1]

            resource = Resource(
                id=article_id,
                resource_url=url,
                resource_content=content,  # 文章正文不截断
                resource_author_name=author_name,
                resource_author_display_name=author_display_name,
                resource_author_url=author_url,
                resource_platform="X/Twitter",
                resource_type="article",
                resource_create_time=create_time,
                analytics=analytics,
                description=title  # 标题存储在 description 中
            )

            return resource

        except Exception as e:
            logger.error(f"[TwitterTweetActor] Error extracting article from page: {e}")
            return None

    # ===== 回复提取（TweetDetail GraphQL · 语义过滤） =====

    def _collect_detail_tweets(self, payloads: List[dict]) -> List[dict]:
        """从 TweetDetail payloads 按出现顺序抽出全部推文 result dict。

        含楼中楼；tweetdetailrelatedtweets 推荐模块与伪装会话线程的推广注入
        也在其中，由调用方的 reply_to 链式过滤排除。
        """
        results: List[dict] = []
        for data in payloads:
            instructions = jmespath.search(
                'data.threaded_conversation_with_injections_v2.instructions', data) or []
            for ins in instructions:
                if ins.get('type') != 'TimelineAddEntries':
                    continue
                for entry in ins.get('entries', []):
                    content = entry.get('content', {})
                    # 模块条目（conversationthread 会话线程 / relatedtweets 推荐等）：
                    # item 有 {"entryId", "item": {"itemContent": …}} 包裹层
                    for it in content.get('items', []) or []:
                        ic = (it.get('item') or {}).get('itemContent') or it.get('itemContent') or {}
                        if ic.get('promotedMetadata'):
                            continue  # 推广注入（伪装成会话线程的广告，无 reply_to 语义）
                        tr = ic.get('tweet_results', {}).get('result')
                        if not isinstance(tr, dict):
                            continue  # tombstone（已删除占位）等
                        if tr.get('__typename') == 'TweetWithVisibilityResults':
                            tr = tr.get('tweet') or {}
                        if tr.get('rest_id'):
                            results.append(tr)
                    # 直挂推文（焦点推文的 tweet-* 条目）
                    ic = content.get('itemContent')
                    if isinstance(ic, dict):
                        tr = ic.get('tweet_results', {}).get('result')
                        if isinstance(tr, dict) and tr.get('rest_id'):
                            results.append(tr)
        return results

    def _build_tweet_resource(self, tr: dict) -> Resource:
        """从 tweet_results.result 构建完整 tweet 资源（与 twitter_user/search 同构：
        note_tweet 长文优先、媒体/外链/hashtags 全量；是回复则带 reply_to 溯源链接）"""
        tweet_id = tr.get('rest_id', '')
        user_result = tr.get('core', {}).get('user_results', {}).get('result', {})
        user_core = user_result.get('core', {})
        screen_name = user_core.get('screen_name', '')
        legacy = tr.get('legacy', {})
        views = tr.get('views', {})

        analytics = Analytics(
            view_count=int(views.get("count", "0") or 0),
            like_count=legacy.get("favorite_count", 0),
            reply_count=legacy.get("reply_count", 0),
            share_count=legacy.get("retweet_count", 0),
            bookmark_count=legacy.get("bookmark_count", 0),
            referenced_count=legacy.get("quote_count", 0),
        )

        links: List[ResourceLink] = []
        for media_item in legacy.get('extended_entities', {}).get('media', []):
            murl = media_item.get('media_url_https', '')
            if media_item.get('type') == 'video':
                variants = [v for v in media_item.get('video_info', {}).get('variants', [])
                            if v.get('content_type') == 'video/mp4']
                if variants:
                    murl = max(variants, key=lambda x: x.get('bitrate', 0))['url']
            links.append(ResourceLink(
                type="video" if media_item.get('type') == 'video' else "image", url=murl))
        for url_entity in legacy.get('entities', {}).get('urls', []):
            links.append(ResourceLink(
                type="link", url=url_entity.get('url', ''),
                expanded_url=url_entity.get('expanded_url', '')))

        hashtags = [ht.get('text', '') for ht in legacy.get('entities', {}).get('hashtags', [])]

        note_tweet = tr.get('note_tweet', {}).get('note_tweet_results', {}).get('result', {})
        content = note_tweet.get('text', '') or legacy.get('full_text', '')

        resource = Resource(
            id=tweet_id,
            resource_type="tweet",
            resource_url=f"https://x.com/{screen_name}/status/{tweet_id}",
            resource_content=content,
            resource_platform="X/Twitter",
            resource_author_name=screen_name,
            resource_author_display_name=user_core.get('name', ''),
            resource_author_url=f"https://x.com/{screen_name}" if screen_name else "",
            resource_create_time=legacy.get("created_at", ""),
            analytics=analytics,
            resource_links=links,
            hashtags=hashtags,
        )

        # 回复溯源：reply_to 链接指向被回复的推文（推荐/推广推文没有此字段）
        parent_id = legacy.get('in_reply_to_status_id_str')
        if parent_id:
            parent_screen = legacy.get('in_reply_to_screen_name', '')
            resource.resource_links.append(ResourceLink(
                type="reply_to",
                url=f"https://x.com/{parent_screen}/status/{parent_id}",
                author=parent_screen,
            ))

        # 引用溯源：quoted_status_result 记 quoted_tweet 链接（被引用已删/Tombstone 时跳过）
        quoted_result = tr.get('quoted_status_result', {}).get('result', {})
        if quoted_result:
            quoted = self._build_tweet_resource(quoted_result)
            if quoted.id:
                resource.resource_links.append(ResourceLink(
                    type="quoted_tweet",
                    url=quoted.resource_url,
                    author=quoted.resource_author_name,
                ))
        return resource

    async def _attach_reply_to_link(self, resource: Resource):
        """焦点推文本体若是回复，从 payload 补 reply_to 溯源链接（DOM 提取拿不到该字段）"""
        # 宽限等待：TweetDetail 可能晚于 goto 返回
        for _ in range(8):
            if self._reply_payloads:
                break
            await asyncio.sleep(0.5)
        for tr in self._collect_detail_tweets(self._reply_payloads):
            if tr.get('rest_id') != resource.id:
                continue
            legacy = tr.get('legacy', {})
            parent_id = legacy.get('in_reply_to_status_id_str')
            if parent_id and not any(l.type == "reply_to" for l in resource.resource_links):
                parent_screen = legacy.get('in_reply_to_screen_name', '')
                resource.resource_links.append(ResourceLink(
                    type="reply_to",
                    url=f"https://x.com/{parent_screen}/status/{parent_id}",
                    author=parent_screen,
                ))
            break

    async def _extract_replies_from_page(self, session, max_replies: int) -> List[Resource]:
        """从 TweetDetail GraphQL 响应提取回复推文（以焦点推文为父入库）。

        语义级过滤（根治 DOM 时代"发现更多"推荐与推广混入的问题）：
        只收 reply_to 指向焦点推文或已收回复的推文（楼中楼按出现顺序渐进放行）——
        推荐模块 tweetdetailrelatedtweets / 推广注入 reply_to 为空自然排除；
        焦点推文的上文会话链（其 reply_to 指向链外）同样排除。
        """
        focal_id = (self.current_tweet_url or "").rstrip('/').split('/')[-1].split('?')[0]

        # 滚动触发 TweetDetail 分页响应（首屏 payload 已在 visit 的 goto 期间收集）
        for _ in range(2):
            await HumanUtils.smart_scroll(session.page, 1, 1)
            await asyncio.sleep(1)

        # 宽限期：最后一个大响应体解析可能晚于滚动结束（同 twitter_user 的处理）
        for _ in range(8):
            if self._reply_payloads:
                await asyncio.sleep(0.5)
                break
            await asyncio.sleep(0.5)

        replies: List[Resource] = []
        accepted = {focal_id}
        for tr in self._collect_detail_tweets(self._reply_payloads):
            rid = tr.get('rest_id')
            parent = tr.get('legacy', {}).get('in_reply_to_status_id_str', '')
            if rid in accepted or parent not in accepted:
                continue
            accepted.add(rid)
            replies.append(self._build_tweet_resource(tr))
            if len(replies) >= max_replies:
                break
        return replies

    # ===== 生命周期 =====

    async def _persist(self, session) -> Optional[Dict[str, Any]]:
        """落库：有回复时主推文建档为父，回复推文声明对话关系进其 comment_ids
        （回复是对话不是派生产出；行仍是 tweet 类型，全局身份/去重不变）"""
        reply_res = self.reply_resources
        if not self.resources and not reply_res:
            return None
        if reply_res and self.resources:
            return await session.save_resources(reply_res, parent_resource=self.resources[0],
                                                relation="comment")
        if reply_res:
            return await session.save_resources(reply_res)
        return await session.save_resources(self.resources)

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾：保存数据（页面/连接由 SessionManager 释放）"""
        # 保存数据（即存即落库）
        storage_stats = await self._persist(session)
        if storage_stats:
            logger.info(f"[TwitterTweetActor] 保存完成: added={storage_stats['added']}, updated={storage_stats['updated']}")

        return {
            "status": "success",
            "message": "Twitter tweet actor 已清理",
            "resources_collected": len(self.resources),
            "storage_stats": storage_stats
        }
