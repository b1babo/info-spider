"""数据路由：/resources（查询 + 编辑 + 删除 + 重抓解析）· /stats · /actions-log"""
from typing import Optional

from fastapi import APIRouter, Depends, Query

from src.actors.registry import ActorRegistry
from src.server.deps import get_storage
from src.storage import Storage
from src.server import errors
from src.server.schemas import UpdateResourceRequest

router = APIRouter(tags=["data"])


@router.get("/resources")
async def query_resources(
    platform: Optional[str] = Query(None, description="平台 slug：x / reddit / product_hunt ..."),
    actor: Optional[str] = Query(None, description="能力名过滤"),
    resource_type: Optional[str] = Query(None, description="类型，逗号分隔多选：keyword,post,article"),
    q: Optional[str] = Query(None, description="关键词，命中内容/描述/作者/标签/URL"),
    author: Optional[str] = Query(None, description="作者名/显示名（模糊）"),
    first_seen_after: Optional[str] = Query(None, description="入库时间下界（ISO 日期，含）"),
    first_seen_before: Optional[str] = Query(None, description="入库时间上界（ISO 日期，含当天）"),
    created_after: Optional[str] = Query(None, description="发布时间下界（ISO 日期，含）"),
    created_before: Optional[str] = Query(None, description="发布时间上界（ISO 日期，含当天）"),
    min_likes: Optional[int] = Query(None, ge=0, description="点赞门槛"),
    min_views: Optional[int] = Query(None, ge=0, description="浏览门槛"),
    min_captures: Optional[int] = Query(None, ge=1, description="捕获次数门槛（重复抓取过的）"),
    has_comments: Optional[bool] = Query(None, description="只看有/无评论的资源"),
    has_outputs: Optional[bool] = Query(None, description="只看有/无产出的资源"),
    session: Optional[str] = Query(None, description="会话 ID：该会话建档或触达的资源"),
    sort: str = Query("last_seen", pattern="^(last_seen|created|likes|views)$"),
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
    storage: Storage = Depends(get_storage),
):
    return await storage.resources.query(
        platform=platform, actor=actor, q=q, sort=sort,
        resource_type=resource_type, author=author,
        first_seen_after=first_seen_after, first_seen_before=first_seen_before,
        created_after=created_after, created_before=created_before,
        min_likes=min_likes, min_views=min_views, min_captures=min_captures,
        has_comments=has_comments, has_outputs=has_outputs,
        session=session,
        limit=limit, offset=offset,
    )


@router.get("/resources/{pk}")
async def get_resource(pk: int, storage: Storage = Depends(get_storage)):
    detail = await storage.resources.get_detail(pk)
    if not detail:
        raise errors.ResourceNotFound(f"Resource not found: pk={pk}")
    return detail


@router.get("/resources/{pk}/refetch")
async def resource_refetch(pk: int, storage: Storage = Depends(get_storage)):
    """解析该资源的重抓方式：按 actor 的 refetch 声明匹配 (platform, resource_type)，
    返回 {actor, mode, action, url, params}——前端据此预填运行弹层并自动串
    run → action → close。只做解析不建 session；无匹配能力 → 404（按钮置灰）。"""
    src = await storage.resources.get_refetch_source(pk)
    if not src:
        raise errors.ResourceNotFound(f"Resource not found: pk={pk}")

    for acls in ActorRegistry.discover().values():
        rule = getattr(acls, "refetch", None)
        if not rule:
            continue
        if rule.get("platform") != src["platform"]:
            continue
        if src["resource_type"] not in (rule.get("resource_types") or []):
            continue
        if not src["resource_url"]:
            break  # 声明匹配但资源无 URL（如派生行），无法重抓
        url_to = rule.get("url_to", "url")
        return {
            "resource_pk": src["pk"],
            "actor": acls.actor_name,
            "mode": getattr(acls, "mode", "browser"),
            "action": rule.get("action", ""),
            "url": src["resource_url"] if url_to == "url" else None,
            "params": {} if url_to == "url" else {url_to: src["resource_url"]},
        }
    raise errors.ResourceNotFound(f"该资源类型不支持重抓: {src['platform']}/{src['resource_type']}")


