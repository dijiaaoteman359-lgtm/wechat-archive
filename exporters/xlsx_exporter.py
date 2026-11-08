# -*- coding: utf-8 -*-
"""独立的 XLSX 导出模块。

设计要点（按需求逐条对应）：
- xlsxwriter constant_memory 流式写，不在内存里攒全部行
- 全部 write_string，关闭 strings_to_formulas/strings_to_urls，防公式注入
- 单 sheet 满 1,048,576 行（含表头）自动新建「聊天记录_N」
- 单元格正文超 32,700 字符按 Unicode 码点切多段，第 11 列写 n/N
- 消息 ID 用 local_id 字符串化（0 保留为 "0"，None 为空）
- 先写临时文件，close 成功后 os.replace 原子替换；失败清理临时文件、保留旧文件
- 空会话也产出只有表头的 xlsx，不抛错
- 不修改 wechatauto/db.py；msgs 由调用方按 ASC 顺序传入
"""
from __future__ import annotations

import datetime as _dt
import os
from typing import Iterable

import xlsxwriter

# Excel 硬限制
ROWS_PER_SHEET = 1_048_576          # 含表头
MAX_CHARS = 32_700                   # 单 cell 安全长度（正文分段阈值）
HEADER = ["消息序号", "发送时间", "会话名称", "发送者", "发送者 UID",
          "消息类型", "消息正文", "消息 ID", "附件路径", "资源说明", "内容分段"]
N_COLS = len(HEADER)                 # 11 列 A..K


def _fmt_time(ts) -> str:
    try:
        ts = int(ts)
        if ts > 10**12:
            ts //= 1000
        return _dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts) if ts is not None else ""


def _resolve_sender(msg: dict, nick_map: dict, self_name: str) -> tuple[str, str]:
    """返回 (显示名, uid)。与 export.py 的 resolve_sender 行为一致。"""
    sid = msg.get("sender_id")
    if str(sid) == "2" or sid == 2:
        return self_name, nick_map.get("__self__", self_name)
    su = msg.get("sender_username") or ""
    if su:
        return nick_map.get(su, su), su
    return self_name, ""


def _split_long_text(text: str, limit: int = MAX_CHARS) -> list[str]:
    """按 Unicode 码点宽度切分正文：BMP 字符（ord <= 0xFFFF）算 1，
     astral-plane 字符（ord > 0xFFFF，如 emoji、部分生僻字）算 2。

    切分以「码点」为单位，不会把一个 emoji 代理对劈成两半。
    注意：这不是按显示宽度（CJK 也算 1），是保守估计，确保任何字符都不会
    超出 Excel 的 32767 字符单元格上限。
    """
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    cur: list[str] = []
    units = 0
    for ch in text:
        w = 2 if ord(ch) > 0xFFFF else 1
        if units + w > limit and cur:
            parts.append("".join(cur))
            cur, units = [], 0
        cur.append(ch)
        units += w
    if cur:
        parts.append("".join(cur))
    return parts or [text]


def _new_sheet(workbook, fmt_head, fmt_cell, index: int):
    name = "聊天记录_%d" % index
    ws = workbook.add_worksheet(name)
    ws.freeze_panes(1, 0)
    widths = [8, 20, 22, 16, 24, 10, 80, 18, 24, 24, 10]
    for i, w in enumerate(widths):
        ws.set_column(i, i, w)
    ws.write_row(0, 0, HEADER, fmt_head)
    return ws, 1   # ws, next_row


def export_xlsx(chat: dict,
                msgs: Iterable[dict],
                nick_map: dict,
                out_path: str,
                self_name: str = "我",
                progress=None) -> str:
    """把一个会话的消息写成 .xlsx。

    参数:
        chat:    {"name": str, "username": str}
        msgs:    已按时间升序排列的消息 dict 列表/可迭代
        nick_map: {username: 显示名}，含 "__self__"
        out_path: 输出 .xlsx 完整路径
        self_name: 自己的昵称
    返回: out_path

    安全性：
      - 先写 <out_path>.tmp.xlsx，workbook.close() 成功后 os.replace 原子替换
      - 任何失败都清理临时文件，已存在的旧 out_path 保留不动
    """
    chat_name = chat.get("name") or chat.get("username") or "未知会话"
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp_path = out_path + ".tmp.xlsx"

    workbook = None
    try:
        # 清掉可能残留的临时文件
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

        workbook = xlsxwriter.Workbook(
            tmp_path,
            {
                "constant_memory": True,
                "tmpdir": os.path.dirname(out_path),
                "strings_to_formulas": False,
                "strings_to_urls": False,
            },
        )
        workbook.use_zip64()
        fmt_head = workbook.add_format({
            "bold": True, "bg_color": "#ECE6FA",
            "text_wrap": True, "valign": "top"})
        fmt_cell = workbook.add_format({
            "text_wrap": True, "valign": "top", "num_format": "@"})

        sheet_idx = 1
        ws, row = _new_sheet(workbook, fmt_head, fmt_cell, sheet_idx)
        seq = 0

        for m in msgs:
            seq += 1
            who, uid = _resolve_sender(m, nick_map, self_name)
            t = _fmt_time(m.get("create_time"))
            mtype = str(m.get("type") or "")
            body = m.get("content")
            body = "" if body is None else str(body)

            # 消息 ID：明确区分 None 和 0
            lid = m.get("local_id")
            mid = "" if lid is None else str(lid)
            # 跨分片 local_id 可能重复；shard 由 db.py 的 SQL "? AS shard" 提供，
            # 缺失时（None/空串）无法加前缀，只能信任 local_id 本身。
            shard = m.get("shard") or ""
            if shard:
                shard_tag = os.path.basename(str(shard)).replace(".db", "")
                mid = "%s:%s" % (shard_tag, mid)

            attach = ""          # 当前未导出媒体
            notice = "" if mtype == "文本" else "[%s]" % mtype

            parts = _split_long_text(body, MAX_CHARS)
            for i, part in enumerate(parts, 1):
                if row >= ROWS_PER_SHEET:
                    # 旧 sheet：autofilter 覆盖到当前最后一行
                    ws.autofilter(0, 0, row - 1, N_COLS - 1)
                    sheet_idx += 1
                    ws, row = _new_sheet(workbook, fmt_head, fmt_cell, sheet_idx)
                # body part 已由 _split_long_text 保证不超 MAX_CHARS；
                # 其他字段不做静默截断——若真超 Excel 32767 限制，
                # xlsxwriter 会显式抛错（这是数据问题，不是吞掉）。
                values = [
                    str(seq), t, chat_name, who, uid,
                    mtype, part, mid, attach, notice,
                    ("%d/%d" % (i, len(parts))) if len(parts) > 1 else "1/1",
                ]
                for col, v in enumerate(values):
                    ws.write_string(row, col, v, fmt_cell)
                row += 1

            if progress and seq % 500 == 0:
                progress(seq)

        # 最后一个 sheet：autofilter 覆盖实际数据行（空会话也覆盖表头）
        ws.autofilter(0, 0, row - 1, N_COLS - 1)

        workbook.close()
        workbook = None

        # 成功：原子替换
        os.replace(tmp_path, out_path)
        return out_path

    except Exception:
        # 失败：关工作簿（如果还开着），删临时文件，保留旧 out_path
        if workbook is not None:
            try:
                workbook.close()
            except Exception:
                pass
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise
