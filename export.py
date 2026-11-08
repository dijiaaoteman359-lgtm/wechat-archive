# -*- coding: utf-8 -*-
"""
微信聊天记录导出助手 v1.0
=========================
只导出你自己的微信 4.x 聊天记录（本机数据），无条数限制。

原理：
  1. 从微信进程内存提取主密钥（只读扫描，微信需已登录）
  2. 由主密钥派生每个加密库的密钥（PBKDF2-HMAC-SHA512, 256000 次）
  3. 解密 SQLCipher 4 数据库后读取消息
  4. 导出为 HTML / TXT / CSV / JSON

用法：
  python export.py                    导出全部会话（HTML）
  python export.py -f html,txt,csv,json
  python export.py -c 向絮影          只导出名称匹配的会话（可多个 -c）
  python export.py -s 2024-01-01 -e 2024-06-30   按日期范围
  python export.py -l                 只列出会话，不导出
  python export.py -o D:\导出结果      指定输出目录
  python export.py --limit 1000       每个会话最多导出条数
"""
import argparse
import datetime
import html
import json
import os
import re
import sys
import time

from wechatauto.db import WeChatDB
from exporters.xlsx_exporter import export_xlsx
from exporters.media_archiver import MediaArchiver

ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def sanitize(name: str, max_len: int = 40) -> str:
    name = ILLEGAL.sub("_", name).strip()
    if len(name) > max_len:
        name = name[:max_len] + "…"
    return name or "未知会话"


def fmt_time(ts):
    try:
        ts = int(ts)
        if ts > 10**12:      # 毫秒 -> 秒
            ts //= 1000
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


def day_of(ts):
    return fmt_time(ts)[:10]


def build_nickname_map(db):
    """一次性构建 微信号->显示名 映射（备注优先）。"""
    nick = {}
    rel = None
    for r, p, _ in db._db_files:
        if os.path.basename(p).lower() == "contact.db":
            rel = r
            break
    if rel:
        try:
            conn = db._open(rel)
            rows = conn.execute(
                "SELECT username, nick_name, remark FROM contact"
            ).fetchall()
            for u, n, r in rows:
                nick[u] = (r or n or u)
        except Exception:
            pass
    try:
        nick[db.wxid] = db.get_self_info().get("nick_name", "我") or "我"
    except Exception:
        nick[db.wxid] = "我"
    return nick


def resolve_sender(msg, nick_map):
    """返回消息发送者显示名。"""
    sid = msg.get("sender_id")
    if str(sid) == "2":
        return nick_map.get("__self__", "我")
    su = msg.get("sender_username") or ""
    if su:
        return nick_map.get(su, su)
    return "我"


def load_chat_messages(db, user, limit=None, start=None, end=None):
    """分页读取某会话全部消息（按时间正序返回）。"""
    msgs, offset = [], 0
    while True:
        page = db.get_messages(user, limit=500, offset=offset)
        if not page:
            break
        msgs.extend(page)
        offset += len(page)
        if limit and len(msgs) >= limit:
            msgs = msgs[:limit]
            break
        if len(page) < 500:
            break
    msgs.reverse()          # DESC -> ASC
    if start or end:
        msgs = [m for m in msgs
                if (not start or day_of(m["create_time"]) >= start)
                and (not end or day_of(m["create_time"]) <= end)]
    return msgs


def build_media_map(db, user, msgs, account_dir, out_media_dir):
    """为当前会话的视频/文件消息回查原始字段并复制媒体文件。

    返回 {local_id: {"kind": "video"|"file", ...}}；复制失败的消息不在 map 里。
    """
    import re as _re
    arch = MediaArchiver(account_dir, out_media_dir)
    mmap = {}
    # packed_info 中第一个 32-hex 是本地 MP4 文件名
    packed_md5_re = _re.compile(rb'([0-9a-f]{32})')
    for m in msgs:
        ltype = m.get("type")
        lid = m.get("local_id")
        shard = m.get("shard")
        if lid is None:
            continue
        try:
            if ltype == "视频":
                # 从 packed_info 提取本地文件 md5（不是 XML 里的 CDN md5）
                row = db.get_message_row(user, lid, local_type=43, shard=shard)
                if row:
                    pi = row.get("packed_info") or b""
                    pm = packed_md5_re.search(pi) if isinstance(pi, bytes) else None
                    if pm:
                        info = arch.archive_video_by_md5(pm.group(1).decode(),
                                                          m.get("create_time"))
                        if info:
                            info["kind"] = "video"
                            mmap[lid] = info
            elif ltype == "文件/链接/卡片":
                # friendly content 已是解压后的 XML 字符串，直接解析
                info = arch.archive_file_from_text(m.get("content") or "",
                                                   m.get("create_time"), lid)
                if info:
                    info["kind"] = "file"
                    mmap[lid] = info
        except Exception:
            continue
    return mmap


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------

