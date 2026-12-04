"""Boss 投递工具桌面版（PyQt5）—— 现代浅色卡片风。

把命令行的五个命令做成按钮，登录态可视化，日志实时回显。
底层逻辑全部复用现有模块，这里只做界面和任务调度。

启动：
    python gui.py
"""

from __future__ import annotations

import contextlib
import html
import io
import os
import shutil
import subprocess
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont, QTextCursor
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# 保证从任意目录启动都能 import 到同目录的模块
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from auth import check_logged_in, interactive_login  # noqa: E402
from browser import PROFILE_DIR  # noqa: E402
from config import (  # noqa: E402
    load_env_file,
    load_profile,
    load_selectors,
    load_settings,
)
from main import BOSS_HOME  # noqa: E402
from scraper import search_jobs  # noqa: E402
from settings_panel import SettingsDialog  # noqa: E402
from store import stats, today_count  # noqa: E402

# 手动回话用的聊天页地址（只打开页面，不做任何自动化操作）
CHAT_URL = "https://www.zhipin.com/web/geek/chat"

# ---------------- 设计系统 ----------------
C = {
    "bg": "#F4F6FA",
    "card": "#FFFFFF",
    "ink": "#1F2937",
    "sub": "#6B7280",
    "faint": "#9CA3AF",
    "line": "#E5E7EB",
    "brand": "#2563EB",
    "brand_dark": "#1D4ED8",
    "brand_soft": "#EFF6FF",
    "green": "#16A34A",
    "green_soft": "#F0FDF4",
    "red": "#DC2626",
    "red_soft": "#FEF2F2",
    "amber": "#D97706",
    "amber_soft": "#FFFBEB",
    "violet": "#7C3AED",
    "violet_soft": "#F5F3FF",
    "teal": "#0D9488",
    "teal_soft": "#F0FDFA",
}

