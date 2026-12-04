"""投递记录：SQLite 去重 + 每日限额统计。"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from config import DB_PATH, ensure_data_dir


def _connect(path: Path = DB_PATH) -> sqlite3.Connection:
    ensure_data_dir()
    conn = sqlite3.connect(str(path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS applied (
            job_key TEXT PRIMARY KEY,
            company  TEXT,
            title    TEXT,
            status   TEXT,
            applied_at DATE
        )
        """
    )
    conn.commit()
    return conn


def is_applied(job_key: str, path: Path = DB_PATH) -> bool:
    conn = _connect(path)
    try:
        row = conn.execute(
            "SELECT 1 FROM applied WHERE job_key=? AND status='applied'", (job_key,)
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def mark_applied(job_key: str, company: str, title: str, path: Path = DB_PATH) -> None:
    conn = _connect(path)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO applied(job_key, company, title, status, applied_at) "
            "VALUES (?,?,?,'applied',?)",
            (job_key, company, title, date.today().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def today_count(path: Path = DB_PATH) -> int:
    conn = _connect(path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM applied WHERE status='applied' AND applied_at=?",
            (date.today().isoformat(),),
        ).fetchone()
        return row[0] if row else 0
    finally:
        conn.close()


def stats(path: Path = DB_PATH) -> str:
    conn = _connect(path)
    try:
        total = conn.execute("SELECT COUNT(*) FROM applied").fetchone()[0]
        today = today_count(path)
        lines = [f"累计投递 {total} 次，今日 {today} 次。", "最近 10 条："]
        for row in conn.execute(
            "SELECT company, title, applied_at FROM applied ORDER BY applied_at DESC LIMIT 10"
        ):
            lines.append(f"  - {row[0]} | {row[1]} | {row[2]}")
        return "\n".join(lines)
    finally:
        conn.close()
