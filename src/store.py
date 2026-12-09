# -*- coding: utf-8 -*-
"""
情绪盲盒 · 数据层（SQLite，标准库）
===================================

设计原则：
1. 最小化留存：只存"情绪标签 + 强度 + 用户自己写的内容 + AI 回复"，
   不采集姓名、学号、手机号、精确位置。
2. 可删除：用户可一键导出或删除全部数据。
3. 可匿名：以随机 token 识别会话，token 只存在于 HttpOnly Cookie。
4. 可统计：为周报提供聚合查询，不在数据库里做长期画像。

表结构版本通过 PRAGMA user_version 管理。
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Dict, List, Optional

DB_PATH = os.environ.get("EBB_DB_PATH", "")

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    nickname    TEXT DEFAULT '',
    created_at  INTEGER NOT NULL,
    last_seen   INTEGER NOT NULL,
    settings    TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS records (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    card_code   TEXT NOT NULL,
    emotion     TEXT NOT NULL,
    label       TEXT NOT NULL,
    intensity   INTEGER NOT NULL,
    content     TEXT NOT NULL,
    ai_validation TEXT DEFAULT '',
    ai_reframe  TEXT DEFAULT '',
    ai_action   TEXT DEFAULT '',
    ai_question TEXT DEFAULT '',
    provider    TEXT DEFAULT 'rule',
    degraded    INTEGER DEFAULT 0,
    risk_level  INTEGER DEFAULT 0,
    tags        TEXT DEFAULT '[]',
    source      TEXT DEFAULT 'box',
    created_at  INTEGER NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_records_user_time ON records(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    record_id   INTEGER,
    role        TEXT NOT NULL,
    content     TEXT NOT NULL,
    provider    TEXT DEFAULT '',
    created_at  INTEGER NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id, id);

CREATE TABLE IF NOT EXISTS draws (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    card_code   TEXT NOT NULL,
    day         TEXT NOT NULL,
    created_at  INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_draws_user_day ON draws(user_id, day);

CREATE TABLE IF NOT EXISTS feedback (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    score       INTEGER NOT NULL,
    comment     TEXT DEFAULT '',
    created_at  INTEGER NOT NULL
);
"""


def _now() -> int:
    return int(time.time())


def _db_path() -> str:
    if DB_PATH:
        p = DB_PATH
    else:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "ebb.db")
    p = os.path.abspath(p)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