def render_txt(chat, msgs, nick_map, out_path):
    lines = [
        "会话: %s  (%s)" % (chat["name"], chat["username"]),
        "导出时间: %s | 消息数: %d" % (time.strftime("%Y-%m-%d %H:%M:%S"), len(msgs)),
        "=" * 60,
    ]
    for m in msgs:
        who = resolve_sender(m, nick_map)
        lines.append("[%s] %s: %s" % (fmt_time(m["create_time"]), who, m["content"]))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return out_path


def render_csv(chat, msgs, nick_map, out_path):
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        f.write("时间,类型,发送者,内容\n")
        for m in msgs:
            who = resolve_sender(m, nick_map)
            row = '"%s","%s","%s","%s"' % (
                fmt_time(m["create_time"]).replace('"', '""'),
                str(m.get("type", "")).replace('"', '""'),
                who.replace('"', '""'),
                str(m.get("content", "")).replace('"', '""').replace("\n", "\\n"),
            )
            f.write(row + "\n")
    return out_path


def render_json(chat, msgs, nick_map, out_path):
    data = {
        "chat": chat,
        "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "messages": [{
            "time": fmt_time(m["create_time"]),
            "type": m.get("type", ""),
            "sender": resolve_sender(m, nick_map),
            "content": m.get("content", ""),
        } for m in msgs],
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return out_path


def esc(s):
    return html.escape(str(s), quote=True)


def render_html(chat, msgs, nick_map, out_path, self_name, media_map=None):
    """单会话 HTML（微信气泡风格）。media_map: {local_id: media_info} 可选。"""
    media_map = media_map or {}
    parts = []
    parts.append("""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s - 微信聊天记录</title>
<style>
body{margin:0;font-family:"Microsoft YaHei","PingFang SC",sans-serif;background:#ededed;color:#333}
.header{background:#f7f7f7;padding:18px 24px;border-bottom:1px solid #e0e0e0;position:sticky;top:0;z-index:9}
.header h1{margin:0 0 6px;font-size:20px}
.header .meta{font-size:12px;color:#999}
.back{display:inline-block;margin-bottom:8px;font-size:13px;color:#576b95;text-decoration:none}
.chat{max-width:860px;margin:0 auto;padding:16px 12px 40px}
.day{text-align:center;margin:18px 0 10px;font-size:12px;color:#999}
.row{display:flex;margin:8px 0;align-items:flex-start}
.row.me{flex-direction:row-reverse}
.avatar{width:36px;height:36px;border-radius:4px;background:#95b6d8;color:#fff;display:flex;align-items:center;justify-content:center;font-size:15px;flex:none;margin:0 8px}
.row.me .avatar{background:#95d8a0}
.body{max-width:68%%;display:flex;flex-direction:column}
.row.me .body{align-items:flex-end}
.name{font-size:12px;color:#999;margin:0 2px 3px}
.bubble{background:#fff;border-radius:6px;padding:9px 12px;font-size:15px;line-height:1.55;word-break:break-word;white-space:pre-wrap}
.row.me .bubble{background:#95ec69}
.time{font-size:11px;color:#bbb;margin-top:3px}
.ty{color:#aaa;font-size:13px}
</style></head><body>
<div class="header"><a class="back" href="index.html">← 返回会话列表</a>
<h1>%s</h1>
<div class="meta">%s · %d 条消息 · 导出于 %s</div></div>
<div class="chat">""" % (
        esc(chat["name"]), esc(chat["name"]),
        esc(chat["username"]), len(msgs), time.strftime("%Y-%m-%d %H:%M:%S")))

    last_day = None
    for m in msgs:
        d = day_of(m["create_time"])
        if d != last_day:
            parts.append('<div class="day">%s</div>' % esc(d))
            last_day = d
        who = resolve_sender(m, nick_map)
        me = who == self_name or str(m.get("sender_id")) == "2"
        av = esc((who or "?")[:1])
        # 媒体气泡
        mi = media_map.get(m.get("local_id"))
        if mi and mi.get("kind") == "video":
            poster = 'poster="%s"' % esc(mi["poster"]) if mi.get("poster") else ""
            bubble = ('<video controls preload="metadata" src="%s" %s '
                      'style="max-width:320px;border-radius:6px"></video>'
                      % (esc(mi["src"]), poster))
        elif mi and mi.get("kind") == "file":
            size_kb = mi.get("size", 0)
            size_txt = ("%.1f MB" % (size_kb/1024/1024)) if size_kb > 1024*1024 else (
                       "%.0f KB" % (size_kb/1024)) if size_kb > 1024 else "%d B" % size_kb
            if mi.get("src") and mi.get("status") == "ok":
                bubble = ('<a href="%s" style="display:inline-block;padding:8px 12px;'
                          'background:#f0f0f0;border-radius:6px;text-decoration:none;color:#333">'
                          '📎 %s <span style="color:#999;font-size:12px">%s</span></a>'
                          % (esc(mi["src"]), esc(mi["name"]), size_txt))
            elif mi.get("status") == "ambiguous":
                bubble = ('<span style="display:inline-block;padding:8px 12px;'
                          'background:#fff8e1;border-radius:6px;color:#996600">'
                          '⚠️ %s <small>（同名文件多个，无法确认）</small></span>'
                          % esc(mi.get("name", "?")))
            else:
                bubble = ('<span style="display:inline-block;padding:8px 12px;'
                          'background:#f5f5f5;border-radius:6px;color:#999;text-decoration:line-through">'
                          '📎 %s <small>（附件已缺失）</small></span>'
                          % esc(mi.get("name", "?")))
        else:
            bubble = esc(m.get("content", "")) or '<span class="ty">[%s]</span>' % esc(m.get("type", ""))
        parts.append('<div class="row%s"><div class="avatar">%s</div><div class="body">'
                     '<div class="name">%s</div><div class="bubble">%s</div>'
                     '<div class="time">%s %s</div></div></div>' % (
                         " me" if me else "",
                         av if not me else esc((self_name or "我")[:1]),
                         "" if me else esc(who),
                         bubble,
                         fmt_time(m["create_time"])[11:16],
                         esc(m.get("type", "")) if str(m.get("type", "")) != "文本" else ""))
    parts.append("</div></body></html>")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    return out_path


