"""本机浏览器可执行文件定位：PATH → App Paths 注册表 → 常见安装位。

Web UI 的远程浏览器启动命令用裸命令名（msedge.exe ...），而 cmd/PowerShell/
Git Bash 只按 PATH 解析裸名——Edge/Chrome 默认不进 PATH（注册在 App Paths，
仅 Win+R / start 等 ShellExecute 场景生效）。这里解析出完整路径，供 UI 在
启动命令上方以注释展示（GET /api/browser-exe）。
"""
import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path
from typing import Optional, Dict, List

# App Paths 之外的常见安装位（注册表未注册的定制/便携安装兜底；{LOCALAPPDATA} 运行时展开）
_COMMON_INSTALLS: Dict[str, List[str]] = {
    "msedge": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ],
    "chrome": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"{LOCALAPPDATA}\Google\Chrome\Application\chrome.exe",
    ],
}


@lru_cache(maxsize=None)
def resolve_browser_exe(browser_type: str) -> Optional[str]:
    """定位本机浏览器可执行文件（msedge/chrome）；找不到返回 None（含非 Windows）。

    顺序：PATH（shutil.which，用户自定义过 PATH 时生效）→ App Paths 注册表
    （HKLM → HKCU，即 Win+R 的解析机制）→ 常见安装位。
    结果进程内缓存（安装位置不会运行时变化）。
    """
    if browser_type not in _COMMON_INSTALLS:
        return None
    exe = f"{browser_type}.exe"

    found = shutil.which(exe)
    if found:
        return found

    if sys.platform == "win32":
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                key_path = rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}"
                with winreg.OpenKey(root, key_path) as key:
                    value, _ = winreg.QueryValueEx(key, None)
                    if value and Path(value).is_file():
                        return str(value)
            except OSError:
                continue
        for raw in _COMMON_INSTALLS[browser_type]:
            candidate = Path(os.path.expandvars(raw))
            if candidate.is_file():
                return str(candidate)
    return None