class Store:
    def __init__(self, path: Optional[str] = None):
        self.path = path or _db_path()
        self._lock = threading.RLock()
        with self._conn() as c:
            c.executescript(SCHEMA)
            c.execute("PRAGMA user_version=1")

    @contextmanager
    def _conn(self):
        # 每次操作独立连接，配合 WAL 支持多线程
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---------------- 用户 ----------------
    def get_or_create_user(self, token: str = "") -> Dict:
        token = (token or "").strip()
        if not token or len(token) < 16 or len(token) > 64:
            token = uuid.uuid4().hex
        with self._lock, self._conn() as c:
            row = c.execute("SELECT * FROM users WHERE id=?", (token,)).fetchone()
            if row is None:
                c.execute("INSERT INTO users(id, created_at, last_seen) VALUES(?,?,?)",
                          (token, _now(), _now()))
            else:
                c.execute("UPDATE users SET last_seen=? WHERE id=?", (_now(), token))
            row = c.execute("SELECT * FROM users WHERE id=?", (token,)).fetchone()
            return dict(row)

    def update_nickname(self, user_id: str, nickname: str) -> None:
        nickname = (nickname or "").strip()[:20]
        with self._lock, self._conn() as c:
            c.execute("UPDATE users SET nickname=? WHERE id=?", (nickname, user_id))

    def user_stats(self, user_id: str) -> Dict:
        with self._conn() as c:
            total = c.execute("SELECT COUNT(*) n FROM records WHERE user_id=?", (user_id,)).fetchone()["n"]
            days = c.execute("SELECT COUNT(DISTINCT date(created_at,'unixepoch','localtime')) n "
                             "FROM records WHERE user_id=?", (user_id,)).fetchone()["n"]
            last = c.execute("SELECT MAX(created_at) t FROM records WHERE user_id=?", (user_id,)).fetchone()["t"]
            return {"total": total, "days": days, "last_at": last or 0}

    # ---------------- 抽卡 ----------------
    def today_draw(self, user_id: str) -> Optional[Dict]:
        day = datetime.now().strftime("%Y-%m-%d")
        with self._conn() as c:
            row = c.execute("SELECT * FROM draws WHERE user_id=? AND day=?", (user_id, day)).fetchone()
            return dict(row) if row else None

    def save_draw(self, user_id: str, card_code: str) -> None:
        day = datetime.now().strftime("%Y-%m-%d")
        with self._lock, self._conn() as c:
            c.execute("INSERT OR REPLACE INTO draws(user_id, card_code, day, created_at) VALUES(?,?,?,?)",
                      (user_id, card_code, day, _now()))

    # ---------------- 记录 ----------------
    def add_record(self, user_id: str, card_code: str, analysis: Dict, content: str,
                   source: str = "box", tags: Optional[List[str]] = None) -> int:
        with self._lock, self._conn() as c:
            cur = c.execute(
                """INSERT INTO records(user_id, card_code, emotion, label, intensity, content,
                                       ai_validation, ai_reframe, ai_action, ai_question,
                                       provider, degraded, risk_level, tags, source, created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (user_id, card_code, analysis.get("emotion_name", ""), analysis.get("label", ""),
                 int(analysis.get("intensity", 3)), content[:500],
                 analysis.get("validation", ""), analysis.get("reframe", ""),
                 analysis.get("action", ""), analysis.get("question", ""),
                 analysis.get("provider", "rule"), int(bool(analysis.get("degraded"))),
                 int((analysis.get("risk") or {}).get("level", 0)),
                 json.dumps(tags or [], ensure_ascii=False), source, _now()),
            )
            return int(cur.lastrowid)

    def list_records(self, user_id: str, limit: int = 30, offset: int = 0,
                     label: str = "") -> List[Dict]:
        limit = max(1, min(int(limit or 30), 100))
        offset = max(0, int(offset or 0))
        sql = "SELECT * FROM records WHERE user_id=?"
        args: List = [user_id]
        if label:
            sql += " AND label=?"
            args.append(label)
        sql += " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?"
        args += [limit, offset]
        with self._conn() as c:
            rows = c.execute(sql, args).fetchall()
            return [self._record_row(r) for r in rows]

    def get_record(self, user_id: str, record_id: int) -> Optional[Dict]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM records WHERE user_id=? AND id=?", (user_id, record_id)).fetchone()
            return self._record_row(row) if row else None

    @staticmethod
    def _record_row(r: sqlite3.Row) -> Dict:
        d = dict(r)
        try:
            d["tags"] = json.loads(d.get("tags") or "[]")
        except Exception:
            d["tags"] = []
        d["time"] = datetime.fromtimestamp(d["created_at"]).strftime("%m-%d %H:%M")
        return d

    # ---------------- 对话 ----------------
    def add_message(self, user_id: str, role: str, content: str,
                    record_id: Optional[int] = None, provider: str = "") -> None:
        with self._lock, self._conn() as c:
            c.execute("INSERT INTO messages(user_id, record_id, role, content, provider, created_at) "
                      "VALUES(?,?,?,?,?,?)",
                      (user_id, record_id, role, content[:2000], provider, _now()))

    def history(self, user_id: str, record_id: Optional[int] = None, limit: int = 12) -> List[Dict]:
        with self._conn() as c:
            if record_id:
                rows = c.execute("SELECT role, content FROM messages WHERE user_id=? AND record_id=? "
                                 "ORDER BY id DESC LIMIT ?", (user_id, record_id, limit)).fetchall()
            else:
                rows = c.execute("SELECT role, content FROM messages WHERE user_id=? "
                                 "ORDER BY id DESC LIMIT ?", (user_id, limit)).fetchall()
            return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    # ---------------- 统计 ----------------
    def weekly_stats(self, user_id: str, days: int = 7) -> Dict:
        since = _now() - days * 86400
        prev_since = since - days * 86400
        with self._conn() as c:
            rows = c.execute("SELECT label, emotion, intensity, created_at FROM records "
                             "WHERE user_id=? AND created_at>=? ORDER BY created_at",
                             (user_id, since)).fetchall()
            prev = c.execute("SELECT AVG(intensity) a, COUNT(*) n FROM records "
                             "WHERE user_id=? AND created_at>=? AND created_at<?",
                             (user_id, prev_since, since)).fetchone()
        total = len(rows)
        dist: Dict[str, int] = {}
        names: Dict[str, str] = {}
        for r in rows:
            dist[r["label"]] = dist.get(r["label"], 0) + 1
            names[r["label"]] = r["emotion"]
        avg = round(sum(r["intensity"] for r in rows) / total, 1) if total else 0
        top_label = max(dist, key=dist.get) if dist else ""
        prev_avg = round(prev["a"], 1) if prev and prev["a"] else 0
        trend = "flat"
        if total and prev_avg:
            if avg <= prev_avg - 0.4:
                trend = "up"      # 强度下降 = 好转
            elif avg >= prev_avg + 0.4:
                trend = "down"
        # 每日强度均值（用于折线图）
        today_midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        daily: List[Dict] = []
        for i in range(days - 1, -1, -1):
            d0 = today_midnight - timedelta(days=i)
            key = d0.strftime("%Y-%m-%d")
            vals = [r["intensity"] for r in rows
                    if datetime.fromtimestamp(r["created_at"]).strftime("%Y-%m-%d") == key]
            daily.append({"date": key, "avg": round(sum(vals) / len(vals), 1) if vals else 0,
                          "count": len(vals)})
        return {
            "days": days,
            "total": total,
            "avg_intensity": avg,
            "prev_avg": prev_avg,
            "trend": trend,
            "distribution": [{"label": k, "emotion": names[k], "count": v,
                              "pct": round(v * 100 / total)} for k, v in
                             sorted(dist.items(), key=lambda kv: -kv[1])],
            "top_emotion": names.get(top_label, ""),
            "daily": daily,
            "streak": self._streak(user_id),
        }

    def _streak(self, user_id: str) -> int:
        """连续记录天数（含今天或昨天）。"""
        with self._conn() as c:
            rows = c.execute("SELECT DISTINCT date(created_at,'unixepoch','localtime') d "
                             "FROM records WHERE user_id=? ORDER BY d DESC LIMIT 60", (user_id,)).fetchall()
        day_list = [r["d"] for r in rows]
        if not day_list:
            return 0
        day_list.sort(reverse=True)   # 确保从最近的一天开始
        today = datetime.now().strftime("%Y-%m-%d")
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        if day_list[0] not in (today, yesterday):
            return 0
        streak, cursor = 1, datetime.strptime(day_list[0], "%Y-%m-%d")
        for d in day_list[1:]:
            cursor -= timedelta(days=1)
            if d == cursor.strftime("%Y-%m-%d"):
                streak += 1
            else:
                break
        return streak
    # ---------------- 反馈 / 导出 / 删除 ----------------
    def add_feedback(self, user_id: str, score: int, comment: str = "") -> None:
        with self._lock, self._conn() as c:
            c.execute("INSERT INTO feedback(user_id, score, comment, created_at) VALUES(?,?,?,?)",
                      (user_id, max(1, min(5, int(score))), (comment or "")[:200], _now()))

    def export_user(self, user_id: str) -> Dict:
        with self._conn() as c:
            user = c.execute("SELECT id, nickname, created_at FROM users WHERE id=?", (user_id,)).fetchone()
            records = c.execute("SELECT * FROM records WHERE user_id=? ORDER BY created_at", (user_id,)).fetchall()
            messages = c.execute("SELECT role, content, created_at FROM messages WHERE user_id=? "
                                 "ORDER BY id", (user_id,)).fetchall()
        return {"exported_at": datetime.now().isoformat(timespec="seconds"),
                "user": dict(user) if user else {},
                "records": [self._record_row(r) for r in records],
                "messages": [dict(m) for m in messages]}

    def delete_user(self, user_id: str) -> None:
        with self._lock, self._conn() as c:
            for t in ("records", "messages", "draws", "feedback"):
                c.execute(f"DELETE FROM {t} WHERE user_id=?", (user_id,))
            c.execute("DELETE FROM users WHERE id=?", (user_id,))

    def aggregate(self) -> Dict:
        """运营侧匿名聚合，用于答辩展示（不含任何个人内容）。"""
        with self._conn() as c:
            total = c.execute("SELECT COUNT(*) n FROM records").fetchone()["n"]
            users = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
            dist = c.execute("SELECT emotion, COUNT(*) n FROM records GROUP BY emotion "
                             "ORDER BY n DESC").fetchall()
            safety = c.execute("SELECT risk_level, COUNT(*) n FROM records GROUP BY risk_level").fetchall()
        return {"records": total, "users": users,
                "distribution": [{"emotion": r["emotion"], "count": r["n"]} for r in dist],
                "risk": {str(r["risk_level"]): r["n"] for r in safety}}


_store: Optional[Store] = None


def get_store() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store
