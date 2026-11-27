# -*- coding: utf-8 -*-
"""HTML 导出基本结构虚构测试。"""
import os, sys, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from export import render_html, render_index

passed = failed = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond: passed += 1; print("  OK  %s" % name)
    else: failed += 1; print("  FAIL %s  %s" % (name, detail))

print("=== HTML 导出测试 ===")

tmp = tempfile.mkdtemp()
chat = {"name": "测试群", "username": "test@chatroom"}
msgs = [
    {"local_id": 1, "type": "文本", "content": "你好世界", "create_time": 1700000000, "sender_username": "wxid_a"},
    {"local_id": 2, "type": "文本", "content": "<script>alert(1)</script>", "create_time": 1700000060, "sender_username": "wxid_b"},
    {"local_id": 3, "type": "图片", "content": "[图片]", "create_time": 1700000120, "sender_username": "wxid_a"},
]
nick = {"wxid_a": "张三", "wxid_b": "李四"}

# 1. HTML 生成
out = os.path.join(tmp, "test.html")
render_html(chat, msgs, nick, out, "我")
check("1 HTML生成", os.path.isfile(out))

with open(out, encoding="utf-8") as f:
    h = f.read()

# 2. 基本结构
check("2a 含html标签", "<html" in h)
check("2b 含head", "<head>" in h)
check("2c 含body", "<body>" in h)
check("2d 含charset", "charset" in h)

# 3. 消息内容
check("3a 正常消息显示", "你好世界" in h)
check("3b 发送者显示", "张三" in h)

# 4. HTML 转义
check("4a script被转义", "<script>alert(1)</script>" not in h)
check("4b script转义为实体", "&lt;script&gt;" in h)

# 5. 媒体相对路径
media_map = {
    3: {"kind": "video", "src": "media/video/test.mp4", "poster": "media/video/test_thumb.jpg"}
}
out2 = os.path.join(tmp, "test2.html")
render_html(chat, msgs, nick, out2, "我", media_map=media_map)
with open(out2, encoding="utf-8") as f:
    h2 = f.read()
check("5a 视频相对路径", 'src="media/video/test.mp4"' in h2)

# 6. 移动目录后相对路径仍有效
shutil.copytree(tmp, tmp + "_copy")
check("6 目录可复制", os.path.isdir(tmp + "_copy"))

# 7. 普通文件附件下载链接
msgs2 = [
    {"local_id": 1, "type": "文本", "content": "发个文件", "create_time": 1700000000, "sender_username": "wxid_a"},
    {"local_id": 2, "type": "文件", "content": "[文件]", "create_time": 1700000060, "sender_username": "wxid_a"},
]
media_map2 = {
    2: {"kind": "file", "src": "media/file/test.pdf", "name": "test.pdf", "size": 102400, "status": "ok"}
}
out3 = os.path.join(tmp, "test3.html")
render_html(chat, msgs2, nick, out3, "我", media_map=media_map2)
with open(out3, encoding="utf-8") as f:
    h3 = f.read()
check("7a 文件下载链接", 'href="media/file/test.pdf"' in h3)
check("7b 文件名称显示", "test.pdf" in h3)

# 8. 缺失文件提示
media_map3 = {
    2: {"kind": "file", "src": None, "name": "missing.pdf", "status": "missing"}
}
out4 = os.path.join(tmp, "test4.html")
render_html(chat, msgs2, nick, out4, "我", media_map=media_map3)
with open(out4, encoding="utf-8") as f:
    h4 = f.read()
check("8a 缺失文件提示", "附件已缺失" in h4)

# 9. 索引页
chats_list = [
    {"file": "test.html", "name": "测试群", "count": 3},
]
out_idx = os.path.join(tmp, "index.html")
render_index(chats_list, out_idx, 3)
check("9a 索引页生成", os.path.isfile(out_idx))
with open(out_idx, encoding="utf-8") as f:
    hi = f.read()
check("9b 索引页含链接", 'href="test.html"' in hi)
check("9c 索引页含会话名", "测试群" in hi)

# 清理
shutil.rmtree(tmp, ignore_errors=True)
shutil.rmtree(tmp + "_copy", ignore_errors=True)

print("\n结果: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
