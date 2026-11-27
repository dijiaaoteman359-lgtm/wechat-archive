# -*- coding: utf-8 -*-
"""导出后台 Worker。

演示分支保持原有无工厂兼容行为；真实分支复用 ``export.py`` 的读取、媒体归档与
HTML/TXT/CSV/JSON/XLSX 渲染能力，并保证：
- 每次导出写入独立时间目录，不覆盖既有结果；
- 成功后才把 ``.partial`` 目录改为正式目录；
- 取消/失败保留 ``.partial`` 目录，明确标记未完成；
- 数据源只在本线程内创建、使用、关闭。
"""
import os
import threading
import time

from PySide6.QtCore import QThread, Signal


class ExportCancelled(Exception):
    pass


class ExportWorker(QThread):
    """导出任务 Worker：无工厂为演示，注入工厂为真实微信数据。"""

    progress = Signal(int, int, str)
    log = Signal(str)
    finished_ok = Signal(dict)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, chats, formats, out_dir, parent=None,
                 data_source_factory=None, date_start=None, date_end=None,
                 limit=0):
        super().__init__(parent)
        self.chats = chats
        self.formats = formats
        self.out_dir = out_dir
        self._factory = data_source_factory
        self.date_start = date_start
        self.date_end = date_end
        self.limit = int(limit or 0)
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def _check_cancel(self):
        if self._cancel.is_set():
            raise ExportCancelled()

    def run(self):
        try:
            if self._factory is None:
                self._run_demo()
            else:
                self._run_real()
        except ExportCancelled:
            self.log.emit("任务已取消")
            self.cancelled.emit()
        except Exception as e:
            self.failed.emit(str(e))

    # ---- 演示分支：保持既有测试契约 ----
    def _run_demo(self):
        total = len(self.chats)
        done = 0
        skipped = 0
        for i, (name, count) in enumerate(self.chats):
            if self._cancel.is_set():
                raise ExportCancelled()
            self.progress.emit(i + 1, total, name)
            self.log.emit("[%d/%d] 处理「%s」(%d 条)..." % (i + 1, total, name, count))
            for _ in range(3):
                if self._cancel.is_set():
                    break
                time.sleep(0.1)
            if self._cancel.is_set():
                raise ExportCancelled()
            if count == 0:
                skipped += 1
                self.log.emit("    无消息，跳过")
            else:
                done += 1
                self.log.emit("    完成，格式: %s" % ",".join(self.formats))
        self.finished_ok.emit({"done": done, "skipped": skipped})

    # ---- 真实分支 ----
    def _run_real(self):
        from export import (
            build_nickname_map, build_media_map, load_chat_messages,
            render_csv, render_html, render_index, render_json, render_txt,
            sanitize,
        )
        from exporters.xlsx_exporter import export_xlsx

        chats = [self._normalize_chat(c) for c in self.chats]
        if not chats:
            raise RuntimeError("没有可导出的会话")
        fmts = [f for f in self.formats if f in ("html", "txt", "csv", "json", "xlsx")]
        if not fmts:
            raise RuntimeError("没有可用的导出格式")
        if not os.path.isdir(self.out_dir):
            raise RuntimeError("输出目录不存在: %s" % self.out_dir)

        final_dir, run_dir = self._create_run_dir(self.out_dir)
        os.makedirs(run_dir, exist_ok=True)
        sub = {f: os.path.join(run_dir, f.upper()) for f in fmts}
        for d in sub.values():
            os.makedirs(d, exist_ok=True)
        if "html" in fmts:
            os.makedirs(os.path.join(run_dir, "媒体"), exist_ok=True)

        ds = None
        db = None
        done = []
        skipped = 0
        total_msgs = 0
        used_names = {}
        try:
            self.log.emit("连接真实微信数据源…")
            ds = self._factory.create()
            db = ds.database
            self._check_cancel()
            self_name = db.get_self_info().get("nick_name", "我") or "我"
            nick_map = build_nickname_map(db)
            nick_map["__self__"] = self_name
            account_dir = getattr(db, "account_dir", "") or ""
            self.log.emit("账号已连接，开始导出 %d 个会话" % len(chats))
            self.progress.emit(0, len(chats), "准备导出")

            for i, c in enumerate(chats, 1):
                self._check_cancel()
                self.progress.emit(i - 1, len(chats), c["name"])
                self.log.emit("[%d/%d] 读取「%s」…" % (i, len(chats), c["name"]))
                msgs = self._load_messages(
                    db, c["username"], limit=self.limit or None,
                    start=self.date_start, end=self.date_end)
                self._check_cancel()
                if not msgs:
                    skipped += 1
                    self.log.emit("    无消息，跳过")
                    self.progress.emit(i, len(chats), c["name"])
                    continue

                total_msgs += len(msgs)
                name = sanitize(c.get("name") or c.get("username") or "未知会话")
                base = name
                k = 1
                while name in used_names and used_names[name] != c["username"]:
                    name = "%s_%d" % (base, k)
                    k += 1
                used_names[name] = c["username"]
                entry = {"name": c["name"], "count": len(msgs)}

                media_map = None
                if "html" in fmts:
                    self._check_cancel()
                    media_chat_dir = os.path.join(run_dir, "媒体", name)
                    media_map = build_media_map(
                        db, c["username"], msgs, account_dir, media_chat_dir)
                    prefix = "../媒体/%s/" % name
                    for v in media_map.values():
                        if v.get("src"):
                            v["src"] = prefix + v["src"]
                        if v.get("poster"):
                            v["poster"] = prefix + v["poster"]

                for f in fmts:
                    self._check_cancel()
                    ext = {"html": ".html", "txt": ".txt", "csv": ".csv",
                           "json": ".json", "xlsx": ".xlsx"}[f]
                    path = os.path.join(sub[f], name + ext)
                    if f == "html":
                        render_html(c, msgs, nick_map, path, self_name,
                                    media_map=media_map)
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
                self.log.emit("    完成 %d 条 → %s" % (
                    len(msgs), os.path.join(sub[fmts[0]], name)))
                self.progress.emit(i, len(chats), c["name"])

            if "html" in fmts and done:
                render_index(done, os.path.join(run_dir, "index.html"), total_msgs)
                self.log.emit("会话索引: %s" % os.path.join(run_dir, "index.html"))

            if self._cancel.is_set():
                raise ExportCancelled()

            os.replace(run_dir, final_dir)
            self.progress.emit(len(chats), len(chats), "完成")
            self.log.emit("导出完成: %s" % final_dir)
            self.finished_ok.emit({
                "done": len(done),
                "skipped": skipped,
                "messages": total_msgs,
                "out_dir": final_dir,
            })
        finally:
            if ds is not None:
                try:
                    ds.close()
                except Exception as e:
                    self.log.emit("关闭数据源异常: %s" % e)
            if db is not None and ds is None:
                try:
                    db.close()
                except Exception:
                    pass

    @staticmethod
    def _normalize_chat(chat):
        if isinstance(chat, dict):
            username = str(chat.get("username") or "").strip()
            if not username:
                raise RuntimeError("会话记录缺少 username")
            return {
                "username": username,
                "name": str(chat.get("name") or username),
                "message_count": int(chat.get("message_count", 0) or 0),
            }
        if isinstance(chat, (tuple, list)) and len(chat) >= 2:
            # 演示元组不用于真实导出
            raise RuntimeError("真实导出需要包含 username 的会话记录")
        raise RuntimeError("非法会话记录: %r" % (chat,))

    def _load_messages(self, db, username, limit=None, start=None, end=None):
        """分页读取并支持取消；返回升序消息。"""
        from export import day_of
        msgs, offset = [], 0
        while True:
            self._check_cancel()
            page = db.get_messages(username, limit=500, offset=offset)
            if not page:
                break
            msgs.extend(page)
            offset += len(page)
            if limit and len(msgs) >= limit:
                msgs = msgs[:limit]
                break
            if len(page) < 500:
                break
        msgs.reverse()
        if start or end:
            msgs = [m for m in msgs
                    if (not start or day_of(m["create_time"]) >= start)
                    and (not end or day_of(m["create_time"]) <= end)]
        return msgs

    @staticmethod
    def _create_run_dir(out_dir):
        stamp = time.strftime("%Y%m%d_%H%M%S")
        for n in range(1, 1000):
            suffix = "" if n == 1 else "_%d" % n
            final_dir = os.path.join(out_dir, "微信导出_%s%s" % (stamp, suffix))
            partial_dir = final_dir + ".partial"
            try:
                os.makedirs(partial_dir, exist_ok=False)
                return final_dir, partial_dir
            except FileExistsError:
                continue
        raise RuntimeError("无法创建唯一导出目录")
