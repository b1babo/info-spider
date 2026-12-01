"""配置加载：config.yaml → AppConfig（server + storage + profiles）"""
import logging
import os
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from src.models import AppConfig

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = "config.yaml"


def load_env_file() -> dict:
    """解析仓库根目录（或 cwd）的 .env，写入 os.environ（不覆盖已有环境变量）。

    语义同 python-dotenv 的 load_dotenv()，但不引入依赖：KEY=VALUE、# 注释、
    值两侧引号会剥掉。CLI 入口与服务器启动前各调一次即可。
    """
    candidates = [Path.cwd() / ".env", Path(__file__).resolve().parents[1] / ".env"]
    loaded: dict = {}
    for path in dict.fromkeys(candidates):  # 去重保序，只加载第一个存在的
        if not path.is_file():
            continue
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("'\"")
            if key:
                os.environ.setdefault(key, value)
                loaded[key] = value
        logger.debug(f"已加载环境变量文件: {path}")
        break
    return loaded


def load_config(path: str = DEFAULT_CONFIG_PATH) -> AppConfig:
    """读取并校验配置；失败时直接退出进程（CLI/服务器共用）"""
    if not os.path.exists(path):
        logger.error(f"找不到配置文件: {path}")
        sys.exit(1)

    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f) or {}
        return AppConfig(**data)
    except ValidationError as e:
        logger.error("配置文件校验失败！")
        logger.error(e)
        sys.exit(1)
    except Exception as e:
        logger.error(f"读取配置失败: {e}")
        sys.exit(1)


def db_path(config: AppConfig) -> Path:
    """SQLite 数据库文件路径（确保父目录存在）"""
    p = Path(config.storage.path)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p
