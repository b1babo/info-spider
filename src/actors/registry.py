"""
Actor 注册表 —— 自动发现 src/actors/ 下的所有能力包。

约定：
- 每个模块定义 BaseActor 子类，类属性 actor_name 为全局唯一名
- registry.discover() 用 pkgutil 遍历子包并导入，自动注册所有子类
  （替代旧的 plugin_loader 手动 import 列表）
"""
import importlib
import logging
import pkgutil
from typing import Dict, List, Optional, Type

from src.actors.base import BaseActor

logger = logging.getLogger(__name__)

_PACKAGE = "src.actors"


class ActorRegistry:
    """Actor注册器 - 管理所有可用的Actor类"""

    _actors: Dict[str, Type[BaseActor]] = {}
    _discovered = False

    @classmethod
    def register(cls, actor_class: Type[BaseActor]):
        """按类属性 actor_name 注册"""
        name = getattr(actor_class, "actor_name", None)
        if not name or name == "base_actor":
            return
        if name in cls._actors:
            logger.warning(f"Actor '{name}' already registered, overwriting")
        cls._actors[name] = actor_class
        logger.info(f"Registered actor: {name} -> {actor_class.__name__}")

    @classmethod
    def discover(cls, force: bool = False) -> Dict[str, Type[BaseActor]]:
        """遍历 src/actors/ 所有子模块，自动注册 BaseActor 子类"""
        if cls._discovered and not force:
            return cls._actors

        pkg = importlib.import_module(_PACKAGE)
        for mod_info in pkgutil.walk_packages(pkg.__path__, prefix=_PACKAGE + "."):
            if mod_info.ispkg:
                continue
            try:
                module = importlib.import_module(mod_info.name)
            except Exception as e:
                logger.error(f"加载模块失败 {mod_info.name}: {e}")
                continue
            for attr in vars(module).values():
                if (isinstance(attr, type)
                        and issubclass(attr, BaseActor)
                        and attr is not BaseActor
                        and attr.__module__ == mod_info.name):
                    cls.register(attr)

        cls._discovered = True
        logger.info(f"Actor discovery complete: {len(cls._actors)} actors")
        return cls._actors

    @classmethod
    def get(cls, name: str) -> Optional[Type[BaseActor]]:
        cls.discover()
        return cls._actors.get(name)

    @classmethod
    def has_actor(cls, name: str) -> bool:
        return cls.get(name) is not None

    @classmethod
    def list_actors(cls) -> List[Dict]:
        """所有能力的完整信息（含 action 列表），供 GET /actors"""
        cls.discover()
        out = []
        for name, acls in sorted(cls._actors.items()):
            instance = acls()
            out.append({
                "name": name,
                "class": acls.__name__,
                "description": getattr(acls, "actor_description", ""),
                "mode": getattr(acls, "mode", "browser"),
                "run": instance.get_run_schema(),
                "actions": instance.list_actions(),
            })
        return out

    @classmethod
    def clear(cls):
        """清空注册（主要用于测试）"""
        cls._actors.clear()
        cls._discovered = False
