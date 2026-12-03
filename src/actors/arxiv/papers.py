"""
arXiv Actor - 纯API模式（export.arxiv.org 官方 API，免key）

run 时必填 query（检索词），固定入口 http://export.arxiv.org/api/query?search_query=all:<query>
（Atom 响应，标准库解析，不引第三方）。

- 检索词建档为父 keyword：id 用统一 kw_<hash> 规则——与 suggest/search/trends
  命中同一行，词谱系跨平台串联（Google 建议挖的词 → arXiv 搜文献，同一词条下汇合）
- 论文 → article（platform=arxiv，id=去版本号 arXiv id，v1→v2 重复抓取命中同一行）
- rank=结果排位（SERP rank）、分类（cs.AI 等）→ hashtags、指标全 0（API 不给引用数）
"""
import logging
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List
from urllib.parse import quote

from src.actors.base import BaseActor
from src.api_client import build_api_client
from src.models import Analytics, Resource, keyword_id

logger = logging.getLogger(__name__)

_WS_RE = re.compile(r"\s+")
# arXiv entry id 形如 http://arxiv.org/abs/2401.12345v2 → 提取 2401.12345（去版本号）
_ARXIV_ID_RE = re.compile(r"abs/([0-9]{4}\.[0-9]{4,5}|[a-z-]+\/[0-9]{7})(v\d+)?$")
# 分类限定符：cs.AI → all:cs.AI 命中主分类树，cat: 只命中精确分类
_FIELD_ALNUM_RE = re.compile(r"^[a-z-]+(\.[A-Z]{1,2})?$")


def _clean(text: str) -> str:
    """arXiv 摘要里的多余空白/换行折叠成单空格"""
    return _WS_RE.sub(" ", text or "").strip()


