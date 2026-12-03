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
        "入口即推文 status 页 https://x.com/<user>/status/<id>"
    )
    mode = "browser"
    # run 初始化：tweet_url 必填（目标推文/文章的 status 页 URL）
    run_schema = {
        "params": [
            {"name": "tweet_url", "type": "string", "required": True,
             "description": "推文/文章 URL，如 https://x.com/Kristof_Poland/status/2075539011502817493"},
        ],
    }

    def setup_actions(self):
        """注册所有单条推文业务 Actions（close 已并入 cleanup 生命周期）"""

        self.register_action(
            "visit",
            self.action_visit,
            description="访问单条推文URL并自动判断类型（推文/文章）",
            params_schema={
                "params": [
                    {"name": "tweet_url", "type": "string", "required": False,
                     "description": "推文URL（缺省用 run 时传入的），如 https://x.com/Kristof_Poland/status/2075539011502817493"},
                    {"name": "extract_replies", "type": "boolean", "required": False, "default": False,
                     "description": "是否提取回复"},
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
        self.detected_type: Optional[str] = None  # 'tweet' 或 'article'

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：导航到 run 传入的推文 status 页（visit 可零参数直接抽取）"""
        tweet_url = (params.get("tweet_url") or "").strip()
        if not tweet_url:
            return {"status": "error", "message": "tweet_url is required"}

        self.current_tweet_url = tweet_url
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
        extract_replies = action_params.get('extract_replies', False)
        max_replies = action_params.get('max_replies', 20)

        if not tweet_url:
            return {
                "status": "error",
                "message": "tweet_url is required（run 时未传且 visit 未指定）"
            }

        logger.info(f"[TwitterTweetActor] Visiting: {tweet_url}")

        try:
            # 重置状态
            self.resources = []
            self.reply_resources: List[Resource] = []
            self.detected_type = None

            # 1. 启用响应拦截进行类型检测
            self._setup_type_detection(session)

            # 2. 访问页面
            await session.page.goto(tweet_url, timeout=60000)
            await asyncio.sleep(3)

            # 等待页面加载
            try:
                await session.page.wait_for_selector('[data-testid="tweet"]', timeout=10000)
            except:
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
            self.reply_resources = []  # 已落库，cleanup 不再重复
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

    def _setup_type_detection(self, session):
        """设置类型检测响应拦截器"""
        detected_type = None

        async def detect_type(response: Response):
            nonlocal detected_type
            if detected_type:  # 已经检测到类型，不再处理
                return

            content_type = response.headers.get("content-type", "")
            if "application/json" not in content_type:
                return
            if "/graphql/" not in response.url:
                return

            try:
                data = await response.json()
                # 检测文章字段
                result = jmespath.search('data.tweetResult.result', data)
                if result and isinstance(result, dict) and 'article' in result:
                    detected_type = "article"
                    logger.info(f"[TwitterTweetActor] Type detection: ARTICLE")
                else:
                    # 检查是否是普通推文
                    if result or jmespath.search('data.threaded_conversation_with_injections_v2', data):
                        detected_type = "tweet"
                        logger.info(f"[TwitterTweetActor] Type detection: TWEET")
            except Exception as e:
                logger.debug(f"[TwitterTweetActor] Type detection error: {e}")

        session.page.on("response", detect_type)

        # 等待一小段时间让检测完成
        async def wait_for_detection():
            await asyncio.sleep(2)
            self.detected_type = detected_type

        # 创建后台任务等待检测
        asyncio.create_task(wait_for_detection())

    async def _extract_tweet(self, session, url: str, extract_replies: bool = False,
                           max_replies: int = 20) -> Dict[str, Any]:
        """提取普通推文内容"""
        try:
            tweet_data = await self._extract_tweet_from_page(session, url)

            if tweet_data:
                self.resources.append(tweet_data)

                # 提取回复（真正入库：type=tweet，pk 进主推文 output_ids）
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
        """从页面元素提取推文内容"""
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
                resource_content=content[:1000],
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

    async def _fetch_article_data_via_api(self, session, url: str) -> Optional[dict]:
        """通过API拦截获取文章数据"""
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

            # 重建正文 Markdown
            body_md = ""
            if content_state.get('blocks'):
                # 这里需要一个函数来将draftjs转换为markdown
                # 为了简化，我们先尝试提取纯文本
                body_md = self._extract_text_from_blocks(content_state.get('blocks', []))

            # 拼接完整内容
            parts = []
            if title:
                parts.append(f"# {title}")
            if summary:
                parts.append(f"> {summary}".replace("\n", "\n> "))
            if body_md:
                parts.append(body_md)

            resource_content = "\n\n".join(parts).strip()

            # 提取媒体（封面图）
            links = []
            cover_url = jmespath.search('cover_media.media_info.original_img_url', article)
            if cover_url:
                links.append(ResourceLink(type="image", url=cover_url))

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

    def _extract_text_from_blocks(self, blocks: list) -> str:
        """从content_state blocks提取文本内容"""
        texts = []
        for block in blocks:
            if isinstance(block, dict):
                block_type = block.get('type', '')
                if block_type == 'text':
                    # 提取文本块内容
                    inline_text_ranges = block.get('inlineTextRanges', [])
                    text = ''.join([r.get('text', '') for r in inline_text_ranges])
                    texts.append(text)
                elif block_type == 'paragraph':
                    # 处理段落
                    inline_text_ranges = block.get('inlineTextRanges', [])
                    text = ''.join([r.get('text', '') for r in inline_text_ranges])
                    if text:
                        texts.append(text)
                elif block_type == 'header':
                    # 处理标题
                    text = block.get('text', '')
                    if text:
                        texts.append(f"## {text}")
                elif block_type == 'image':
                    # 处理图片
                    alt_text = block.get('altText', '')
                    texts.append(f"[图片: {alt_text}]" if alt_text else "[图片]")
                elif block_type == 'video':
                    texts.append("[视频]")
                elif block_type == 'divider':
                    texts.append("---")

        return '\n\n'.join(texts)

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
                resource_content=content[:5000],  # 文章可能更长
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

    async def _extract_replies_from_page(self, session, max_replies: int) -> List[Resource]:
        """从页面提取回复推文，转为完整 tweet 资源（进主推文的 output_ids）"""
        reply_resources: List[Resource] = []
        seen_ids = set()

        try:
            # 滚动加载更多回复
            for _ in range(2):
                await HumanUtils.smart_scroll(session.page, 1, 1)
                await asyncio.sleep(1)

            reply_elements = await session.page.query_selector_all('[data-testid="tweet"]')

            # 跳过第一条（那是原推文）
            for elem in reply_elements[1:max_replies + 1]:
                try:
                    data = await elem.evaluate("""el => {
                      const txt = (sel) => { const n = el.querySelector(sel); return n ? n.innerText.trim() : ''; };
                      const t = el.querySelector('time');
                      const a = t ? t.closest('a') : null;
                      const authorA = el.querySelector('[data-testid="User-Name"] a[href]');
                      return {
                        url: a ? a.href : '',
                        time: t ? t.getAttribute('datetime') : '',
                        content: txt('[data-testid="tweetText"]'),
                        author_href: authorA ? authorA.getAttribute('href') : '',
                        author_display: txt('[data-testid="User-Name"] span span'),
                        reply: txt('[data-testid="reply"] span'),
                        retweet: txt('[data-testid="retweet"] span'),
                        like: txt('[data-testid="like"] span')
                      };
                    }""")
                except Exception:
                    continue

                if not data or not data.get("url"):
                    continue  # 无永久链接（广告/推荐卡）跳过
                reply_id = data["url"].rstrip('/').split('/')[-1]
                if reply_id in seen_ids:
                    continue
                seen_ids.add(reply_id)

                reply_resources.append(Resource(
                    id=reply_id,
                    resource_type="tweet",
                    resource_url=data["url"],
                    resource_content=(data.get("content") or "")[:1000],
                    resource_author_name=(data.get("author_href") or "").lstrip('/').lstrip('@'),
                    resource_author_display_name=data.get("author_display", ""),
                    resource_author_url=f"https://x.com{data['author_href']}" if data.get("author_href") else "",
                    resource_platform="X/Twitter",
                    resource_create_time=data.get("time", ""),
                    analytics=Analytics(
                        reply_count=_parse_metric(data.get("reply")),
                        share_count=_parse_metric(data.get("retweet")),
                        like_count=_parse_metric(data.get("like")),
                    ),
                ))

        except Exception as e:
            logger.error(f"[TwitterTweetActor] Error extracting replies: {e}")

        return reply_resources

    # ===== 生命周期 =====

    async def _persist(self, session) -> Optional[Dict[str, Any]]:
        """落库：有回复时主推文建档为父，回复推文进其 output_ids"""
        reply_res = self.reply_resources
        if not self.resources and not reply_res:
            return None
        if reply_res and self.resources:
            return await session.save_resources(reply_res, parent_resource=self.resources[0])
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
