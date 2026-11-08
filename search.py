# -*- coding: utf-8 -*-
"""v1.1 聊天记录检索：分页遍历 + Python 子串匹配。

不修改 db.py，不引入 FTS5，不影响 v1.0 导出。
"""
from __future__ import annotations
import datetime as _dt
import html as _html
import os
import time
from typing import Optional


def _ts_to_date(ts) -> str:
    try:
        ts = int(ts)
        if ts > 10**12:
            ts //= 1000
        return _dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    except Exception:
        return ""


def search_in_chat(db, user, keyword: str, chat_name: str = "",
                   start: Optional[str] = None, end: Optional[str] = None,
                   msg_type: Optional[str] = None,
                   page_size: int = 1000,
                   max_scan: int = 500000) -> dict:
    """在单个会话中搜索关键词。

    Returns:
        {"results": [...], "scanned": N, "matched": M, "elapsed": seconds}
    """
    kw = (keyword or "").strip().lower()
    if not kw:
        return {"results": [], "scanned": 0, "matched": 0, "elapsed": 0,
                "error": "empty keyword"}

    results = []
    scanned = 0
    offset = 0
    t0 = time.time()

    while scanned < max_scan:
        try:
            page = db.get_messages(user, limit=page_size, offset=offset)
        except Exception:
            break
        if not page:
            break
        for m in page:
            scanned += 1
            # 时间过滤
            d = _ts_to_date(m.get("create_time"))
            if start and d < start:
                continue
            if end and d > end:
                continue
            # 类型过滤
            if msg_type and m.get("type") != msg_type:
                continue
            # 关键词匹配（不区分大小写，纯子串）
            content = m.get("content")
            if not isinstance(content, str):
                continue
            if kw in content.lower():
                results.append({
                    "chat": chat_name or user,
                    "username": user,
                    "sender": m.get("sender_username") or "?",
                    "time": m.get("create_time"),
                    "content": content,
                    "type": m.get("type") or "",
                    "local_id": m.get("local_id"),
                    "shard": m.get("shard") or "",
                })
        offset += len(page)
        if len(page) < page_size:
            break

    return {
        "results": results,
        "scanned": scanned,
        "matched": len(results),
        "elapsed": round(time.time() - t0, 2),
    }


def search_all_chats(db, keyword: str,
                     chats: Optional[list] = None,
                     start: Optional[str] = None,
                     end: Optional[str] = None,
                     msg_type: Optional[str] = None) -> dict:
    """跨会话搜索。chats 为 list_message_chats() 返回的列表。"""
    if chats is None:
        chats = db.list_message_chats()
    all_results = []
    total_scanned = 0
    t0 = time.time()
    for c in chats:
        r = search_in_chat(db, c["username"], keyword,
                           chat_name=c.get("name", c["username"]),
                           start=start, end=end, msg_type=msg_type)
        all_results.extend(r["results"])
        total_scanned += r["scanned"]
    # 按时间倒序
    all_results.sort(key=lambda x: x.get("time", 0), reverse=True)
    return {
        "results": all_results,
        "scanned": total_scanned,
        "matched": len(all_results),
        "elapsed": round(time.time() - t0, 2),
    }


def get_context(db, user, local_id, shard, before: int = 5, after: int = 5) -> list:
    """获取目标消息前后上下文。

    用 get_messages 分页找到目标位置，然后取前后 N 条。
    """
    # 先找到目标消息在分页中的位置
    offset = 0
    target_idx = -1
    all_msgs = []
    while True:
        page = db.get_messages(user, limit=500, offset=offset)
        if not page:
            break
        for i, m in enumerate(page):
            all_msgs.append(m)
            if m.get("local_id") == local_id and (not shard or m.get("shard") == shard):
                target_idx = len(all_msgs) - 1
                break
        if target_idx >= 0:
            break
        offset += len(page)
        if len(page) < 500:
            break
        if offset > 50000:
            break

    if target_idx < 0:
        return []
    lo = max(0, target_idx - before)
    hi = min(len(all_msgs), target_idx + after + 1)
    return all_msgs[lo:hi]


def render_search_html(result: dict, keyword: str, out_path: str):
    """生成搜索结果 HTML。"""
    esc = _html.escape
    kw_lower = keyword.lower()

    rows = []
    for r in result["results"]:
        content = r.get("content", "")
        # 高亮关键词
        content_escaped = esc(content)
        if kw_lower and kw_lower in content.lower():
            # 简单高亮：不做正则，直接字符串替换（大小写不敏感）
            idx = 0
            highlighted = ""
            content_lower = content.lower()
            while True:
                pos = content_lower.find(kw_lower, idx)
                if pos < 0:
                    highlighted += esc(content[idx:])
                    break
                highlighted += esc(content[idx:pos])
                highlighted += '<mark>%s</mark>' % esc(content[pos:pos+len(keyword)])
                idx = pos + len(keyword)
            content_escaped = highlighted

        rows.append(
            '<div class="item">'
            '<div class="meta">%s · %s · %s · %s</div>'
            '<div class="body">%s</div>'
            '</div>' % (
                esc(r["chat"]), esc(r.get("sender", "?")),
                _dt.datetime.fromtimestamp(int(r["time"])).strftime("%Y-%m-%d %H:%M") if r.get("time") else "",
                esc(r.get("type", "")),
                content_escaped,
            ))

    page = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>搜索: %s</title>
<style>
body{font-family:"Microsoft YaHei",sans-serif;max-width:860px;margin:0 auto;padding:20px;background:#f5f5f5}
h1{font-size:20px}
.item{background:#fff;border-radius:8px;padding:12px 16px;margin:8px 0;box-shadow:0 1px 2px rgba(0,0,0,.05)}
.meta{font-size:12px;color:#999;margin-bottom:6px}
.body{font-size:15px;line-height:1.5;word-break:break-word;white-space:pre-wrap}
mark{background:#fff3a0;padding:0 2px}
.stats{color:#666;font-size:13px;margin:12px 0}
</style></head><body>
<h1>搜索结果: %s</h1>
<div class="stats">命中 %d 条 · 扫描 %d 条 · 耗时 %.1f 秒</div>
%s
</body></html>""" % (
        esc(keyword), esc(keyword),
        result["matched"], result["scanned"], result["elapsed"],
        "\n".join(rows))

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(page)
    return out_path
