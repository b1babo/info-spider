"""
Actor 基类 —— 能力层。

一个 Actor = 一类平台场景的能力包：
- setup_actions() 注册业务 action（对外可见，通过 POST /sessions/{sid}/actions/{name} 调用）
- init() / cleanup() 是生命周期钩子（不在公开 action 列表里）：
  - init   由 POST /actors/{actor}/run 自动调用，初始化参数（url 等）随 run 传入
  - cleanup 由 POST /sessions/{sid}/close 自动调用
- action 签名统一为 handler(session, params)，session 提供 .page / .url / .save_resources()
"""
import logging
from typing import Dict, Any, List, Optional, Callable, Awaitable, TYPE_CHECKING

if TYPE_CHECKING:
    from src.sessions.session import Session

# Action Handler 函数类型定义（仅异步）
ActionHandler = Callable[["Session", Dict[str, Any]], Awaitable[Dict[str, Any]]]

logger = logging.getLogger(__name__)


class ActionNotFoundError(KeyError):
    pass


class BaseActor:
    """Actor基类 - 定义平台特定的业务 Actions"""

    actor_name: str = "base_actor"
    actor_description: str = ""
    # 运行模式：browser（需要连接浏览器）/ api（纯 HTTP 请求）
    mode: str = "browser"
    # run 初始化参数 schema（None → 按 mode 推导默认；子类覆写以精确描述 url 语义与 init 参数）：
    # {"url": {"required": bool, "default": str, "description": str, "example": str} 或 None（表示本 actor 不用 url）,
    #  "params": [{name, type, required, default, description}, ...],   （与 action 的 params_schema 同构）
    #  "requires_any": [name, ...]}   （列出的 url/params 至少提供一个，如 search 系的 ["query", "url"]）
    # url.default = 语义固定的入口页（如 x.com/home），init 缺省回退到它 → agent 可零参数运行
    run_schema: Optional[Dict[str, Any]] = None
    # 重抓声明（可选）：本 actor 能单独重抓哪类资源。资源详情页"重新获取"按钮按它解析
    # 运行方式（GET /api/resources/{pk}/refetch），执行仍走既有 run → action → close 三原语。
    # 缺省 = 不支持。结构：
    # {"platform": "x",              # 匹配资源的 platform slug
    #  "resource_types": ["tweet"],  # 匹配的资源类型列表
    #  "action": "visit",            # 重抓时自动 invoke 的业务 action（须已注册）
    #  "url_to": "tweet_url"}        # 资源 URL 灌进哪：值为 "url" 写 run 顶层 url 键，否则为 params 键名
    refetch: Optional[Dict[str, Any]] = None

    def __init__(self):
        self._actions: Dict[str, Dict[str, Any]] = {}
        self.setup_actions()

    def setup_actions(self):
        """注册此Actor支持的所有业务 Actions（子类实现）"""
        return

    # ===== 生命周期钩子（不注册为 action，由 SessionManager 调用） =====

    async def init(self, session: "Session", params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：由 run 端点自动调用。

        默认行为：browser 模式且给了 url 就导航过去。
        子类可覆盖（如 TwitterUserActor 会清理 URL）。
        """
        url = params.get("url") or session.url
        if session.page and url:
            await session.page.goto(url)
        return {"status": "success", "message": "session initialized", "url": url}

    async def cleanup(self, session: "Session") -> Dict[str, Any]:
        """会话收尾：由 close 端点自动调用（页面/连接的释放由 SessionManager 负责）"""
        return {"status": "success", "message": "session cleaned up"}

    # ===== Action 注册与执行 =====

    def register_action(
        self,
        name: str,
        handler: ActionHandler,
        description: str = "",
        params_schema: Optional[Dict[str, Any]] = None,
        result_schema: Optional[Dict[str, Any]] = None
    ):
        """注册Action

        Args:
            name: Action名称
            handler: Action处理函数（异步），签名 handler(session, params)
            description: Action描述
            params_schema: 输入参数schema定义
            result_schema: 返回值schema定义（键 → {type, description}；暴露给 GET /actors 供
                agent/MCP outputSchema 映射；缺省只声明公共的 status 键）
        """
        self._actions[name] = {
            "handler": handler,
            "description": description,
            "schema": params_schema or {},
            "result_schema": result_schema,
        }
        logger.debug(f"[{self.actor_name}] Registered action: {name}")

    async def execute_action(self, session: "Session", action_name: str,
                             action_params: Dict[str, Any]) -> Dict[str, Any]:
        """执行Action（参数以请求传入为准，不再有预定义合并）"""
        if action_name not in self._actions:
            raise ActionNotFoundError(
                f"Unknown action '{action_name}' for actor '{self.actor_name}'. "
                f"Available actions: {', '.join(self._actions.keys())}"
            )
        handler = self._actions[action_name]["handler"]
        return await handler(session, action_params or {})

    # ===== 内省（GET /actors 用） =====

    def get_run_schema(self) -> Dict[str, Any]:
        """run 初始化参数 schema：子类声明 run_schema，未声明时按 mode 推导默认。"""
        if self.run_schema is not None:
            return self.run_schema
        if self.mode == "browser":
            return {"url": {"required": True, "description": "初始化导航的目标页面"}, "params": []}
        return {"params": []}  # api 模式无 url 输入（缺键与 "url": None 等价）

    def validate_run(self, url: Optional[str], params: Dict[str, Any]) -> Optional[str]:
        """按 run_schema 预检 run 参数，返回错误信息（None = 通过）。

        run 端点在建 CDP 连接前调用，缺必填直接 400，不浪费 profile 名额。
        """
        schema = self.get_run_schema()
        uspec = schema.get("url")
        if uspec is not None and uspec.get("required") and not (url or params.get("url")):
            desc = uspec.get("description") or "目标页面 URL"
            example = uspec.get("example")
            msg = f"缺少必填的 url：{desc}"
            if example:
                msg += f"（如 {example}）"
            return msg
        for p in schema.get("params", []):
            if p.get("required") and not params.get(p["name"]):
                msg = f"缺少必填的初始化参数：{p['name']}"
                if p.get("description"):
                    msg += f"（{p['description']}）"
                return msg
        any_names = schema.get("requires_any") or []
        if any_names and not any(params.get(n) or (n == "url" and url) for n in any_names):
            return f"{' 与 '.join(any_names)} 至少提供一个"
        return None

    def list_actions(self) -> List[Dict[str, Any]]:
        """列出所有公开的业务 Actions（params 输入 / result 输出，供 UI 与 MCP 映射）"""
        return [
            {
                "name": name,
                "description": info["description"],
                "params": info["schema"],
                "result": info["result_schema"] or {
                    "status": {"type": "string", "description": "success | error"},
                },
            }
            for name, info in self._actions.items()
        ]

    def has_action(self, action_name: str) -> bool:
        return action_name in self._actions
