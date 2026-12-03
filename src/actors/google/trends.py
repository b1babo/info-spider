"""
Google Trends Actor - 通过下载按钮获取CSV数据
遵循标准的 create -> extract -> close 模式
"""
import logging
import json
import asyncio
import urllib.parse
import csv
from typing import List, Dict, Any
from playwright.async_api import Response
from datetime import datetime, timedelta
from pathlib import Path

from src.actors.base import BaseActor
from src.models import Resource, Analytics, keyword_id
from src import utils

logger = logging.getLogger(__name__)


class GoogleTrendsActor(BaseActor):
    """Google Trends Actor - 标准模式"""

    actor_name = "google_trends_actor"
    actor_description = (
        "Google Trends 趋势分析Actor · 固定入口 "
        "https://trends.google.com/explore"
    )
    mode = "browser"
    # run 初始化：无参数（入口 URL 固定，不对外暴露）
    run_schema = {"params": []}

    def setup_actions(self):
        """注册所有业务 Actions（create/status/close 已并入 init/cleanup 生命周期）"""

        self.register_action(
            "search_trends",
            self.action_search_trends,
            description="搜索关键词趋势并保存到数据库",
            params_schema={
                "params": [
                    {"name": "keyword", "type": "string", "required": True},
                    {"name": "time_range", "type": "string", "required": False, "default": "today 12-m"},
                    {"name": "geo", "type": "string", "required": False, "default": ""}
                ]
            }
        ,
    result_schema={
                "status": {
                        "type": "string",
                        "description": "success | error"
                },
                "keyword": {
                        "type": "string",
                        "description": "查询的关键词"
                },
                "total_collected": {
                        "type": "integer",
                        "description": "入库的趋势资源数"
                },
                "csv_file": {
                        "type": "string",
                        "description": "下载的 CSV 文件路径（session 数据目录下，若有）"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                }
        },)

        self.register_action(
            "compare_keywords",
            self.action_compare_keywords,
            description="比较多个关键词的趋势并保存到数据库",
            params_schema={
                "params": [
                    {"name": "keywords", "type": "array", "required": True},
                    {"name": "time_range", "type": "string", "required": False, "default": "today 12-m"},
                    {"name": "geo", "type": "string", "required": False, "default": ""}
                ]
            }
        ,
    result_schema={
                "status": {
                        "type": "string",
                        "description": "success | error"
                },
                "keywords": {
                        "type": "array",
                        "description": "比较的关键词列表（string[]）"
                },
                "total_collected": {
                        "type": "integer",
                        "description": "入库的趋势资源数"
                },
                "csv_file": {
                        "type": "string",
                        "description": "下载的 CSV 文件路径（若有）"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                }
        },)

        self.register_action(
            "regional_interest",
            self.action_regional_interest,
            description="获取关键词的地区分布数据并保存到数据库",
            params_schema={
                "params": [
                    {"name": "keyword", "type": "string", "required": True},
                    {"name": "geo", "type": "string", "required": False, "default": "US"},
                    {"name": "time_range", "type": "string", "required": False, "default": "today 12-m"}
                ]
            }
        ,
    result_schema={
                "status": {
                        "type": "string",
                        "description": "success | error"
                },
                "keyword": {
                        "type": "string",
                        "description": "查询的关键词"
                },
                "geo": {
                        "type": "string",
                        "description": "地区代码"
                },
                "csv_file": {
                        "type": "string",
                        "description": "下载的 CSV 文件路径"
                },
                "regional_note": {
                        "type": "string",
                        "description": "地区数据不可用时给出的说明"
                },
                "storage_stats": {
                        "type": "object",
                        "description": "落库统计 {total, added, updated, skipped}"
                }
        },)

        # 状态变量
        self.resources: List[Resource] = []
        self.trend_data = {}
        self.downloaded_files = []

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：导航到 Google Trends 探索页面"""
        url = "https://trends.google.com/explore"

        try:
            logger.info(f"[init] 导航到 Google Trends: {url}")
            await session.page.goto(url, timeout=60000)
            await asyncio.sleep(3)

            title = await session.page.title()
            current_url = session.page.url

            logger.info(f"[init] 页面已加载: {title}")

            return {
                "status": "success",
                "message": "Google Trends actor initialized",
                "actor": self.actor_name,
                "url": current_url,
                "title": title
            }
        except Exception as e:
            logger.error(f"[init] 初始化会话失败: {e}")
            return {
                "status": "error",
                "message": str(e)
            }

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾：清空资源（页面/连接由 SessionManager 释放）"""
        logger.info(f"[cleanup] 清理 Google Trends actor")

        # 清空资源
        collected = len(self.resources)
        self.resources = []

        return {
            "status": "success",
            "message": "Google Trends actor cleaned up",
            "resources_collected": collected
        }

    async def action_search_trends(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """搜索关键词趋势 - 下载并保存数据"""
        keyword = action_params.get('keyword', '')
        time_range = action_params.get('time_range', 'today 12-m')
        geo = action_params.get('geo', '')

        if not keyword:
            return {"status": "error", "message": "keyword is required"}

        logger.info(f"[search_trends] 搜索趋势: {keyword}")
        self.trend_data = {}

        # 创建下载目录（使用任务专属目录）
        download_dir = session.get_data_dir()
        download_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"下载目录: {download_dir}")

        try:
            # 构造搜索 URL 并导航
            encoded_keyword = urllib.parse.quote(keyword)
            trends_url = f"https://trends.google.com/explore?q={encoded_keyword}&date={time_range}"
            if geo:
                trends_url += f"&geo={geo}"

            logger.info(f"[search_trends] 导航到: {trends_url}")
            await session.page.goto(trends_url, timeout=60000)
            await asyncio.sleep(5)

            # 点击下载按钮获取数据
            result = await self._click_download_button(session, keyword, download_dir,
                                                       time_range=time_range, geo=geo)

            # 保存数据到数据库：查询词建档为父，趋势报告与相关查询词进其 output_ids
            if result.get("status") == "success" and self.resources:
                stats = await self._save_data(
                    session, parent_resource=self._build_input_keyword(keyword))
                result["storage_stats"] = stats
                # 移除大的数据字段
                result.pop("posts", None)
                result.pop("trends", None)

            return result

        except Exception as e:
            logger.error(f"[search_trends] 搜索失败: {e}", exc_info=True)
            return {
                "status": "error",
                "message": str(e),
                "keyword": keyword
            }

    async def action_compare_keywords(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """比较多个关键词的趋势 - 下载并保存数据"""
        keywords = action_params.get('keywords', [])
        time_range = action_params.get('time_range', 'today 12-m')
        geo = action_params.get('geo', '')

        if not keywords:
            return {"status": "error", "message": "keywords is required"}

        if len(keywords) > 5:
            return {"status": "error", "message": "Maximum 5 keywords allowed"}

        if len(keywords) < 2:
            return {"status": "error", "message": "At least 2 keywords required for comparison"}

        logger.info(f"[compare_keywords] 比较关键词: {keywords}")
        self.trend_data = {}

        # 创建下载目录
        download_dir = session.get_data_dir()
        download_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 构造比较 URL：多个关键词用逗号分隔
            encoded_keywords = ','.join([urllib.parse.quote(kw) for kw in keywords])
            compare_url = f"https://trends.google.com/explore?date={time_range}&q={encoded_keywords}"
            if geo:
                compare_url += f"&geo={geo}"

            logger.info(f"[compare_keywords] 导航到: {compare_url}")
            await session.page.goto(compare_url, timeout=60000)
            await asyncio.sleep(5)

            # 点击下载按钮获取数据
            result = await self._click_download_button(session, f"compare_{'_'.join(keywords)}",
                                                       download_dir, time_range=time_range, geo=geo)

            # 添加比较元数据
            result["keywords"] = keywords
            result["comparison_type"] = "multi_keyword"

            # 保存数据到数据库：每个输入词都建档，共同产出（多父）
            if result.get("status") == "success" and self.resources:
                stats = await self._save_data(
                    session, parent_resource=[self._build_input_keyword(kw) for kw in keywords])
                result["storage_stats"] = stats
                # 移除大的数据字段
                result.pop("posts", None)
                result.pop("trends", None)

            return result

        except Exception as e:
            logger.error(f"[compare_keywords] 比较失败: {e}", exc_info=True)
            return {
                "status": "error",
                "message": str(e),
                "keywords": keywords
            }

    async def action_regional_interest(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """获取关键词的地区分布数据 - 下载并保存"""
        keyword = action_params.get('keyword', '')
        geo = action_params.get('geo', 'US')
        time_range = action_params.get('time_range', 'today 12-m')

        if not keyword:
            return {"status": "error", "message": "keyword is required"}

        logger.info(f"[regional_interest] 获取地区分布: {keyword} in {geo}")
        self.trend_data = {}

        # 创建下载目录
        download_dir = session.get_data_dir()
        download_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 构造 URL 并导航
            encoded_keyword = urllib.parse.quote(keyword)
            trends_url = f"https://trends.google.com/explore?geo={geo}&date={time_range}&q={encoded_keyword}"

            logger.info(f"[regional_interest] 导航到: {trends_url}")
            await session.page.goto(trends_url, timeout=60000)
            await asyncio.sleep(5)

            # 尝试切换到地区分布视图
            try:
                # 查找地区相关的下载按钮
                regional_button = await session.page.query_selector('button[aria-label*="regional" i][aria-label*="CSV" i]')
                if regional_button:
                    logger.info("[regional_interest] 找到地区下载按钮")
                    await regional_button.scroll_into_view_if_needed()
                    await asyncio.sleep(1)

                    async with session.page.expect_download(timeout=30000) as download_info:
                        await regional_button.click()

                    download = await download_info.value
                    suggested_filename = download.suggested_filename
                    download_url = download.url
                    csv_file = download_dir / suggested_filename

                    base64_data = await session.page.evaluate(f"""
                        async () => {{
                            const response = await fetch("{download_url}");
                            const blob = await response.blob();
                            return new Promise((resolve) => {{
                                const reader = new FileReader();
                                reader.onloadend = () => resolve(reader.result);
                                reader.readAsDataURL(blob);
                            }});
                        }}
                    """)

                    import base64
                    content = base64.b64decode(base64_data.split(",")[1])
                    with open(str(csv_file), "wb") as f:
                        f.write(content)

                    logger.info(f"[regional_interest] 地区数据已保存: {csv_file}")

                    # 解析地区数据
                    regional_data = self._parse_regional_csv(str(csv_file))
                    self.trend_data["regional"] = regional_data

                    # 构建资源
                    resource = self._build_trend_resource(keyword, time_range, geo)
                    if resource:
                        self.resources.append(resource)

                    # 保存数据（查询词建档为父）
                    stats = await self._save_data(
                        session, parent_resource=self._build_input_keyword(keyword))

                    return {
                        "status": "success",
                        "keyword": keyword,
                        "geo": geo,
                        "csv_file": str(csv_file),
                        "storage_stats": stats
                    }
            except Exception as e:
                logger.warning(f"[regional_interest] 地区下载按钮未找到或失败: {e}")

            # 如果没有专门的地区下载按钮，返回通用数据
            result = await self._click_download_button(session, keyword, download_dir)
            result["regional_note"] = "Regional-specific data not available, returned general data"

            # 保存数据
            if result.get("status") == "success" and self.resources:
                stats = await self._save_data(
                    session, parent_resource=self._build_input_keyword(keyword))
                result["storage_stats"] = stats

            return result

        except Exception as e:
            logger.error(f"[regional_interest] 地区分布获取失败: {e}", exc_info=True)
            return {
                "status": "error",
                "message": str(e),
                "keyword": keyword,
                "geo": geo
            }

    async def _click_download_button(self, session, keyword: str, download_dir: Path,
                                     time_range: str = "today 12-m", geo: str = "") -> Dict[str, Any]:
        """查找并点击所有下载按钮 - 使用 aria-label 定位"""
        # 定义要下载的按钮类型
        download_types = [
            ("interest_over_time", '[aria-label="Download interest over time CSV"]', "Interest Over Time"),
            ("top_queries", '[aria-label="Download top queries CSV"]', "Top Queries"),
            ("rising_queries", '[aria-label="Download rising queries CSV"]', "Rising Queries"),
            ("related_topics", '[aria-label="Download related topics CSV"]', "Related Topics"),
            ("related_queries", '[aria-label="Download related queries CSV"]', "Related Queries"),
        ]

        downloaded_files = {}
        self.trend_data = {}

        try:
            # 等待页面完全加载
            await asyncio.sleep(3)

            # 滚动页面以加载所有内容
            logger.info("滚动以加载所有内容...")

            # 先点击页面主体获取焦点
            try:
                await session.page.click("body")
                await asyncio.sleep(0.5)
            except:
                pass

            # 模拟真实用户滚动：使用 End 键滚动到底部
            await session.page.keyboard.press("End")
            await asyncio.sleep(2)
            await session.page.keyboard.press("End")
            await asyncio.sleep(2)

            # 再用 Home 回到顶部
            await session.page.keyboard.press("Home")
            await asyncio.sleep(2)

            await asyncio.sleep(2)

            # 调试：打印页面上所有按钮的信息
            logger.info("调试: 检查页面上所有按钮...")
            all_buttons = await session.page.locator("button").all()
            logger.info(f"总共找到 {len(all_buttons)} 个按钮")

            for i, btn in enumerate(all_buttons[:30]):  # 只看前30个
                try:
                    aria_label = await btn.get_attribute("aria-label")
                    if aria_label and ("download" in aria_label.lower() or "export" in aria_label.lower() or "csv" in aria_label.lower()):
                        logger.info(f"  按钮 {i+1}: aria-label='{aria_label}'")
                except:
                    pass

            # 先检查页面上有哪些可用的下载按钮
            logger.info("扫描可用的下载按钮...")
            available_buttons = []
            all_download_buttons = await session.page.locator('button[aria-label*="Download" i][aria-label*="CSV" i]').all()
            for btn in all_download_buttons:
                try:
                    if await btn.is_visible():
                        aria_label = await btn.get_attribute("aria-label")
                        available_buttons.append(aria_label)
                        logger.info(f"  找到: {aria_label}")
                except:
                    pass

            if not available_buttons:
                logger.warning("页面上没有找到下载按钮")
                return {
                    "status": "error",
                    "message": "No download buttons found",
                    "keyword": keyword
                }

            logger.info(f"总共可用下载按钮: {len(available_buttons)}")

            # 遍历每种下载类型
            for data_type, selector, label in download_types:
                logger.info(f"查找 {label} 按钮...")

                try:
                    # 等待按钮出现（减少超时时间到 3 秒）
                    await session.page.wait_for_selector(selector, state="visible", timeout=3000)
                except:
                    logger.debug(f"{label} 按钮未找到（超时）")
                    continue

                # 查找按钮
                button = await session.page.query_selector(selector)
                if not button:
                    logger.warning(f"{label} 按钮查询返回 None，跳过...")
                    continue

                try:
                    await button.scroll_into_view_if_needed()
                    await asyncio.sleep(2)

                    # 下载文件
                    async with session.page.expect_download(timeout=30000) as download_info:
                        await button.click()

                    download = await download_info.value
                    suggested_filename = download.suggested_filename
                    download_url = download.url
                    logger.info(f"[{label}] 下载开始: {suggested_filename} {download_url}")
                    csv_file = download_dir / suggested_filename


                    base64_data = await session.page.evaluate(f"""
                        async () => {{
                            const response = await fetch("{download_url}");
                            const blob = await response.blob();
                            return new Promise((resolve) => {{
                                const reader = new FileReader();
                                reader.onloadend = () => resolve(reader.result);
                                reader.readAsDataURL(blob);
                            }});
                        }}
                    """)

                    # 解码并保存
                    import base64
                    content = base64.b64decode(base64_data.split(",")[1])
                    with open(str(csv_file), "wb") as f:
                        f.write(content)


                    # 保存文件

                    # await download.save_as(str(csv_file))
                    logger.info(f"[{label}] CSV 文件已保存: {csv_file}")

                    downloaded_files[data_type] = str(csv_file)
                    await asyncio.sleep(2)

                except Exception as e:
                    logger.error(f"[{label}] 下载失败: {e}")
                    continue

            # 如果没有下载任何文件，进行调试
            if not downloaded_files:
                logger.warning("没有下载任何文件，检查页面上可用按钮...")
                # 调试：查找所有包含 "Download" 的 aria-label 按钮
                all_buttons = await session.page.locator('button[aria-label*="Download"]').all()
                logger.info(f"找到 {len(all_buttons)} 个 aria-label 中包含 'Download' 的按钮")
                for i, btn in enumerate(all_buttons[:20]):
                    try:
                        aria_label = await btn.get_attribute("aria-label")
                        logger.info(f"  按钮 {i+1}: aria-label='{aria_label}'")
                    except:
                        pass

                return {
                    "status": "error",
                    "message": "No files downloaded",
                    "keyword": keyword
                }

            # 解析所有下载的文件
            total_entries = 0
            for data_type, csv_path in downloaded_files.items():
                try:
                    if data_type == "interest_over_time":
                        csv_data = self._parse_timeline_csv(csv_path)
                        if csv_data:
                            self.trend_data["timeline"] = csv_data
                            total_entries += len(csv_data)
                            logger.info(f"解析了 {len(csv_data)} 条时间线数据")
                    elif data_type in ("top_queries", "rising_queries"):
                        csv_data = self._parse_queries_csv(csv_path)
                        if csv_data:
                            self.trend_data[data_type] = csv_data
                            total_entries += len(csv_data)
                            logger.info(f"解析了 {len(csv_data)} 条 {data_type}")
                    elif data_type in ("related_topics", "related_queries"):
                        csv_data = self._parse_queries_csv(csv_path)
                        if csv_data:
                            self.trend_data[data_type] = csv_data
                            total_entries += len(csv_data)
                            logger.info(f"解析了 {len(csv_data)} 条 {data_type}")
                except Exception as e:
                    logger.error(f"解析 {data_type} 失败: {e}")

            # 保留下载的 CSV 文件到任务目录
            logger.info(f"下载的 CSV 文件保存到: {download_dir}")

            # 构建资源对象
            resource = self._build_trend_resource(keyword, time_range, geo)
            if resource:
                self.resources.append(resource)

            return {
                "status": "success",
                "keyword": keyword,
                "has_data": True,
                "entries": total_entries,
                "downloaded_types": list(downloaded_files.keys()),
                "total_collected": len(self.resources)
            }

        except Exception as e:
            logger.error(f"点击下载按钮失败: {e}")
            return {
                "status": "error",
                "message": str(e),
                "keyword": keyword
            }

    def _parse_timeline_csv(self, csv_path: str) -> list:
        """解析Google Trends CSV文件 - Interest Over Time格式"""
        timeline_data = []

        try:
            with open(csv_path, 'r', encoding='utf-8-sig') as f:
                lines = [line for line in csv.reader(f)]

            # Google Trends CSV 格式:
            # 第1行: 类别 (如 "Interest over time")
            # 第2行: 空行
            # 第3行: 列标题 (Week, Category: AI, ...)
            # 第4行开始: 数据

            if len(lines) < 4:
                logger.warning(f"CSV 文件太短: {len(lines)} 行")
                return []

            # 从第3行开始是数据，跳过最后空行
            data_lines = lines[2:-1] if len(lines) > 3 else []

            for row in data_lines:
                if len(row) >= 2:
                    try:
                        time_str = row[0].strip()
                        val_str = row[1].strip()

                        # 处理值（可能是 <1 或数字）
                        if val_str.startswith('<'):
                            val = 0  # 处理 "<1" 的情况
                        else:
                            val = int(val_str.replace(',', '').strip())

                        timeline_data.append({
                            "time": time_str,
                            "formattedTime": time_str,
                            "value": [val],
                            "formattedValue": [val_str]
                        })
                    except ValueError:
                        continue
                    except Exception as e:
                        logger.debug(f"解析行时出错: {e}")
                        continue

            logger.info(f"从 CSV 解析了 {len(timeline_data)} 条时间线数据")
            return timeline_data

        except Exception as e:
            logger.error(f"解析 CSV 时出错: {e}", exc_info=True)
            return []

    def _parse_queries_csv(self, csv_path: str) -> list:
        """解析Google Trends CSV文件 - Top/Rising Queries格式"""
        queries_data = []

        try:
            with open(csv_path, 'r', encoding='utf-8-sig') as f:
                lines = [line for line in csv.reader(f)]

            # Google Trends Queries CSV 格式:
            # 第1行: 类别 (如 "Top queries" 或 "Rising queries")
            # 第2行: 列标题 (通常包含查询词和百分比等)
            # 第3行开始: 数据

            if len(lines) < 3:
                logger.warning(f"CSV 文件太短: {len(lines)} 行")
                return []

            # 找到数据起始行（跳过标题行）
            data_lines = lines[1:] if len(lines) > 2 else []

            for row in data_lines:
                if not row or len(row) < 1:
                    continue

                try:
                    # 第一列通常是查询词
                    query = row[0].strip()

                    # 第二列可能是搜索量百分比（如果有）
                    value = None
                    if len(row) >= 2 and row[1]:
                        val_str = row[1].strip()
                        try:
                            # 处理百分比格式 (如 "50%") 或数字
                            if val_str.endswith('%'):
                                value = int(val_str[:-1].strip())
                            else:
                                value = int(val_str.replace(',', '').strip())
                        except ValueError:
                            value = val_str  # 保留原始字符串

                    if query:
                        queries_data.append({
                            "query": query,
                            "value": value
                        })
                except Exception as e:
                    logger.debug(f"解析行时出错: {e}")
                    continue

            logger.info(f"从 CSV 解析了 {len(queries_data)} 条查询数据")
            return queries_data

        except Exception as e:
            logger.error(f"解析查询 CSV 时出错: {e}", exc_info=True)
            return []

    def _parse_regional_csv(self, csv_path: str) -> dict:
        """解析Google Trends地区分布CSV文件"""
        regional_data = {
            "country": [],
            "city": [],
            "metro": []
        }

        try:
            with open(csv_path, 'r', encoding='utf-8-sig') as f:
                lines = [line for line in csv.reader(f)]

            if len(lines) < 3:
                logger.warning(f"地区 CSV 文件太短: {len(lines)} 行")
                return regional_data

            # 跳过标题行，解析数据
            data_lines = lines[1:] if len(lines) > 2 else []

            for row in data_lines:
                if not row or len(row) < 2:
                    continue

                try:
                    region_name = row[0].strip()
                    value_str = row[1].strip()

                    if not region_name:
                        continue

                    # 解析值（可能是数字或百分比）
                    try:
                        if value_str.endswith('%'):
                            value = int(value_str[:-1].strip())
                        else:
                            value = int(value_str.replace(',', '').strip())
                    except ValueError:
                        value = 0

                    regional_data["country"].append({
                        "region": region_name,
                        "value": value
                    })
                except Exception as e:
                    logger.debug(f"解析地区行时出错: {e}")
                    continue

            # 按值排序
            for key in regional_data:
                regional_data[key].sort(key=lambda x: x["value"], reverse=True)

            logger.info(f"解析地区数据: {len(regional_data['country'])} 个地区")
            return regional_data

        except Exception as e:
            logger.error(f"解析地区 CSV 时出错: {e}", exc_info=True)
            return regional_data

    def _build_trend_resource(self, keyword: str, time_range: str, geo: str) -> Resource:
        """构建趋势资源对象"""
        timeline = self.trend_data.get("timeline", [])
        top_queries = self.trend_data.get("top_queries", [])
        rising_queries = self.trend_data.get("rising_queries", [])

        timeline_values = []
        timeline_data_formatted = []

        for item in timeline[:100]:  # 限制100条
            try:
                time_str = item.get("formattedTime", "")
                val = item.get("value", [0])
                if isinstance(val, list) and len(val) > 0:
                    value = val[0]
                else:
                    value = int(val) if val else 0

                if value > 0:
                    timeline_values.append(value)
                    timeline_data_formatted.append({"time": time_str, "value": value})
            except:
                continue

        # 计算统计信息
        avg_value = sum(timeline_values) / len(timeline_values) if timeline_values else 0
        peak_value = max(timeline_values) if timeline_values else 0

        # 构建内容
        content = f"""# Google Trends Analysis

## Keyword: {keyword}

## Time Range: {time_range}
## Geo: {geo or 'Worldwide'}

## Trend Statistics
- Average Interest: {avg_value:.1f}
- Peak Interest: {peak_value}
- Data Points: {len(timeline_values)}

## Timeline Data (Recent 10)
{self._format_timeline(timeline_data_formatted[-10:] if len(timeline_data_formatted) > 10 else timeline_data_formatted)}

## Top Queries (Top 10)
{self._format_queries(top_queries[:10])}

## Rising Queries (Top 10)
{self._format_queries(rising_queries[:10])}
"""

        # 相关查询词不再塞 hashtags（词性内容走关系）：由 _build_related_keyword_resources 建档为 keyword

        return Resource(
            id=f"gt_{keyword}_{time_range}_{geo or 'worldwide'}",
            resource_type="keyword_trend",
            resource_url=f"https://trends.google.com/explore?q={keyword}&date={time_range}"
                         + (f"&geo={geo}" if geo else ""),
            resource_content=content,
            description=f"Google Trends for: {keyword}",
            resource_platform="Google Trends",
            resource_author_name="Google Trends",
            analytics=Analytics(
                like_count=int(peak_value),
                view_count=int(avg_value)
            ),
            conditions={"time_range": time_range, "geo": geo or "worldwide"},
        )

    def _build_input_keyword(self, word: str) -> Resource:
        """输入建档：查询词本身是 keyword 资源（id 与 suggest/search 同规则，词谱系串联）"""
        return Resource(
            id=keyword_id(word),
            resource_type="keyword",
            resource_url=f"https://trends.google.com/explore?q={urllib.parse.quote(word)}",
            resource_content=word,
            description="趋势查询词",
            resource_platform="Google Trends",
            resource_author_name="Google Trends",
        )

    def _build_related_keyword_resources(self) -> List[Resource]:
        """trends 的 top/rising 相关查询词 → keyword 资源（进输入词的 output_ids）"""
        words: Dict[str, int] = {}
        for key in ("top_queries", "rising_queries"):
            for q in self.trend_data.get(key, [])[:10]:
                if isinstance(q, dict) and q.get("query"):
                    words.setdefault(str(q["query"]).strip(), 0)
        timestamp = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        return [
            Resource(
                id=keyword_id(word),
                resource_type="keyword",
                resource_url=f"https://trends.google.com/explore?q={urllib.parse.quote(word)}",
                resource_content=word,
                description="相关查询词（trends）",
                resource_platform="Google Trends",
                resource_author_name="Google Trends",
                resource_create_time=timestamp,
            )
            for word in words if word
        ]

    def _format_timeline(self, timeline: list) -> str:
        """格式化时间线数据"""
        if not timeline:
            return "No data"
        lines = [f"- {t['time']}: {t['value']}" for t in timeline]
        return "\n".join(lines)

    def _format_queries(self, queries: list) -> str:
        """格式化查询数据"""
        if not queries:
            return "No data"
        lines = []
        for q in queries[:10]:
            if isinstance(q, dict):
                query = q.get("query", "")
                value = q.get("value", "")
                if value:
                    lines.append(f"- {query}: {value}")
                else:
                    lines.append(f"- {query}")
        return "\n".join(lines) if lines else "No data"

    def _format_related_queries(self, queries: list) -> str:
        """格式化相关查询（保留用于向后兼容）"""
        return self._format_queries(queries)

    async def _save_data(self, session, parent_resource=None) -> Dict[str, Any]:
        """保存收集的数据（即存即落库）：趋势报告 + 相关查询词（keyword）一起入库，
        全部进输入关键词的 output_ids"""
        if not self.resources:
            logger.warning(f"[_save_data] 没有资源可保存")
            return None

        try:
            children = self._build_related_keyword_resources() + self.resources
            stats = await session.save_resources(children, parent_resource=parent_resource)

            logger.info(
                f"[_save_data] 数据已保存: "
                f"added={stats['added']}, "
                f"skipped={stats['skipped']}"
            )

            return stats
        except Exception as e:
            logger.error(f"[_save_data] 保存数据时出错: {e}")
            return None
