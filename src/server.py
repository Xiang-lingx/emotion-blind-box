# -*- coding: utf-8 -*-
"""
情绪盲盒 · HTTP 服务
====================

为什么不用 Flask？—— 本作品承诺「零第三方依赖」：
在评委老师的电脑上，只要装了 Python 3.9+，双击即可运行，不需要 pip install。
整个服务基于标准库 http.server 实现，约 400 行，功能与 Flask 等价：
  · 路由（方法 + 路径模式）
  · JSON 请求/响应
  · 静态文件 + 缓存 + 安全响应头
  · HttpOnly Cookie 会话
  · 简单令牌桶限流
  · 统一异常处理与访问日志

API 一览：
  GET  /api/health              健康检查 + AI 通道状态
  POST /api/session             建立/读取匿名会话
  GET  /api/cards               卡牌列表
  POST /api/draw                抽一张盲盒卡（每人每天一次，可指定情绪）
  POST /api/checkin             提交心情 + 获取 AI 回应
  POST /api/chat                多轮陪伴对话
  GET  /api/records             历史记录
  GET  /api/stats/weekly        周报数据
  GET  /api/card/<code>         扫码进入指定卡
  POST /api/feedback            体验反馈
  GET  /api/export              导出我的全部数据
  POST /api/delete              删除我的全部数据
  GET  /api/aggregate           匿名聚合数据（答辩展示用）
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import sys
import threading
import time
import traceback
import urllib.parse
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ai_engine
import cards as cardlib
import qrcode_mini
import safety
from store import get_store

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(ROOT, "static")
HOST = os.environ.get("EBB_HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
PORT = int(os.environ.get("PORT") or os.environ.get("EBB_PORT") or "8000")
# 印刷二维码时用的对外地址：本地演示用 127.0.0.1，部署后改成公网域名
PUBLIC_URL = os.environ.get("EBB_PUBLIC_URL", f"http://{HOST}:{PORT}").rstrip("/")
MAX_BODY = 64 * 1024
COOKIE_NAME = "ebb_sid"
APP_VERSION = "1.0.0"

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
    ".webmanifest": "application/manifest+json",
}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'; connect-src 'self'; font-src 'self' data:; "
        "media-src 'self' blob:; frame-ancestors 'self'"
    ),
}


# ---------------------------------------------------------------------------
# 限流：内存令牌桶（单机足够；多实例可换 Redis）
# ---------------------------------------------------------------------------
class RateLimiter:
    def __init__(self):
        self._hits: Dict[str, List[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: int = 60) -> bool:
        now = time.time()
        with self._lock:
            arr = [t for t in self._hits.get(key, []) if now - t < window]
            if len(arr) >= limit:
                self._hits[key] = arr
                return False
            arr.append(now)
            self._hits[key] = arr
            return True


LIMITER = RateLimiter()


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _json_default(o):
    if isinstance(o, (set, tuple)):
        return list(o)
    return str(o)


class Handler(BaseHTTPRequestHandler):
    server_version = f"EmotionBlindBox/{APP_VERSION}"
    protocol_version = "HTTP/1.1"

    # ---------------- 基础工具 ----------------
    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (datetime.now().strftime("%H:%M:%S"), fmt % args))

    def _send(self, status: int, body: bytes, content_type: str,
              extra: Optional[Dict[str, str]] = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _json(self, data, status: int = 200, extra: Optional[Dict[str, str]] = None):
        body = json.dumps(data, ensure_ascii=False, default=_json_default).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", extra)

    def _error(self, status: int, code: str, message: str):
        self._json({"ok": False, "error": {"code": code, "message": message}}, status)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ApiError(413, "payload_too_large", "内容太长了，请精简到 500 字以内")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            raise ApiError(400, "bad_json", "请求格式不正确")
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "请求格式不正确")
        return data

    # ---------------- 会话 ----------------
    def _cookies(self) -> Dict[str, str]:
        raw = self.headers.get("Cookie") or ""
        out = {}
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = urllib.parse.unquote(v.strip())
        return out

    def _user(self) -> Dict:
        sid = self._cookies().get(COOKIE_NAME, "")
        user = get_store().get_or_create_user(sid)
        return user

    def _user_with_demo(self, query: Dict[str, List[str]]) -> Dict:
        """演示/截图用：?demo=<id> 以指定会话查看数据（需显式开启）。

        默认关闭；设置环境变量 EBB_DEMO_MODE=1 后可用。生产部署请保持关闭。
        """
        demo = (query.get("demo") or [""])[0]
        if demo and os.environ.get("EBB_DEMO_MODE", "0") == "1":
            return get_store().get_or_create_user(demo)
        return self._user()

    def _set_sid_cookie(self, sid: str) -> Dict[str, str]:
        return {"Set-Cookie": f"{COOKIE_NAME}={sid}; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000"}

    def _client_key(self, user: Dict) -> str:
        return user["id"]

    # ---------------- 路由 ----------------
    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_OPTIONS(self):
        self._send(204, b"", "text/plain")

    def _dispatch(self, method: str):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)
        try:
            if path.startswith("/api/"):
                self._route_api(method, path, query)
            else:
                self._serve_static(path)
        except ApiError as e:
            self._error(e.status, e.code, e.message)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self._error(500, "internal_error", "服务开小差了，请稍后再试")

    def _route_api(self, method: str, path: str, query: Dict[str, List[str]]):
        routes: List[Tuple[str, str, Callable]] = [
            ("GET", r"^/api/health$", self.api_health),
            ("POST", r"^/api/session$", self.api_session),
            ("GET", r"^/api/cards$", self.api_cards),
            ("POST", r"^/api/draw$", self.api_draw),
            ("POST", r"^/api/checkin$", self.api_checkin),
            ("POST", r"^/api/chat$", self.api_chat),
            ("GET", r"^/api/records$", self.api_records),
            ("GET", r"^/api/stats/weekly$", self.api_stats),
            ("POST", r"^/api/nickname$", self.api_nickname),
            ("POST", r"^/api/feedback$", self.api_feedback),
            ("GET", r"^/api/export$", self.api_export),
            ("POST", r"^/api/delete$", self.api_delete),
            ("GET", r"^/api/aggregate$", self.api_aggregate),
            ("GET", r"^/api/card/([A-Za-z])$", self.api_card),
            ("GET", r"^/api/qr/([A-Za-z])\.svg$", self.api_qr),
        ]
        for m, pat, fn in routes:
            if m == method:
                match = re.match(pat, path)
                if match:
                    return fn(query, *match.groups())
        raise ApiError(404, "not_found", "接口不存在")

    # ---------------- 静态文件 ----------------
    def _serve_static(self, path: str):
        if path in ("/", ""):
            path = "/index.html"
        # 防目录穿越
        safe = os.path.normpath(os.path.join(STATIC_DIR, path.lstrip("/")))
        if not safe.startswith(STATIC_DIR):
            return self._error(403, "forbidden", "禁止访问")
        if not os.path.isfile(safe):
            # SPA 路由回退
            if "." not in os.path.basename(path):
                safe = os.path.join(STATIC_DIR, "index.html")
            else:
                return self._error(404, "not_found", "文件不存在")
        ext = os.path.splitext(safe)[1].lower()
        ctype = MIME.get(ext) or mimetypes.guess_type(safe)[0] or "application/octet-stream"
        try:
            with open(safe, "rb") as f:
                body = f.read()
        except OSError:
            return self._error(404, "not_found", "文件不存在")
        cache = "no-cache" if ext in (".html", ".js", ".css") else "public, max-age=86400"
        self._send(200, body, ctype, {"Cache-Control": cache})

    # ---------------- API 实现 ----------------
    def api_health(self, query):
        store = get_store()
        self._json({
            "ok": True,
            "app": "情绪盲盒",
            "version": APP_VERSION,
            "time": datetime.now().isoformat(timespec="seconds"),
            "ai": ai_engine.provider_status(),
            "aggregate": store.aggregate(),
        })

    def api_session(self, query):
        user = self._user_with_demo(query)
        store = get_store()
        stats = store.user_stats(user["id"])
        draw = store.today_draw(user["id"])
        self._json({"ok": True, "session": {
            "id": user["id"], "nickname": user.get("nickname") or "",
            "created_at": user["created_at"], "stats": stats,
            "today_draw": {"code": draw["card_code"]} if draw else None,
            "provider": ai_engine.provider_status()["provider"],
        }}, extra=self._set_sid_cookie(user["id"]))

    def api_cards(self, query):
        self._json({"ok": True, "cards": cardlib.all_cards_public()})

    def api_card(self, query, code: str):
        code = code.upper()
        card = cardlib.CARD_MAP.get(code)
        if not card:
            raise ApiError(404, "card_not_found", "没有这张卡")
        self._json({"ok": True, "card": cardlib.card_public(card),
                    "source": "qr"})

    def api_qr(self, query, code: str):
        code = code.upper()
        card = cardlib.CARD_MAP.get(code)
        if not card:
            raise ApiError(404, "card_not_found", "没有这张卡")
        target = f"{PUBLIC_URL}/#/reveal/{code}"
        svg = qrcode_mini.to_svg(qrcode_mini.make_matrix(target, "M"), size=320, margin=4)
        self._send(200, svg.encode("utf-8"), "image/svg+xml",
                   {"Cache-Control": "public, max-age=86400"})

    def api_draw(self, query):
        user = self._user()
        if not LIMITER.allow(f"draw:{user['id']}", 12, 60):
            raise ApiError(429, "too_many", "抽得太快啦，歇一会儿再来")
        body = self._body()
        want = str(body.get("label") or "").strip().lower()
        store = get_store()
        if want and want in cardlib.LABEL_MAP:
            card = cardlib.LABEL_MAP[want]
        else:
            card = cardlib.draw_card()
        store.save_draw(user["id"], card.code)
        self._json({"ok": True, "card": cardlib.card_public(card)})

    def api_checkin(self, query):
        user = self._user()
        if not LIMITER.allow(f"checkin:{user['id']}", 10, 60):
            raise ApiError(429, "too_many", "慢一点，给自己一点时间")
        body = self._body()
        text = str(body.get("text") or "").strip()
        card_code = str(body.get("card_code") or "").strip().upper()
        if not text:
            raise ApiError(400, "empty", "写一句此刻的感受吧，哪怕只有几个字")
        if len(text) > 500:
            raise ApiError(400, "too_long", "最多 500 字，说重点就好")

        analysis = ai_engine.analyze(text, card_code)
        risk = analysis.risk or {}
        store = get_store()
        record_id = None
        # L2/L3 不落原文，只留风险等级，避免把最脆弱的表达留在库里
        if risk.get("level", 0) >= 2:
            record_id = store.add_record(user["id"], card_code or "A",
                                         {"emotion_name": "需要支持", "label": "risk", "intensity": 5,
                                          "validation": analysis.validation, "reframe": "",
                                          "action": analysis.action, "question": "",
                                          "provider": analysis.provider,
                                          "degraded": analysis.degraded, "risk": risk},
                                         "（高风险内容已折叠，未存储原文）",
                                         source="safety", tags=["safety"])
        else:
            record_id = store.add_record(user["id"], card_code or analysis.label,
                                         analysis.to_dict(), text,
                                         source=str(body.get("source") or "box"),
                                         tags=analysis.keywords)
            store.add_message(user["id"], "user", text, record_id, provider=analysis.provider)
            if analysis.provider == "deepseek":
                store.add_message(user["id"], "assistant", analysis.validation, record_id, "deepseek")

        self._json({"ok": True, "record_id": record_id, "analysis": analysis.to_dict()})

    def api_chat(self, query):
        user = self._user()
        if not LIMITER.allow(f"chat:{user['id']}", 30, 60):
            raise ApiError(429, "too_many", "说得有点快，让我缓一缓")
        body = self._body()
        text = str(body.get("text") or "").strip()
        card_code = str(body.get("card_code") or "").strip().upper()
        try:
            record_id = int(body.get("record_id") or 0) or None
        except (TypeError, ValueError):
            record_id = None
        if not text:
            raise ApiError(400, "empty", "说点什么吧")
        if len(text) > 500:
            raise ApiError(400, "too_long", "一次最多 500 字")

        store = get_store()
        history = store.history(user["id"], record_id, limit=10)
        reply = ai_engine.chat(text, history, card_code)
        store.add_message(user["id"], "user", text, record_id, provider=reply.provider)
        store.add_message(user["id"], "assistant", reply.reply, record_id, reply.provider)
        self._json({"ok": True, "reply": {
            "text": reply.reply, "question": reply.question, "tone": reply.tone,
            "provider": reply.provider, "degraded": reply.degraded,
            "latency_ms": reply.latency_ms, "risk": reply.risk,
        }})

    def api_records(self, query):
        user = self._user_with_demo(query)
        limit = int((query.get("limit") or ["30"])[0])
        offset = int((query.get("offset") or ["0"])[0])
        label = (query.get("label") or [""])[0]
        rows = get_store().list_records(user["id"], limit, offset, label)
        self._json({"ok": True, "records": rows, "count": len(rows)})

    def api_stats(self, query):
        user = self._user_with_demo(query)
        days = int((query.get("days") or ["7"])[0])
        days = 7 if days not in (7, 30) else days
        stats = get_store().weekly_stats(user["id"], days)
        report = ai_engine.report_summary(stats)
        self._json({"ok": True, "stats": stats, "report": report})

    def api_nickname(self, query):
        user = self._user()
        body = self._body()
        nick = str(body.get("nickname") or "").strip()[:20]
        get_store().update_nickname(user["id"], nick)
        self._json({"ok": True, "nickname": nick})

    def api_feedback(self, query):
        user = self._user()
        body = self._body()
        try:
            score = int(body.get("score") or 0)
        except (TypeError, ValueError):
            raise ApiError(400, "bad_score", "评分需为 1-5")
        if not 1 <= score <= 5:
            raise ApiError(400, "bad_score", "评分需为 1-5")
        get_store().add_feedback(user["id"], score, str(body.get("comment") or ""))
        self._json({"ok": True})

    def api_export(self, query):
        user = self._user()
        data = get_store().export_user(user["id"])
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self._send(200, body, "application/json; charset=utf-8",
                   {"Content-Disposition": 'attachment; filename="emotion-blind-box-export.json"'})

    def api_delete(self, query):
        user = self._user()
        get_store().delete_user(user["id"])
        self._json({"ok": True, "message": "已删除"},
                   extra={"Set-Cookie": f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"})

    def api_aggregate(self, query):
        self._json({"ok": True, "data": get_store().aggregate(),
                    "ai": ai_engine.provider_status(),
                    "hotlines": safety.RESOURCES})


def run(host: str = HOST, port: int = PORT):
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    status = ai_engine.provider_status()
    print("=" * 58)
    print("  情绪盲盒 · Emotion Blind Box  v" + APP_VERSION)
    print("  " + "—" * 52)
    print(f"  访问地址 : http://{host}:{port}")
    print(f"  AI 通道 : {status['provider']}  ({status['model']})")
    print(f"  说明     : {status['note']}")
    print("  " + "—" * 52)
    print("  按 Ctrl+C 停止服务")
    print("=" * 58)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    run()