QSS = f"""
* {{ font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', 'Segoe UI', sans-serif; }}
QMainWindow, QWidget#central {{ background: {C['bg']}; }}

/* 顶部品牌栏 */
QFrame#header {{ background: {C['card']}; border: none; }}
QLabel#appName {{ font-size: 20px; font-weight: 700; color: {C['ink']}; }}
QLabel#appSub  {{ font-size: 12px; color: {C['sub']}; }}

/* 卡片 */
QFrame#card {{
    background: {C['card']};
    border: 1px solid {C['line']};
    border-radius: 14px;
}}
QLabel#cardTitle {{ font-size: 14px; font-weight: 700; color: {C['ink']}; }}
QLabel#cardHint  {{ font-size: 11px; color: {C['faint']}; }}

/* 登录徽章 */
QFrame#badge {{
    border-radius: 20px;
    padding: 6px 14px;
    border: 1px solid transparent;
}}
QLabel#badgeText {{ font-size: 13px; font-weight: 700; }}

/* 统计数字 */
QLabel#statNum {{ font-size: 26px; font-weight: 700; color: {C['ink']}; }}
QLabel#statLabel {{ font-size: 11px; color: {C['sub']}; }}

/* 按钮通用 */
QPushButton {{
    border: 1px solid {C['line']};
    border-radius: 10px;
    background: {C['card']};
    color: {C['ink']};
    padding: 10px 16px;
    font-size: 13px;
    font-weight: 600;
    min-height: 20px;
}}
QPushButton:hover:enabled   {{ background: #F9FAFB; border-color: #D1D5DB; }}
QPushButton:pressed:enabled {{ background: #F3F4F6; }}
QPushButton:disabled        {{ color: #B8BEC7; background: #FAFAFA; border-color: #EED; }}

/* 主按钮（蓝） */
QPushButton[role="primary"] {{
    background: {C['brand']}; color: #FFFFFF; border-color: {C['brand']};
    font-size: 14px; font-weight: 700; padding: 14px 18px;
}}
QPushButton[role="primary"]:hover:enabled {{ background: {C['brand_dark']}; border-color: {C['brand_dark']}; }}
QPushButton[role="primary"]:disabled      {{ background: #C7D2FE; border-color: #C7D2FE; color: #EEF2FF; }}

/* 次按钮（浅蓝） */
QPushButton[role="soft"] {{
    background: {C['brand_soft']}; color: {C['brand']}; border-color: #DBEAFE;
    font-size: 13px; font-weight: 600; padding: 12px 16px;
}}
QPushButton[role="soft"]:hover:enabled {{ background: #DBEAFE; }}

/* 手动回话按钮（青绿，跟自动投递区分开） */
QPushButton[role="chat"] {{
    background: {C['teal']}; color: #FFFFFF; border-color: {C['teal']};
    font-size: 14px; font-weight: 700; padding: 14px 18px;
}}
QPushButton[role="chat"]:hover:enabled {{ background: #0F766E; border-color: #0F766E; }}
QPushButton[role="chat"]:disabled      {{ background: #99F6E4; border-color: #99F6E4; color: #F0FDFA; }}

/* 危险按钮（红） */
QPushButton[role="danger"] {{
    background: {C['red']}; color: #FFFFFF; border-color: {C['red']};
    font-size: 14px; font-weight: 700; padding: 14px 18px;
}}
QPushButton[role="danger"]:hover:enabled {{ background: #B91C1C; }}
QPushButton[role="danger"]:disabled      {{ background: #FCA5A5; border-color: #FCA5A5; color: #FEF2F2; }}

/* 幽灵按钮 */
QPushButton[role="ghost"] {{
    background: transparent; border-color: transparent; color: {C['sub']};
    font-size: 12px; font-weight: 600; padding: 6px 10px;
}}
QPushButton[role="ghost"]:hover:enabled {{ background: #F3F4F6; color: {C['ink']}; }}

/* 日志区 */
QPlainTextEdit#log {{
    background: #FBFCFE;
    border: 1px solid {C['line']};
    border-radius: 10px;
    font-family: 'Consolas', 'Microsoft YaHei';
    font-size: 12px;
    padding: 8px;
    color: {C['ink']};
}}

/* 状态栏 */
QStatusBar {{ background: {C['card']}; color: {C['sub']}; font-size: 11px; border-top: 1px solid {C['line']}; }}
"""


