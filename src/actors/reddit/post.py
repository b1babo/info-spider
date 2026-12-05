"""Reddit 单个帖子 Actor。

访问单个 Reddit 帖子并提取内容和评论。
"""
import asyncio
import logging
import re
from typing import List, Dict, Any, Optional

from src.actors.base import BaseActor
from src.models import Resource, Author, Analytics, ResourceLink
from src import utils
from src.utils import HumanUtils

logger = logging.getLogger(__name__)


class RedditPostActor(BaseActor):
    """Reddit 单个帖子 Actor"""

    actor_name = "reddit_post_actor"
    actor_description = (
        "Reddit 单个帖子抓取Actor（含评论树）· 入口即帖子详情页 "
        "https://www.reddit.com/comments/<id>/..."
    )
    mode = "browser"
    # run 初始化：post_url 必填（目标帖子的详情页 URL）
    run_schema = {
        "params": [
            {"name": "post_url", "type": "string", "required": True,
             "description": "帖子URL，如 https://www.reddit.com/r/ClaudeAI/comments/1uts1ra/..."},
        ],
    }
    # 重抓：库内 post 资源 → run(post_url=resource_url) + visit
    refetch = {"platform": "reddit", "resource_types": ["post"],
               "action": "visit", "url_to": "post_url"}

    def setup_actions(self):
        """注册所有单个帖子相关的业务 Actions（close 已并入 cleanup 生命周期）"""
        self.register_action(
            "visit",
            self.action_visit,
            description="访问单个Reddit帖子URL并提取内容",
            params_schema={
                "params": [
                    {"name": "post_url", "type": "string", "required": False,
                     "description": "帖子URL（缺省用 run 时传入的），如 https://www.reddit.com/r/ClaudeAI/comments/1uts1ra/..."},
                    {"name": "extract_comments", "type": "boolean", "required": False, "default": True,
                     "description": "是否提取评论"},
                    {"name": "max_comments", "type": "integer", "required": False, "default": 50,
                     "description": "最大评论数量"}
                ]
            }
        ,
    result_schema={
                "status": {
                        "type": "string",
                        "description": "success | warning（页面加载但提取失败） | error"
                },
                "post": {
                        "type": "object",
                        "description": "帖子本体：{id, title, content, author, url, likes, comments_count, created_at}"
                },
                "extracted_comments_count": {
                        "type": "integer",
                        "description": "抓到的评论总数（全量已入库）"
                },
                "comments": {
                        "type": "array",
                        "description": "评论预览（前 10 条）"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                },
                "message": {
                        "type": "string",
                        "description": "warning / error 时的说明"
                },
                "url": {
                        "type": "string",
                        "description": "访问的帖子 URL"
                }
        },)

        # 初始化内部状态
        self.current_post_url = ""  # run 时由 init 从参数写入
        self.resources: List[Resource] = []
        self._seen_comment_ids: set = set()  # 单帖评论去重（懒加载重复节点）

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：导航到 run 传入的帖子详情页（visit 可零参数直接抽取）"""
        post_url = (params.get("post_url") or "").strip()
        if not post_url:
            return {"status": "error", "message": "post_url is required"}

        self.current_post_url = post_url
        logger.info(f"[init] 导航到帖子页: {post_url}")
        await session.page.goto(post_url, timeout=60000)
        await asyncio.sleep(2)
        return {
            "status": "success",
            "message": "Reddit post actor initialized",
            "actor": self.actor_name,
            "url": session.page.url,
            "title": await session.page.title(),
        }

    async def action_visit(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """访问单个Reddit帖子并提取内容"""
        post_url = (action_params.get('post_url') or self.current_post_url or "").strip()
        extract_comments = action_params.get('extract_comments', True)
        max_comments = action_params.get('max_comments', 50)

        if not post_url:
            return {
                "status": "error",
                "message": "post_url is required（run 时未传且 visit 未指定）"
            }

        logger.info(f"[RedditPostActor] Visiting Reddit post: {post_url}")

        try:
            # 重置状态
            self.resources = []

            # 复用判定：同一 tab 已在目标帖子页则不再重复导航
            # （init 已导航过；纯 DOM 提取无需重新加载，省一次加载也不虚增 view_count）
            m = re.search(r"/comments/([^/]+)", post_url)
            target_id = m.group(1) if m else ""
            on_target = bool(target_id) and target_id in (session.page.url or "")
            if not on_target:
                # 访问帖子页面
                await session.page.goto(post_url, timeout=60000)
                await asyncio.sleep(3)
            else:
                logger.info("[RedditPostActor] 页面已在目标帖子，跳过重复导航")

            # 等待帖子加载
            try:
                await session.page.wait_for_selector('shreddit-post', timeout=10000)
            except:
                logger.warning("Reddit post selector not found")

            # 提取帖子内容
            post_data = await self._extract_single_post_from_page(session, post_url)

            if post_data:
                # 提取评论
                comments = []
                comment_resources = []
                if extract_comments:
                    comments, comment_resources = await self._extract_comments_from_single_post(session, max_comments)

                # 将评论资源添加到帖子数据中
                post_data.comment_resource = comment_resources
                self.resources.append(post_data)

                # 保存数据（即存即落库）
                storage_stats = None
                if self.resources:
                    storage_stats = await session.save_resources(self.resources)
                    self.resources = []  # 已落库，清空避免 cleanup 重复保存（重复 UPDATE 虚增 capture_count 与快照）
                    logger.info(f"[RedditPostActor] 保存完成: added={storage_stats.get('added', 0)}, skipped={storage_stats.get('skipped', 0)}")

                return {
                    "status": "success",
                    "post": {
                        "id": post_data.id,
                        "title": post_data.resource_content[:200] if post_data.resource_content else "",
                        "content": post_data.resource_content,
                        "author": post_data.resource_author_name,
                        "url": post_data.resource_url,
                        "likes": post_data.analytics.like_count if post_data.analytics else 0,
                        "comments_count": post_data.analytics.reply_count if post_data.analytics else 0,
                        "created_at": post_data.resource_create_time
                    },
                    "extracted_comments_count": len(comments),
                    "comments": comments[:10],  # 返回前10条作为预览
                    "storage_stats": storage_stats
                }
            else:
                return {
                    "status": "warning",
                    "message": "Post page loaded but content extraction failed",
                    "url": post_url
                }

        except Exception as e:
            logger.error(f"[RedditPostActor] Error visiting Reddit post {post_url}: {e}")
            return {
                "status": "error",
                "message": str(e),
                "url": post_url
            }

    async def _extract_single_post_from_page(self, session, url: str) -> Optional[Resource]:
        """从页面提取单个帖子内容（与 RedditCommunityActor 保持一致）"""
        try:
            # 查找主帖子 - 使用 locator 而不是 query_selector
            post_element = session.page.locator("shreddit-post").first

            try:
                await post_element.wait_for(timeout=5000)
            except:
                logger.warning(f"Post element load timeout: {session.page.url}")
                return None

            # 提取基础元数据 - 使用与 RedditCommunityActor 相同的方式
            post_id = await post_element.get_attribute("id") or ""
            if post_id:
                post_id = post_id.replace('t3_', '')

            post_title = await post_element.get_attribute("post-title") or await session.page.title()
            author_name = await post_element.get_attribute("author") or "unknown"
            score = await post_element.get_attribute("score") or "0"
            comment_count = await post_element.get_attribute("comment-count") or "0"
            created_at = await post_element.get_attribute("created-timestamp") or ""
            content_href = await post_element.get_attribute("content-href") or ""

            # 提取正文 - 使用 locator 而不是 query_selector
            content_body = ""
            body_elem = post_element.locator("div[slot='text-body']")
            if await body_elem.count() > 0:
                content_body = await body_elem.inner_text()

            full_content = f"{post_title}\n\n{content_body}".strip()

            # 提取媒体
            media = await self._extract_media(post_element)

            # 提取 Flair (作为 Tag)
            hashtags = await self._extract_flair(post_element)

            # 提取 subreddit
            subreddit = ""
            try:
                import re
                subreddit_match = re.search(r'/r/([^/]+)', url)
                if subreddit_match:
                    subreddit = subreddit_match.group(1)
            except:
                pass

            # 构建对象
            analytics = Analytics(
                like_count=utils.convert_to_number(score),
                reply_count=utils.convert_to_number(comment_count)
            )

            # 提取 URL（正文外链）
            links = []
            if content_href:
                links.append(ResourceLink(type="link", url=content_href, expanded_url=content_href))

            resource = Resource(
                id=post_id,
                resource_url=url,
                resource_content=full_content,
                resource_type="post",
                resource_platform="Reddit",
                resource_author_name=author_name,
                resource_author_display_name=author_name,
                resource_author_url=f"https://www.reddit.com/user/{author_name}/",
                analytics=analytics,
                resource_create_time=created_at,
                resource_links=media + links,
                hashtags=hashtags
            )

            return resource

        except Exception as e:
            logger.error(f"Error extracting post from page: {e}")
            return None

    async def _extract_media(self, post_element) -> List[ResourceLink]:
        """提取媒体（与 RedditCommunityActor 完全一致）"""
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
        """提取 Flair 作为 Tag（与 RedditCommunityActor 完全一致）"""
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

    async def _extract_comments_from_single_post(self, session, max_comments: int) -> tuple[List[Dict[str, Any]], List[Resource]]:
        """从单个帖子页面提取评论（与 RedditCommunityActor 保持一致）

        Returns:
            tuple: (简化的评论字典列表, 完整的Resource对象列表)
        """
        comments = []
        comment_resources = []

        try:
            # 滚动加载更多评论
            for _ in range(3):
                await HumanUtils.smart_scroll(session.page, 1, 2)
                await asyncio.sleep(1)

            # 查找评论元素 - 使用与 RedditCommunityActor 相同的选择器
            self._seen_comment_ids = set()
            comment_elements = await session.page.query_selector_all('shreddit-comment')

            # querySelectorAll 会把嵌套回复也当顶层抓一遍；只留非嵌套的
            top_level = []
            for el in comment_elements:
                try:
                    nested = await el.evaluate("el => !!(el.parentElement && el.parentElement.closest('shreddit-comment'))")
                except Exception:
                    nested = False
                if not nested:
                    top_level.append(el)
            comment_elements = top_level

            logger.info(f"[RedditPostActor] Found {len(comment_elements)} comment elements")

            # 使用与 RedditCommunityActor 相同的递归方法处理每个评论
            # 帖子页 URL 供构造评论自身 permalink
            from urllib.parse import urlsplit
            post_url_path = urlsplit(session.page.url).path
            for i, comment_elem in enumerate(comment_elements[:max_comments]):
                try:
                    comment_resource = await self._parse_single_comment(comment_elem, max_depth=1, max_per_level=0,
                                                                        current_depth=1, post_url_path=post_url_path)
                    if comment_resource:
                        comment_resources.append(comment_resource)

                        # 添加到简化列表（用于返回预览）
                        comments.append({
                            "index": i,
                            "author": comment_resource.resource_author_name,
                            "content": comment_resource.resource_content[:500],
                            "score": comment_resource.analytics.like_count if comment_resource.analytics else 0
                        })

                except Exception as e:
                    logger.warning(f"[RedditPostActor] Error extracting comment {i}: {e}")
                    continue

        except Exception as e:
            logger.error(f"[RedditPostActor] Error extracting comments: {e}")

        return comments, comment_resources

    async def _parse_single_comment(self, comment_elem, max_depth: int, max_per_level: int,
                                    current_depth: int, post_url_path: str = "") -> Optional[Resource]:
        """解析单个评论（与 RedditCommunityActor 完全一致）"""
        if current_depth > max_depth:
            return None

        try:
            # 使用与 RedditCommunityActor 相同的属性提取方式
            c_id = await comment_elem.get_attribute("id") or await comment_elem.get_attribute("thingid") or ""
            # 无 id 无法可靠去重（url 是作者主页会撞行），重复 id 是懒加载重复节点
            if not c_id or c_id in self._seen_comment_ids:
                return None
            self._seen_comment_ids.add(c_id)
            c_author = await comment_elem.get_attribute("author") or ""
            c_score = await comment_elem.get_attribute("score") or "0"

            # 评论自身 permalink：DOM permalink 属性优先，回退由帖子 URL + 评论 id 构造
            c_permalink = await comment_elem.get_attribute("permalink") or ""
            if c_permalink:
                c_url = "https://www.reddit.com" + c_permalink
            elif post_url_path:
                cid = c_id[3:] if c_id.startswith("t1_") else c_id
                c_url = f"https://www.reddit.com{post_url_path}comment/{cid}/"
            else:
                c_url = f"https://www.reddit.com/user/{c_author}/"

            # 提取评论内容 - 使用与 RedditCommunityActor 相同的 selector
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

            # 递归解析子评论 - 使用与 RedditCommunityActor 相同的方式
            child_comments = []
            if current_depth < max_depth:
                try:
                    child_elems = await comment_elem.query_selector_all("shreddit-comment")
                    if child_elems and len(child_elems) > 0:
                        for child_elem in child_elems[:max_per_level]:
                            child_comment = await self._parse_single_comment(child_elem, max_depth, max_per_level, current_depth + 1)
                            if child_comment:
                                child_comments.append(child_comment)
                except Exception as e:
                    logger.debug(f"[RedditPostActor] 解析子评论失败: {e}")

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
            logger.debug(f"[RedditPostActor] 解析单个评论失败: {e}")
            return None

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾：保存已收集的数据（页面/连接由 SessionManager 释放）"""
        # 保存数据
        storage_stats = None
        if self.resources:
            storage_stats = await session.save_resources(self.resources)
            logger.info(f"[RedditPostActor] cleanup 保存完成: added={storage_stats.get('added', 0)}, skipped={storage_stats.get('skipped', 0)}")

        return {
            "status": "success",
            "message": "Reddit post actor cleaned up",
            "resources_collected": len(self.resources),
            "storage_stats": storage_stats
        }
