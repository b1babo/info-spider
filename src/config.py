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
