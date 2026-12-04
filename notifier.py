"""通知（可选）：投递完成后通过企业微信机器人推送汇总。未配置 webhook 则跳过。"""

from __future__ import annotations

import json
import urllib.request

from config import RuntimeSettings


def notify_summary(settings: RuntimeSettings, applied: int, skipped: int, failed: int) -> None:
    if not settings.wechat_webhook:
        return
    content = (
        f"Boss 投递完成\n成功 {applied} / 跳过 {skipped} / 失败 {failed}\n"
        f"时间：{__import__('datetime').datetime.now():%Y-%m-%d %H:%M}"
    )
    payload = json.dumps(
        {"msgtype": "text", "text": {"content": content}}
    ).encode("utf-8")
    req = urllib.request.Request(
        settings.wechat_webhook,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            resp.read()
        print("[notify] 已推送企业微信通知。")
    except Exception as e:
        print(f"[notify] 推送失败：{e}")