@router.delete("/resources/{pk}")
async def delete_resource(
    pk: int,
    cascade: bool = Query(False, description="连同产出与评论（output_ids+comment_ids 传递闭包）一起删"),
    storage: Storage = Depends(get_storage),
):
    """删除资源：行 + 增长快照 + 话题标签，并从其余资源的谱系数组中移除引用。
    返回被删 pk 列表（cascade 时含全部后代）。"""
    result = await storage.resources.delete_resource(pk, cascade=cascade)
    if not result:
        raise errors.ResourceNotFound(f"Resource not found: pk={pk}")
    return result


@router.put("/resources/{pk}")
async def update_resource(pk: int, body: UpdateResourceRequest,
                          storage: Storage = Depends(get_storage)):
    """编辑资源（目前支持 hashtags）。人工标签受保护：actor 再抓到空标签不会覆盖。"""
    if body.hashtags is None:
        raise errors.BadRequest("没有可更新的字段（当前仅支持 hashtags）")
    result = await storage.resources.set_hashtags(pk, body.hashtags)
    if not result:
        raise errors.ResourceNotFound(f"Resource not found: pk={pk}")
    return result


@router.get("/stats")
async def stats(storage: Storage = Depends(get_storage)):
    import asyncio
    return await asyncio.to_thread(storage.resources.stats_sync)


@router.get("/stats/daily")
async def stats_daily(
    days: int = Query(30, ge=7, le=90),
    storage: Storage = Depends(get_storage),
):
    """近 N 天每日入库量（按平台分组），给总览趋势图"""
    return await storage.resources.daily(days=days)


@router.get("/stats/composition")
async def stats_composition(storage: Storage = Depends(get_storage)):
    """内容构成画像：类型分布 / 作者榜 / 标签榜 / 发布新鲜度（近 90 天直方图）"""
    return await storage.resources.composition()


@router.get("/stats/actors")
async def stats_actors(storage: Storage = Depends(get_storage)):
    """能力健康度：各 actor 执行次数 / 失败 / 平均耗时 / 抓取·入库·去重量"""
    return await storage.action_log.actor_stats()


@router.get("/stats/growth")
async def stats_growth(
    movers: int = Query(10, ge=1, le=50, description="增长最快榜取前 N 条"),
    storage: Storage = Depends(get_storage),
):
    """增长追踪：Δlikes 最快的资源榜 + 每日新增互动量（快照相邻配对差值）"""
    return await storage.resources.growth(movers=movers)


@router.get("/stats/lineage")
async def stats_lineage(
    limit: int = Query(15, ge=1, le=50),
    storage: Storage = Depends(get_storage),
):
    """词谱系产出力榜：产出最多的父资源，分平台计数"""
    return await storage.resources.lineage(limit=limit)


@router.get("/stats/keywords")
async def stats_keywords(
    limit: int = Query(60, ge=10, le=150, description="词云取前 N 个词"),
    storage: Storage = Depends(get_storage),
):
    """关键词分布（词云语料）：全库 content+description 分词计频（英文单词 + 中文 bigram）"""
    return await storage.resources.keywords(limit=limit)


@router.get("/actions-log")
async def actions_log(
    session_id: Optional[str] = None,
    actor: Optional[str] = None,
    action: Optional[str] = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    storage: Storage = Depends(get_storage),
):
    return await storage.action_log.query(
        session_id=session_id, actor=actor, action=action, limit=limit, offset=offset
    )


@router.get("/sessions-history")
async def sessions_history(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    storage: Storage = Depends(get_storage),
):
    """历史会话：sessions 表实存行（run 建行/close 收口，重启不丢）+ action_runs 汇总统计"""
    return await storage.session_log.history(limit=limit, offset=offset)
