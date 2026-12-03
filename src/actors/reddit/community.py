"""
Reddit Community Actor - 异步版本
"""
import logging
import asyncio
from typing import List, Dict, Any, Optional
from playwright.async_api import Page, Response

from src.actors.base import BaseActor
from src.models import Resource, Author, Analytics, ResourceLink
from src import utils
from src.utils import HumanUtils

import jmespath

logger = logging.getLogger(__name__)


class RedditCommunityActor(BaseActor):
    """Reddit社区帖子Actor"""

    actor_name = "reddit_community_actor"
    actor_description = (
        "Reddit 社区（subreddit）帖子抓取Actor · 固定入口 "
        "https://www.reddit.com/r/<subreddit>/"
    )
    mode = "browser"
    # run 初始化：subreddit 必填（入口 URL 由 actor 固定构建，不是输入项）
    run_schema = {
        "params": [
            {"name": "subreddit", "type": "string", "required": True, "description": "社区名（不含 r/ 前缀，如 python）"},
        ],
    }

    def setup_actions(self):
        """注册所有业务 Actions（create/status/close 已并入 init/cleanup 生命周期）"""
        self.register_action(
            "scroll_and_extract",
            self.action_scroll_and_extract,
            description="滚动并提取帖子",
            params_schema={
                "params": [
                    {"name": "scroll_times", "type": "integer", "required": False, "default": 10},
                    {"name": "max", "type": "integer", "required": False, "default": 50},
                    {"name": "max_comments_depth", "type": "integer", "required": False, "default": 2},
                    {"name": "max_comments_per_level", "type": "integer", "required": False, "default": 3},
                    {"name": "reset", "type": "boolean", "required": False, "default": True}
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
                        "description": "收集到的帖子数"
                },
                "scroll_times": {
                        "type": "integer",
                        "description": "实际滚动次数"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                }
        },)

        # 状态变量
        self.subreddit = ""  # run 时由 init 从参数写入
        self.resources: List[Resource] = []
        self._seen_comment_ids: set = set()  # 单棵帖子树的评论去重（懒加载重复节点）
        self.processed_ids = set()

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：由 subreddit 构建固定入口的社区页 URL 并导航"""
        subreddit = (params.get("subreddit") or "").strip().removeprefix("r/").removeprefix("/r/")
        if not subreddit:
            return {
                "status": "error",
                "message": "subreddit is required"
            }
        self.subreddit = subreddit
        url = f"https://www.reddit.com/r/{subreddit}/"

        logger.info(f"Navigating to: {url}")
        await session.page.goto(url, timeout=60000)
        await asyncio.sleep(3)

        return {
            "status": "success",
            "url": session.page.url,
            "title": await session.page.title()
        }

    async def action_scroll_and_extract(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """滚动并提取帖子"""
        scroll_times = action_params.get('scroll_times', 10)
        max_items = action_params.get('max', 50)
        max_comments_depth = action_params.get('max_comments_depth', 2)
        max_comments_per_level = action_params.get('max_comments_per_level', 3)
        reset = action_params.get('reset', True)

        logger.info(f"[RedditCommunityActor] 开始抓取: scroll_times={scroll_times}, max={max_items}, reset={reset}")

        if reset:
            logger.info("[RedditCommunityActor] 重置收集器，开始新的抓取会话")
            self.resources = []
            self.processed_ids = set()
        else:
            logger.info(f"[RedditCommunityActor] 累加模式，当前已有 {len(self.resources)} 条数据")

        for i in range(scroll_times):
            if len(self.resources) >= max_items:
                logger.info(f"已达到最大采集数量 {max_items}，停止滚动")
                break

            logger.info(f"Scroll {i + 1}/{scroll_times}")
            await self._process_current_posts(session, max_items, max_comments_depth, max_comments_per_level)

            if len(self.resources) < max_items:
                await HumanUtils.smart_scroll(session.page, 1, 2)
                await asyncio.sleep(2)

        # 保存数据（即存即落库）
        stats = None
        if self.resources:
            stats = await session.save_resources(self.resources)
            logger.info(f"[RedditCommunityActor] 保存完成: added={stats['added']}, updated={stats['updated']}, skipped={stats['skipped']}")

        return {
            "status": "success",
            "total_collected": len(self.resources),
            "scroll_times": scroll_times + i,  # 实际滚动次数
            "storage_stats": stats
        }

    async def _process_current_posts(self, session, max_items: int, max_comments_depth: int, max_comments_per_level: int):
        """处理当前可见的帖子"""
        try:
            posts_locators = await session.page.locator("shreddit-post").all()
            logger.info(f"   扫描到 {len(posts_locators)} 个帖子")

            for post_loc in posts_locators:
                if len(self.resources) >= max_items:
                    break

                try:
                    p_id = await post_loc.get_attribute("id")
                    permalink = await post_loc.get_attribute("permalink")

                    if not p_id or not permalink:
                        continue

                    if p_id in self.processed_ids:
                        continue

                    logger.info(f"   处理帖子: {p_id}")
                    resource = await self._fetch_post_detail(session, permalink, max_comments_depth, max_comments_per_level)

                    if resource:
                        self.resources.append(resource)
                        self.processed_ids.add(p_id)
                        logger.info(f"   ✅ 抓取成功 (正文长度: {len(resource.resource_content)})")

                    await asyncio.sleep(1)  # 速率限制

                except Exception as e:
                    logger.warning(f"   处理帖子失败: {e}")
                    continue

        except Exception as e:
            logger.error(f"扫描帖子列表失败: {e}")

    async def _fetch_post_detail(self, session, permalink: str, max_depth: int, max_per_level: int) -> Optional[Resource]:
        """获取帖子详情"""
        detail_url = f"https://www.reddit.com{permalink}"
        detail_page = None

        try:
            detail_page = await session.page.context.new_page()
            await detail_page.goto(detail_url, timeout=30000)
            await asyncio.sleep(1)

            resource = await self._parse_detail_page(detail_page, permalink, max_depth, max_per_level)
            return resource

        except Exception as e:
            logger.warning(f"获取详情失败 {detail_url}: {e}")
            return None
        finally:
            if detail_page:
                try:
                    await detail_page.close()
                except:
                    pass

    async def _parse_detail_page(self, page: Page, permalink: str, max_depth: int, max_per_level: int) -> Optional[Resource]:
        """解析详情页"""
        try:
            post_element = page.locator("shreddit-post").first

            try:
                await post_element.wait_for(timeout=5000)
            except:
                logger.warning(f"详情页加载超时: {page.url}")
                return None

            # 提取基础元数据
            post_id = await post_element.get_attribute("id") or ""
            post_title = await post_element.get_attribute("post-title") or await page.title()
            author_name = await post_element.get_attribute("author") or "unknown"
            score = await post_element.get_attribute("score") or "0"
            comment_count = await post_element.get_attribute("comment-count") or "0"
            created_at = await post_element.get_attribute("created-timestamp") or ""
            content_href = await post_element.get_attribute("content-href") or ""

            resource_url = f"https://www.reddit.com{permalink}"

            # 提取正文
            content_body = ""
            body_elem = post_element.locator("div[slot='text-body']")
            if await body_elem.count() > 0:
                content_body = await body_elem.inner_text()

            full_content = f"{post_title}\n\n{content_body}".strip()

            # 提取媒体
            media = await self._extract_media(post_element)

            # 提取 Flair (作为 Tag)
            hashtags = await self._extract_flair(post_element)

            # 构建对象
            analytics = Analytics(
                like_count=utils.convert_to_number(score),
                reply_count=utils.convert_to_number(comment_count)
            )

            author = Author(
                id=author_name,
                author_name=author_name,
                author_display_name=author_name,
                author_url=f"https://www.reddit.com/user/{author_name}/"
            )

            # 提取评论（post permalink 供构造评论自身 URL）
            comments_tree = await self._parse_comments(page, max_depth, max_per_level,
                                                       post_permalink=permalink)

            resource = Resource(
                comment_resource=comments_tree,
                hashtags=hashtags,
                id=post_id,
                resource_content=full_content,
                description=post_title,
                resource_url=resource_url,
                resource_type="post",
                resource_platform="Reddit",
                resource_author_name=author.author_name,
                resource_author_display_name=author.author_display_name,
                resource_author_url=author.author_url,
                analytics=analytics,
                resource_links=(
                    media
                    + ([ResourceLink(type="link", url=content_href, expanded_url=content_href)] if content_href else [])
                ),
                resource_create_time=created_at,
            )

            return resource

        except Exception as e:
            logger.error(f"解析详情页出错 {page.url}: {e}")
            return None

    async def _extract_media(self, post_element) -> List[ResourceLink]:
        """提取媒体"""
        media = []
        try:
            images = await post_element.locator("img.preview-img, img[alt='Post image']").all()
            for img in images:
                src = await img.get_attribute("src")
                if src:
                    media.append(ResourceLink(type="image", url=src))

            post_type = await post_element.get_attribute("post-type")
            if post_type == "video":
                content_href = await post_element.get_attribute("content-href")
                if content_href:
                    media.append(ResourceLink(type="video", url=content_href))
        except Exception as e:
            logger.warning(f"提取媒体失败: {e}")
        return media

    async def _extract_flair(self, post_element) -> List[str]:
        """提取 Flair 作为 Tag"""
        hashtags = []
        try:
            flair_elem = post_element.locator("shreddit-post-flair[slot='post-flair']")
            if await flair_elem.count() > 0:
                flair_text = await flair_elem.inner_text()
                if flair_text:
                    hashtags.append(flair_text.strip())
            hashtags = list(set(hashtags))
        except Exception as e:
            logger.warning(f"提取 Flair 失败: {e}")
        return hashtags

    async def _parse_comments(self, page: Page, max_depth: int, max_per_level: int,
                              current_depth: int = 1, post_permalink: str = "") -> List[Resource]:
        """递归解析评论（post_permalink 用于给评论构造自身 permalink URL）"""
        if current_depth > max_depth:
            return []

        parsed_comments = []

        try:
            if current_depth == 1:
                # 每棵帖子树共用一个已解析 id 集合（Reddit 懒加载会出现同 id 重复 DOM 节点）
                self._seen_comment_ids = set()

            # 查找评论 - 统一使用 query_selector_all
            comment_elems = await page.query_selector_all('shreddit-comment')

            if current_depth == 1:
                # shreddit-comment 在 DOM 里嵌套：querySelectorAll 会把回复也当顶层
                # 抓一遍 → 同一评论既进父的树又单独入库。顶层只留父元素无 shreddit-comment 的
                top_level = []
                for el in comment_elems:
                    try:
                        nested = await el.evaluate("el => !!(el.parentElement && el.parentElement.closest('shreddit-comment'))")
                    except Exception:
                        nested = False
                    if not nested:
                        top_level.append(el)
                comment_elems = top_level

            if len(comment_elems) > max_per_level:
                comment_elems = comment_elems[:max_per_level]

            logger.info(f"[RedditCommunityActor] Depth {current_depth}: found {len(comment_elems)} comment elements")

            # 使用专门的递归方法处理每个评论
            for comment_elem in comment_elems:
                comment_obj = await self._parse_single_comment(comment_elem, max_depth, max_per_level,
                                                               current_depth, post_permalink)
                if comment_obj:
                    parsed_comments.append(comment_obj)

        except Exception as e:
            logger.warning(f"解析评论失败 (depth={current_depth}): {e}")

        return parsed_comments

    async def _parse_single_comment(self, comment_elem, max_depth: int, max_per_level: int,
                                    current_depth: int, post_permalink: str = "") -> Optional[Resource]:
        """解析单个评论（用于递归）"""
        if current_depth > max_depth:
            return None

        try:
            c_id = await comment_elem.get_attribute("id") or await comment_elem.get_attribute("thingid") or ""
            # 无 id 无法可靠去重（url 是作者主页会撞行），重复 id 是懒加载重复节点
            if not c_id or c_id in self._seen_comment_ids:
                return None
            self._seen_comment_ids.add(c_id)
            c_author = await comment_elem.get_attribute("author") or ""
            c_score = await comment_elem.get_attribute("score") or "0"

            # 评论自身 permalink：DOM permalink 属性优先，回退由帖子 URL + 评论 id 构造
            # （resource_url 曾用作者主页——点击进不去评论本体，也引发过 url 去重撞行）
            c_permalink = await comment_elem.get_attribute("permalink") or ""
            if c_permalink:
                c_url = "https://www.reddit.com" + c_permalink
            elif post_permalink:
                cid = c_id[3:] if c_id.startswith("t1_") else c_id
                c_url = f"https://www.reddit.com{post_permalink}comment/{cid}/"
            else:
                c_url = f"https://www.reddit.com/user/{c_author}/"

            # 提取评论内容 - 使用 query_selector 而不是 locator
            c_text = ""
            try:
                c_body_div = await comment_elem.query_selector("div[slot='comment']")
                if c_body_div:
                    c_text = await c_body_div.inner_text()
                else:
                    # 回退到整个元素的文本
                    c_text = await comment_elem.inner_text()
            except Exception:
                try:
                    c_text = await comment_elem.inner_text()
                except:
                    pass

            if not c_text or len(c_text.strip()) == 0:
                return None

            # 递归解析子评论 - 使用 query_selector_all 而不是 locator
            child_comments = []
            if current_depth < max_depth:
                try:
                    child_elems = await comment_elem.query_selector_all("shreddit-comment")
                    if child_elems and len(child_elems) > 0:
                        for child_elem in child_elems[:max_per_level]:
                            child_comment = await self._parse_single_comment(child_elem, max_depth, max_per_level,
                                                                             current_depth + 1, post_permalink)
                            if child_comment:
                                child_comments.append(child_comment)
                except Exception as e:
                    logger.debug(f"解析子评论失败: {e}")

            return Resource(
                id=c_id,
                resource_url=c_url,
                resource_content=c_text,
                resource_type="comment",
                resource_platform="Reddit",
                resource_author_name=c_author,
                resource_author_display_name=c_author,
                resource_author_url=f"https://www.reddit.com/user/{c_author}/",
                analytics=Analytics(
                    like_count=utils.convert_to_number(c_score),
                    reply_count=len(child_comments)
                ),
                comment_resource=child_comments
            )

        except Exception as e:
            logger.debug(f"解析单个评论失败: {e}")
            return None

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾（页面/连接由 SessionManager 释放）"""
        return {
            "status": "success",
            "message": "Reddit community actor cleaned up",
            "resources_collected": len(self.resources)
        }
