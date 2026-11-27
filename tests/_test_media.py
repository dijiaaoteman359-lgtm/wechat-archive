# -*- coding: utf-8 -*-
"""虚构数据测试媒体归档。"""
import os, sys, shutil, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from exporters.media_archiver import MediaArchiver, _sanitize_name

TMP = tempfile.mkdtemp(prefix="media_test_")
print("tmp:", TMP)

# 构造假 account_dir
acct = os.path.join(TMP, "account")
os.makedirs(os.path.join(acct, "msg", "video", "2026-09"))
os.makedirs(os.path.join(acct, "msg", "file", "2026-09"))
# 假 mp4 + thumb
with open(os.path.join(acct, "msg", "video", "2026-09", "a"*32 + ".mp4"), "wb") as f:
    f.write(b"\x00\x00\x00\x18ftypmp42 fake video")
with open(os.path.join(acct, "msg", "video", "2026-09", "a"*32 + "_thumb.jpg"), "wb") as f:
    f.write(b"\xff\xd8\xff\xe0 fake jpg")
# 假文件
with open(os.path.join(acct, "msg", "file", "2026-09", "报告.pdf"), "wb") as f:
    f.write(b"PDF-1.4 fake")

out = os.path.join(TMP, "out", "chat1")
arch = MediaArchiver(acct, out)

# 1. 视频
pi = b'\x08\x0b\x10\x02""B ' + b"a"*32 + b'X\x00'
info = arch.archive_video(pi, 1790563309)
assert info and "video/" in info["src"], info
assert os.path.isfile(os.path.join(out, info["src"]))
assert "poster" in info, info
print("1. 视频复制 OK:", info)

# 2. 视频 md5 缺失
assert arch.archive_video(b"no md5 here", 1790563309) is None
print("2. 缺 md5 降级 OK")

# 3. 视频文件不存在
pi2 = b"B " + b"b"*32
assert arch.archive_video(pi2, 1790563309) is None
print("3. 文件缺失降级 OK")

# 4. 文件消息（appmsg type=6）
import zstandard as zstd
xml = ('<?xml version="1.0"?><msg><appmsg><type>6</type>'
       '<title>报告.pdf</title>'
       '<appattach><filename>报告.pdf</filename>'
       '<totallen>100</totallen></appattach></appmsg></msg>').encode("utf-8")
content = zstd.ZstdCompressor().compress(xml)
info = arch.archive_file(content, 1790563309, 123)
assert info and "file/" in info["src"], info
assert info["name"] == "报告.pdf"
assert os.path.isfile(os.path.join(out, info["src"]))
print("4. 文件复制 OK:", info)

# 5. 链接卡片（type=5）不应被当文件
xml_link = '<msg><appmsg><type>5</type><title>链接</title></appmsg></msg>'.encode("utf-8")
content_link = zstd.ZstdCompressor().compress(xml_link)
assert arch.archive_file(content_link, 1790563309, 124) is None
print("5. 链接卡片不处理 OK")

# 6. 路径穿越文件名
evil = "../../etc/passwd"
assert "/" not in _sanitize_name(evil) and "\\" not in _sanitize_name(evil)
print("6. 路径穿越清洗 OK:", _sanitize_name(evil))

# 7. 同名文件不覆盖
xml2 = ('<msg><appmsg><type>6</type>'
        '<appattach><filename>报告.pdf</filename><totallen>100</totallen></appattach></appmsg></msg>').encode("utf-8")
content2 = zstd.ZstdCompressor().compress(xml2)
info2 = arch.archive_file(content2, 1790563309, 124)
assert info2 and info2["src"] != info["src"], (info, info2)
print("7. 同名去重 OK:", info2["src"])

# 8. 空 content
assert arch.archive_file(b"", 1790563309, 125) is None
print("8. 空 content OK")

shutil.rmtree(TMP, ignore_errors=True)
print("\n全部媒体测试通过")
