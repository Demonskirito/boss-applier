"""浏览器上下文：统一用 patchright 启动本机真实 Chrome 的持久化配置。

为什么不用官方 playwright：
    Boss 的风控会检测 Playwright/CDP 留下的调试痕迹。一旦识别成功，
    它自己的 main.js 会直接调用 window.close() 关掉标签页 —— 表现出来
    就是浏览器打开后一个白页、地址栏空、等不到扫码框。

    patchright 是专门去掉这些痕迹的 Playwright 分支（API 完全兼容）。
    实测：官方 playwright / 真实 Chrome + CDP 都会白屏，patchright 正常。

为什么用持久化配置（user_data_dir）：
    扫码登录一次，cookie 就存在本地这个浏览器配置目录里，后面
    scrape / run 直接复用，不用再管 storage_state 文件。
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from config import DATA_DIR, ensure_data_dir

# 浏览器用户配置目录：登录态、缓存、本地存储都在这里
PROFILE_DIR: Path = DATA_DIR / "chrome-profile"

# 优先用本机真实 Chrome（指纹最正常），没有则退回 patchright 自带 Chromium
_CHANNEL = "chrome"


@contextmanager
def boss_context(headless: bool = False) -> Iterator[object]:
    """打开一个已持久化的浏览器上下文，退出时自动关闭。

    用法：
        with boss_context(headless=False) as context:
            page = context.pages[0] if context.pages else context.new_page()
    """
    from patchright.sync_api import sync_playwright

    ensure_data_dir()
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    pw = sync_playwright().start()
    context = None
    try:
        kwargs = dict(
            user_data_dir=str(PROFILE_DIR),
            headless=headless,
            no_viewport=True,          # 用窗口真实尺寸，别伪造 viewport
            args=["--start-maximized"],
        )
        try:
            context = pw.chromium.launch_persistent_context(channel=_CHANNEL, **kwargs)
        except Exception as exc:
            print(f"[browser] 本机 Chrome 启动失败，改用自带内核：{str(exc)[:100]}")
            context = pw.chromium.launch_persistent_context(**kwargs)
        yield context
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        try:
            pw.stop()
        except Exception:
            pass


def first_page(context):
    """取第一个标签页，没有就新建一个。"""
    return context.pages[0] if context.pages else context.new_page()
