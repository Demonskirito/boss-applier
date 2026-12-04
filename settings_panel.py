"""可视化配置面板：编辑 profile.yaml 和 .env 里的常用参数。

不碰 selectors.yaml（那是页面选择器，Boss 改版才动，放配置文件里改更安全）。
每个参数都带中文说明，用户不用翻 README 也能看懂改的是什么。
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

import yaml
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from config import ROOT

# 与主界面一致的设计系统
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
    "amber": "#D97706",
    "amber_soft": "#FFFBEB",
    "violet": "#7C3AED",
    "violet_soft": "#F5F3FF",
    "red": "#DC2626",
    "red_soft": "#FEF2F2",
}

PANEL_QSS = f"""
* {{ font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', 'Segoe UI', sans-serif; }}
QDialog, QWidget#panelRoot {{ background: {C['bg']}; }}
QLabel#dlgTitle {{ font-size: 18px; font-weight: 700; color: {C['ink']}; }}
QLabel#dlgSub   {{ font-size: 11px; color: {C['sub']}; }}

QFrame#card {{
    background: {C['card']};
    border: 1px solid {C['line']};
    border-radius: 12px;
}}
QLabel#sectionTitle {{ font-size: 14px; font-weight: 700; color: {C['ink']}; }}
QLabel#sectionHint  {{ font-size: 11px; color: {C['faint']}; }}
QLabel#fieldLabel   {{ font-size: 12px; font-weight: 600; color: {C['ink']}; }}
QLabel#fieldHint    {{ font-size: 11px; color: {C['sub']}; }}

QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar::tab {{
    background: transparent; color: {C['sub']};
    padding: 10px 22px; font-size: 13px; font-weight: 600;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {C['brand']}; border-bottom-color: {C['brand']}; }}
QTabBar::tab:hover:!selected {{ color: {C['ink']}; }}

QLineEdit, QSpinBox, QPlainTextEdit {{
    background: #FFFFFF;
    border: 1px solid {C['line']};
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 12px;
    color: {C['ink']};
}}
QLineEdit:focus, QSpinBox:focus, QPlainTextEdit:focus {{
    border-color: {C['brand']};
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; }}

QCheckBox {{ font-size: 12px; color: {C['ink']}; spacing: 8px; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border-radius: 5px;
    border: 1px solid {C['line']}; background: #FFFFFF;
}}
QCheckBox::indicator:checked {{ background: {C['brand']}; border-color: {C['brand']}; }}

