"""投递主循环：立即沟通 → 发招呼语 → 随机延迟 → 下一个。

防封要点全部集中在这里：随机延迟、每日上限、已投去重、验证码暂停。

踩过的坑（改代码前务必看）：
1. 详情页顶部吸顶栏有个同名「立即沟通」隐藏按钮，CSS 取第一个会点到隐藏元素上，
   必须用可见性过滤。
2. 点击必须用 Playwright 原生 click（真实鼠标事件），JS 的 el.click() 触发不了
   页面的框架事件，聊天窗不会初始化。
3. 点「立即沟通」Boss 会立刻发一条账号预设的默认招呼语，沟通就算建立了。
   所以从这里开始只能算「已投递」，后面发消息失败也不能重投。
4. 聊天输入框是 contenteditable 的 div（#chat-input），只能用 type 输入。
"""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING, Callable, List, Optional

from config import RuntimeSettings, Selectors

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext
from greeter import generate_greeting
from models import ApplyOutcome, Job, Profile
from scraper import read_job_description
from store import is_applied, mark_applied, today_count

CHAT_URL = "https://www.zhipin.com/web/geek/chat"


def detect_captcha(page, selectors: Selectors) -> bool:
    """检测是否被风控拦截：页面出现验证码标志就返回 True。"""
    try:
        body = page.locator("body").inner_text(timeout=2000)
        for marker in selectors.captcha_markers:
            if marker and marker in body:
                return True
    except Exception:
        pass
    return False


def click_contact(page) -> str:
    """点可见的「立即沟通 / 继续沟通」，返回点到的文本。

    用 Playwright 原生 click：真实鼠标事件才能让页面初始化聊天窗。
    """
    for text in ("立即沟通", "继续沟通"):
        loc = page.locator(
            f"a:has-text('{text}'), button:has-text('{text}'), "
            f"span:has-text('{text}')"
        )
        try:
            total = loc.count()
        except Exception:
            continue
        for i in range(min(total, 10)):
            el = loc.nth(i)
            try:
                if not el.is_visible():
                    continue
                # 只认文本完全一致的，避免点到「感兴趣 立即沟通」这种外层容器
                if el.inner_text(timeout=1000).strip() != text:
                    continue
                el.click(timeout=6000)
                return text
            except Exception:
                continue
    return ""


def _chat_input_text(page) -> str:
    """读聊天输入框当前内容，用于判断消息是否已提交（提交后会被清空）。"""
    try:
        return page.evaluate(
            """
            () => {
              const e = document.querySelector('#chat-input');
              return e ? (e.innerText || '').trim() : '';
            }
            """
        ) or ""
    except Exception:
        return ""


def wait_send_enabled(page, selector: str, timeout_ms: int = 5000) -> bool:
    """等发送按钮从 disabled 变成可点击（输入内容后才会解禁）。"""
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        try:
            cls = page.locator(selector).first.get_attribute("class") or ""
            if "disabled" not in cls:
                return True
        except Exception:
            pass
        page.wait_for_timeout(200)
    return False


def wait_chat_input(page, timeout_ms: int = 8000) -> bool:
    """等聊天输入框出现。"""
    try:
        page.locator("#chat-input").first.wait_for(state="visible", timeout=timeout_ms)
        return True
    except Exception:
        return False


def _open_conversation(page, company: str) -> bool:
    """在聊天页里点开目标会话，返回输入框是否出现。

    公司名有时是脱敏的（"某大型计算机软件公司"），按名匹配不到，
    退而点最新一条会话——刚发起沟通的那个一定排最前。
    """
    candidates = []
    if company:
        candidates.append(page.locator("li").filter(has_text=company).first)
        if len(company) >= 4:
            candidates.append(page.locator("li").filter(has_text=company[:4]).first)
    candidates.append(page.locator("li").filter(has_text="[送达]").first)
    candidates.append(page.locator("li").filter(has_text="招聘").first)

    for item in candidates:
        try:
            if not item.count():
                continue
            item.click(timeout=6000)
            page.wait_for_timeout(2000)
            if page.locator("#chat-input").count():
                return True
        except Exception:
            continue
    return False


def open_chat_in_chat_page(page, company: str) -> bool:
    """兜底：详情页弹窗没出来时，去聊天页点开会话。"""
    try:
        page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=40000)
        page.wait_for_timeout(4000)
        return _open_conversation(page, company)
    except Exception:
        return False


def send_greeting(page, selectors: Selectors, greeting: str) -> str:
    """在已打开的聊天窗里输入并发送，返回结果说明。"""
    chat = page.locator("#chat-input").first
    chat.click()
    page.wait_for_timeout(250)
    chat.type(greeting, delay=20)
    page.wait_for_timeout(500)

    typed = _chat_input_text(page)
    print(f"        [debug] 已输入 {len(typed)} 字")

    send = page.locator(selectors.send_button).first
    if send.count() and wait_send_enabled(page, selectors.send_button):
        send.click(timeout=4000)
    else:
        chat.press("Enter")
    page.wait_for_timeout(1500)

    # 校验：消息提交后输入框会被清空。没清空说明没发出去，改用回车兜底重试一次。
    if _chat_input_text(page):
        chat.click()
        page.wait_for_timeout(200)
        chat.press("Enter")
        page.wait_for_timeout(1500)

    if _chat_input_text(page):
        return "已发起沟通，但消息未确认发出"
    return "已发送招呼语"


