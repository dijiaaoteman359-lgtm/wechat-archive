# -*- coding: utf-8 -*-
"""文件归档（archive_file_from_text）虚构测试。"""
import os, sys, shutil, tempfile, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from exporters.media_archiver import MediaArchiver, _sanitize_name

# 固定时间：2026-06-15
TS = int(datetime.datetime(2026, 6, 15, 12, 0, 0).timestamp())
MONTH = "2026-06"

def make_xml(title, totallen, ftype=6):
    return (f'<msg><appmsg appid="wx" sdkver="0">'
            f'<title>{title}</title><type>{ftype}</type>'
            f'<appattach><totallen>{totallen}</totallen>'
            f'<fileext>pdf</fileext></appattach>'
            f'</appmsg></msg>')

def setup_fake_account(files):
    """files: list of (relative_name, content_bytes) under msg/file/<MONTH>/"""
    root = tempfile.mkdtemp(prefix="wx_acc_")
    fdir = os.path.join(root, "msg", "file", MONTH)
    os.makedirs(fdir, exist_ok=True)
    for name, data in files:
        with open(os.path.join(fdir, name), "wb") as f:
            f.write(data)
    return root

def setup_out():
    return tempfile.mkdtemp(prefix="wx_out_")

passed = failed = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  OK  %s" % name)
    else:
        failed += 1
        print("  FAIL %s  %s" % (name, detail))

print("=== 文件归档测试 ===")

# 1. 正常精确匹配
_data1 = b"%PDF-1.4 fake content"
acc = setup_fake_account([("报告.pdf", _data1)])
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(make_xml("报告.pdf", len(_data1)), TS, 1)
check("1 正常匹配", r and r["status"]=="ok" and os.path.isfile(os.path.join(out,"file","报告.pdf")), str(r))
shutil.rmtree(acc); shutil.rmtree(out)

# 2. 文件不存在
acc = setup_fake_account([])
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(make_xml("缺失.pdf", 100), TS, 2)
check("2 文件缺失", r and r["status"]=="missing" and r["src"] is None, str(r))
shutil.rmtree(acc); shutil.rmtree(out)

# 3. 同名不同大小（只精确匹配，不模糊）
acc = setup_fake_account([("报告.pdf", b"small")])  # 5 bytes
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(make_xml("报告.pdf", 9999), TS, 3)  # 大小不符
check("3 同名大小不符→missing", r and r["status"]=="missing", str(r))
shutil.rmtree(acc); shutil.rmtree(out)

# 4. 重名 (1) 后缀，大小一致 → 模糊匹配成功
acc = setup_fake_account([("报告(1).pdf", b"AAABBB")])
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(make_xml("报告.pdf", 6), TS, 4)
check("4 重名(1)大小一致→ok", r and r["status"]=="ok" and os.path.isfile(os.path.join(out,"file","报告.pdf")), str(r))
shutil.rmtree(acc); shutil.rmtree(out)

# 5. 多个同名同大小候选 → ambiguous（精确名不存在，只有(1)(2)）
acc = setup_fake_account([("报告(1).pdf", b"same"), ("报告(2).pdf", b"same")])
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(make_xml("报告.pdf", 4), TS, 5)
check("5 多个候选→ambiguous", r and r["status"]=="ambiguous", str(r))
shutil.rmtree(acc); shutil.rmtree(out)

# 6. 重复发送：同一会话两次归档同一文件，第二次不覆盖
_data6 = b"paper-content-123"
acc = setup_fake_account([("论文.pdf", _data6)])
out = setup_out()
arch = MediaArchiver(acc, out)
r1 = arch.archive_file_from_text(make_xml("论文.pdf", len(_data6)), TS, 10)
r2 = arch.archive_file_from_text(make_xml("论文.pdf", len(_data6)), TS, 11)
check("6a 第一次复制", r1 and r1["status"]=="ok")
check("6b 第二次不覆盖", r2 and r2["src"] != r1["src"], "%s vs %s" % (r1,r2))
if r1 and r2:
    check("6c 两个文件都存在", os.path.isfile(os.path.join(out,"file",os.path.basename(r1["src"])))
          and os.path.isfile(os.path.join(out,"file",os.path.basename(r2["src"]))))
shutil.rmtree(acc); shutil.rmtree(out)

# 7. 非文件类 type=49（链接卡片 type=5）
acc = setup_fake_account([])
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(make_xml("某链接", 0, ftype=5), TS, 7)
check("7 链接卡片不处理", r is None)
shutil.rmtree(acc); shutil.rmtree(out)

# 8. 非法 XML / 缺字段
out = setup_out()
arch = MediaArchiver(setup_fake_account([]), out)
r = arch.archive_file_from_text("not xml at all <<<", TS, 8)
check("8 非法XML→None", r is None)
r2 = arch.archive_file_from_text("<appmsg><type>6</type></appmsg>", TS, 8)
check("8b 缺title→None", r2 is None)

# 9. 中文空格括号文件名
acc = setup_fake_account([("实习 日志(手写).docx", b"doc-content")])
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(make_xml("实习 日志(手写).docx", 11), TS, 9)
check("9 中文空格括号", r and r["status"]=="ok" and os.path.isfile(os.path.join(out,"file","实习 日志(手写).docx")), str(r))
shutil.rmtree(acc); shutil.rmtree(out)

# 10. 路径穿越
acc = setup_fake_account([])
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(make_xml("..\\..\\windows\\system32\\cmd.exe", 100), TS, 10)
# title 里的 ../ 不应逃逸
check("10 路径穿越清洗", r is not None and r["status"]=="missing", str(r))
# 确认没有在 out 外面创建文件
shutil.rmtree(acc); shutil.rmtree(out)

# 11. 非字符串 content
acc = setup_fake_account([])
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(None, TS, 11)
check("11 None content", r is None)
shutil.rmtree(acc); shutil.rmtree(out)

# 12. 大小校验后复制正确性
data = b"0123456789" * 100  # 1000 bytes
acc = setup_fake_account([("数据.csv", data)])
out = setup_out()
arch = MediaArchiver(acc, out)
r = arch.archive_file_from_text(make_xml("数据.csv", 1000), TS, 12)
dst = os.path.join(out, "file", "数据.csv")
check("12 复制后大小一致", r and r["status"]=="ok" and os.path.getsize(dst)==1000)
shutil.rmtree(acc); shutil.rmtree(out)

print("\n结果: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
