"""
Bing Search Actor - Bing 搜索结果抓取

使用浏览器模式抓取 Bing 搜索结果，包括：
- 网页列表（URL、标题、摘要）
- 相关搜索
- 人们也在问

遵循 init -> extract -> cleanup 生命周期模式（create/status/close 已并入生命周期）
"""
import logging
import asyncio
import hashlib
from typing import List, Dict, Any, Optional
from urllib.parse import urlencode, urlparse, parse_qs

from src.actors.base import BaseActor
from src.models import Resource, Author, Analytics, keyword_id
from src.page_extract import extract_and_save

logger = logging.getLogger(__name__)


class BingSearchResult:
    """Bing 搜索结果数据类"""

    def __init__(
        self,
        url: str,
        title: str,
        snippet: str,
        rank: int = 0,
        display_url: str = ""
    ):
        self.url = url
        self.title = title
        self.snippet = snippet
        self.rank = rank
        self.display_url = display_url or url

    def to_dict(self) -> Dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "snippet": self.snippet,
            "rank": self.rank,
            "display_url": self.display_url
        }


class RelatedSearch:
    """相关搜索数据类"""

    def __init__(
        self,
        query: str,
        display_text: str = "",
        rank: int = 0
    ):
        self.query = query
        self.display_text = display_text or query
        self.rank = rank

    def to_dict(self) -> Dict[str, Any]:
        return {
            "query": self.query,
            "display_text": self.display_text,
            "rank": self.rank
        }


class PeopleAlsoAsk:
    """人们也在问数据类"""

    def __init__(
        self,
        question: str,
        rank: int = 0
    ):
        self.question = question
        self.rank = rank

    def to_dict(self) -> Dict[str, Any]:
        return {
            "question": self.question,
            "rank": self.rank
        }


