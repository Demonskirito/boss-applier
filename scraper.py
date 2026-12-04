"""岗位抓取：按关键词搜索，提取岗位卡片，读 JD，并按画像条件预筛选。"""

from __future__ import annotations

import random
import time
from typing import List

from typing import TYPE_CHECKING

from config import Selectors
from models import Job, Profile

if TYPE_CHECKING:  # 仅供类型检查，运行时不导入，方便纯逻辑独立测试
    from playwright.sync_api import BrowserContext


# Boss 用自定义字体把数字换成了私用区字符：0xE031 起依次对应 0-9。
# 不还原的话，薪资会显示成 "\\ue032\\ue031-\\ue034K" 这种乱码，薪资筛选直接失效。
_FONT_BASE = 0xE031
_FONT_TOP = 0xE03A


def decode_boss_font(text: str) -> str:
    """把 Boss 字体加密的数字还原成普通数字。"""
    if not text:
        return text
    out = []
    for ch in text:
        code = ord(ch)
        if _FONT_BASE <= code <= _FONT_TOP:
            out.append(str(code - _FONT_BASE))
        else:
            out.append(ch)
    return "".join(out)


def _job_id_from_url(url: str) -> str:
    """从 /job_detail/xxxx.html 里取出岗位 ID。"""
    if "/job_detail/" not in url:
        return ""
    tail = url.split("/job_detail/", 1)[1]
    return tail.split(".html")[0]


def _text(page_or_locator, selector: str, default: str = "") -> str:
    """在给定选择器里取文本，取不到就返回默认值。

    只取第一行：Boss 部分卡片会把薪资塞进标题容器里，inner_text 会带换行，
    直接拼接会把薪资混进岗位名。
    """
    if not selector:
        return default
    try:
        el = page_or_locator.locator(selector).first
        if not el.count():
            return default
        raw = (el.inner_text(timeout=1500) or "").strip()
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        return lines[0] if lines else default
    except Exception:
        return default


def salary_min_k(salary: str) -> float | None:
    """把各种薪资写法换算成「月薪下限(K)」，用于和 profile 里的 salary_min 比较。

    支持：20-40K / 4000-5000元/月 / 440-500元/天 / 20-40万 / 面议
    返回 None 表示无法判断（比如面议），此时不做薪资过滤。
    """
    if not salary:
        return None
    text = salary.replace(" ", "")
    head = text.split("-")[0]
    digits = "".join(c for c in head if c.isdigit() or c == ".")
    if not digits:
        return None
    try:
        value = float(digits)
    except ValueError:
        return None

    if "万" in text:          # 年包，按月折算
        return value * 10000 / 12 / 1000
    if "元/天" in text or "/天" in text:   # 日薪，按月 22 天折算
        return value * 22 / 1000
    if "元/月" in text or "元" in text:    # 已经是月薪（元）
        return value / 1000
    return value              # 就是 K


# Boss 搜索页实际调用的内部接口：一次固定返回 30 条，薪资是明文（不受字体加密影响）。
# 必须在已登录的页面上下文里 fetch，才能带上 __zp_stoken__ 等风控 cookie。
JOBLIST_API = "/wapi/zpgeek/search/joblist.json"


def search_jobs_via_api(
    context: BrowserContext,
    profile: Profile,
    query: str,
    max_jobs: int,
    pages: int = 8,
) -> List[Job]:
    """走 Boss 内部接口批量抓岗位（推荐路径）。

    比逐页解析 DOM 快得多，且薪资是明文。实测 page=1..8 稳定返回 30 条/页，
    page>=10 会触发 code=37 安全校验，所以默认最多翻 8 页。
    接口不可用时返回空列表，由调用方回退到 DOM 抓取。
    """
    from urllib.parse import quote

    page = context.pages[0] if context.pages else context.new_page()
    jobs: List[Job] = []
    seen = set()

    for pn in range(1, pages + 1):
        url = (
            f"{JOBLIST_API}?scene=1&query={quote(query)}"
            f"&city={profile.city_code}&page={pn}&pageSize=30"
        )
        try:
            data = page.evaluate(
                """async (url) => {
                    const resp = await fetch(url, { credentials: 'include' });
                    const j = await resp.json();
                    return { code: j.code, list: (j.zpData && j.zpData.jobList) || [] };
                }""",
                url,
            )
        except Exception as e:
            print(f"[scrape-api] 第 {pn} 页请求失败：{str(e)[:80]}")
            break

        if data.get("code") == 37:
            # code=37 有随机性：有时是临时风控，歇几秒重试一次就能过；
            # 重试仍失败就收手，别硬撞把账号投进黑名单。
            print(f"[scrape-api] 第 {pn} 页触发安全校验(code=37)，歇 6 秒重试一次…")
            time.sleep(6)
            try:
                data = page.evaluate(
                    """async (url) => {
                        const resp = await fetch(url, { credentials: 'include' });
                        const j = await resp.json();
                        return { code: j.code, list: (j.zpData && j.zpData.jobList) || [] };
                    }""",
                    url,
                )
            except Exception:
                pass
            if data.get("code") == 37 or not data.get("list"):
                print(f"[scrape-api] 第 {pn} 页重试仍被拦截，停止翻页（已抓 {len(jobs)} 个）。")
                break
            print(f"[scrape-api] 第 {pn} 页重试成功，继续。")
        if data.get("code") != 0 or not data.get("list"):
            print(f"[scrape-api] 第 {pn} 页无数据(code={data.get('code')})，停止翻页。")
            break

        for item in data["list"]:
            job = Job(
                title=item.get("jobName", "") or "",
                company=item.get("brandName", "") or "",
                salary=item.get("salaryDesc", "") or "",
                location=item.get("cityName", "") or "",
                hr_name=item.get("bossName", "") or "",
                hr_active="在线" if item.get("bossOnline") else "",
                query=query,
                job_id=item.get("encryptJobId", "") or "",
            )
            # 必须构造详情页 URL：投递循环靠它跳转到岗位页再点「立即沟通」。
            # 少了这行会停留在搜索列表页，报"找不到可见的立即沟通按钮"。
            if job.job_id:
                job.url = f"https://www.zhipin.com/job_detail/{job.job_id}.html"
            if not passes_filters(job, profile):
                continue
            if job.key in seen:
                continue
            seen.add(job.key)
            jobs.append(job)
            if len(jobs) >= max_jobs:
                return jobs

        time.sleep(random.uniform(0.8, 1.8))  # 接口也放慢，降低风控概率

    return jobs