def apply_one(
    page,
    job: Job,
    profile: Profile,
    selectors: Selectors,
    settings: RuntimeSettings,
) -> ApplyOutcome:
    """对单个岗位执行一次投递，返回结果。"""
    # 必须先跳到岗位详情页，否则「立即沟通」按钮根本不在当前页面上。
    if not job.url:
        return ApplyOutcome(job=job, status="failed", reason="岗位缺少详情页链接，无法投递")
    try:
        page.goto(job.url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1200)
    except Exception as e:
        return ApplyOutcome(job=job, status="failed", reason=f"详情页打开失败：{str(e)[:60]}")

    # 读 JD 用于个性化招呼语（失败不影响投递）
    read_job_description(page, selectors, job)
    greeting = generate_greeting(job, profile, settings)

    clicked = click_contact(page)
    if not clicked:
        return ApplyOutcome(job=job, status="failed", reason="找不到可见的「立即沟通」按钮")

    # 点下去 Boss 会立刻发一条账号预设的默认招呼语，并发起沟通。
    # 从这里开始就算「已投递」，后面自定义消息失败也不能算失败，否则下次会重复投。
    page.wait_for_timeout(2000)

    if detect_captcha(page, selectors):
        # 触发验证码说明风控已经盯上了，继续投只会更糟，整轮必须停
        return ApplyOutcome(job=job, status="captcha", reason="遇到验证码，已停止本轮投递")

    try:
        # 模板留空 = 只用 Boss 预设的默认招呼语，不发第二条
        if not greeting:
            return ApplyOutcome(
                job=job, status="applied", reason="已发起沟通（模板为空，只发默认招呼语）"
            )

        # 正常情况：详情页会就地弹出聊天窗（老版行为，等 4 秒够用）
        ready = wait_chat_input(page, 4000)

        # 兜底：弹窗没出来（新版详情页有时只建立沟通不给窗口），去聊天页发
        if not ready:
            print("        [debug] 详情页聊天窗未出现，转去聊天页发送")
            ready = open_chat_in_chat_page(page, job.company)

        if not ready:
            return ApplyOutcome(
                job=job, status="applied", reason="已发起沟通，但找不到聊天输入框"
            )

        reason = send_greeting(page, selectors, greeting)
        return ApplyOutcome(job=job, status="applied", reason=reason)
    except Exception as e:
        return ApplyOutcome(
            job=job,
            status="applied",
            reason=f"已发起沟通，但自定义消息未发送（{str(e)[:80]}）",
        )


def _interruptable_sleep(seconds: float, should_stop: Optional[Callable[[], bool]]) -> bool:
    """分段睡眠，随时可被停止信号打断。返回 True 表示被中途叫停。"""
    if should_stop is None:
        time.sleep(seconds)
        return False
    deadline = time.time() + seconds
    while time.time() < deadline:
        if should_stop():
            return True
        time.sleep(min(0.5, max(0, deadline - time.time())))
    return should_stop()


def run_apply_loop(
    context: BrowserContext,
    jobs: List[Job],
    profile: Profile,
    selectors: Selectors,
    settings: RuntimeSettings,
    budget: int | None = None,
    should_stop: Optional[Callable[[], bool]] = None,
) -> List[ApplyOutcome]:
    """遍历岗位执行投递，内置去重、限额、随机延迟。

    budget：本次最多成功投几个（None 表示只受每日上限约束）。
    should_stop：可选回调，返回 True 时在当前岗位完成后停止（GUI 的「停止投递」按钮用）。
    """
    page = context.pages[0] if context.pages else context.new_page()
    outcomes: List[ApplyOutcome] = []
    applied_today = today_count()
    applied_now = 0

    for job in jobs:
        # 用户手动停止（在投下一个之前检查，不会投到一半硬中断）
        if should_stop and should_stop():
            print("[apply] 收到停止指令，已停止投递。")
            break

        # 本次额度
        if budget is not None and applied_now >= budget:
            print(f"[apply] 已达本次额度 {budget} 个，停止投递。")
            break

        # 每日上限
        if applied_today >= settings.daily_limit:
            print(f"[apply] 已达今日上限 {settings.daily_limit}，停止投递。")
            break

        # 已投去重：明确打出来，否则用户会以为"抓了很多却没投"
        if is_applied(job.key):
            print(f"[apply] 跳过已投过：{job.company} | {job.title}")
            outcomes.append(ApplyOutcome(job=job, status="skipped", reason="已投递过"))
            continue

        print(f"[apply] 正在投递：{job.company} | {job.title}")
        result = apply_one(page, job, profile, selectors, settings)
        outcomes.append(result)

        if result.status == "captcha":
            # 风控已触发，立刻收手，别把剩下的额度往枪口上撞
            print(f"        中止：{result.reason}")
            break

        if result.status == "applied":
            mark_applied(job.key, job.company, job.title)
            applied_today += 1
            applied_now += 1
            print(f"        成功（今日第 {applied_today} 个）：{result.reason}")
        else:
            print(f"        跳过/失败：{result.reason}")

        # 随机延迟，模拟真人节奏（期间可响应停止）
        delay = random.uniform(settings.delay_min, settings.delay_max)
        if _interruptable_sleep(delay, should_stop):
            print("[apply] 收到停止指令，已停止投递。")
            break

        # 阶段性休息：真人不会一口气连点几十个
        if settings.rest_every > 0 and applied_now and applied_now % settings.rest_every == 0:
            rest = random.uniform(settings.rest_min, settings.rest_max)
            print(f"[apply] 已投 {applied_now} 个，歇 {rest:.0f} 秒（模拟真人节奏）…")
            if _interruptable_sleep(rest, should_stop):
                print("[apply] 收到停止指令，已停止投递。")
                break

    return outcomes