class BingSearchActor(BaseActor):
    """Bing 搜索 Actor - 搜索结果抓取"""

    actor_name = "bing_search_actor"
    actor_description = "Bing 搜索结果抓取（浏览器模式）"
    mode = "browser"
    # run 初始化：query 为主输入（也可直接给搜索结果 URL），二选一必填；hl/gl 为地区×语言提示
    run_schema = {
        "url": {"required": False, "description": "Bing 搜索结果 URL（与 query 二选一，优先 query）"},
        "params": [
            {"name": "query", "type": "string", "required": False, "description": "搜索关键词（与 url 二选一）"},
            {"name": "hl", "type": "string", "required": False, "description": "界面语言（如 zh-cn）"},
            {"name": "gl", "type": "string", "required": False, "description": "地区（如 US）"},
        ],
        "requires_any": ["query", "url"],
    }

    # Bing 搜索 URL
    SEARCH_URL = "https://www.bing.com/search"

    def setup_actions(self):
        """注册所有业务 Actions（create/status/close 已并入 init/cleanup 生命周期）"""

        self.register_action(
            "extract_page",
            self.action_extract_page,
            description="抽取当前已导航页面的 title/meta/H2 章节（任意 URL，通用选择器）",
            params_schema={
                "params": [
                    {"name": "max_sections", "type": "integer", "required": False, "default": 20}
                ]
            }
        ,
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
                        "description": "页面标题"
                },
                "meta_description": {
                        "type": "string",
                        "description": "meta description"
                },
                "section_count": {
                        "type": "integer",
                        "description": "章节数（章节已入库为 page_section，挂在 page 的 output_ids 下）"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                }
        },)

        self.register_action(
            "scroll_and_extract",
            self.action_scroll_and_extract,
            description="滚动页面并提取搜索结果并保存到数据库",
            params_schema={
                "params": [
                    {"name": "scroll_times", "type": "integer", "required": False, "default": 10},
                    {"name": "max", "type": "integer", "required": False, "default": 100}
                ]
            }
        ,
    result_schema={
                "status": {
                        "type": "string",
                        "description": "success | error"
                },
                "query": {
                        "type": "string",
                        "description": "生效的搜索词"
                },
                "scroll_times": {
                        "type": "integer",
                        "description": "滚动次数"
                },
                "total_collected": {
                        "type": "integer",
                        "description": "搜索结果数"
                },
                "related_searches": {
                        "type": "integer",
                        "description": "相关搜索数"
                },
                "people_also_ask": {
                        "type": "integer",
                        "description": "People also ask 数"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                }
        },)

        # 状态变量
        self.results: List[BingSearchResult] = []
        self.related_searches: List[RelatedSearch] = []
        self.people_also_ask: List[PeopleAlsoAsk] = []
        self.processed_urls = set()
        self.current_query = ""
        self.current_url = ""

    def _generate_result_id(self, url: str) -> str:
        """生成结果 ID"""
        url_hash = hashlib.md5(url.encode('utf-8')).hexdigest()[:12]
        return f"bs_{url_hash}"

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：构建搜索 URL 并导航（query 或任意 url；hl/gl 为地区×语言提示）"""
        query = params.get("query", "")
        url = params.get("url") or session.url or ""

        # 如果提供了 query，构建 Bing 搜索 URL
        if query:
            self.current_query = query
            query_params: Dict[str, Any] = {"q": query}
            # 地区×语言提示：hl→setlang，gl→cc（缺省不拼，保持原行为）
            if params.get("hl"):
                query_params["setlang"] = params["hl"]
            if params.get("gl"):
                query_params["cc"] = params["gl"]
            url = f"{self.SEARCH_URL}?{urlencode(query_params)}"
        elif url:
            # 如果提供了 url，从中提取查询参数
            self.current_url = url
            try:
                parsed = urlparse(url)
                qs = parse_qs(parsed.query)
                self.current_query = qs.get("q", [""])[0]
            except:
                self.current_query = ""
        else:
            return {"status": "error", "message": "query or url is required"}

        self.current_url = url

        logger.info(f"[init] 导航到: {url}")
        logger.info(f"[init] 查询: {self.current_query}")

        await session.page.goto(url, timeout=60000)
        await asyncio.sleep(2)

        return {
            "status": "success",
            "message": "Bing Search actor initialized",
            "actor": self.actor_name,
            "url": session.page.url,
            "title": await session.page.title(),
            "query": self.current_query
        }

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾：清空内部状态（页面/连接由 SessionManager 释放）"""
        logger.info(f"[cleanup] 清理 Bing Search actor")

        # 清空资源
        results_count = len(self.results)
        related_count = len(self.related_searches)
        paa_count = len(self.people_also_ask)

        self.results = []
        self.related_searches = []
        self.people_also_ask = []
        self.processed_urls = set()
        self.current_query = ""

        return {
            "status": "success",
            "message": "Bing Search actor cleaned up",
            "results_collected": results_count,
            "related_searches": related_count,
            "people_also_ask": paa_count
        }

    # ===== Bing特定Actions =====

    async def action_extract_page(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """抽取当前已导航页面并落库（page + page_section，章节进 page 的 output_ids）"""
        max_sections = action_params.get("max_sections", 20)
        return await extract_and_save(session, "Bing Search", max_sections=max_sections)

    async def action_scroll_and_extract(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """滚动页面并提取结果并保存到数据库"""
        scroll_times = action_params.get("scroll_times", 10)
        max_items = action_params.get("max", 100)

        logger.info(f"[scroll_and_extract] 滚动次数={scroll_times}, 最大={max_items}")

        # 清空之前的数据
        self.results = []
        self.related_searches = []
        self.people_also_ask = []
        self.processed_urls = set()

        for i in range(scroll_times):
            if len(self.results) >= max_items:
                logger.info(f"[scroll_and_extract] 已达到最大数量 {max_items}，停止")
                break

            logger.info(f"[scroll_and_extract] 第 {i + 1}/{scroll_times} 次滚动")

            # 滚动到底部
            await self._scroll_to_bottom(session)
            await asyncio.sleep(1)

            # 提取当前可见的结果
            results = await self._parse_search_results(session, max_items)
            for result in results:
                if result.url not in self.processed_urls:
                    self.results.append(result)
                    self.processed_urls.add(result.url)

            logger.info(f"[scroll_and_extract] 当前总数: {len(self.results)}")

            # 只在第一次提取相关搜索
            if i == 0:
                related = await self._parse_related_searches(session)
                for item in related:
                    if item.query not in {r.query for r in self.related_searches}:
                        self.related_searches.append(item)

                paa = await self._parse_people_also_ask(session)
                for item in paa:
                    if item.question not in {q.question for q in self.people_also_ask}:
                        self.people_also_ask.append(item)

        logger.info(f"[scroll_and_extract] 提取完成: 结果={len(self.results)}, 相关={len(self.related_searches)}, PAA={len(self.people_also_ask)}")

        # 保存数据到数据库（即存即落库）：查询词建档为父，结果进其 output_ids
        stats = None

        if self.results or self.related_searches or self.people_also_ask:
            resources = self._results_to_resources()

            stats = await session.save_resources(
                resources, parent_resource=self._query_parent_resource()
            )
            logger.info(f"[scroll_and_extract] 保存完成: added={stats['added']}, skipped={stats['skipped']}")

        return {
            "status": "success",
            "query": self.current_query,
            "scroll_times": scroll_times,
            "total_collected": len(self.results),
            "related_searches": len(self.related_searches),
            "people_also_ask": len(self.people_also_ask),
            "storage_stats": stats
        }

    async def _scroll_to_bottom(self, session):
        """滚动到页面底部"""
        await session.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")

    async def _parse_search_results(self, session, max_items: int = 100) -> List[BingSearchResult]:
        """解析搜索结果

        Bing 搜索结果结构（根据实际 HTML 分析）：
        - 主结果容器: <li class="b_algo">
        - 标题链接: <h2><a href="...">
        - 描述: <p class="b_lineclamp2"> 或 .b_caption p
        """
        results = []

        try:
            logger.info("[_parse_search_results] 开始解析搜索结果...")

            # Bing 主结果选择器
            elements = await session.page.locator("li.b_algo").all()
            logger.info(f"[_parse_search_results] 找到 {len(elements)} 个 b_algo 元素")

            for idx, element in enumerate(elements):
                if len(results) >= max_items:
                    break

                try:
                    # 提取标题和链接 - 直接子元素 h2 > a
                    title_elem = element.locator("h2 > a").first
                    if await title_elem.count() == 0:
                        # 尝试 h2 a（非直接子元素）
                        title_elem = element.locator("h2 a").first

                    if await title_elem.count() == 0:
                        continue

                    title = await title_elem.inner_text()
                    url = await title_elem.get_attribute("href")

                    if not url or not title:
                        continue

                    # 提取描述 - 优先使用 b_lineclamp2 类
                    snippet = ""
                    snippet_selectors = [
                        "p.b_lineclamp2",
                        ".b_caption p.b_lineclamp2",
                        ".b_caption p",
                        "p"
                    ]

                    for snippet_sel in snippet_selectors:
                        snippet_elem = element.locator(snippet_sel).first
                        if await snippet_elem.count() > 0:
                            snippet_text = await snippet_elem.inner_text()
                            if snippet_text and len(snippet_text.strip()) > 10:
                                snippet = snippet_text.strip()
                                break

                    # 清理数据
                    title = title.strip()

                    # 过滤无效结果
                    if not self._is_valid_result(url, title):
                        continue

                    result = BingSearchResult(
                        url=url,
                        title=title,
                        snippet=snippet,
                        rank=len(results) + 1
                    )
                    results.append(result)

                    logger.debug(f"  结果[{len(results)}]: {title[:50]}...")

                except Exception as e:
                    logger.debug(f"[_parse_search_results] 解析元素 {idx} 失败: {e}")
                    continue

            logger.info(f"[_parse_search_results] 解析了 {len(results)} 个搜索结果")

        except Exception as e:
            logger.error(f"[_parse_search_results] 解析错误: {e}")

        return results

    async def _parse_related_searches(self, session) -> List[RelatedSearch]:
        """解析相关搜索

        Bing 相关搜索结构（根据实际 HTML 分析）：
        - 容器: li.rslist, .b_rrsr .b_vList li
        - 链接: <a href="/search?q=...">
        - 文本: .b_suggestionText
        """
        results = []

        try:
            logger.info("[_parse_related_searches] 开始解析相关搜索...")

            # Bing 相关搜索选择器（按优先级）
            selectors = [
                "li.rslist a",
                ".b_rrsr .b_vList li a",
                "#brsv3.rsExplr .b_vList li a",
                ".b_suggestionText"
            ]

            for selector in selectors:
                try:
                    elements = await session.page.locator(selector).all()
                    logger.info(f"[_parse_related_searches] 选择器 '{selector}': 找到 {len(elements)} 个元素")

                    if not elements:
                        continue

                    for idx, element in enumerate(elements):
                        try:
                            # 如果选择的是 .b_suggestionText，需要获取父级 a 元素
                            if selector == ".b_suggestionText":
                                parent = element.locator("xpath=..")
                                if await parent.count() == 0:
                                    continue
                                text = await element.inner_text()
                                href = await parent.get_attribute("href")
                            else:
                                text = await element.inner_text()
                                href = await element.get_attribute("href")

                            if not text:
                                continue

                            # 清理 HTML 标签和多余空格
                            text = text.strip()

                            # 避免重复
                            if any(r.query == text for r in results):
                                continue

                            results.append(RelatedSearch(
                                query=text,
                                display_text=text,
                                rank=len(results) + 1
                            ))

                            logger.debug(f"  相关搜索[{len(results)}]: {text}")

                        except Exception as e:
                            logger.debug(f"[_parse_related_searches] 解析链接 {idx} 失败: {e}")
                            continue

                    if results:
                        break

                except Exception as e:
                    logger.debug(f"[_parse_related_searches] 选择器 '{selector}' 失败: {e}")
                    continue

            logger.info(f"[_parse_related_searches] 解析了 {len(results)} 个相关搜索")

        except Exception as e:
            logger.error(f"[_parse_related_searches] 错误: {e}")

        return results

    async def _parse_people_also_ask(self, session) -> List[PeopleAlsoAsk]:
        """解析人们也在问

        注意：Bing 可能没有此功能，此方法保留以保持与 Google Search Actor 的一致性。
        如果将来 Bing 添加了类似功能，可以在此添加选择器。
        """
        results = []

        try:
            logger.debug("[_parse_people_also_ask] Bing 可能没有此功能")

        except Exception as e:
            logger.debug(f"[_parse_people_also_ask] 错误: {e}")

        return results

    def _is_valid_result(self, url: str, title: str) -> bool:
        """验证结果是否有效"""
        # 过滤掉非网页结果
        skip_prefixes = [
            "javascript:",
            "mailto:",
            "tel:",
            "#",
            "/search",
            "bing.com"
        ]

        for prefix in skip_prefixes:
            if url.startswith(prefix):
                return False

        # 标题不能为空
        if not title or len(title) < 2:
            return False

        return True

    def _results_to_resources(self) -> List[Resource]:
        """将结果转换为 Resource 格式"""
        resources = []

        # 网页搜索结果（与 google 统一为 search_result，引擎区分靠 platform）
        for result in self.results:
            resource = Resource(
                id=self._generate_result_id(result.url),
                resource_type="search_result",
                resource_url=result.url,
                resource_content=result.snippet,
                description=result.title,
                resource_platform="Bing Search",
                analytics=Analytics(
                    view_count=0,
                    like_count=0,
                    reply_count=0
                )
            )
            resource.urls = [{"type": "search_result", "rank": result.rank, "url": result.url}]
            resources.append(resource)

        # 相关搜索词：本质是 keyword（与 suggest 词同 id 规则，词谱系串联）
        for related in self.related_searches:
            from urllib.parse import urlencode
            search_url = f"{self.SEARCH_URL}?{urlencode({'q': related.query})}"

            resource = Resource(
                id=keyword_id(related.query),
                resource_type="keyword",
                resource_url=search_url,
                resource_content=related.query,
                description="相关搜索词",
                resource_platform="Bing Search",
                analytics=Analytics(
                    view_count=0,
                    like_count=0,
                    reply_count=0
                )
            )
            resource.urls = [{"type": "related_search", "rank": related.rank, "query": related.query}]
            resources.append(resource)

        # 人们也在问结果
        for paa in self.people_also_ask:
            from urllib.parse import urlencode
            search_url = f"{self.SEARCH_URL}?{urlencode({'q': paa.question})}"

            resource = Resource(
                id=f"bs_paa_{hashlib.md5(paa.question.encode('utf-8')).hexdigest()[:12]}",
                resource_type="people_also_ask",
                resource_url=search_url,
                resource_content="",
                description=paa.question,
                resource_platform="Bing Search",
                analytics=Analytics(
                    view_count=0,
                    like_count=0,
                    reply_count=0
                )
            )
            resource.urls = [{"type": "people_also_ask", "rank": paa.rank, "question": paa.question}]
            resources.append(resource)

        return resources

    def _query_parent_resource(self) -> Optional[Resource]:
        """输入建档：当前查询词 → keyword 父资源（id 与 suggest 词同规则）"""
        query = (self.current_query or "").strip()
        if not query:
            return None
        from urllib.parse import urlencode
        return Resource(
            id=keyword_id(query),
            resource_type="keyword",
            resource_url=self.current_url or f"{self.SEARCH_URL}?{urlencode({'q': query})}",
            resource_content=query,
            description="搜索查询词",
            resource_platform="Bing Search",
            resource_author_name="Bing Search",
        )