def search_jobs(
    context: BrowserContext,
    selectors: Selectors,
    profile: Profile,
    query: str,
    max_jobs: int,
    pages: int = 2,
    prefer_api: bool = True,
) -> List[Job]:
    """按单个关键词搜索，返回符合筛选条件的岗位列表。

    优先走内部接口（快、薪资明文），失败则回退到 DOM 抓取。
    """
    if prefer_api:
        api_jobs = search_jobs_via_api(context, profile, query, max_jobs, pages)
        if api_jobs:
            print(f"[scrape] 关键词「{query}」走接口抓到 {len(api_jobs)} 个。")
            return api_jobs
        print(f"[scrape] 关键词「{query}」接口不可用，回退到页面抓取。")

    page = context.pages[0] if context.pages else context.new_page()
    jobs: List[Job] = []
    seen = set()  # 翻页之间会有重复岗位，这里先去重

    for pn in range(1, pages + 1):
        url = selectors.search_url.format(
            query=query, city=profile.city_code, page=pn
        )
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(1500)  # 等卡片渲染

        cards = page.locator(selectors.job_card)
        count = cards.count()
        if count == 0:
            print(f"[scrape] 关键词「{query}」第 {pn} 页没有岗位，停止翻页。")
            break

        f = selectors.card_fields
        for i in range(count):
            card = cards.nth(i)
            job = Job(
                title=decode_boss_font(_text(card, f.get("title", ""), "")),
                company=decode_boss_font(_text(card, f.get("company", ""), "")),
                salary=decode_boss_font(_text(card, f.get("salary", ""), "")),
                location=decode_boss_font(_text(card, f.get("location", ""), "")),
                hr_name=decode_boss_font(_text(card, f.get("hr_name", ""), "")),
                hr_active=_text(card, f.get("hr_active", ""), ""),
                query=query,
            )
            # 岗位链接（新版列表里岗位名本身就是链接）
            try:
                link = card.locator("a[href*='/job_detail/']").first
                if link.count():
                    href = link.get_attribute("href") or ""
                    job.url = (
                        href if href.startswith("http") else f"https://www.zhipin.com{href}"
                    )
                    job.job_id = _job_id_from_url(job.url)
            except Exception:
                pass

            if not passes_filters(job, profile):
                continue

            if job.key in seen:
                continue
            seen.add(job.key)

            jobs.append(job)
            if len(jobs) >= max_jobs:
                return jobs

        time.sleep(random.uniform(1.0, 2.5))  # 翻页之间也放慢，降低风控概率

    return jobs


def passes_filters(job: Job, profile: Profile) -> bool:
    """投放前的预筛选：把明显不合适的岗位挡在额度消耗之前。"""
    f = profile.filters

    # 黑名单公司
    for bad in f.blacklist_companies:
        if bad and bad in job.company:
            return False

    # 排除关键词（标题 + 简介）
    haystack = f"{job.title} {job.description}"
    for word in f.exclude_keywords:
        if word and word in haystack:
            return False

    # 最低薪资：统一换算成月薪 K 再比较，避免 4000元/月 被当成 4000K
    if f.salary_min > 0 and job.salary:
        low = salary_min_k(job.salary)
        if low is not None and low < f.salary_min:
            return False

    # 猎头岗位：标题或公司名含"猎头"就跳过
    if f.skip_headhunter and ("猎头" in job.company or "猎头" in job.title):
        return False

    # HR 活跃度：只保留"刚刚活跃/今日活跃/在线"这类，具体文案看平台
    if f.skip_inactive_hr_days > 0 and job.hr_active:
        active = job.hr_active
        if any(k in active for k in ["分钟前", "小时前", "今日", "刚刚", "在线"]):
            return True
        # 明确是很多天没活跃的才跳过，避免误杀
        if "天前" in active or "月前" in active:
            return False

    return True


def read_job_description(page, selectors: Selectors, job: Job) -> str:
    """读岗位 JD，失败则返回空串（不影响投递主流程）。

    调用方（apply_one）通常已经跳到详情页，这里检测当前 URL 是否就是目标岗位，
    是则直接读，避免重复 goto 浪费时间、增加风控概率。
    """
    if not job.url:
        return ""
    try:
        if job.job_id and job.job_id in (page.url or ""):
            pass  # 已在详情页
        else:
            page.goto(job.url, wait_until="domcontentloaded")
            page.wait_for_timeout(800)
        # Boss 详情页 JD 常见容器
        desc = page.locator(
            ".job-detail-section, .job-description, .text, [class*='job-detail']"
        ).first
        job.description = (desc.inner_text(timeout=2000) or "").strip()
    except Exception:
        pass
    return job.description
