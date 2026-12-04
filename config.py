"""配置加载：读取 .env、profile.yaml、selectors.yaml，集中成一份运行时配置。"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import List

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from models import Profile

# 源码运行：配置文件在脚本同目录。
# 打包成 exe 后：__file__ 指向临时解压目录，配置和数据必须放在 exe 旁边，
# 否则每次运行都是空的、登录态和配置全丢。
if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
STATE_PATH = DATA_DIR / "boss_state.json"   # 登录态（cookie）
DB_PATH = DATA_DIR / "applied.db"           # 投递记录


class RuntimeSettings(BaseSettings):
    """从 .env 读取的行为参数。"""

    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    headless: bool = False
    daily_limit: int = 50
    delay_min: float = 5.0
    delay_max: float = 12.0
    max_jobs_per_run: int = 30
    # 抓取范围：每个关键词抓多少个、翻几页。Boss 一页约 30 张卡片，
    # 想要 20+ 个就得多翻几页，只调数量不调页数是抓不到的。
    scrape_limit: int = 240
    scrape_pages: int = 8
    wechat_webhook: str = ""

    # 真人节奏：连续投若干次后停下歇一会儿（真人也需要看手机、思考、走神）
    rest_every: int = 6          # 每投几个休息一次，0 表示不休息
    rest_min: float = 45.0       # 休息时长下限（秒）
    rest_max: float = 150.0      # 休息时长上限（秒）


class Selectors(BaseModel):
    """页面选择器，全部来自 selectors.yaml。"""

    search_url: str
    logged_in_marker: str
    login_button: str
    job_card: str
    card_fields: dict
    contact_button: str
    chat_input: str
    send_button: str
    captcha_markers: List[str] = Field(default_factory=list)
    # 登录页「APP扫码登录」标签，多个候选用逗号分隔
    qr_tab: str = (
        "text=APP扫码登录, .qrcode-tab, [class*='qrcode-tab'], "
        ".login-tab-qr, [class*='scan-login']"
    )


def _ensure_template(src: Path, dst: Path, label: str) -> None:
    """首次运行时把 example 模板复制成正式配置文件。"""
    if not dst.exists():
        if not src.exists():
            raise FileNotFoundError(f"找不到 {label} 模板：{src}")
        shutil.copy(src, dst)
        print(f"[init] 已生成 {dst.name}，请先按你的情况修改后再运行。")


def load_profile(path: Path | None = None) -> Profile:
    path = path or (ROOT / "profile.yaml")
    _ensure_template(ROOT / "profile.example.yaml", path, "画像")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Profile(**raw)


def load_selectors(path: Path | None = None) -> Selectors:
    path = path or (ROOT / "selectors.yaml")
    _ensure_template(ROOT / "selectors.example.yaml", path, "选择器")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Selectors(**raw)


def load_settings() -> RuntimeSettings:
    return RuntimeSettings()


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_env_file() -> None:
    """把 .env 里的键注入 os.environ，供 Playwright 等库读取。"""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"'))
