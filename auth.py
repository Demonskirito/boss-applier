"""登录：在你的真实 Chrome 里扫码一次，登录态存进本地浏览器配置。

登录成功后 cookie 会留在 data/chrome-profile 目录里，后面的
scrape / run 直接复用，不需要单独存 state 文件。
"""

from __future__ import annotations

import time

from browser import boss_context, first_page
from config import Selectors

LOGIN_URL = "https://www.zhipin.com/web/user/?ka=header-login"
HOME_URL = "https://www.zhipin.com/"

# 出现这些 URL 片段说明还停在登录页
_LOGIN_URL_HINTS = ("/web/user", "passport", "verify")


def is_login_page(url: str) -> bool:
    return any(h in url for h in _LOGIN_URL_HINTS)


# 登录成功后 Boss 才会种下的鉴权 cookie（存在即代表已登录，最可靠）
AUTH_COOKIES = ("zp_at", "geek_zp_token")


def _zhipin_cookies(page):
    try:
        return page.context.cookies("https://www.zhipin.com")
    except Exception:
        return []


def cookie_names(page) -> set:
    return {c.get("name", "") for c in _zhipin_cookies(page)}


def has_auth_cookie(page) -> bool:
    names = cookie_names(page)
    return any(n in names for n in AUTH_COOKIES)


def is_logged_in(page, selectors: Selectors) -> bool:
    """判断是否已登录。

    第一优先：鉴权 cookie 出现（登录成功的硬证据，与页面结构无关）。
    其次：用户区标志元素出现。
    最后兜底：已离开登录页，且页面上找不到登录表单/登录按钮。
    """
    if has_auth_cookie(page):
        return True

    try:
        if is_login_page(page.url):
            return False
    except Exception:
        return False

    try:
        if page.locator(selectors.logged_in_marker).first.count() > 0:
            return True
    except Exception:
        pass

    try:
        login_form = "input#phone, .login-form, .sign-form, " + selectors.login_button
        if page.locator(login_form).count() == 0:
            return True
    except Exception:
        pass

    return False


def open_login_page(page, selectors: Selectors) -> None:
    """打开登录页，并尽量切到「APP 扫码登录」标签。"""
    page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=40000)
    page.wait_for_timeout(1500)
    # 默认停在手机验证码登录，切到扫码更省事
    for sel in [s.strip() for s in selectors.qr_tab.split(",") if s.strip()]:
        try:
            tab = page.locator(sel).first
            if tab.count():
                tab.click(timeout=2500)
                page.wait_for_timeout(800)
                return
        except Exception:
            continue


def interactive_login(selectors: Selectors, timeout_seconds: int = 300) -> bool:
    """打开浏览器等用户扫码，登录成功后直接把登录态留在本地配置里。"""
    print("[auth] 正在启动浏览器……（首次启动稍慢）")
    with boss_context(headless=False) as context:
        page = first_page(context)
        try:
            open_login_page(page, selectors)
        except Exception as exc:
            print(f"[auth] 打开登录页失败：{str(exc)[:160]}")
            return False

        print("")
        print("=" * 56)
        print("  请在打开的浏览器里扫码登录")
        print("  · 页面左上角「APP扫码登录」→ 用 Boss 直聘 App 扫码")
        print("  · 或直接用手机号 + 验证码登录")
        print("  · 登录成功后本脚本会自动识别并结束")
        print("=" * 56)
        print("")

        deadline = time.time() + timeout_seconds
        last_report = 0.0
        while time.time() < deadline:
            if is_logged_in(page, selectors):
                print("[auth] 登录成功，登录态已保存在本地浏览器配置中。")
                print("[auth] 接下来可以运行：python main.py scrape")
                return True
            # 每 10 秒报一次状态，别让人对着黑窗口猜
            if time.time() - last_report > 10:
                try:
                    url = page.url
                except Exception:
                    url = "<页面已关闭>"
                names = cookie_names(page)
                print(
                    "[auth] 等待扫码… 当前页面：%s | boss cookie %d 个%s"
                    % (url[:58], len(names), "（已含鉴权）" if has_auth_cookie(page) else "")
                )
                last_report = time.time()
            time.sleep(2)

        names = sorted(cookie_names(page))
        print("[auth] 等待超时（%d 秒）。" % timeout_seconds)
        print("[auth] 诊断信息：当前页面 %s" % (page.url if not page.is_closed() else "<已关闭>"))
        print("[auth] 诊断信息：boss cookie = %s" % (", ".join(names)[:200] or "无"))
        print("[auth] 如果确认已经登录成功，把上面的 cookie 名发我，我按真实名字改判定逻辑。")
        return False


def check_logged_in(selectors: Selectors, headless: bool = True) -> bool:
    """复用已保存的登录态，验证是否仍然有效。"""
    with boss_context(headless=headless) as context:
        page = first_page(context)
        try:
            page.goto(HOME_URL, wait_until="domcontentloaded", timeout=40000)
            page.wait_for_timeout(2500)
        except Exception as exc:
            print(f"[auth] 打开首页失败：{str(exc)[:140]}")
            return False
        return is_logged_in(page, selectors)