class ArxivActor(BaseActor):
    """arXiv 论文检索 Actor - 纯 API 模式（export.arxiv.org 官方 API）"""

    actor_name = "arxiv_actor"
    actor_description = (
        "arXiv 论文检索（纯API模式，export.arxiv.org 免key）· 固定入口 "
        "http://export.arxiv.org/api/query?search_query=all:<query>，"
        "query 建父 keyword（词谱系跨平台串联），论文 → article（rank=结果排位）"
    )
    mode = "api"
    API_URL = "http://export.arxiv.org/api/query"

    # run 初始化：query 必填（入口 URL 由 actor 固定构建，不是输入项）
    run_schema = {
        "params": [
            {"name": "query", "type": "string", "required": True,
             "description": "检索词（如 attention is all you need；cs.AI 等分类名自动转 cat: 限定）"},
        ],
    }

    def setup_actions(self):
        """注册所有业务 Actions（create/status/close 已并入生命周期）"""

        self.register_action(
            "search",
            self.action_search,
            description="按检索词搜论文并落库（query 建父 keyword，论文 pk 进其 output_ids）",
            params_schema={
                "params": [
                    {"name": "max_results", "type": "integer", "required": False, "default": 25,
                     "description": "最多返回条数（API 单页上限）"},
                    {"name": "start", "type": "integer", "required": False, "default": 0,
                     "description": "偏移量（翻页用）"},
                    {"name": "sort_by", "type": "string", "required": False, "default": "relevance",
                     "description": "排序：relevance | submittedDate（最新）| lastUpdatedDate"},
                ]
            },
            result_schema={
                "status": {"type": "string", "description": "success | error"},
                "query": {"type": "string", "description": "检索词（父 keyword 资源内容）"},
                "count": {"type": "integer", "description": "实际入库的论文数"},
                "total_results": {"type": "integer", "description": "API 报告的总命中数（可翻页）"},
                "storage_stats": {"type": "object", "description": "落库统计 {total, added, updated, skipped}"},
            },
        )

        # 状态变量
        self.query = ""
        self.paper_count = 0

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：记录检索词、构建 api 客户端（query 必填已在 run 端点预检）"""
        self.query = " ".join(((params.get("query") or "")).split())
        session.api_client = build_api_client(session.profile, timeout=60.0)
        self.paper_count = 0
        return {
            "status": "success",
            "message": "arXiv actor initialized",
            "actor": self.actor_name,
            "query": self.query,
        }

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾（api_client 由 SessionManager 统一关闭）"""
        logger.info("[cleanup] 清理 arXiv actor")
        collected = self.paper_count
        self.query = ""
        self.paper_count = 0
        return {"status": "success", "message": "arXiv actor cleaned up",
                "papers_collected": collected}

    # ===== 解析 =====

    def _keyword_parent(self) -> Resource:
        """检索词建档为父 keyword（kw_<hash> 统一 id，与 suggest/search/trends 同词同行）"""
        return Resource(
            id=keyword_id(self.query),
            resource_type="keyword",
            resource_url=f"http://export.arxiv.org/api/query?search_query={quote(f'all:{self.query}')}",
            resource_content=self.query,
            description="arXiv 检索词",
            resource_platform="arXiv",
            resource_author_name="arXiv API",
        )

    def _parse_entry(self, entry, rank: int, conditions: Dict[str, Any]) -> Resource:
        """Atom entry → article 资源（多个作者拼 display_name，首作者落 author_name）"""
        ns = "{http://www.w3.org/2005/Atom}"

        entry_id = (entry.findtext(f"{ns}id") or "").strip()   # http://arxiv.org/abs/2401.12345v2（原始 id 带版本 → resource_url）
        m = _ARXIV_ID_RE.search(entry_id)
        # 平台 id 去版本号（v1→v2 重复抓取命中同一行，更新不重插）
        arxiv_id = m.group(1) if m else entry_id

        authors = [_clean(a.findtext(f"{ns}name") or "")
                   for a in entry.findall(f"{ns}author")]
        authors = [a for a in authors if a]
        categories = [c.get("term") for c in entry.findall(f"{ns}category")
                      if (c.get("term") or "").strip()]

        return Resource(
            id=arxiv_id,
            resource_type="article",
            resource_url=entry_id,
            resource_content=_clean(entry.findtext(f"{ns}title")),
            description=_clean(entry.findtext(f"{ns}summary"))[:2000],
            resource_author_name=authors[0] if authors else "",
            resource_author_display_name=", ".join(authors),
            resource_platform="arXiv",
            resource_create_time=(entry.findtext(f"{ns}published") or "").strip() or None,
            resource_update_time=(entry.findtext(f"{ns}updated") or "").strip() or None,
            hashtags=categories,
            analytics=Analytics(rank=rank),  # SERP 排位（1 = 最相关/最新第一名）
            conditions=conditions,
        )

    # ===== Actions =====

    async def action_search(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """检索论文：query 建父 keyword，论文 pk 进其 output_ids"""
        if not self.query:
            return {"status": "error", "message": "query is required"}
        max_results = int(action_params.get("max_results", 25))
        start = int(action_params.get("start", 0))
        sort_by = action_params.get("sort_by", "relevance")

        # 检索词是分类名（cs.AI / math）时转 cat: 限定（all: 分类名会当普通词查，结果跑偏）
        if _FIELD_ALNUM_RE.match(self.query) and "." in self.query:
            search_query = f"cat:{self.query}"
        elif _FIELD_ALNUM_RE.match(self.query) and len(self.query.split(".")) == 1 \
                and self.query in {"cs", "math", "physics", "stat", "q-bio", "q-fin", "eess", "econ"}:
            search_query = f"cat:{self.query}.*"
        else:
            search_query = f"all:{self.query}"

        sort_map = {"relevance": "relevance", "submittedDate": "submittedDate",
                    "lastUpdatedDate": "lastUpdatedDate"}
        params = {
            "search_query": search_query,
            "start": str(start),
            "max_results": str(max_results),
            "sortBy": sort_map.get(sort_by, "relevance"),
            "sortOrder": "descending",
        }

        try:
            resp = await session.api_client.get(self.API_URL, params=params)
            resp.raise_for_status()
            root = ET.fromstring(resp.text)
        except ET.ParseError as e:
            return {"status": "error", "message": f"arXiv 响应解析失败: {e}"}

        ns = "{http://www.w3.org/2005/Atom}"
        opensearch = "{http://a9.com/-/spec/opensearch/1.1/}"
        total_results = int(root.findtext(f"{opensearch}totalResults") or 0)

        conditions = {"query": self.query, "sort": sort_by, "start": start}
        papers = [
            self._parse_entry(e, rank=i + 1, conditions=conditions)
            for i, e in enumerate(root.findall(f"{ns}entry"))
        ]
        self.paper_count += len(papers)

        stats = await session.save_resources(papers, parent_resource=self._keyword_parent())
        logger.info(f"[search] '{self.query}' 命中 {total_results}，入库 {len(papers)} 条, "
                    f"added={stats.get('added')}")
        return {"status": "success", "query": self.query, "count": len(papers),
                "total_results": total_results, "storage_stats": stats}
