# -*- coding: utf-8 -*-
"""媒体归档：视频和普通文件的路径解析 + 安全复制。

设计原则：
- 只读 account_dir，不修改原始微信目录
- 只复制能通过消息记录准确定位的文件，不扫描整个目录
- 复制目标固定在 out_dir 内，防路径穿越
- 文件缺失时返回 None，调用方降级为占位文本
- 同名文件加 local_id 前缀去重，不覆盖
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import shutil
from typing import Optional

try:
    import zstandard as _zstd
except ImportError:
    try:
        import zstd as _zstd
    except ImportError:
        _zstd = None

_ILLEGAL = re.compile(r'[\\/:*?"<>|\r\n\t]+')
_MD5 = re.compile(rb'([0-9a-f]{32})')
_FILENAME_TAG = re.compile(rb'<filename[^>]*>([^<]*)</filename>')
_TITLE_TAG = re.compile(rb'<title[^>]*>([^<]*)</title>')
_TOTALLEN = re.compile(rb'<totallen[^>]*>(\d+)</totallen>')
_APPMSG_TYPE = re.compile(rb'<appmsg[^>]*>.*?<type[^>]*>(\d+)</type>', re.DOTALL)
# 字符串版（friendly content 已是解压后的 str，新方法使用）
_TITLE_TAG_S = re.compile(r'<title[^>]*>([^<]*)</title>')
_TOTALLEN_S = re.compile(r'<totallen[^>]*>(\d+)</totallen>')
_APPMSG_TYPE_S = re.compile(r'<appmsg[^>]*>.*?<type[^>]*>(\d+)</type>', re.DOTALL)


def _zstd_decompress(content: bytes) -> Optional[bytes]:
    if not _zstd or not content:
        return None
    try:
        return _zstd.ZstdDecompressor().decompress(content, max_output_size=200000)
    except Exception:
        return None


def _sanitize_name(name: str) -> str:
    """清洗文件名：去非法字符、去路径分隔符、截断长度。"""
    name = name.replace("/", "_").replace("\\", "_")
    name = _ILLEGAL.sub("_", name)
    name = name.strip(" .")
    if not name:
        name = "unnamed"
    if len(name) > 120:
        root, ext = os.path.splitext(name)
        name = root[:110] + ext
    return name


class MediaArchiver:
    """按会话归档视频和文件。每个会话一个实例。"""

    def __init__(self, account_dir: str, out_dir: str):
        self.account_dir = os.path.abspath(account_dir)
        self.out_dir = os.path.abspath(out_dir)
        self.video_dir = os.path.join(self.out_dir, "video")
        self.file_dir = os.path.join(self.out_dir, "file")
        os.makedirs(self.video_dir, exist_ok=True)
        os.makedirs(self.file_dir, exist_ok=True)
        self._used_video_names: set = set()
        self._used_file_names: set = set()

    # ---------- 视频 ----------
    def archive_video_by_md5(self, md5: str, create_time) -> Optional[dict]:
        """已知 md5，直接定位并复制 mp4 + thumb 到输出目录。

        返回 {"src": "video/xxx.mp4", "poster": "video/xxx_thumb.jpg"} 或 None。
        """
        if not md5:
            return None
        try:
            month = _dt.datetime.fromtimestamp(int(create_time)).strftime("%Y-%m")
        except Exception:
            return None

        src_mp4 = os.path.join(self.account_dir, "msg", "video", month, md5 + ".mp4")
        if not os.path.isfile(src_mp4):
            return None

        dst_name = md5 + ".mp4"
        n = 1
        while dst_name in self._used_video_names:
            dst_name = "%s_%d.mp4" % (md5, n)
            n += 1
        self._used_video_names.add(dst_name)

        dst_mp4 = os.path.join(self.video_dir, dst_name)
        try:
            shutil.copy2(src_mp4, dst_mp4)
        except OSError:
            return None

        rel = {"src": "video/" + dst_name}
        src_thumb = os.path.join(self.account_dir, "msg", "video", month, md5 + "_thumb.jpg")
        if os.path.isfile(src_thumb):
            thumb_name = dst_name[:-4] + "_thumb.jpg"
            try:
                shutil.copy2(src_thumb, os.path.join(self.video_dir, thumb_name))
                rel["poster"] = "video/" + thumb_name
            except OSError:
                pass
        return rel

    def archive_video(self, packed_info: bytes, create_time) -> Optional[dict]:
        """从 packed_info 提取 md5，复制 mp4 + thumb 到输出目录。"""
        if not packed_info:
            return None
        m = _MD5.search(packed_info)
        if not m:
            return None
        return self.archive_video_by_md5(m.group(1).decode(), create_time)

    # ---------- 普通文件 ----------
    def archive_file(self, content: bytes, create_time, local_id) -> Optional[dict]:
        """从 message_content (zstd 压缩的 appmsg XML) 解析文件名，复制到输出目录。

        返回 {"src": "file/xxx.pdf", "name": "xxx.pdf", "size": 12345} 或 None。
        非文件类 appmsg（链接卡片、合并转发等）返回 None。
        """
        if not content:
            return None
        try:
            xml = _zstd_decompress(content)
        except Exception:
            return None
        if not xml:
            return None

        # 只处理文件类 appmsg：<type>6</type>
        tm = _APPMSG_TYPE.search(xml)
        if not tm or tm.group(1) != b"6":
            return None

        fm = _FILENAME_TAG.search(xml)
        if not fm:
            return None
        try:
            filename = fm.group(1).decode("utf-8", errors="replace")
        except Exception:
            return None
        filename = _sanitize_name(filename)
        if not filename:
            return None

        sm = _TOTALLEN.search(xml)
        size = int(sm.group(1)) if sm else 0

        try:
            month = _dt.datetime.fromtimestamp(int(create_time)).strftime("%Y-%m")
        except Exception:
            return None

        # 候选路径：msg/file/<month>/<filename>
        src = os.path.join(self.account_dir, "msg", "file", month, filename)
        if not os.path.isfile(src):
            return None

        # 同名去重：加 local_id 前缀
        stem, ext = os.path.splitext(filename)
        dst_name = filename
        n = 1
        while dst_name in self._used_file_names:
            dst_name = "%s_%d%s" % (stem, local_id, ext) if n == 1 else "%s_%d_%d%s" % (stem, local_id, n, ext)
            n += 1
        self._used_file_names.add(dst_name)

        dst = os.path.join(self.file_dir, dst_name)
        try:
            shutil.copy2(src, dst)
        except OSError:
            return None

        return {"src": "file/" + dst_name, "name": filename, "size": size}

    # ---------- 普通文件（friendly XML 字符串版）----------
    def archive_file_from_text(self, content: str, create_time, local_id) -> Optional[dict]:
        """从 friendly content XML 字符串解析文件消息，复制到输出目录。

        content: get_messages 返回的已解压 XML 字符串。
        只处理 appmsg type=6（普通文件附件）。
        返回 {"src","name","size","status"} 或 None（非文件类消息）。
        status: "ok" | "missing" | "ambiguous"
        """
        if not content:
            return None
        text = content if isinstance(content, str) else content.decode("utf-8", errors="replace")

        # 只处理文件类 appmsg：<type>6</type>
        tm = _APPMSG_TYPE_S.search(text)
        if not tm or tm.group(1) != "6":
            return None

        tm2 = _TITLE_TAG_S.search(text)
        if not tm2:
            return None
        raw_name = tm2.group(1).strip()
        if not raw_name:
            return None
        # 还原 XML 转义
        raw_name = (raw_name.replace("&amp;", "&").replace("&lt;", "<")
                            .replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'"))

        sm = _TOTALLEN_S.search(text)
        expected_size = int(sm.group(1)) if sm else 0

        try:
            month = _dt.datetime.fromtimestamp(int(create_time)).strftime("%Y-%m")
        except Exception:
            return None

        fdir = os.path.join(self.account_dir, "msg", "file", month)
        if not os.path.isdir(fdir):
            return {"src": None, "name": raw_name, "size": expected_size,
                    "status": "missing"}

        # 1) 精确匹配
        exact = os.path.join(fdir, raw_name)
        if os.path.isfile(exact):
            if expected_size == 0 or os.path.getsize(exact) == expected_size:
                return self._copy_file(exact, raw_name, expected_size, local_id, "ok")
            # 大小不符，不采用
            return {"src": None, "name": raw_name, "size": expected_size,
                    "status": "missing"}

        # 2) 模糊匹配：同目录下 basename*.ext 且大小一致
        stem, ext = os.path.splitext(raw_name)
        candidates = []
        try:
            for f in os.listdir(fdir):
                fp = os.path.join(fdir, f)
                if not os.path.isfile(fp):
                    continue
                # 文件名以 stem 开头（容忍 (1)(2) 后缀），扩展名相同
                if not (f.startswith(stem) and f.endswith(ext)):
                    continue
                if expected_size > 0 and os.path.getsize(fp) != expected_size:
                    continue
                candidates.append(fp)
        except OSError:
            pass

        if len(candidates) == 1:
            return self._copy_file(candidates[0], raw_name, expected_size, local_id, "ok")
        if len(candidates) > 1:
            return {"src": None, "name": raw_name, "size": expected_size,
                    "status": "ambiguous"}
        return {"src": None, "name": raw_name, "size": expected_size,
                "status": "missing"}

    def _copy_file(self, src: str, raw_name: str, size: int, local_id, status: str) -> dict:
        """内部：复制文件到输出目录，处理重名，返回 rel dict。"""
        safe_name = _sanitize_name(os.path.basename(raw_name))
        stem, ext = os.path.splitext(safe_name)
        dst_name = safe_name
        n = 1
        while dst_name in self._used_file_names:
            suffix = "_%s" % local_id if n == 1 else "_%s_%d" % (local_id, n)
            dst_name = "%s%s%s" % (stem, suffix, ext)
            n += 1
        self._used_file_names.add(dst_name)

        dst = os.path.join(self.file_dir, dst_name)
        try:
            shutil.copy2(src, dst)
        except OSError:
            return {"src": None, "name": raw_name, "size": size, "status": "missing"}

        # 校验
        if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(src):
            try:
                os.remove(dst)
            except OSError:
                pass
            return {"src": None, "name": raw_name, "size": size, "status": "missing"}

        return {"src": "file/" + dst_name, "name": raw_name, "size": size, "status": status}