QPushButton {{ border-radius: 9px; padding: 10px 20px; font-size: 13px; font-weight: 600;
              border: 1px solid {C['line']}; background: #FFFFFF; color: {C['ink']}; }}
QPushButton:hover {{ background: #F9FAFB; }}
QPushButton[role="save"] {{ background: {C['brand']}; color: #FFFFFF; border-color: {C['brand']}; font-weight: 700; }}
QPushButton[role="save"]:hover {{ background: {C['brand_dark']}; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #D1D5DB; border-radius: 5px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""


def _hint(text: str, name: str = "fieldHint") -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


def _field(label_text: str, widget: QWidget, hint_text: str) -> QVBoxLayout:
    """统一的字段结构：标题 → 控件 → 灰色说明。"""
    lay = QVBoxLayout()
    lay.setSpacing(4)
    lab = QLabel(label_text)
    lab.setObjectName("fieldLabel")
    lay.addWidget(lab)
    lay.addWidget(widget)
    lay.addWidget(_hint(hint_text))
    return lay


def _card(title: str, hint: str = "") -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(12)
    head = QHBoxLayout()
    t = QLabel(title)
    t.setObjectName("sectionTitle")
    head.addWidget(t)
    if hint:
        h = QLabel(hint)
        h.setObjectName("sectionHint")
        head.addWidget(h)
    head.addStretch(1)
    lay.addLayout(head)
    return card, lay


def _read_env(path: Path) -> dict:
    data = {}
    if not path.exists():
        return data
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"')
    return data


def _write_env(path: Path, updates: dict) -> None:
    """只替换已有键，保留注释和顺序；没有的键追加到末尾。"""
    if not path.exists():
        path.write_text("", encoding="utf-8")
    lines = path.read_text(encoding="utf-8").splitlines()
    seen = set()
    out = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in updates:
                out.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        out.append(line)
    for key, value in updates.items():
        if key not in seen:
            out.append(f"{key}={value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


class SettingsDialog(QDialog):
    """配置窗口：两个标签页，改动即时写回配置文件。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("配置参数")
        self.resize(760, 720)
        self.setStyleSheet(PANEL_QSS)
        self.profile_path = ROOT / "profile.yaml"
        self.env_path = ROOT / ".env"
        self.profile_data = yaml.safe_load(
            self.profile_path.read_text(encoding="utf-8")
        ) or {}
        self.env_data = _read_env(self.env_path)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 顶部标题
        head = QFrame()
        head.setStyleSheet(f"background: {C['card']}; border-bottom: 1px solid {C['line']};")
        head_lay = QHBoxLayout(head)
        head_lay.setContentsMargins(24, 16, 24, 12)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        t = QLabel("配置参数")
        t.setObjectName("dlgTitle")
        s = QLabel("改完点保存，下次执行任务时生效")
        s.setObjectName("dlgSub")
        titles.addWidget(t)
        titles.addWidget(s)
        head_lay.addLayout(titles)
        head_lay.addStretch(1)
        root.addWidget(head)

        # 标签页
        self.tabs = QTabWidget()
        self.tabs.addTab(self._wrap_scroll(self._build_profile_tab()), "投递配置")
        self.tabs.addTab(self._wrap_scroll(self._build_runtime_tab()), "运行参数")
        root.addWidget(self.tabs, 1)

        # 底部保存栏
        footer = QFrame()
        footer.setStyleSheet(
            f"background: {C['card']}; border-top: 1px solid {C['line']};"
        )
        foot_lay = QHBoxLayout(footer)
        foot_lay.setContentsMargins(24, 12, 24, 12)
        path_hint = _hint(f"配置文件目录：{ROOT}")
        foot_lay.addWidget(path_hint)
        foot_lay.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        save = QPushButton("保存配置")
        save.setProperty("role", "save")
        save.setStyleSheet(
            f"background: {C['brand']}; color: #FFFFFF; border: 1px solid {C['brand']}; "
            "font-weight: 700; padding: 10px 22px; border-radius: 9px; font-size: 13px;"
        )
        save.clicked.connect(self.save)
        foot_lay.addWidget(cancel)
        foot_lay.addWidget(save)
        root.addWidget(footer)

    def _wrap_scroll(self, content: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        return scroll

    # ---------- 投递配置 ----------
    def _build_profile_tab(self) -> QWidget:
        p = self.profile_data
        f = p.get("filters", {}) or {}
        root = QWidget()
        root.setObjectName("panelRoot")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(14)

        # 基本信息
        card, lay = _card("基本信息", "用于招呼语里的自我介绍")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.name = QLineEdit(str(p.get("name", "")))
        row.addLayout(_field("姓名", self.name, "招呼语里的 $myname"), 2)
        self.years = QSpinBox()
        self.years.setRange(0, 50)
        self.years.setValue(int(p.get("years_experience", 0)))
        self.years.setFixedWidth(100)
        row.addLayout(_field("工作年限", self.years, "招呼语里的 $years"), 1)
        lay.addLayout(row)
        self.summary = QLineEdit(str(p.get("summary", "")))
        lay.addLayout(_field(
            "一句话简介", self.summary,
            "招呼语里的 $summary，建议突出对口经验",
        ))
        layout.addWidget(card)

        # 搜索与技能
        card, lay = _card("搜索与技能", "决定搜什么岗位")
        self.skills = QPlainTextEdit("\n".join(p.get("skills", [])))
        self.skills.setMaximumHeight(84)
        lay.addLayout(_field("技能清单", self.skills, "每行一个，用于招呼语和 AI 提示词"))
        self.queries = QPlainTextEdit("\n".join(p.get("search_queries", [])))
        self.queries.setMaximumHeight(84)
        lay.addLayout(_field(
            "搜索关键词", self.queries,
            "每行一个，程序逐个到 Boss 搜索。想投更多岗位就在这里加词",
        ))
        self.city = QLineEdit(str(p.get("city_code", "100010000")))
        lay.addLayout(_field(
            "城市码", self.city,
            "100010000=全国；北京 101010000、上海 101020000、深圳 101280600、广州 101280100",
        ))
        layout.addWidget(card)

        # 筛选条件
        card, lay = _card("筛选条件", "决定哪些岗位会被跳过")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.salary = QSpinBox()
        self.salary.setRange(0, 200)
        self.salary.setSuffix(" K")
        self.salary.setValue(int(f.get("salary_min", 0)))
        row.addLayout(_field("最低薪资", self.salary, "低于就跳过；0=不限"), 1)
        self.inactive = QSpinBox()
        self.inactive.setRange(0, 365)
        self.inactive.setSuffix(" 天")
        self.inactive.setValue(int(f.get("skip_inactive_hr_days", 0)))
        row.addLayout(_field("HR 活跃度", self.inactive, "HR 超过 N 天没上线就跳过；0=不检查"), 1)
        lay.addLayout(row)

        self.skip_headhunter = QCheckBox("跳过猎头发布的岗位")
        self.skip_headhunter.setChecked(bool(f.get("skip_headhunter", True)))
        lay.addWidget(self.skip_headhunter)

        self.exclude = QPlainTextEdit("\n".join(f.get("exclude_keywords", [])))
        self.exclude.setMaximumHeight(76)
        lay.addLayout(_field(
            "排除关键词", self.exclude,
            "每行一个，标题或描述命中就跳过（外包、实习、兼职等）",
        ))
        self.blacklist = QPlainTextEdit("\n".join(f.get("blacklist_companies", [])))
        self.blacklist.setMaximumHeight(76)
        lay.addLayout(_field("公司黑名单", self.blacklist, "每行一个公司名，永不投递"))
        layout.addWidget(card)

        # 招呼语
        card, lay = _card("招呼语", "点「立即沟通」后补发的第二条消息")
        self.greeting = QPlainTextEdit(str(p.get("greeting_template", "")))
        self.greeting.setMaximumHeight(88)
        lay.addLayout(_field(
            "招呼语模板",
            self.greeting,
            "可用变量：$myname 姓名、$name HR、$company 公司、$title 岗位、$years 年限、$skills 技能、$summary 简介。留空=只用 Boss 默认招呼语",
        ))
        self.use_llm = QCheckBox("启用 AI 按岗位描述生成招呼语（需填运行参数里的接口）")
        self.use_llm.setChecked(bool(p.get("use_llm", False)))
        lay.addWidget(self.use_llm)
        layout.addWidget(card)

        layout.addStretch(1)
        return root

    # ---------- 运行参数 ----------
    def _build_runtime_tab(self) -> QWidget:
        e = self.env_data
        root = QWidget()
        root.setObjectName("panelRoot")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(14)

        card, lay = _card("抓取范围", "决定每个关键词搜出多少个候选岗位")

        row = QHBoxLayout()
        row.setSpacing(12)
        self.scrape_limit = QSpinBox()
        self.scrape_limit.setRange(1, 1000)
        self.scrape_limit.setSuffix(" 个")
        self.scrape_limit.setValue(int(e.get("SCRAPE_LIMIT", "240") or 240))
        row.addLayout(_field(
            "每次抓取数量", self.scrape_limit,
            "每个关键词最多抓多少个候选。默认 240，给已投去重留足余量",
        ), 1)
        self.scrape_pages = QSpinBox()
        self.scrape_pages.setRange(1, 9)
        self.scrape_pages.setSuffix(" 页")
        self.scrape_pages.setValue(int(e.get("SCRAPE_PAGES", "8") or 8))
        row.addLayout(_field(
            "翻页页数", self.scrape_pages,
            "接口每页 30 条；实测第 10 页起会触发安全校验，最多设 9 页",
        ), 1)
        lay.addLayout(row)
        layout.addWidget(card)

        card, lay = _card("投递节奏", "防封的关键，别调太激进")

        self.daily_limit = QSpinBox()
        self.daily_limit.setRange(1, 1000)
        self.daily_limit.setValue(int(e.get("DAILY_LIMIT", "50") or 50))
        lay.addLayout(_field(
            "每日上限", self.daily_limit,
            "一天最多投几个。Boss 平台硬上限约 150，投到这个量级风控概率明显上升",
        ))

        row = QHBoxLayout()
        row.setSpacing(12)
        self.delay_min = QSpinBox()
        self.delay_min.setRange(0, 600)
        self.delay_min.setSuffix(" 秒")
        self.delay_min.setValue(int(float(e.get("DELAY_MIN", "25") or 25)))
        self.delay_max = QSpinBox()
        self.delay_max.setRange(0, 600)
        self.delay_max.setSuffix(" 秒")
        self.delay_max.setValue(int(float(e.get("DELAY_MAX", "55") or 55)))
        row.addLayout(_field("最小间隔", self.delay_min, "每个岗位之间至少等多久"), 1)
        row.addLayout(_field("最大间隔", self.delay_max, "间隔上限，在两者间随机取值"), 1)
        lay.addLayout(row)

        self.rest_every = QSpinBox()
        self.rest_every.setRange(0, 100)
        self.rest_every.setValue(int(e.get("REST_EVERY", "4") or 4))
        lay.addLayout(_field(
            "休息频率", self.rest_every,
            "每投几个歇一次；0=不休息（不建议）。实测每 4 个歇 2~5 分钟最稳",
        ))

        row = QHBoxLayout()
        row.setSpacing(12)
        self.rest_min = QSpinBox()
        self.rest_min.setRange(0, 3600)
        self.rest_min.setSuffix(" 秒")
        self.rest_min.setValue(int(float(e.get("REST_MIN", "120") or 120)))
        self.rest_max = QSpinBox()
        self.rest_max.setRange(0, 3600)
        self.rest_max.setSuffix(" 秒")
        self.rest_max.setValue(int(float(e.get("REST_MAX", "300") or 300)))
        row.addLayout(_field("最短休息", self.rest_min, "阶段休息至少多久"), 1)
        row.addLayout(_field("最长休息", self.rest_max, "阶段休息最多多久"), 1)
        lay.addLayout(row)

        self.headless = QCheckBox("无头模式（不显示浏览器窗口）")
        self.headless.setChecked(str(e.get("HEADLESS", "false")).lower() == "true")
        lay.addWidget(self.headless)
        lay.addWidget(_hint("⚠️ 不建议勾选：Boss 风控容易识别无头浏览器并白屏"))
        layout.addWidget(card)

        card, lay = _card("AI 接口", "只有勾了「启用 AI」才需要填")
        self.base_url = QLineEdit(str(e.get("OPENAI_BASE_URL", "https://api.openai.com/v1")))
        lay.addLayout(_field("接口地址", self.base_url, "兼容 OpenAI 格式的 API 地址"))
        self.api_key = QLineEdit(str(e.get("OPENAI_API_KEY", "")))
        self.api_key.setEchoMode(QLineEdit.Password)
        lay.addLayout(_field("API Key", self.api_key, "密钥留空则 AI 生成不可用"))
        self.model = QLineEdit(str(e.get("OPENAI_MODEL", "gpt-4o-mini")))
        lay.addLayout(_field("模型名称", self.model, "如 gpt-4o-mini、deepseek-chat 等"))
        layout.addWidget(card)

        layout.addStretch(1)
        return root

    # ---------- 保存 ----------
    @staticmethod
    def _lines(text: str) -> list:
        return [x.strip() for x in text.splitlines() if x.strip()]

    def save(self):
        try:
            p = self.profile_data
            p["name"] = self.name.text().strip()
            p["years_experience"] = self.years.value()
            p["summary"] = self.summary.text().strip()
            p["skills"] = self._lines(self.skills.toPlainText())
            p["search_queries"] = self._lines(self.queries.toPlainText())
            p["city_code"] = self.city.text().strip()
            p["greeting_template"] = self.greeting.toPlainText().strip()
            p["use_llm"] = self.use_llm.isChecked()
            f = p.get("filters") or {}
            f["salary_min"] = self.salary.value()
            f["skip_headhunter"] = self.skip_headhunter.isChecked()
            f["skip_inactive_hr_days"] = self.inactive.value()
            f["exclude_keywords"] = self._lines(self.exclude.toPlainText())
            f["blacklist_companies"] = self._lines(self.blacklist.toPlainText())
            p["filters"] = f

            if self.delay_max.value() < self.delay_min.value():
                self.delay_max.setValue(self.delay_min.value())
            if self.rest_max.value() < self.rest_min.value():
                self.rest_max.setValue(self.rest_min.value())

            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            shutil.copy(self.profile_path, self.profile_path.with_suffix(f".yaml.bak_{timestamp}"))
            self.profile_path.write_text(
                yaml.safe_dump(p, allow_unicode=True, sort_keys=False), encoding="utf-8"
            )

            env_updates = {
                "SCRAPE_LIMIT": str(self.scrape_limit.value()),
                "SCRAPE_PAGES": str(self.scrape_pages.value()),
                "DAILY_LIMIT": str(self.daily_limit.value()),
                "DELAY_MIN": str(self.delay_min.value()),
                "DELAY_MAX": str(self.delay_max.value()),
                "REST_EVERY": str(self.rest_every.value()),
                "REST_MIN": str(self.rest_min.value()),
                "REST_MAX": str(self.rest_max.value()),
                "HEADLESS": "true" if self.headless.isChecked() else "false",
                "OPENAI_BASE_URL": self.base_url.text().strip(),
                "OPENAI_API_KEY": self.api_key.text().strip(),
                "OPENAI_MODEL": self.model.text().strip(),
            }
            _write_env(self.env_path, env_updates)

            # 同步到当前进程环境，保存后不用重启也能生效
            import os
            for key, value in env_updates.items():
                os.environ[key] = value

            self.accept()
        except Exception as e:
            QMessageBox.warning(self, "保存失败", str(e))
