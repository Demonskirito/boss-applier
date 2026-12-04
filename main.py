"""CLI 入口：boss 投递工具的命令行。

用法：
  python main.py login          # 扫码登录（只需一次）
  python main.py check          # 检查登录态是否有效
  python main.py scrape         # 只抓取岗位看看，不投递
  python main.py run            # 完整流程：抓取 → 投递
  python main.py stats          # 查看投递统计
"""

from __future__ import annotations

import argparse

from applier import run_apply_loop
from auth import check_logged_in, interactive_login, is_logged_in, is_login_page
from browser import boss_context, first_page
from config import (
    load_env_file,
    load_profile,
    load_selectors,
    load_settings,
)
from notifier import notify_summary
from scraper import search_jobs
from store import stats

BOSS_HOME = "https://www.zhipin.com/"


def cmd_login(args) -> None:
    selectors = load_selectors()
    ok = interactive_login(selectors)
    if not ok:
        raise SystemExit(1)


def cmd_check(args) -> None:
    selectors = load_selectors()
    # 用有头模式检查：patchright 在无头下更容易被风控识别
    if check_logged_in(selectors, headless=False):
        print("[check] 登录态有效，可以投递。")
    else:
        print("[check] 登录态无效，请重新运行：python main.py login")


def cmd_scrape(args) -> None:
    profile = load_profile()
    selectors = load_selectors()
    settings = load_settings()
    queries = args.query or profile.search_queries

    with boss_context(headless=settings.headless) as context:
        page = first_page(context)
        page.goto(BOSS_HOME, wait_until="domcontentloaded", timeout=40000)
        page.wait_for_timeout(2500)
        if is_login_page(page.url) or not is_logged_in(page, selectors):
            print("[scrape] 登录态无效，请先运行：python main.py login")
            return
        # 命令行参数优先，没传就用配置里的抓取数量/页数
        limit = args.limit if args.limit > 0 else settings.scrape_limit
        pages = args.pages if args.pages > 0 else settings.scrape_pages
        print(f"[scrape] 每个关键词最多抓 {limit} 个，最多翻 {pages} 页。")
        for q in queries:
            jobs = search_jobs(context, selectors, profile, q, limit, pages=pages)
            print(f"\n[scrape] 关键词「{q}」抓到 {len(jobs)} 个符合条件的岗位：")
            for j in jobs:
                print(f"  - {j.company} | {j.title} | {j.salary} | {j.location}")


def cmd_run(args) -> None:
    profile = load_profile()
    selectors = load_selectors()
    settings = load_settings()
    queries = args.query or profile.search_queries

    # --limit 优先：本次最多成功投几个
    budget = args.limit if args.limit and args.limit > 0 else None

    all_outcomes = []
    remaining = budget
    with boss_context(headless=settings.headless) as context:
        page = first_page(context)
        page.goto(BOSS_HOME, wait_until="domcontentloaded", timeout=40000)
        page.wait_for_timeout(2500)
        if is_login_page(page.url) or not is_logged_in(page, selectors):
            print("[run] 登录态无效，请先运行：python main.py login")
            return

        for idx, q in enumerate(queries):
            if remaining is not None and remaining <= 0:
                break
            # 额度按剩余关键词平分，避免第一个词就把额度吃光
            left_queries = len(queries) - idx
            q_budget = (
                None if remaining is None else max(1, -(-remaining // left_queries))
            )
            # 抓取数留足候选，避免首个岗位已投过就白跑
            # 配置里的 scrape_limit 作为下限，保证用户设的数量真正生效
            fetch_n = max(settings.scrape_limit, (q_budget or settings.max_jobs_per_run) * 2)
            jobs = search_jobs(
                context, selectors, profile, q, fetch_n, pages=settings.scrape_pages
            )
            print(f"[run] 关键词「{q}」抓到 {len(jobs)} 个岗位，开始投递。")
            outcomes = run_apply_loop(
                context, jobs, profile, selectors, settings, budget=q_budget
            )
            all_outcomes.extend(outcomes)
            if any(o.status == "captcha" for o in outcomes):
                print("[run] 触发风控验证码，本轮提前结束。建议隔几小时再跑。")
                break
            if remaining is not None:
                remaining -= sum(1 for o in outcomes if o.status == "applied")

    applied = sum(1 for o in all_outcomes if o.status == "applied")
    skipped = sum(1 for o in all_outcomes if o.status == "skipped")
    failed = sum(1 for o in all_outcomes if o.status == "failed")
    captcha = sum(1 for o in all_outcomes if o.status == "captcha")
    tail = f"，触发风控 {captcha}" if captcha else ""
    print(
        f"\n[done] 本次共处理 {len(all_outcomes)} 个候选："
        f"成功 {applied}，已投过跳过 {skipped}，失败 {failed}{tail}。"
    )
    notify_summary(settings, applied, skipped, failed)


def cmd_stats(args) -> None:
    print(stats())


def main() -> None:
    parser = argparse.ArgumentParser(description="Boss 直聘自动投递工具（个人自用）")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("login", help="扫码登录（只需一次）").set_defaults(func=cmd_login)

    p_check = sub.add_parser("check", help="检查登录态是否有效")
    p_check.set_defaults(func=cmd_check)

    p_scrape = sub.add_parser("scrape", help="只抓取岗位，不投递")
    p_scrape.add_argument("--query", action="append", help="搜索关键词，可多次指定")
    p_scrape.add_argument("--limit", type=int, default=0, help="每个关键词最多抓几个，0=用配置里的 SCRAPE_LIMIT")
    p_scrape.add_argument("--pages", type=int, default=0, help="最多翻几页，0=用配置里的 SCRAPE_PAGES")
    p_scrape.set_defaults(func=cmd_scrape)

    p_run = sub.add_parser("run", help="抓取并投递")
    p_run.add_argument("--query", action="append", help="搜索关键词，可多次指定")
    p_run.add_argument("--limit", type=int, default=0, help="本次最多成功投几个，默认按 .env")
    p_run.set_defaults(func=cmd_run)

    sub.add_parser("stats", help="查看投递统计").set_defaults(func=cmd_stats)

    args = parser.parse_args()
    load_env_file()
    args.func(args)


if __name__ == "__main__":
    main()
