"""配置加载：config.yaml → AppConfig（server + storage + profiles）"""
import json
import logging
import os
import re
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


def append_profile_to_config(path: str, profile) -> None:
    """把新 profile 追加进 config.yaml 的 profiles 列表末尾。

    文本化插入（不整文件重 dump）：保留原文件的注释、密钥与排版。
    插入点 = profiles 列表最后一个条目的块结束处（下一个顶层键之前 / 文件尾）。
    """
    def _yv(v) -> str:
        """YAML 值字面量：字符串用双引号（JSON 转义与 YAML 双引号兼容）"""
        return json.dumps(v, ensure_ascii=False)

    block = [f'  - name: {_yv(profile.name)}', f'    mode: {_yv(profile.mode)}']
    if profile.mode == "browser":
        block += [
            f'    browser_host: {_yv(profile.browser_host or "localhost")}',
            f'    port: {profile.port}',
            f'    browser_type: {_yv(profile.browser_type or "msedge")}',
        ]
    else:
        if profile.proxy:
            block.append(f'    proxy: {_yv(profile.proxy)}')
        if profile.params:
            block.append(f'    params: {json.dumps(profile.params, ensure_ascii=False)}')
    if profile.max_sessions:
        block.append(f'    max_sessions: {profile.max_sessions}')

    text = Path(path).read_text(encoding='utf-8')
    lines = text.splitlines()
    # 保持文件以换行结尾
    trailing_nl = text.endswith("\n")

    # 定位 profiles: 列表块
    try:
        start = next(i for i, l in enumerate(lines) if re.match(r'^profiles:\s*$', l))
    except StopIteration:
        raise ValueError("config.yaml 中没有 profiles: 段")

    # 列表内最后一个条目的起始行（"  - " 缩进两层）
    item_idx = None
    for i in range(start + 1, len(lines)):
        if re.match(r'^\S', lines[i]):  # 下一个顶层键 → 列表结束
            break
        if re.match(r'^  - ', lines[i]):
            item_idx = i
    end = len(lines)  # 默认插到文件尾
    if item_idx is not None:
        # 从最后条目向后找块结束（下一个顶层键）
        for i in range(item_idx + 1, len(lines)):
            if re.match(r'^\S', lines[i]):
                end = i
                break
    lines[end:end] = block
    Path(path).write_text("\n".join(lines) + ("\n" if trailing_nl else ""), encoding='utf-8')


def db_path(config: AppConfig) -> Path:
    """SQLite 数据库文件路径（确保父目录存在）"""
    p = Path(config.storage.path)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p