def render_index(chats, out_path, total_msgs):
    """会话列表页。"""
    rows = []
    for c in chats:
        rows.append(
            '<li><a href="%s">%s</a>'
            '<span class="cnt">%s 条</span></li>' % (
                esc(c["file"]), esc(c["name"]), c["count"]))
    page = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>微信聊天记录导出</title>
<style>
body{margin:0;font-family:"Microsoft YaHei",sans-serif;background:#f5f5f5;color:#333}
.header{background:#fff;padding:20px 28px;border-bottom:1px solid #e5e5e5}
.header h1{margin:0;font-size:22px}
.header .meta{font-size:13px;color:#888;margin-top:6px}
ul{list-style:none;margin:20px auto;padding:0;max-width:860px}
li{display:flex;justify-content:space-between;align-items:center;background:#fff;
   margin:6px 0;padding:12px 18px;border-radius:8px;box-shadow:0 1px 2px rgba(0,0,0,.05)}
a{color:#576b95;text-decoration:none;font-size:15px}
.cnt{color:#999;font-size:13px}
</style></head><body>
<div class="header"><h1>微信聊天记录导出</h1>
<div class="meta">共 %d 个会话 · %s 条消息 · 导出于 %s</div></div>
<ul>%s</ul></body></html>""" % (
        len(chats), format(total_msgs, ","), time.strftime("%Y-%m-%d %H:%M:%S"),
        "\n".join(rows))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(page)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="微信聊天记录导出助手（仅限导出你自己的数据）")
    ap.add_argument("-o", "--out", default=None, help="输出目录（默认: 本目录\\导出结果）")
    ap.add_argument("-f", "--formats", default="html",
                    help="导出格式，逗号分隔: html,txt,csv,json,xlsx（默认 html）")
    ap.add_argument("-c", "--chat", action="append", default=None,
                    help="只导出名称/微信号匹配的会话，可重复指定")
    ap.add_argument("-s", "--start", default=None, help="起始日期 YYYY-MM-DD")
    ap.add_argument("-e", "--end", default=None, help="结束日期 YYYY-MM-DD")
    ap.add_argument("--limit", type=int, default=None, help="每会话最多消息条数")
    ap.add_argument("-l", "--list", action="store_true", help="只列出会话")
    ap.add_argument("--dbdir", default=None, help="微信数据目录 xwechat_files 路径")
    ap.add_argument("--account", default=None, help="指定账号（目录名或 wxid）")
    ap.add_argument("--search", default=None, help="搜索关键词（搜索模式，不导出）")
    args = ap.parse_args()

    base = os.path.dirname(os.path.abspath(__file__))
    out_dir = args.out or os.path.join(base, "导出结果")

    print("== 初始化（提取密钥/解密，首次约 1-2 分钟，之后有缓存秒级） ==")
    db = WeChatDB(db_dir=args.dbdir, account=args.account)
    self_name = db.get_self_info().get("nick_name", "我") or "我"
    nick_map = build_nickname_map(db)
    nick_map["__self__"] = self_name
    print("账号: %s（%s）| 可解密库: %d/%d"
          % (db.wxid, self_name, len(db._keys), len(db._db_files)))

    chats = db.list_message_chats()
    print("会话总数: %d" % len(chats))

    if args.chat:
        keys = args.chat
        chats = [c for c in chats if any(
            k in c["name"] or k in c["username"] or k in c["md5"] for k in keys)]
        print("按条件筛选后: %d 个会话" % len(chats))

    if args.list:
        print("\n%-6s %-8s %-30s %s" % ("序号", "消息数", "名称", "微信号"))
        for i, c in enumerate(chats, 1):
            print("%-6d %-8d %-30s %s" % (i, c["message_count"], c["name"][:30], c["username"]))
        return

    if not chats:
        print("没有匹配的会话，退出。")
        return

    # 搜索模式
    if args.search:
        from search import search_all_chats, render_search_html
        print("搜索关键词: %s" % args.search)
        result = search_all_chats(db, args.search, chats=chats,
                                  start=args.start, end=args.end)
        out_path = os.path.join(out_dir, "搜索结果_%s.html" % args.search[:20])
        render_search_html(result, args.search, out_path)
        print("命中 %d 条 · 扫描 %d 条 · 耗时 %.1f 秒" % (
            result["matched"], result["scanned"], result["elapsed"]))
        print("结果: %s" % out_path)
        return

    fmts = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    os.makedirs(out_dir, exist_ok=True)
    sub = {f: os.path.join(out_dir, f.upper()) for f in fmts}
    for d in sub.values():
        os.makedirs(d, exist_ok=True)

    total = 0
    done = []
    used_names = {}
    t0 = time.time()
    for i, c in enumerate(chats, 1):
        print("[%d/%d] 导出「%s」（%d 条）..." % (i, len(chats), c["name"], c["message_count"]))
        msgs = load_chat_messages(db, c["username"], limit=args.limit,
                                  start=args.start, end=args.end)
        if not msgs:
            print("    无消息，跳过")
            continue
        total += len(msgs)
        name = sanitize(c["name"])
        base = name
        k = 1
        while name in used_names and used_names[name] != c["username"]:
            name = "%s_%d" % (base, k)
            k += 1
        used_names[name] = c["username"]
        entry = {"name": c["name"], "count": len(msgs)}
        media_map = None
        if "html" in fmts:
            media_root = os.path.join(out_dir, "媒体")
            media_chat_dir = os.path.join(media_root, name)
            media_map = build_media_map(db, c["username"], msgs, db.account_dir, media_chat_dir)
            # HTML 在 导出结果/HTML/<name>.html，媒体在 导出结果/媒体/<name>/
            # 相对路径前缀：../媒体/<name>/
            prefix = "../媒体/%s/" % name
            for k, v in media_map.items():
                if v.get("src"):
                    v["src"] = prefix + v["src"]
                if v.get("poster"):
                    v["poster"] = prefix + v["poster"]
        for f in fmts:
            ext = {"html": ".html", "txt": ".txt", "csv": ".csv",
                   "json": ".json", "xlsx": ".xlsx"}[f]
            path = os.path.join(sub[f], name + ext)
            if f == "html":
                render_html(c, msgs, nick_map, path, self_name, media_map=media_map)
            elif f == "txt":
                render_txt(c, msgs, nick_map, path)
            elif f == "csv":
                render_csv(c, msgs, nick_map, path)
            elif f == "json":
                render_json(c, msgs, nick_map, path)
            elif f == "xlsx":
                export_xlsx(c, msgs, nick_map, path, self_name=self_name)
        if "html" in fmts:
            entry["file"] = name + ".html"
            done.append(entry)
        print("    ✔ %d 条 -> %s" % (len(msgs), ", ".join(
            os.path.join(sub[f], name + (".html" if f == "html" else ".%s" % f))
            for f in fmts)))

    if "html" in fmts and done:
        render_index(done, os.path.join(out_dir, "index.html"), total)
        print("\n会话列表: %s" % os.path.join(out_dir, "index.html"))

    print("\n完成: %d 个会话, 共 %d 条消息, 用时 %.1f 秒" % (len(done), total, time.time() - t0))
    print("输出目录: %s" % out_dir)


if __name__ == "__main__":
    main()