def _btn(text: str, role: str = "", slot=None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if role:
        b.setProperty("role", role)
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(slot)
    return b


def _card(title: str, hint: str = "") -> tuple[QFrame, QVBoxLayout]:
    """创建一张白色圆角卡片，返回卡片和它的内容布局。"""
    card = QFrame()
    card.setObjectName("card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(20, 16, 20, 16)
    lay.setSpacing(12)
    if title:
        head = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("cardTitle")
        head.addWidget(t)
        if hint:
            h = QLabel(hint)
            h.setObjectName("cardHint")
            head.addWidget(h)
        head.addStretch(1)
        lay.addLayout(head)
    return card, lay


# 重定向 print 到界面日志的辅助类
class _StreamToSignal(io.TextIOBase):
    def __init__(self, signal):
        super().__init__()
        self._signal = signal
        self._buf = ""

    def write(self, s):
        if not s:
            return 0
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self._signal.emit(line)
        return len(s)

    def flush(self):
        if self._buf:
            self._signal.emit(self._buf)
            self._buf = ""


class Worker(QThread):
    """在后台线程执行耗时任务，通过信号把日志和结果送回界面。"""

    log = pyqtSignal(str)
    finished_ok = pyqtSignal(object)  # 携带任务实际返回值
    failed = pyqtSignal(str)

    def __init__(self, task_name, func, *args, **kwargs):
        super().__init__()
        self.task_name = task_name
        self.func = func
        self.args = args
        self.kwargs = kwargs
        self.stop_event = threading.Event()

    def run(self):
        try:
            stream = _StreamToSignal(self.log)
            with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                result = self.func(*self.args, **self.kwargs)
            stream.flush()
            self.finished_ok.emit(result if not self.stop_event.is_set() else None)
        except Exception as e:
            tb = traceback.format_exc()
            self.failed.emit(f"[{self.task_name}] 出错：{e}\n{tb}")

    def stop(self):
        self.stop_event.set()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Boss 投递助手")
        self.resize(940, 760)
        self.setMinimumSize(840, 640)
        self.worker = None
        self._chat_active = False   # 手动回话模式：浏览器开着，程序不操作
        self._chat_proc = None      # 我们启动的 Chrome 主进程
        self._builtin_stdout = sys.stdout
        self._builtin_stderr = sys.stderr

        load_env_file()

        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())
        root.addSpacing(14)

        body = QVBoxLayout()
        body.setContentsMargins(22, 0, 22, 14)
        body.setSpacing(14)

        body.addWidget(self._build_stats_row())
        body.addWidget(self._build_login_card())
        body.addWidget(self._build_action_card())
        body.addWidget(self._build_log_card(), 1)

        root.addLayout(body, 1)
        self.statusBar().showMessage("就绪")

        # 启动时自动检测一次登录态
        self.check_login()
        self.refresh_stats()

    # ---------- 界面构建 ----------
    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("header")
        lay = QHBoxLayout(header)
        lay.setContentsMargins(24, 16, 24, 16)
        # 品牌色小方块
        mark = QFrame()
        mark.setFixedSize(38, 38)
        mark.setStyleSheet(
            f"background: {C['brand']}; border-radius: 10px;"
        )
        mark_lay = QHBoxLayout(mark)
        mark_lay.setContentsMargins(0, 0, 0, 0)
        letter = QLabel("B")
        letter.setStyleSheet(
            "color: #FFFFFF; font-size: 20px; font-weight: 800; background: transparent;"
        )
        letter.setAlignment(Qt.AlignCenter)
        mark_lay.addWidget(letter)
        lay.addWidget(mark)
        lay.addSpacing(12)

        texts = QVBoxLayout()
        texts.setSpacing(2)
        name = QLabel("Boss 投递助手")
        name.setObjectName("appName")
        sub = QLabel("自动投递 · 模拟真人节奏 · 防风控")
        sub.setObjectName("appSub")
        texts.addWidget(name)
        texts.addWidget(sub)
        lay.addLayout(texts)
        lay.addStretch(1)

        # 右上角运行状态胶囊
        self.run_state = QLabel("● 空闲")
        self.run_state.setStyleSheet(
            f"color: {C['sub']}; background: {C['bg']}; "
            "border-radius: 14px; padding: 6px 14px; font-size: 12px; font-weight: 600;"
        )
        lay.addWidget(self.run_state)
        return header

    def _build_stats_row(self) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        self.stat_today, l1 = self._stat_card("今日已投", "0", C["brand"], C["brand_soft"])
        self.stat_total, l2 = self._stat_card("累计投递", "0", C["violet"], C["violet_soft"])
        self.stat_remain, l3 = self._stat_card("今日剩余", "—", C["green"], C["green_soft"])

        for w in (l1, l2, l3):
            lay.addWidget(w, 1)
        return row

    def _stat_card(self, label: str, value: str, color: str, soft: str) -> tuple[QLabel, QFrame]:
        card = QFrame()
        card.setObjectName("card")
        lay = QHBoxLayout(card)
        lay.setContentsMargins(18, 14, 18, 14)
        icon = QLabel("●")
        icon.setFixedSize(34, 34)
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet(
            f"color: {color}; background: {soft}; border-radius: 9px; font-size: 13px;"
        )
        lay.addWidget(icon)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        num = QLabel(value)
        num.setObjectName("statNum")
        lab = QLabel(label)
        lab.setObjectName("statLabel")
        texts.addWidget(num)
        texts.addWidget(lab)
        lay.addLayout(texts)
        lay.addStretch(1)
        return num, card

    def _build_login_card(self) -> QFrame:
        card, lay = _card("登录状态", "登录态保存在本机，扫码一次即可长期使用")
        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self.login_badge = QFrame()
        self.login_badge.setObjectName("badge")
        self.login_badge.setStyleSheet(
            f"background: {C['bg']}; border: 1px solid {C['line']};"
        )
        badge_lay = QHBoxLayout(self.login_badge)
        badge_lay.setContentsMargins(0, 0, 0, 0)
        self.login_label = QLabel("检测中…")
        self.login_label.setObjectName("badgeText")
        self.login_label.setStyleSheet(f"color: {C['sub']};")
        badge_lay.addWidget(self.login_label)
        status_row.addWidget(self.login_badge)

        self.login_detail = QLabel("")
        self.login_detail.setStyleSheet(f"color: {C['sub']}; font-size: 12px;")
        status_row.addWidget(self.login_detail)
        status_row.addStretch(1)
        lay.addLayout(status_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_refresh = _btn("🔄 刷新状态", "soft", self.check_login, "重新检测登录态")
        self.btn_login = _btn("扫码登录", "primary", self.do_login, "弹出浏览器扫码，登录态存本机")
        self.btn_logout = _btn("退出登录", "", self.do_logout, "清除本机登录态，需重新扫码")
        btn_row.addWidget(self.btn_refresh)
        btn_row.addWidget(self.btn_login)
        btn_row.addWidget(self.btn_logout)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        return card

    def _build_action_card(self) -> QFrame:
        card, lay = _card("操作", "点按钮执行，下方实时显示日志")

        row1 = QHBoxLayout()
        row1.setSpacing(12)
        self.btn_scrape = _btn(
            "🔍  抓取岗位", "soft", self.do_scrape,
            "只抓岗位不投递，先看看能抓到什么",
        )
        self.btn_run = _btn(
            "🚀  开始投递", "primary", self.do_run,
            "按配置抓取并投递，模拟真人节奏",
        )
        self.btn_stop = _btn(
            "⏹  停止投递", "danger", self.do_stop,
            "当前岗位完成后停下，已投记录不丢失",
        )
        self.btn_stop.setEnabled(False)
        for b in (self.btn_scrape, self.btn_run, self.btn_stop):
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            row1.addWidget(b)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(12)
        self.btn_chat = _btn(
            "💬  手动回话", "chat", self.do_chat,
            "只打开 Boss 聊天页给自己回消息，程序不做任何自动操作",
        )
        self.btn_stats = _btn("📊  统计", "", self.do_stats, "查看投递记录")
        self.btn_config = _btn("⚙️  配置参数", "", self.do_config, "修改画像、筛选和节奏参数")
        for b in (self.btn_chat, self.btn_stats, self.btn_config):
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            row2.addWidget(b)
        lay.addLayout(row2)
        return card

    def _build_log_card(self) -> QFrame:
        card, lay = _card("运行日志", "按颜色区分状态 · 自动滚动")
        head = QHBoxLayout()
        head.addStretch(1)
        self.btn_clear_log = _btn("清空日志", "ghost", self.clear_log)
        head.addWidget(self.btn_clear_log)
        lay.addLayout(head)

        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        lay.addWidget(self.log_view, 1)
        return card

    # ---------- 日志与状态 ----------
    def append_log(self, text):
        ts = datetime.now().strftime("%H:%M:%S")
        # 按内容分级着色
        if any(k in text for k in ("回话", "聊天页", "[chat]")):
            color = C["teal"]
        elif any(k in text for k in ("成功", "已发送", "执行完成", "已停止", "有效")):
            color = C["green"]
        elif any(k in text for k in ("出错", "错误", "失败", "Traceback", "异常")):
            color = C["red"]
        elif any(k in text for k in ("验证码", "中止", "停止", "未登录", "无效", "风控")):
            color = C["amber"]
        elif any(k in text for k in ("[run]", "[apply]", "[scrape]", "[init]")):
            color = C["brand"]
        else:
            color = C["sub"]
        safe = html.escape(text)
        self.log_view.appendHtml(
            f'<span style="color:{C["faint"]};">{ts}</span> '
            f'<span style="color:{color};">{safe}</span>'
        )
        self.log_view.moveCursor(QTextCursor.End)

    def clear_log(self):
        self.log_view.clear()
        self.append_log("日志已清空")

    def refresh_stats(self):
        """刷新顶部统计卡片。"""
        try:
            today = today_count()
            self.stat_today.setText(str(today))
            # 从配置和数据库读累计
            import sqlite3
            from config import DB_PATH
            conn = sqlite3.connect(str(DB_PATH))
            total = conn.execute("SELECT COUNT(*) FROM applied WHERE status='applied'").fetchone()[0]
            conn.close()
            self.stat_total.setText(str(total))
            settings = load_settings()
            remain = max(0, settings.daily_limit - today)
            self.stat_remain.setText(str(remain))
        except Exception:
            pass

    def _set_run_state(self, text: str, color: str, bg: str):
        self.run_state.setText(text)
        self.run_state.setStyleSheet(
            f"color: {color}; background: {bg}; border-radius: 14px; "
            "padding: 6px 14px; font-size: 12px; font-weight: 600;"
        )

    def set_buttons_enabled(self, enabled, allow_stop=False):
        # 手动回话期间：其余按钮全部禁用，只有「结束回话」能点
        for b in (
            self.btn_refresh, self.btn_login, self.btn_logout,
            self.btn_scrape, self.btn_run, self.btn_stats, self.btn_config,
            self.btn_clear_log,
        ):
            b.setEnabled(enabled and not self._chat_active)
        self.btn_chat.setEnabled(enabled or self._chat_active)
        self.btn_stop.setEnabled(
            allow_stop and bool(self.worker and not self.worker.stop_event.is_set())
        )

    def run_task(self, name, func, *args, **kwargs):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "忙", "上一个任务还在运行，请等它结束。")
            return
        worker = Worker(name, func, *args, **kwargs)
        worker.log.connect(self.append_log)
        worker.finished_ok.connect(lambda result, n=name: self.on_task_done(n, result))
        worker.failed.connect(self.on_task_failed)
        self.worker = worker
        self.set_buttons_enabled(False, allow_stop=(name == "run"))
        label = {
            "check": "检测登录态", "login": "等待扫码", "scrape": "抓取岗位中",
            "run": "正在投递", "stats": "读取统计",
        }.get(name, name)
        color = C["brand"] if name in ("run", "scrape") else C["sub"]
        bg = C["brand_soft"] if name in ("run", "scrape") else C["bg"]
        self._set_run_state(f"● {label}", color, bg)
        self.statusBar().showMessage(f"正在执行：{name}")
        worker.start()

    def on_task_done(self, name, result=None):
        stopped = bool(self.worker and self.worker.stop_event.is_set())
        self.append_log(f"[{name}] {'已停止' if stopped else '执行完成'}")
        self.set_buttons_enabled(True)
        self._set_run_state("● 空闲", C["sub"], C["bg"])
        self.statusBar().showMessage("就绪")
        self.refresh_stats()
        if name == "login":
            self.check_login()
        elif name == "check":
            self._update_login_label(bool(result))

    def _update_login_label(self, ok):
        if ok:
            self.login_label.setText("已登录")
            self.login_badge.setStyleSheet(
                f"background: {C['green_soft']}; border: 1px solid #BBF7D0;"
            )
            self.login_label.setStyleSheet(f"color: {C['green']};")
            self.login_detail.setText("登录态有效，可以开始投递")
        else:
            self.login_label.setText("未登录")
            self.login_badge.setStyleSheet(
                f"background: {C['red_soft']}; border: 1px solid #FECACA;"
            )
            self.login_label.setStyleSheet(f"color: {C['red']};")
            self.login_detail.setText("请点「扫码登录」登录后再投递")

    def on_task_failed(self, msg):
        self.append_log(msg)
        self.set_buttons_enabled(True)
        self._set_run_state("● 出错", C["red"], C["red_soft"])
        self.statusBar().showMessage("出错")
        QMessageBox.warning(self, "错误", msg.split("\n")[0])

    # ---------- 各命令 ----------
    def check_login(self):
        def task():
            selectors = load_selectors()
            return check_logged_in(selectors, headless=False)

        self.run_task("check", task)

    def do_login(self):
        def task():
            selectors = load_selectors()
            return interactive_login(selectors)

        self.run_task("login", task)

    def do_logout(self):
        """删除持久化浏览器配置，清空登录态。"""
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "忙", "请先等当前任务结束。")
            return
        reply = QMessageBox.question(
            self, "确认退出",
            "退出登录会删除本地浏览器配置（含登录 Cookie），需要重新扫码。确定吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            if PROFILE_DIR.exists():
                backup = PROFILE_DIR.with_name(
                    PROFILE_DIR.name + "_backup_" + datetime.now().strftime("%Y%m%d%H%M%S")
                )
                PROFILE_DIR.rename(backup)
                self.append_log(f"[logout] 已退出登录，原配置备份到：{backup.name}")
            else:
                self.append_log("[logout] 没有找到登录配置，已经是未登录状态")
            self._update_login_label(False)
            self.statusBar().showMessage("已退出登录")
        except Exception as e:
            self.append_log(f"[logout] 退出失败：{e}")
            QMessageBox.warning(self, "错误", f"退出登录失败：{e}")

    def do_scrape(self):
        def task():
            profile = load_profile()
            selectors = load_selectors()
            settings = load_settings()
            from browser import boss_context, first_page
            from auth import is_login_page, is_logged_in

            with boss_context(headless=settings.headless) as context:
                page = first_page(context)
                page.goto(BOSS_HOME, wait_until="domcontentloaded", timeout=40000)
                page.wait_for_timeout(2500)
                if is_login_page(page.url) or not is_logged_in(page, selectors):
                    print("[scrape] 登录态无效，请先扫码登录。")
                    return
                print(
                    f"[scrape] 每个关键词最多抓 {settings.scrape_limit} 个，"
                    f"最多翻 {settings.scrape_pages} 页。"
                )
                for q in profile.search_queries:
                    jobs = search_jobs(
                        context, selectors, profile, q,
                        settings.scrape_limit, pages=settings.scrape_pages,
                    )
                    print(f"\n[scrape] 关键词「{q}」抓到 {len(jobs)} 个符合条件的岗位：")
                    for j in jobs:
                        print(f"  - {j.company} | {j.title} | {j.salary} | {j.location}")

        self.run_task("scrape", task)

    def do_run(self):
        def task():
            profile = load_profile()
            selectors = load_selectors()
            settings = load_settings()
            from browser import boss_context, first_page
            from auth import is_login_page, is_logged_in
            from applier import run_apply_loop

            with boss_context(headless=settings.headless) as context:
                page = first_page(context)
                page.goto(BOSS_HOME, wait_until="domcontentloaded", timeout=40000)
                page.wait_for_timeout(2500)
                if is_login_page(page.url) or not is_logged_in(page, selectors):
                    print("[run] 登录态无效，请先扫码登录。")
                    return
                stop_event = self.worker.stop_event
                for q in profile.search_queries:
                    if stop_event.is_set():
                        print("[run] 已停止，不再切换关键词。")
                        break
                    # 投递流程要留足候选（很多已投过会被去重），取较大值
                    fetch_n = max(settings.scrape_limit, settings.max_jobs_per_run * 2)
                    jobs = search_jobs(
                        context, selectors, profile, q,
                        fetch_n, pages=settings.scrape_pages,
                    )
                    print(f"[run] 关键词「{q}」抓到 {len(jobs)} 个岗位，开始投递。")
                    outcomes = run_apply_loop(
                        context, jobs, profile, selectors, settings,
                        should_stop=stop_event.is_set,
                    )
                    applied = sum(1 for o in outcomes if o.status == "applied")
                    skipped = sum(1 for o in outcomes if o.status == "skipped")
                    failed = sum(1 for o in outcomes if o.status == "failed")
                    captcha = any(o.status == "captcha" for o in outcomes)
                    print(
                        f"[run] 关键词「{q}」抓到 {len(jobs)} 个："
                        f"成功 {applied}，已投过跳过 {skipped}，失败 {failed}。"
                    )
                    if captcha:
                        print("[run] 触发风控验证码，本轮提前结束。")
                        break

        self.run_task("run", task)

    def do_stop(self):
        """请求停止投递：在当前岗位完成后收尾，不会投到一半硬中断。"""
        if not (self.worker and self.worker.isRunning()):
            return
        self.worker.stop()
        self.btn_stop.setEnabled(False)
        self.append_log("[stop] 已发送停止指令，当前岗位完成后会停下来…")
        self._set_run_state("● 正在停止", C["amber"], C["amber_soft"])
        self.statusBar().showMessage("正在停止…")

    def do_stats(self):
        def task():
            print(stats())

        self.run_task("stats", task)

    @staticmethod
    def _find_chrome() -> str | None:
        """找本机 Chrome 可执行文件，跟 browser.py 的 channel="chrome" 保持一致。"""
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if not base:
                continue
            exe = Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if exe.exists():
                return str(exe)
        return None

    def do_chat(self):
        """打开 Boss 聊天页给自己回消息——只开页面，程序不做任何读写或发送。"""
        if self._chat_active:
            self.end_chat()
            return
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "忙", "请先等当前任务结束，再打开聊天页。")
            return

        chrome = self._find_chrome()
        if not chrome:
            QMessageBox.warning(self, "找不到 Chrome", "没在本机找到 Chrome，请先安装 Chrome 浏览器。")
            return
        if not PROFILE_DIR.exists():
            reply = QMessageBox.question(
                self, "还没有登录态",
                "没找到登录配置，打开的聊天页可能是未登录状态。仍要打开吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        try:
            proc = subprocess.Popen(
                [
                    chrome,
                    f"--user-data-dir={PROFILE_DIR}",
                    "--new-window",
                    CHAT_URL,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            self.append_log(f"[chat] 打开聊天页失败：{e}")
            QMessageBox.warning(self, "打开失败", str(e))
            return

        self._chat_proc = proc
        self._chat_active = True
        self.btn_chat.setText("⏹  结束回话")
        self.btn_chat.setProperty("role", "danger")
        self.btn_chat.style().unpolish(self.btn_chat)
        self.btn_chat.style().polish(self.btn_chat)
        self.set_buttons_enabled(True)
        self._set_run_state("● 手动回话中", C["teal"], C["teal_soft"])
        self.statusBar().showMessage("手动回话中 · 程序不做任何操作")
        self.append_log("[chat] 已打开 Boss 聊天页，程序不会读取或发送任何消息。")
        self.append_log("[chat] 回完消息请点「结束回话」，关闭浏览器并恢复投递按钮。")

    def end_chat(self):
        """结束手动回话：关掉我们启动的 Chrome（用户已手动关则跳过），恢复界面。"""
        proc = self._chat_proc
        if proc is not None and proc.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
            except Exception:
                pass
        self._chat_proc = None
        self._chat_active = False
        self.btn_chat.setText("💬  手动回话")
        self.btn_chat.setProperty("role", "chat")
        self.btn_chat.style().unpolish(self.btn_chat)
        self.btn_chat.style().polish(self.btn_chat)
        self.set_buttons_enabled(True)
        self._set_run_state("● 空闲", C["sub"], C["bg"])
        self.statusBar().showMessage("就绪")
        self.append_log("[chat] 回话结束，浏览器已关闭，可以继续投递了。")

    def do_config(self):
        dialog = SettingsDialog(self)
        if dialog.exec_() == dialog.Accepted:
            self.append_log("[config] 配置已保存，下次执行任务时生效。")
            self.refresh_stats()
            self.statusBar().showMessage("配置已保存")

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            reply = QMessageBox.question(
                self, "任务还在运行",
                "有任务正在执行，关闭窗口会中断它。确定退出吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                event.ignore()
                return
        sys.stdout = self._builtin_stdout
        sys.stderr = self._builtin_stderr
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
