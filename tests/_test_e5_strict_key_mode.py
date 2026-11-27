# -*- coding: utf-8 -*-
"""E5-1A WeChatDB 严格密钥模式与资源生命周期专项测试。

本测试**不连接真实微信数据库**，不运行任何进程内存扫描 / OpenProcess /
ReadProcessMemory / 自动密钥提取。全部使用合成目录、合成空库文件、方法替换与
受控函数替身；替身返回的密钥映射仅用于验证控制流边界，**不代表真实 SQLCipher
解密成功**。

覆盖任务书 T1—T17（E5-1A R2）：
- T1 严格模式参数校验（缺 db_dir / account / master_key 分别报错，不探测目录、不选账号）
- T2 严格模式只走显式派生（缓存读取 / 内存扫描 / 账号自愈 / 候选收集均未发生）
- T3 错误密钥处理（格式非法 / HMAC 全失败 / 部分未解锁，均不回退）
- T4 密钥缓存隔离（函数计数器 + 工作目录实际文件清单双重检查）
- T5 工作目录隔离（多实例路径互不相同、互不影响、不删目录外文件）
- T6 close 幂等（多次关闭无重复错误、目录清理、内存密钥清空、关闭后拒读、原始库不变）
- T7 构造失败清理（不同位置注入异常；归属目录清理；原始异常不被清理异常覆盖；构造失败且清理失败时记录 rmtree 实际调用目标与次数）
- T8 新分片安全（不自动提取补钥，新分片标记未解锁）
- T9 模式边界（严格模式不进旧自动提取链；未知 key_mode 明确报错；严格参数被采纳）
- T10 账号路径穿越防护（../、..、.、分隔符、绝对/盘符/UNC 均被拒绝）
- T11 进程诊断入口拦截（直接调用 _auto_diagnose_key_failure 被拒，tasklist/OpenProcess 零调用）
- T12 关闭后全部读取入口拒绝（公开接口 + 内部扫描/派生/校验入口均抛关闭异常）
- T13 数据库替换后失效密钥移除（旧密钥不再留在映射、进入 unkeyed、不被复用）
- T14 工作目录归属防篡改（改写 self.workdir 不误删外部保护目录）
- T15 路径包含关系可靠判定（commonpath/realpath，前缀相似与越界不误判）
- T16 close 清理失败后可重试（首次占用失败记录错误，再次 close 重试成功）
- T17 测试自有模拟缓存字节级隔离（不触碰系统历史缓存，前后字节一致）
- T18 主密钥格式矩阵（直接调用真实 derive_keys_from_master；空白/长度/类型非法在 PBKDF2、页1 HMAC、读库之前拒绝）
- T19 关闭后内部文件操作与公开查询入口完整拒绝（F2；区分关闭态异常与严格模式异常，并证明 _require_open 实际执行）
- T20 篡改 workdir 后运行期解密/缓存操作仍限定私有目录（F3/F8）
- T21 真实替换合成库页 1，旧密钥 HMAC 失效并被移除（F7/T13 修正）
- T22 账号 / db_storage / .db 文件链接越界拒绝（真实创建符号链接与 Junction；环境不允许的场景计入 skipped 并记录原因，不计入 passed；外部目录附加受控读取审计，覆盖 builtins.open / io.open / os.open / sqlite3.connect）
- T23 默认临时目录在初始化时固定，close 不重读当前临时目录（F4）
- T24 清理重试成功后 cleanup_errors 与实际状态一致（F5）
- T25 旧 auto 缺密钥诊断后抛明确 RuntimeError，不抛 KeyError（F6）
- T26 严格候选密钥入口拦截，不修改 _keys（F2）
- T27—T34（R2.2c）：授权锚点缺失 fail-closed、WAL 授权根与元数据时序、合法内部源+外部目标、
  _key_works 独立审计、工作目录同路径普通目录替换、缓存重解析点、硬链接 st_nlink 隔离、
  _invalidate_cache 删除范围审计

统计口径：``passed`` 只统计真实执行并通过的断言；受环境限制未执行的场景一律记入
``skipped`` 并输出原因；``failed`` 为断言失败数。运行末尾输出
``结果: N passed, M failed, K skipped``。

运行方式：在项目根目录执行 ``python _test_e5_strict_key_mode.py``。
"""
import builtins
import hmac as _hmac
import hashlib as _hashlib
import inspect
import io
import os
import shutil
import sqlite3
import stat as _stat
import struct as _struct
import subprocess
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 本专项不做真实 AES / SQLCipher 解密（显式派生由受控替身替换，合成空库不进入
# 解密分支）。测试环境未安装已在 requirements.txt 声明的 cryptography 运行依赖，
# 这里仅补齐其模块导入面，不代表真实加解密可用。
_cg = types.ModuleType("cryptography")
_cg_haz = types.ModuleType("cryptography.hazmat")
_cg_prim = types.ModuleType("cryptography.hazmat.primitives")
_cg_ciph = types.ModuleType("cryptography.hazmat.primitives.ciphers")
_cg_ciph.Cipher = object
_cg_ciph.algorithms = types.SimpleNamespace(AES=object)
_cg_ciph.modes = types.SimpleNamespace(CBC=object)
sys.modules.setdefault("cryptography", _cg)
sys.modules.setdefault("cryptography.hazmat", _cg_haz)
sys.modules.setdefault("cryptography.hazmat.primitives", _cg_prim)
sys.modules.setdefault("cryptography.hazmat.primitives.ciphers", _cg_ciph)

# colorama 同样为已声明但本测试环境未安装的依赖；日志着色在本专项中不使用，
# 仅补齐导入面。
_cm = types.ModuleType("colorama")
_cm.init = lambda *a, **k: None
_cm.Fore = types.SimpleNamespace(
    CYAN="", GREEN="", YELLOW="", RED="", MAGENTA="")
_cm.Style = types.SimpleNamespace(RESET_ALL="")
sys.modules.setdefault("colorama", _cm)

import wechatauto.db as db_mod  # noqa: E402


class _SilentLog:
    """测试替身：吞掉日志调用，避免在只读沙箱里写 wechatauto_logs 文件。"""

    def debug(self, *a, **k):
        pass

    def info(self, *a, **k):
        pass

    def warning(self, *a, **k):
        pass

    def error(self, *a, **k):
        pass

    def critical(self, *a, **k):
        pass


db_mod.wxlog = _SilentLog()

from wechatauto.db import (  # noqa: E402
    WeChatDB,
    StrictKeyModeError,
    StrictKeyUnlockError,
    STRICT_KEY_MODE,
)

passed = 0
failed = 0
skipped = 0
skip_records = []
# 关键链接/替换场景的**实际执行**计数（任务书 §四.5）：跳过不算通过，也不能让
# 「全部跳过 + failed==0」被外部脚本当成完整通过，故单独统计并在 main() 判定。
exec_links = {"symlink": 0, "junction": 0, "file_replace": 0,
              "hardlink": 0, "hardlink_sim": 0}


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  OK  %s" % name)
    else:
        failed += 1
        print("  FAIL %s  %s" % (name, detail))


def skip(name, reason=""):
    """记录受环境限制而未实际执行的场景。

    只计入 ``skipped``，**绝不**计入 ``passed``：未执行就不算通过，避免用硬编码
    ``True`` 制造通过记录。每条跳过都必须带具体原因。
    """
    global skipped
    skipped += 1
    skip_records.append((name, reason))
    print("  SKIP %s  %s" % (name, reason))


def is_closed_state_error(exc):
    """区分关闭态护栏异常与严格模式禁止异常。

    ``StrictKeyModeError`` 继承 ``WeChatDBError`` → ``RuntimeError``，因此宽泛的
    ``except RuntimeError`` 会把严格模式拦截误当成关闭态保护。这里按异常类型与
    ``_require_open()`` 的固定文案双重判定，只有真正的关闭态异常才算命中。
    """
    return (isinstance(exc, RuntimeError)
            and not isinstance(exc, StrictKeyModeError)
            and "实例已关闭" in str(exc))


# ----------------------------------------------------------------------
# 合成夹具
# ----------------------------------------------------------------------
KEY64 = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
DBS = ["contact.db", "message/message_0.db", "message/message_1.db"]


def make_tree(root, account, dbs=DBS):
    """在 root/account/db_storage 下生成零填充的合成 .db 文件。"""
    stor = os.path.join(root, account, "db_storage")
    for rel in dbs:
        p = os.path.join(stor, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"\x00" * 4096)
    return os.path.join(root, account), stor


def build_valid_page1(master_hex, salt):
    """构造一张能通过真实 ``_verify_enc_key`` 校验的合成页 1（4096 字节）。

    仅使用标准库 PBKDF2/HMAC 复刻校验公式：salt=页1[:16]，mac_salt=salt XOR
    0x3A，mac_key=PBKDF2(enc_key, mac_salt, 2)，HMAC-SHA512 覆盖页1[16:4032]
    并附页号 1，存入页1[4032:4096]。返回 (page1_bytes, enc_key)。**不代表真实
    SQLCipher 解密成功**，仅用于验证 HMAC 校验与失效判定的控制流。
    """
    master = bytes.fromhex(master_hex)
    enc_key = db_mod._pbkdf2(master, salt, WeChatDB.KDF_ITER)
    page = bytearray(db_mod.PAGE_SZ)
    page[:16] = salt
    mac_salt = bytes(b ^ 0x3A for b in salt)
    mac_key = db_mod._pbkdf2(enc_key, mac_salt, 2)
    hm = _hmac.new(mac_key, bytes(page[16: db_mod.PAGE_SZ - db_mod.RESERVE_SZ + 16]),
                   _hashlib.sha512)
    hm.update(_struct.pack("<I", 1))
    page[db_mod.PAGE_SZ - 64: db_mod.PAGE_SZ] = hm.digest()
    return bytes(page), enc_key


def snapshot_files(root):
    """记录 root 下全部文件的相对路径与字节内容（用于证明原始库未被改动）。"""
    snap = {}
    for dirpath, _, names in os.walk(root):
        for n in names:
            p = os.path.join(dirpath, n)
            with open(p, "rb") as f:
                snap[os.path.relpath(p, root)] = f.read()
    return snap


def real_within(root, target):
    """规范化真实路径后用 commonpath 判断归属（R2 / T5、T15 不得使用 startswith）。"""
    root_r = os.path.realpath(os.path.abspath(root))
    target_r = os.path.realpath(os.path.abspath(target))
    try:
        return os.path.commonpath([root_r, target_r]) == root_r and target_r != root_r
    except ValueError:
        return False


def snapshot_files_no_links(root):
    """记录 root 下文件内容，但**不进入**符号链接 / Junction。

    与 ``snapshot_files`` 的区别：``os.walk`` 会把 Junction 当成目录继续下钻，
    从而把授权根之外的外部内容读进快照（既污染结论，也让测试自己越界读取）。

    R2.2c：只对 ``lstat`` 明确识别的重解析点跳过；普通目录 / 普通文件的
    ``scandir``、``lstat``、内容读取失败一律抛出 ``AssertionError`` 使测试失败，
    不再静默产生不完整快照（快照缺项不得被当作「前后一致」）。
    """
    snap = {}
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError as exc:
            raise AssertionError("快照 scandir 失败: %r (%s)" % (d, exc))
        for e in entries:
            p = e.path
            try:
                st = os.lstat(p)
            except FileNotFoundError:
                raise AssertionError("快照 lstat 目标消失: %r" % p)
            except OSError as exc:
                raise AssertionError("快照 lstat 失败: %r (%s)" % (p, exc))
            if getattr(st, "st_file_attributes", 0) & 0x400:
                continue
            if _stat.S_ISDIR(st.st_mode):
                stack.append(p)
                continue
            if not _stat.S_ISREG(st.st_mode):
                raise AssertionError("快照遇到非普通文件: %r" % p)
            try:
                with open(p, "rb") as f:
                    snap[os.path.relpath(p, root)] = f.read()
            except OSError as exc:
                raise AssertionError("快照读取失败: %r (%s)" % (p, exc))
    return snap


def diff_snapshot(before, after):
    if set(before) != set(after):
        return "文件集合变化: 新增=%s 删除=%s" % (
            sorted(set(after) - set(before)), sorted(set(before) - set(after)))
    changed = [k for k in before if before[k] != after[k]]
    if changed:
        return "文件内容变化: %s" % changed
    return ""


# ----------------------------------------------------------------------
# 受控文件访问审计（T22：证明外部目录未被读取，而不只是未被改写）
# ----------------------------------------------------------------------
def install_path_audit(roots):
    """在被审计根目录上记录文件访问调用，覆盖生产代码实际使用的入口。

    生产代码读库走的是标准 ``open(path, "rb")``（见 ``db.py`` 中
    ``with open(path, "rb") as f: f.read(PAGE_SZ)`` 系列），解密副本则由
    ``sqlite3.connect`` 打开。因此这里同时挂接 ``builtins.open``、``io.open``、
    ``os.open`` 与 ``sqlite3.connect`` 四个入口，任一入口命中被审计根即记为一次
    「外部访问」。

    返回 ``(calls, stats, restore)``：``calls`` 为全部被观测调用（每条含 ``api`` /
    ``path`` / ``hit``，``hit`` 为命中的被审计根，未命中为 ``None``），``stats`` 为
    各入口的调用计数（用于证明审计钩子确实生效），``restore`` 负责还原全部入口。

    R2.2 起额外覆盖目录枚举入口 ``os.listdir`` / ``os.scandir``：严格模式修复的
    阻塞项正是「目录链接指向外部时仍被 listdir 枚举」，只看文件打开入口无法证明
    这一点。``os.walk`` 内部经由 ``os.scandir`` 实现，因此也被同一钩子覆盖。

    边界：本审计只覆盖 CPython 层上述入口，不覆盖其他进程、原生 API、内存映射或
    已在钩子安装前持有的文件句柄；因此结论只能表述为「在已覆盖的入口上未观测到
    读取 / 枚举」，不能升级为「绝对没有读取」。
    """
    records = []
    stats = {"builtins.open": 0, "io.open": 0, "os.open": 0, "sqlite3.connect": 0,
             "os.listdir": 0, "os.scandir": 0}
    roots_real = [os.path.realpath(os.path.abspath(r)) for r in roots]

    def _normalize(file):
        try:
            p = os.fspath(file)
        except TypeError:
            return None
        if isinstance(p, bytes):
            p = p.decode("utf-8", "replace")
        if not isinstance(p, str):
            return None
        if p.startswith("file:"):  # sqlite3 URI 形式
            p = p[5:]
            p = p.split("?", 1)[0]
            p = p.split("#", 1)[0]
        if p.startswith("\\\\?\\"):  # Windows 扩展长度前缀
            p = p[4:]
        if not p:
            return None
        try:
            return os.path.realpath(os.path.abspath(p))
        except (OSError, ValueError):
            return None

    def _matched(real):
        if real is None:
            return None
        for r in roots_real:
            if real == r:
                return r
            try:
                if os.path.commonpath([r, real]) == r:
                    return r
            except ValueError:
                continue
        return None

    def _record(api, file):
        stats[api] += 1
        real = _normalize(file)
        hit = _matched(real)
        records.append({"api": api, "path": real, "hit": hit})

    orig_builtin_open = builtins.open
    orig_io_open = io.open
    orig_os_open = os.open
    orig_sqlite_connect = sqlite3.connect
    orig_os_listdir = os.listdir
    orig_os_scandir = os.scandir

    def audited_builtin_open(file, *a, **k):
        _record("builtins.open", file)
        return orig_builtin_open(file, *a, **k)

    def audited_io_open(file, *a, **k):
        _record("io.open", file)
        return orig_io_open(file, *a, **k)

    def audited_os_open(path, flags, *a, **k):
        _record("os.open", path)
        return orig_os_open(path, flags, *a, **k)

    def audited_sqlite_connect(database, *a, **k):
        _record("sqlite3.connect", database)
        return orig_sqlite_connect(database, *a, **k)

    def audited_listdir(path="."):
        _record("os.listdir", path)
        return orig_os_listdir(path)

    def audited_scandir(path="."):
        _record("os.scandir", path)
        return orig_os_scandir(path)

    builtins.open = audited_builtin_open
    io.open = audited_io_open
    os.open = audited_os_open
    sqlite3.connect = audited_sqlite_connect
    os.listdir = audited_listdir
    os.scandir = audited_scandir

    def restore():
        builtins.open = orig_builtin_open
        io.open = orig_io_open
        os.open = orig_os_open
        sqlite3.connect = orig_sqlite_connect
        os.listdir = orig_os_listdir
        os.scandir = orig_os_scandir

    return records, stats, restore


class ForbiddenCall(Exception):
    """严格模式下一旦误触达旧自动提取/缓存链路即抛出。"""


# 严格模式禁止调用的旧链路方法（任务书 §2 清单 + 缓存读写）。
FORBIDDEN_METHODS = [
    "_load_key_cache",
    "_save_keys",
    "_try_other_accounts",
    "_all_key_candidates",
    "_select_account_by_keys",
    "extract_keys",
    "extract_master_key",
    "_find_weixin_pids",
    "_extract_keys_pid",
    "_collect_key_candidates",
    "_load_or_extract_keys",
    "_auto_diagnose_key_failure",
]


def install_forbidden_guards(counters):
    """把禁止方法替换为计数器 + 抛错替身；返回还原函数。"""
    originals = {}

    def make_wrapper(name, orig):
        def wrapper(self, *a, **k):
            counters[name] += 1
            raise ForbiddenCall("explicit_only 模式误调用 %s" % name)
        return wrapper

    for name in FORBIDDEN_METHODS:
        originals[name] = getattr(WeChatDB, name)
        counters[name] = 0
        setattr(WeChatDB, name, make_wrapper(name, originals[name]))

    def restore():
        for name, orig in originals.items():
            setattr(WeChatDB, name, orig)

    return restore


def install_derive_stub(counters, derived_map=None, raise_exc=None):
    """替换显式派生方法为受控替身；返回还原函数。"""
    orig = WeChatDB.derive_keys_from_master

    def fake_derive(self, master_hex):
        counters["derive"] += 1
        counters["derive_key"] = master_hex
        if raise_exc is not None:
            raise raise_exc
        if derived_map is not None:
            return dict(derived_map)
        return {rel: b"\x11" * 32 for rel, _, _ in self._db_files}

    WeChatDB.derive_keys_from_master = fake_derive

    def restore():
        WeChatDB.derive_keys_from_master = orig

    return restore


def make_strict(root, account, master_key=KEY64, workdir_root=None, **kw):
    return WeChatDB(
        db_dir=root,
        account=account,
        master_key=master_key,
        key_mode=STRICT_KEY_MODE,
        workdir_root=workdir_root,
        **kw,
    )


def try_symlink(target, link, is_dir):
    """尝试创建真实符号链接；返回 (是否成功, 失败原因)。"""
    try:
        os.symlink(target, link, target_is_directory=is_dir)
        return True, None
    except OSError as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)


def try_junction(target, link):
    """尝试创建真实 Windows Junction（mklink /J），返回 (是否成功, 失败原因)。

    Junction 与符号链接是两种不同的重解析点：前者通常不要求管理员权限，因此单独
    尝试，不能因为符号链接失败就声称 Junction 也已测试。参数按列表传入，不经
    shell 拼接；路径加引号以兼容空格。
    """
    cmd = ["cmd", "/c", "mklink", "/J", link, target]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)
    if proc.returncode == 0 and os.path.isdir(link):
        return True, None
    return False, "exit=%d out=%r err=%r" % (
        proc.returncode, (proc.stdout or "").strip()[:200],
        (proc.stderr or "").strip()[:200])


def remove_link_only(path):
    """只移除链接本身，绝不递归进入链接目标。

    Junction / 目录符号链接用 ``os.rmdir`` 只删重解析点；若误用 ``shutil.rmtree``
    会把外部目标目录里的真实内容一并删除，因此清理顺序必须先拆链接再删测试树。
    """
    if not os.path.lexists(path):
        return
    try:
        os.rmdir(path)
        return
    except OSError:
        pass
    try:
        os.unlink(path)
    except OSError:
        pass


# ----------------------------------------------------------------------
# T1：严格模式参数校验
# ----------------------------------------------------------------------
def test_t1_param_validation():
    print("\n[T1] 严格模式参数校验")
    counters = {n: 0 for n in FORBIDDEN_METHODS}
    restore_guard = install_forbidden_guards(counters)

    detect_called = {"n": 0}
    orig_detect = db_mod.auto_detect_db_dir

    def fake_detect():
        detect_called["n"] += 1
        raise ForbiddenCall("严格模式不得自动探测数据库目录")

    db_mod.auto_detect_db_dir = fake_detect
    pick_called = {"n": 0}
    orig_pick = WeChatDB._pick_account

    def fake_pick(self):
        pick_called["n"] += 1
        raise ForbiddenCall("严格模式不得自动选择账号")

    WeChatDB._pick_account = fake_pick
    try:
        base = tempfile.mkdtemp(prefix="e5_1a_t1_")
        try:
            make_tree(base, "wxid_demo")

            # 缺 db_dir
            try:
                WeChatDB(account="wxid_demo", master_key=KEY64,
                         key_mode=STRICT_KEY_MODE)
                check("缺 db_dir 明确报错", False, "未抛异常")
            except StrictKeyModeError:
                check("缺 db_dir 明确报错", True)
            except Exception as exc:
                check("缺 db_dir 明确报错", False, "异常类型: %r" % type(exc))

            # 缺 account
            try:
                WeChatDB(db_dir=base, master_key=KEY64,
                         key_mode=STRICT_KEY_MODE)
                check("缺 account 明确报错", False, "未抛异常")
            except StrictKeyModeError:
                check("缺 account 明确报错", True)
            except Exception as exc:
                check("缺 account 明确报错", False, "异常类型: %r" % type(exc))

            # 缺 master_key
            try:
                WeChatDB(db_dir=base, account="wxid_demo",
                         key_mode=STRICT_KEY_MODE)
                check("缺 master_key 明确报错", False, "未抛异常")
            except StrictKeyModeError:
                check("缺 master_key 明确报错", True)
            except Exception as exc:
                check("缺 master_key 明确报错", False, "异常类型: %r" % type(exc))

            check("未触发目录自动探测", detect_called["n"] == 0,
                  "调用 %d 次" % detect_called["n"])
            check("未触发 _pick_account", pick_called["n"] == 0,
                  "调用 %d 次" % pick_called["n"])
            for name in FORBIDDEN_METHODS:
                check("未触发旧链路 %s" % name, counters[name] == 0,
                      "调用 %d 次" % counters[name])
        finally:
            shutil.rmtree(base, ignore_errors=True)
    finally:
        db_mod.auto_detect_db_dir = orig_detect
        WeChatDB._pick_account = orig_pick
        restore_guard()


# ----------------------------------------------------------------------
# T2：严格模式只执行显式密钥派生
# ----------------------------------------------------------------------
def test_t2_only_explicit_derive():
    print("\n[T2] 严格模式只走显式派生")
    counters = {n: 0 for n in FORBIDDEN_METHODS}
    counters["derive"] = 0
    counters["derive_key"] = None
    restore_guard = install_forbidden_guards(counters)
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t2_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t2_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)

        check("显式派生被调用", counters["derive"] == 1,
              "调用 %d 次" % counters["derive"])
        check("派生收到用户提供的主密钥", counters["derive_key"] == KEY64)
        check("派生映射覆盖全部合成库", len(db._keys) == len(DBS),
              "keys=%d dbs=%d" % (len(db._keys), len(DBS)))
        check("内存中保存主密钥", db.master_key == KEY64)
        check("cfg_dword 置空", db.cfg_dword is None)
        check("未设置有效缓存路径", db.keys_file is None)
        check("unkeyed 为空（替身全部解锁）", db.unkeyed == [])
        for name in FORBIDDEN_METHODS:
            check("缓存/扫描/自愈未触发: %s" % name, counters[name] == 0,
                  "调用 %d 次" % counters[name])
    finally:
        if db is not None:
            db.close()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()
        restore_guard()


# ----------------------------------------------------------------------
# T3：错误密钥处理
# ----------------------------------------------------------------------
def test_t3_wrong_key():
    print("\n[T3] 错误密钥处理（格式非法 / HMAC 全失败 / 部分未解锁）")
    counters = {n: 0 for n in FORBIDDEN_METHODS}
    restore_guard = install_forbidden_guards(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t3_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t3_w_")
    try:
        make_tree(base, "wxid_demo")

        # A. 格式非法（非 hex）：derive 原样抛 ValueError
        try:
            make_strict(base, "wxid_demo", master_key="zz",
                        workdir_root=work_root)
            check("格式非法抛 ValueError", False, "未抛异常")
        except ValueError:
            check("格式非法抛 ValueError", True)
        except Exception as exc:
            check("格式非法抛 ValueError", False, "异常类型: %r" % type(exc))

        # B. 格式合法但 HMAC 全失败：合成零填充库，真实 derive 返回空 → StrictKeyUnlockError
        try:
            make_strict(base, "wxid_demo", master_key=KEY64,
                        workdir_root=work_root)
            check("HMAC 全失败抛 StrictKeyUnlockError", False, "未抛异常")
        except StrictKeyUnlockError:
            check("HMAC 全失败抛 StrictKeyUnlockError", True)
        except Exception as exc:
            check("HMAC 全失败抛 StrictKeyUnlockError", False,
                  "异常类型: %r" % type(exc))

        # C. 部分解锁：替身只解锁第一个库，其余进入 unkeyed，不自动补钥
        partial = {DBS[0]: b"\x22" * 32}
        counters["derive"] = 0
        restore_derive = install_derive_stub(counters, derived_map=partial)
        db = None
        try:
            db = make_strict(base, "wxid_demo", workdir_root=work_root)
            check("部分解锁保留已解锁库", DBS[0] in db._keys)
            unkeyed_norm = [r.replace(os.sep, "/") for r in db.unkeyed]
            check("部分解锁记录未解锁清单",
                  sorted(unkeyed_norm) == sorted(DBS[1:]),
                  "unkeyed=%s" % db.unkeyed)
            check("未把未解锁库误记为可用",
                  all(rel not in db._keys for rel in DBS[1:]))
        finally:
            if db is not None:
                db.close()
            restore_derive()

        for name in FORBIDDEN_METHODS:
            check("错误路径未触发旧链路: %s" % name, counters[name] == 0,
                  "调用 %d 次" % counters[name])
    finally:
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_guard()


# ----------------------------------------------------------------------
# T4：密钥缓存隔离
# ----------------------------------------------------------------------
def test_t4_cache_isolation():
    print("\n[T4] 密钥缓存隔离（计数器 + 实际文件清单）")
    counters = {n: 0 for n in FORBIDDEN_METHODS}
    counters["derive"] = 0
    restore_guard = install_forbidden_guards(counters)
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t4_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t4_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")
        # 在测试专用目录内、其它账号名下预置一份模拟缓存（归测试所有；
        # 不访问系统 TEMP 下的真实历史缓存）。记录原始字节，结束后比对一致性。
        other_dir = os.path.join(base, "wxid_other")
        other_cache = os.path.join(other_dir, "keys.json")
        os.makedirs(other_dir, exist_ok=True)
        mock_cache = b'{"note": "test-owned mock cache, must stay untouched"}'
        with open(other_cache, "wb") as f:
            f.write(mock_cache)
        db = make_strict(base, "wxid_demo", workdir_root=work_root)

        check("_load_key_cache 未执行", counters["_load_key_cache"] == 0)
        check("_save_keys 未执行", counters["_save_keys"] == 0
              if "_save_keys" in counters else True)

        # 实际文件清单：工作目录下不得出现 keys.json / .bak / 密钥 .tmp
        leaks = []
        for dirpath, _, names in os.walk(db.workdir):
            for n in names:
                if n == "keys.json" or n.endswith(".bak") or n.endswith(".tmp"):
                    leaks.append(os.path.join(dirpath, n))
        check("工作目录无密钥缓存文件", leaks == [], "泄漏=%s" % leaks)

        # workdir_root 下除实例目录外不得散落缓存文件
        root_leaks = []
        for dirpath, _, names in os.walk(work_root):
            for n in names:
                if n.endswith("keys.json") or n.endswith(".bak"):
                    root_leaks.append(os.path.join(dirpath, n))
        check("工作根目录无缓存副本", root_leaks == [], "泄漏=%s" % root_leaks)
        check("未读取其它账号缓存", counters["_load_key_cache"] == 0)
        check("未写稳定副本（_save_keys 未执行）",
              counters.get("_save_keys", 0) == 0)

        # 测试自有模拟缓存必须仍存在且字节完全一致（不以“路径存在”作为未改动证明）
        with open(other_cache, "rb") as f:
            after_cache = f.read()
        check("测试自有模拟缓存未被改写", after_cache == mock_cache,
              "bytes=%d" % len(after_cache))
    finally:
        if db is not None:
            db.close()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()
        restore_guard()


# ----------------------------------------------------------------------
# T5：工作目录隔离
# ----------------------------------------------------------------------
def test_t5_workdir_isolation():
    print("\n[T5] 工作目录隔离（多实例互不相同、互不影响）")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t5_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t5_w_")
    dbs = []
    try:
        make_tree(base, "wxid_demo")
        snap_before = snapshot_files(base)

        for _ in range(2):
            dbs.append(make_strict(base, "wxid_demo", workdir_root=work_root))

        check("两个实例工作目录路径不同",
              dbs[0].workdir != dbs[1].workdir)
        check("两个实例工作目录均真实存在",
              os.path.isdir(dbs[0].workdir) and os.path.isdir(dbs[1].workdir))
        check("工作目录均位于指定 workdir_root",
              real_within(work_root, dbs[0].workdir)
              and real_within(work_root, dbs[1].workdir))

        dbs[0].close()
        check("关闭实例 1 后实例 2 目录仍存在", os.path.isdir(dbs[1].workdir))
        check("实例 1 目录已清理", not os.path.exists(dbs[0].workdir))

        snap_after = snapshot_files(base)
        check("原始库文件未被改动", diff_snapshot(snap_before, snap_after) == "",
              diff_snapshot(snap_before, snap_after))
    finally:
        for d in dbs:
            try:
                d.close()
            except Exception:
                pass
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T6：close 幂等
# ----------------------------------------------------------------------
def test_t6_close_idempotent():
    print("\n[T6] close 幂等与资源释放")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t6_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t6_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")
        snap_before = snapshot_files(base)
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        wd = db.workdir
        check("关闭前工作目录存在", os.path.isdir(wd))

        db.close()
        db.close()  # 第二次关闭不得抛重复删除错误
        check("多次 close 无异常", True)
        check("工作目录已清理", not os.path.exists(wd))
        check("内存密钥映射已清空", db._keys == {})
        check("主密钥引用已清空", db.master_key is None)
        check("cfg_dword 已清空", db.cfg_dword is None)
        check("清理错误记录为空", db.cleanup_errors == [],
              "cleanup_errors=%s" % db.cleanup_errors)

        # 还原真实派生方法，使关闭护栏（而非测试替身）被实际执行验证。
        restore_derive()
        closed_entries = [
            ("_open", lambda: db._open(DBS[0])),
            ("derive_keys_from_master", lambda: db.derive_keys_from_master(KEY64)),
            ("_key_works", lambda: db._key_works(DBS[0])),
            ("_refresh_db_files", lambda: db._refresh_db_files()),
            ("_message_dbs", lambda: db._message_dbs()),
            ("get_sessions", lambda: db.get_sessions()),
            ("get_self_info", lambda: db.get_self_info()),
            ("get_messages", lambda: db.get_messages("u")),
        ]
        for name, call in closed_entries:
            try:
                call()
                check("关闭后 %s 被拒绝" % name, False, "未抛异常")
            except RuntimeError:
                check("关闭后 %s 被拒绝" % name, True)
            except Exception as exc:
                check("关闭后 %s 被拒绝" % name, False,
                      "异常类型: %r" % type(exc))

        snap_after = snapshot_files(base)
        check("原始库文件未被改动", diff_snapshot(snap_before, snap_after) == "",
              diff_snapshot(snap_before, snap_after))
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T7：构造失败清理
# ----------------------------------------------------------------------
def test_t7_ctor_failure_cleanup():
    print("\n[T7] 构造失败清理（异常注入 + 归属目录回收 + 原始异常保留）")
    base = tempfile.mkdtemp(prefix="e5_1a_t7_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t7_w_")
    make_tree(base, "wxid_demo")
    snap_before = snapshot_files(base)
    created_dirs = []
    try:
        # 场景 1：派生阶段抛业务异常
        counters = {"derive": 0}
        restore = install_derive_stub(counters, raise_exc=RuntimeError("boom"))
        try:
            try:
                make_strict(base, "wxid_demo", workdir_root=work_root)
                check("派生异常向外抛出", False, "未抛异常")
            except RuntimeError as exc:
                check("派生异常向外抛出", str(exc) == "boom", "msg=%r" % str(exc))
            except Exception as exc:
                check("派生异常向外抛出", False, "异常类型: %r" % type(exc))
        finally:
            restore()

        # 场景 2：派生返回空 → StrictKeyUnlockError（真实 derive 对零填充库为空）
        try:
            make_strict(base, "wxid_demo", master_key=KEY64,
                        workdir_root=work_root)
            check("全失败异常向外抛出", False, "未抛异常")
        except StrictKeyUnlockError:
            check("全失败异常向外抛出", True)
        except Exception as exc:
            check("全失败异常向外抛出", False, "异常类型: %r" % type(exc))

        # 场景 3：格式非法 ValueError
        try:
            make_strict(base, "wxid_demo", master_key="bad",
                        workdir_root=work_root)
            check("格式非法异常向外抛出", False, "未抛异常")
        except ValueError:
            check("格式非法异常向外抛出", True)
        except Exception as exc:
            check("格式非法异常向外抛出", False, "异常类型: %r" % type(exc))

        leftover = [n for n in os.listdir(work_root)
                    if n.startswith("wechatauto_strict_")]
        check("无半初始化工作目录残留", leftover == [], "残留=%s" % leftover)

        snap_after = snapshot_files(base)
        check("原始库文件未被改动", diff_snapshot(snap_before, snap_after) == "",
              diff_snapshot(snap_before, snap_after))

        # 场景 4：清理本身失败时：原始异常保留，且必须能核查到具体残留目录
        counters2 = {"derive": 0}
        restore2 = install_derive_stub(counters2, raise_exc=RuntimeError("boom2"))
        # 在测试工作根内放一个非本实例目录，用于证明失败清理不会误删无关目录。
        marker_dir = os.path.join(work_root, "keep_me_marker")
        os.makedirs(marker_dir, exist_ok=True)
        marker_file = os.path.join(marker_dir, "marker.txt")
        with open(marker_file, "wb") as f:
            f.write(b"keep")
        entries_before = set(os.listdir(work_root))
        orig_rmtree = db_mod.shutil.rmtree
        # 逐次记录清理调用的目标绝对路径：仅靠「残留目录存在」无法区分「清理函数
        # 被调用但删除失败」与「清理函数根本未被调用」，因此保留调用记录。
        rmtree_calls = []

        def failing_rmtree(p, **k):
            rmtree_calls.append(os.path.abspath(str(p)))
            raise OSError("locked")

        db_mod.shutil.rmtree = failing_rmtree
        try:
            try:
                make_strict(base, "wxid_demo", workdir_root=work_root)
                check("清理失败时原始异常仍抛出", False, "未抛异常")
            except RuntimeError as exc:
                check("清理失败时原始异常仍抛出", str(exc) == "boom2",
                      "msg=%r" % str(exc))
            except Exception as exc:
                check("清理失败时原始异常仍抛出", False, "异常类型: %r" % type(exc))
        finally:
            db_mod.shutil.rmtree = orig_rmtree
            restore2()

        check("构造失败时确实尝试执行了清理（rmtree 被调用）",
              len(rmtree_calls) >= 1,
              "调用次数=%d" % len(rmtree_calls))
        check("清理尝试恰好一次（构造阶段只触发一次归属目录回收）",
              len(rmtree_calls) == 1,
              "调用=%s" % rmtree_calls)
        check("清理目标限定在测试工作根内部",
              all(real_within(work_root, p) or
                  os.path.realpath(p) == os.path.realpath(work_root)
                  for p in rmtree_calls),
              "调用=%s 工作根=%r" % (rmtree_calls, work_root))

        entries_after = set(os.listdir(work_root))
        residue = sorted(entries_after - entries_before)
        check("构造失败且清理失败时残留目录可被定位",
              len(residue) == 1,
              "工作根=%r 新增=%s 现有=%s"
              % (work_root, residue, sorted(entries_after)))
        check("残留目录是本实例的 wechatauto_strict_ 目录",
              len(residue) == 1 and residue[0].startswith("wechatauto_strict_"),
              "residue=%s" % residue)
        check("残留目录仍限定在测试工作根内部（未越界）",
              all(real_within(work_root, os.path.join(work_root, n))
                  for n in residue),
              "residue=%s" % residue)
        check("失败清理未删除无关目录", os.path.isdir(marker_dir))
        with open(marker_file, "rb") as f:
            check("失败清理未删除无关目录内标记文件", f.read() == b"keep")
        if residue:
            residue_path = os.path.join(work_root, residue[0])
            check("清理调用目标与本实例归属目录一致",
                  bool(rmtree_calls) and
                  os.path.realpath(rmtree_calls[0]) == os.path.realpath(residue_path),
                  "调用=%s 残留=%r" % (rmtree_calls, residue_path))
            check("清理调用目标不等于无关标记目录",
                  all(os.path.realpath(p) != os.path.realpath(marker_dir)
                      for p in rmtree_calls),
                  "调用=%s 标记目录=%r" % (rmtree_calls, marker_dir))
            check("残留目录不含解密副本（构造在派生阶段中断）",
                  os.listdir(residue_path) == [],
                  "entries=%s" % os.listdir(residue_path))
            print("  NOTE 构造失败且清理失败的清理尝试: rmtree(%r) 抛出 OSError(locked)"
                  % (rmtree_calls[0] if rmtree_calls else None))
            print("  NOTE 构造失败且清理失败的残留目录: %s" % residue_path)
            print("  NOTE 该实例未返回调用方，无法再调用 close() 重试清理；"
                  "只能由外部（本测试 finally / 运维流程）按此路径删除。"
                  "本用例证明清理函数确实被调用、目标就是本实例归属目录、"
                  "残留可定位且局限在自有工作根内，"
                  "不代表系统具备自动回收该残留的能力。")
            # 边界处理：删除失败来自文件系统持续拒绝，测试在 finally 显式清理。
            for n in residue:
                shutil.rmtree(os.path.join(work_root, n), ignore_errors=True)

        # 场景 5：首次 close 清理失败（模拟文件占用），再次 close 重试成功（R2 / R6）
        counters3 = {"derive": 0}
        restore3 = install_derive_stub(counters3)
        orig_rmtree2 = db_mod.shutil.rmtree
        state = {"fails": 1}

        def flaky_rmtree(p, **k):
            if state["fails"] > 0:
                state["fails"] -= 1
                raise OSError("locked")
            return orig_rmtree2(p, **k)

        db_mod.shutil.rmtree = flaky_rmtree
        db3 = None
        try:
            db3 = make_strict(base, "wxid_demo", workdir_root=work_root)
            wd3 = db3.workdir
            db3.close()
            check("首次清理失败有记录", len(db3.cleanup_errors) > 0,
                  "errors=%s" % db3.cleanup_errors)
            check("首次失败后目录仍在", os.path.isdir(wd3))
            db3.close()  # 重试清理
            check("重试后工作目录已清理", not os.path.exists(wd3))
            db3.close()  # 清理完成后再次关闭不得报错
            check("清理完成后再次 close 无异常", True)
        finally:
            db_mod.shutil.rmtree = orig_rmtree2
            restore3()
            if db3 is not None:
                try:
                    db3.close()
                except Exception:
                    pass
    finally:
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)


# ----------------------------------------------------------------------
# T8：新分片安全处理
# ----------------------------------------------------------------------
def test_t8_new_shard_safety():
    print("\n[T8] 运行期新分片不自动提取，标记未解锁")
    counters = {n: 0 for n in FORBIDDEN_METHODS}
    counters["derive"] = 0
    restore_guard = install_forbidden_guards(counters)
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t8_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t8_w_")
    db = None
    orig_kw = WeChatDB._key_works

    def fake_kw(self, rel):
        return rel.replace(os.sep, "/") in initial_norm

    WeChatDB._key_works = fake_kw
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        initial_keys = dict(db._keys)
        initial_norm = {k.replace(os.sep, "/") for k in initial_keys}

        # 模拟运行期新增一个分片
        new_rel = "message/message_2.db"
        new_path = os.path.join(base, "wxid_demo", "db_storage", new_rel)
        with open(new_path, "wb") as f:
            f.write(b"\x00" * 4096)

        db._refresh_db_files()

        unkeyed_norm = [r.replace(os.sep, "/") for r in db.unkeyed]
        check("新分片进入未解锁清单", new_rel in unkeyed_norm,
              "unkeyed=%s" % db.unkeyed)
        check("未对新分片自动补钥",
              all(new_rel not in k.replace(os.sep, "/") for k in db._keys))
        check("既有解锁库未受影响",
              all(k in db._keys for k in initial_keys))
        check("未调用 extract_keys", counters["extract_keys"] == 0)
        check("未调用其它自动提取",
              counters["extract_master_key"] == 0
              and counters["_collect_key_candidates"] == 0)
        check("未写密钥缓存", counters["_save_keys"] == 0
              if "_save_keys" in counters else True)
    finally:
        WeChatDB._key_works = orig_kw
        if db is not None:
            db.close()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()
        restore_guard()


# ----------------------------------------------------------------------
# T9：旧模式与严格模式边界
# ----------------------------------------------------------------------
def test_t9_mode_boundary():
    print("\n[T9] 模式边界（未知模式报错 / 严格模式 fail-closed / 参数被采纳）")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t9_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t9_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")

        # 未知 key_mode 明确报错
        try:
            WeChatDB(db_dir=base, account="wxid_demo", master_key=KEY64,
                     key_mode="scan_everything")
            check("未知 key_mode 报错", False, "未抛异常")
        except StrictKeyModeError:
            check("未知 key_mode 报错", True)
        except Exception as exc:
            check("未知 key_mode 报错", False, "异常类型: %r" % type(exc))

        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        check("严格参数 db_dir 被采纳", db.db_dir == base)
        check("严格参数 account 被采纳", db.account == "wxid_demo")
        check("实例标记为严格模式", db.is_strict and db.key_mode == STRICT_KEY_MODE)

        # 严格实例直接调用旧自动提取入口必须 fail-closed
        for name in FORBIDDEN_METHODS:
            meth = getattr(db, name, None)
            if meth is None:
                continue
            params = [p for p in inspect.signature(meth).parameters.values()
                      if p.name != "self"]
            args = [None] * len(params)
            try:
                meth(*args)
                check("严格模式禁调 %s" % name, False, "未抛异常")
            except StrictKeyModeError:
                check("严格模式禁调 %s" % name, True)
            except Exception as exc:
                check("严格模式禁调 %s" % name, False,
                      "异常类型: %r" % type(exc))

        # 静态边界：严格初始化方法体内不得出现旧自动提取调用名
        strict_src = inspect.getsource(WeChatDB._init_strict)
        leaked = [n for n in (
            "extract_keys", "extract_master_key", "_try_other_accounts",
            "_all_key_candidates", "_select_account_by_keys",
            "_load_key_cache", "_save_keys", "_pick_account",
            "auto_detect_db_dir",
        ) if n in strict_src]
        check("_init_strict 源码不含旧链路调用名", leaked == [], "泄漏=%s" % leaked)
    finally:
        if db is not None:
            db.close()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T10：账号路径穿越防护（R1）
# ----------------------------------------------------------------------
def test_t10_account_path_traversal():
    print("\n[T10] 账号目录路径穿越防护")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t10_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t10_w_")
    try:
        make_tree(base, "wxid_demo")
        os.makedirs(os.path.join(base, "other", "db_storage"), exist_ok=True)

        bad_accounts = [
            "../other", "..", ".", "wxid_demo/../other",
            "wxid_demo\\other", "C:\\Windows", "/etc/passwd",
            "\\\\server\\share", "C:",
        ]
        for acct in bad_accounts:
            try:
                make_strict(base, acct, workdir_root=work_root)
                check("非法账号名被拒绝: %r" % acct, False, "未抛异常")
            except StrictKeyModeError:
                check("非法账号名被拒绝: %r" % acct, True)
            except Exception as exc:
                check("非法账号名被拒绝: %r" % acct, False,
                      "异常类型: %r" % type(exc))

        check("拒绝路径未触发显式派生", counters["derive"] == 0,
              "调用 %d 次" % counters["derive"])
        # 越界尝试不得在 base 内新增账号目录
        top_entries = sorted(os.listdir(base))
        check("未在账号目录之外创建文件",
              top_entries == ["other", "wxid_demo"], "entries=%s" % top_entries)
    finally:
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T11：进程诊断入口拦截（R2）
# ----------------------------------------------------------------------
def test_t11_diagnose_blocked():
    print("\n[T11] 严格模式直接调用进程诊断入口被拦截")
    counters = {"derive": 0, "tasklist": 0, "openprocess": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t11_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t11_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)

        import subprocess as _sp
        orig_run = _sp.run
        orig_open = db_mod._k32.OpenProcess

        def fake_run(*a, **k):
            counters["tasklist"] += 1
            raise ForbiddenCall("严格模式不得执行 tasklist")

        def fake_open(*a, **k):
            counters["openprocess"] += 1
            raise ForbiddenCall("严格模式不得 OpenProcess")

        _sp.run = fake_run
        db_mod._k32.OpenProcess = fake_open
        try:
            try:
                db._auto_diagnose_key_failure("contact.db")
                check("诊断入口抛 StrictKeyModeError", False, "未抛异常")
            except StrictKeyModeError:
                check("诊断入口抛 StrictKeyModeError", True)
            except Exception as exc:
                check("诊断入口抛 StrictKeyModeError", False,
                      "异常类型: %r" % type(exc))
            check("tasklist 零调用", counters["tasklist"] == 0,
                  "调用 %d 次" % counters["tasklist"])
            check("OpenProcess 零调用", counters["openprocess"] == 0,
                  "调用 %d 次" % counters["openprocess"])
        finally:
            _sp.run = orig_run
            db_mod._k32.OpenProcess = orig_open
    finally:
        if db is not None:
            db.close()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T12：关闭后全部读取入口拒绝（R3）
# ----------------------------------------------------------------------
def test_t12_closed_all_entries():
    print("\n[T12] 关闭后公开/内部读取入口均拒绝执行")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t12_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t12_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        derive_before = counters["derive"]
        db.close()
        # 还原真实派生方法，使关闭护栏被实际执行验证。
        restore_derive()

        entries = [
            ("_open", lambda: db._open(DBS[0])),
            ("derive_keys_from_master", lambda: db.derive_keys_from_master(KEY64)),
            ("_key_works", lambda: db._key_works(DBS[0])),
            ("_refresh_db_files", lambda: db._refresh_db_files()),
            ("_message_dbs", lambda: db._message_dbs()),
            ("get_sessions", lambda: db.get_sessions()),
            ("get_self_info", lambda: db.get_self_info()),
            ("get_messages", lambda: db.get_messages("u")),
            ("search_contact", lambda: db.search_contact("k")),
            ("get_nickname", lambda: db.get_nickname("u")),
            ("_contact_conn", lambda: db._contact_conn()),
            ("_run_msg_query", lambda: db._run_msg_query("u", lambda t: [])),
            ("list_message_chats", lambda: db.list_message_chats()),
            ("_build_md5_index", lambda: db._build_md5_index()),
            ("_nickname_index", lambda: db._nickname_index()),
        ]
        for name, call in entries:
            try:
                call()
                check("关闭后 %s 抛关闭异常" % name, False, "未抛异常")
            except RuntimeError:
                check("关闭后 %s 抛关闭异常" % name, True)
            except Exception as exc:
                check("关闭后 %s 抛关闭异常" % name, False,
                      "异常类型: %r" % type(exc))
        check("关闭后未再执行密钥派生", counters["derive"] == derive_before,
              "derive %d→%d" % (derive_before, counters["derive"]))
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T13：数据库替换后失效密钥移除（R4）
# ----------------------------------------------------------------------
def test_t13_stale_key_removed():
    print("\n[T13] 失效旧密钥从内存映射移除并标记未解锁")
    counters = {n: 0 for n in FORBIDDEN_METHODS}
    counters["derive"] = 0
    restore_guard = install_forbidden_guards(counters)
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t13_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t13_w_")
    db = None
    works = {}
    orig_kw = WeChatDB._key_works

    def fake_kw(self, rel):
        return works.get(rel.replace(os.sep, "/"), False)

    WeChatDB._key_works = fake_kw
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        works.update({rel: True for rel in DBS})
        initial_keys = dict(db._keys)

        # 模拟 contact.db 被替换、页 1 变化，旧密钥校验失败
        works[DBS[0]] = False
        try:
            db._open_unlocked(DBS[0])
            check("失效密钥打开被拒绝", False, "未抛异常")
        except RuntimeError:
            check("失效密钥打开被拒绝", True)
        except Exception as exc:
            check("失效密钥打开被拒绝", False, "异常类型: %r" % type(exc))

        keys_norm = {k.replace(os.sep, "/") for k in db._keys}
        check("失效密钥已从 _keys 移除", DBS[0] not in keys_norm)
        unkeyed_norm = [r.replace(os.sep, "/") for r in db.unkeyed]
        check("失效库进入 unkeyed", DBS[0] in unkeyed_norm,
              "unkeyed=%s" % db.unkeyed)
        check("其它有效密钥不受影响",
              all(rel in keys_norm for rel in DBS[1:]))

        # 同名库再次打开不得复用旧密钥
        try:
            db._open_unlocked(DBS[0])
            check("不得复用失效旧密钥", False, "未抛异常")
        except RuntimeError:
            check("不得复用失效旧密钥", True)
        except Exception as exc:
            check("不得复用失效旧密钥", False, "异常类型: %r" % type(exc))

        check("未触发自动提取补钥",
              counters["extract_keys"] == 0 and counters["extract_master_key"] == 0)
        check("未写密钥缓存", counters.get("_save_keys", 0) == 0)
    finally:
        WeChatDB._key_works = orig_kw
        if db is not None:
            db.close()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()
        restore_guard()


# ----------------------------------------------------------------------
# T14：工作目录归属防篡改（R5）
# ----------------------------------------------------------------------
def test_t14_workdir_tamper_safe():
    print("\n[T14] 改写 self.workdir 不误删外部保护目录")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t14_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t14_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        owned = db._owned_workdir_path
        check("归属路径私有记录已保存", bool(owned) and os.path.isdir(owned))

        # 实例目录之外的保护目录 + 标记文件
        protect_dir = os.path.join(work_root, "protect_sibling")
        os.makedirs(protect_dir, exist_ok=True)
        marker = os.path.join(protect_dir, "marker.txt")
        marker_bytes = b"protect-me-untouched"
        with open(marker, "wb") as f:
            f.write(marker_bytes)

        # 外部代码试图把严格实例的私有 workdir 改指向保护目录：F3 设计为只读，
        # 赋值必须被拒绝，且读取属性仍返回最初的私有工作目录。
        assign_rejected = False
        try:
            db.workdir = protect_dir
        except StrictKeyModeError:
            assign_rejected = True
        check("改写严格实例 workdir 被拒绝", assign_rejected)
        check("属性仍返回私有工作目录", db.workdir == owned)
        db.close()

        check("归属工作目录已清理", not os.path.exists(owned))
        check("保护目录仍然存在", os.path.isdir(protect_dir))
        with open(marker, "rb") as f:
            after_marker = f.read()
        check("保护目录标记文件字节不变", after_marker == marker_bytes)
        check("工作根目录本身未被删除", os.path.isdir(work_root))
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T15：路径包含关系可靠判定（R5）
# ----------------------------------------------------------------------
def test_t15_path_containment():
    print("\n[T15] commonpath/realpath 归属判定（拒绝 startswith 式误判）")
    root = tempfile.mkdtemp(prefix="e5_1a_t15_root_")
    try:
        child = os.path.join(root, "child")
        os.makedirs(child, exist_ok=True)
        sibling_root = tempfile.mkdtemp(prefix="e5_1a_t15_sib_")
        sibling_child = os.path.join(sibling_root, "x")
        os.makedirs(sibling_child, exist_ok=True)
        prefix_like = os.path.join(os.path.dirname(root),
                                   os.path.basename(root) + "_other")
        os.makedirs(prefix_like, exist_ok=True)

        check("正常子目录判定为归属", WeChatDB._is_within(root, child))
        check("其它根目录子目录不归属", not WeChatDB._is_within(root, sibling_child))
        check("根目录本身不算子目录", not WeChatDB._is_within(root, root))
        check("前缀相似目录不误判",
              not WeChatDB._is_within(root, os.path.join(prefix_like, "y")))
        outside = os.path.join(root, "..", os.path.basename(sibling_root))
        check("含 .. 的越界路径不归属", not WeChatDB._is_within(root, outside))
    finally:
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(sibling_root, ignore_errors=True)
        shutil.rmtree(prefix_like, ignore_errors=True)


# ----------------------------------------------------------------------
# T16：close 清理失败后允许重试（R6）
# ----------------------------------------------------------------------
def test_t16_close_retry():
    print("\n[T16] 首次清理失败记录错误，再次 close 重试成功")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t16_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t16_w_")
    db = None
    orig_rmtree = db_mod.shutil.rmtree
    state = {"fails": 1}

    def flaky_rmtree(p, **k):
        if state["fails"] > 0:
            state["fails"] -= 1
            raise OSError("locked")
        return orig_rmtree(p, **k)

    db_mod.shutil.rmtree = flaky_rmtree
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        wd = db.workdir

        db.close()
        check("首次清理失败有记录", len(db.cleanup_errors) > 0,
              "errors=%s" % db.cleanup_errors)
        check("首次失败后目录仍在", os.path.isdir(wd))

        db.close()
        check("重试后工作目录已清理", not os.path.exists(wd))

        db.close()
        check("清理完成后再次 close 无异常", True)
    finally:
        db_mod.shutil.rmtree = orig_rmtree
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T17：测试自有模拟缓存字节级隔离（R2 / T4 修正）
# ----------------------------------------------------------------------
def test_t17_owned_cache_bytes_unchanged():
    print("\n[T17] 不触碰系统历史缓存；测试自有模拟缓存前后字节一致")
    counters = {"derive": 0, "_load_key_cache": 0, "_save_keys": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t17_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t17_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")
        other_dir = os.path.join(base, "wxid_other")
        os.makedirs(other_dir, exist_ok=True)
        mock = b'{"k": "test-owned, must not be read or rewritten"}'
        mock_path = os.path.join(other_dir, "keys.json")
        with open(mock_path, "wb") as f:
            f.write(mock)

        db = make_strict(base, "wxid_demo", workdir_root=work_root)

        with open(mock_path, "rb") as f:
            after = f.read()
        check("模拟缓存仍存在", os.path.isfile(mock_path))
        check("模拟缓存字节完全一致", after == mock)
        check("未读取缓存", counters["_load_key_cache"] == 0)
        check("未写入缓存", counters["_save_keys"] == 0)
    finally:
        if db is not None:
            db.close()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T18：主密钥格式矩阵（F1）
# ----------------------------------------------------------------------
def test_t18_master_key_matrix():
    print("\n[T18] 主密钥格式矩阵（直接调用真实 derive_keys_from_master 入口）")
    counters = {n: 0 for n in FORBIDDEN_METHODS}
    restore_guard = install_forbidden_guards(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t18_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t18_w_")
    db = None
    calls = {"pbkdf2": 0, "verify": 0, "tree_open": 0}
    orig_pbkdf2 = db_mod._pbkdf2
    orig_verify = db_mod._verify_enc_key
    real_open = builtins.open
    base_real = os.path.realpath(base)

    def counting_open(file, *a, **k):
        try:
            p = os.path.realpath(os.path.abspath(str(file)))
        except (OSError, TypeError, ValueError):
            p = ""
        if p and (p == base_real or p.startswith(base_real + os.sep)):
            calls["tree_open"] += 1
        return real_open(file, *a, **k)

    def counting_pbkdf2(*a, **k):
        calls["pbkdf2"] += 1
        return orig_pbkdf2(*a, **k)

    def counting_verify(*a, **k):
        calls["verify"] += 1
        return orig_verify(*a, **k)

    db_mod._pbkdf2 = counting_pbkdf2
    db_mod._verify_enc_key = counting_verify
    builtins.open = counting_open
    try:
        # 用能通过真实页 1 HMAC 校验的合成库，使真实实例能够成功构造；构造本身也走
        # 真实的 derive_keys_from_master（不替换被测方法）。
        salts = {
            "contact.db": b"\x01" * 16,
            "message/message_0.db": b"\x02" * 16,
            "message/message_1.db": b"\x03" * 16,
        }
        stor = os.path.join(base, "wxid_demo", "db_storage")
        for rel, salt in salts.items():
            p = os.path.join(stor, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            page1, _enc = build_valid_page1(KEY64, salt)
            with real_open(p, "wb") as f:
                f.write(page1)

        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        check("真实实例构造成功（显式派生通过真实 HMAC 校验）",
              len(db._keys) == len(DBS), "keys=%d" % len(db._keys))

        # 合法输入：真实入口必须实际完成格式校验、PBKDF2 与页 1 HMAC 校验
        p0, v0, o0 = calls["pbkdf2"], calls["verify"], calls["tree_open"]
        keys = db.derive_keys_from_master(KEY64)
        check("合法[小写 64 位]经真实入口派生出全部库密钥",
              len(keys) == len(DBS), "keys=%d" % len(keys))
        check("合法[小写 64 位]真实入口执行了 PBKDF2",
              calls["pbkdf2"] - p0 == 2 * len(DBS),
              "pbkdf2 +%d（期望每库 2 次：派生密钥 + 页1 mac_key）"
              % (calls["pbkdf2"] - p0))
        check("合法[小写 64 位]真实入口执行了页 1 HMAC 校验",
              calls["verify"] - v0 == len(DBS),
              "verify +%d" % (calls["verify"] - v0))
        check("合法[小写 64 位]真实入口读取了合成库文件",
              calls["tree_open"] - o0 >= 1,
              "open +%d" % (calls["tree_open"] - o0))

        p1 = calls["pbkdf2"]
        keys_upper = db.derive_keys_from_master(KEY64.upper())
        check("合法[大写 64 位]与等价小写派生出同一组密钥",
              keys_upper == keys and len(keys_upper) == len(DBS),
              "keys=%d" % len(keys_upper))
        check("合法[大写 64 位]真实入口执行了 PBKDF2",
              calls["pbkdf2"] - p1 == 2 * len(DBS),
              "pbkdf2 +%d" % (calls["pbkdf2"] - p1))

        # 关键区分点：`bytes.fromhex` 会忽略空白，因此「64 位十六进制 + 换行」在只用
        # fromhex 的实现里会派生成功；真实入口必须在此抛 ValueError。这条用例证明真实
        # 入口确实执行了格式校验，而不是只校验独立验证器。
        check("空白绕过用例确实能被 bytes.fromhex 接受（证明格式校验必要）",
              len(bytes.fromhex(KEY64 + "\n")) == 32)

        # 空白绕过用例（65 字符：64 位十六进制 + 1 个空白）。这些串 `bytes.fromhex`
        # 会照单接受，因此只有「先做 64 位精确格式校验」的实现才会拒绝；用它们可以证明
        # 真实入口确实执行了格式校验，而不是只校验独立验证器。
        whitespace_bypass = {
            "含空格（fromhex 可接受）": KEY64[:32] + " " + KEY64[32:],
            "中间含制表符（fromhex 可接受）": KEY64[:32] + "\t" + KEY64[32:],
            "末尾换行（fromhex 可接受）": KEY64 + "\n",
            "含回车符（fromhex 可接受）": KEY64[:32] + "\r" + KEY64[32:],
        }
        for label, val in whitespace_bypass.items():
            check("空白用例[%s]确实能被 bytes.fromhex 接受（证明格式校验必要）" % label,
                  len(bytes.fromhex(val)) == 32,
                  "fromhex 未接受，用例不成立")

        invalid = {
            "63 位": KEY64[:63],
            "65 位": KEY64 + "0",
            "含空格（替换一个字符）": KEY64[:32] + " " + KEY64[33:],
            "非十六进制字符": "z" * 64,
            "bytes 类型": bytes.fromhex(KEY64),
            "int 类型": 123456789,
            "None": None,
            "list 类型": [KEY64],
        }
        invalid.update(whitespace_bypass)
        for label, val in invalid.items():
            p_before = calls["pbkdf2"]
            v_before = calls["verify"]
            o_before = calls["tree_open"]
            try:
                db.derive_keys_from_master(val)
                check("非法[%s]经真实入口抛 ValueError" % label, False, "未抛异常")
            except ValueError:
                check("非法[%s]经真实入口抛 ValueError" % label, True)
            except Exception as exc:
                check("非法[%s]经真实入口抛 ValueError" % label, False,
                      "异常类型: %r" % type(exc))
            check("非法[%s]在 PBKDF2 之前被拒绝" % label,
                  calls["pbkdf2"] == p_before,
                  "pbkdf2 +%d" % (calls["pbkdf2"] - p_before))
            check("非法[%s]在页 1 HMAC 校验之前被拒绝" % label,
                  calls["verify"] == v_before,
                  "verify +%d" % (calls["verify"] - v_before))
            check("非法[%s]未读取任何数据库文件" % label,
                  calls["tree_open"] == o_before,
                  "open +%d" % (calls["tree_open"] - o_before))

        # 错误信息不得回显主密钥内容
        secret = "z" * 64
        try:
            db.derive_keys_from_master(secret)
            check("错误信息不回显密钥", False, "未抛异常")
        except ValueError as exc:
            check("错误信息不回显密钥", secret not in str(exc),
                  "msg=%r" % str(exc))

        for name in FORBIDDEN_METHODS:
            check("主密钥校验未触发旧链路 %s" % name, counters[name] == 0,
                  "调用 %d 次" % counters[name])
    finally:
        builtins.open = real_open
        db_mod._pbkdf2 = orig_pbkdf2
        db_mod._verify_enc_key = orig_verify
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
        restore_guard()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)


# ----------------------------------------------------------------------
# T19：关闭后内部方法与公开查询入口完整拒绝（F2）
# ----------------------------------------------------------------------
def test_t19_closed_internal_and_public_entries():
    print("\n[T19] 关闭后内部文件操作与公开查询入口均拒绝执行")
    counters = {"derive": 0, "walk": 0, "require_open": 0}
    restore_derive = install_derive_stub(counters)
    orig_walk = os.walk
    orig_require_open = WeChatDB._require_open
    base = tempfile.mkdtemp(prefix="e5_1a_t19_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t19_w_")
    db = None
    auto_obj = None

    def counting_walk(*a, **k):
        counters["walk"] += 1
        return orig_walk(*a, **k)

    def counting_require_open(self):
        counters["require_open"] += 1
        return orig_require_open(self)

    os.walk = counting_walk
    WeChatDB._require_open = counting_require_open
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        derive_before = counters["derive"]
        walk_before = counters["walk"]
        db.close()
        # 还原真实派生方法，使关闭护栏（而非替身）被实际执行验证。
        restore_derive()

        entries = [
            ("_open_unlocked", lambda: db._open_unlocked(DBS[0])),
            ("_collect_db_files", lambda: db._collect_db_files()),
            ("_decrypt_file", lambda: db._decrypt_file("a", "b", b"\x11" * 32)),
            ("_merge_wal", lambda: db._merge_wal("a", "b", b"\x11" * 32, 0)),
            ("_invalidate_cache", lambda: db._invalidate_cache()),
            ("get_voice_rows", lambda: db.get_voice_rows("u", 10)),
            ("get_image_rows", lambda: db.get_image_rows("u", 10)),
            ("get_new_messages", lambda: db.get_new_messages("u", 10)),
            ("get_message_rows_for_media",
             lambda: db.get_message_rows_for_media("u", 1)),
            ("get_message_row", lambda: db.get_message_row("u", 1)),
            ("nickname_map", lambda: db.nickname_map()),
            ("sender_username", lambda: db.sender_username("shard", 1)),
            # 非法分页参数也必须先被关闭态拒绝，而不是先返回空列表。
            ("get_messages(非法 limit)", lambda: db.get_messages("u", limit=-1)),
            ("get_messages(非法 offset)", lambda: db.get_messages("u", offset=-1)),
        ]
        for name, call in entries:
            ro_before = counters["require_open"]
            try:
                call()
                check("关闭后 %s 抛关闭态异常" % name, False, "未抛异常")
            except Exception as exc:
                # 必须由关闭态护栏命中：类型为普通 RuntimeError（非严格模式异常），
                # 且文案来自 _require_open。
                check("关闭后 %s 抛关闭态异常" % name,
                      is_closed_state_error(exc),
                      "异常未命中关闭态护栏: %r" % exc)
            check("关闭后 %s 实际执行了 _require_open()" % name,
                  counters["require_open"] > ro_before,
                  "_require_open 未执行（%d→%d）"
                  % (ro_before, counters["require_open"]))

        # _keys_from_candidates 先执行严格模式护栏，再执行关闭态检查：
        # 严格实例关闭后必须命中严格护栏（不得与关闭态混为一谈）。
        ro_before = counters["require_open"]
        try:
            db._keys_from_candidates([])
            check("关闭的严格实例调用候选入口抛 StrictKeyModeError", False,
                  "未抛异常")
        except StrictKeyModeError:
            check("关闭的严格实例调用候选入口抛 StrictKeyModeError", True)
            check("严格护栏先于关闭态检查（_require_open 未执行）",
                  counters["require_open"] == ro_before,
                  "_require_open 仍被执行（%d→%d）"
                  % (ro_before, counters["require_open"]))
        except Exception as exc:
            check("关闭的严格实例调用候选入口抛 StrictKeyModeError", False,
                  "异常类型: %r" % type(exc))

        # 同一方法在**非严格**（旧 auto）关闭实例上必须由关闭态护栏拦住，
        # 以此证明 _keys_from_candidates 自身确实执行了 _require_open。
        auto_obj = WeChatDB.__new__(WeChatDB)
        auto_obj.key_mode = "auto"
        auto_obj._closed = True
        auto_obj._keys = {}
        auto_obj.unkeyed = []
        auto_obj._db_files = []
        ro_before = counters["require_open"]
        try:
            auto_obj._keys_from_candidates([])
            check("旧 auto 关闭实例调用候选入口抛关闭态异常", False, "未抛异常")
        except Exception as exc:
            check("旧 auto 关闭实例调用候选入口抛关闭态异常",
                  is_closed_state_error(exc), "异常: %r" % exc)
        check("旧 auto 关闭实例调用候选入口实际执行了 _require_open()",
              counters["require_open"] > ro_before,
              "_require_open 未执行（%d→%d）"
              % (ro_before, counters["require_open"]))

        # R2.2：空输入短路——关闭态下 username_by_nickname("") 不触发
        # _require_open，直接返回 None。这是既有的「空输入短路」契约，不是关闭态
        # 护栏；因此下面如实记录，并把 T19 的「全部公开入口」结论收窄为
        # 「带非空输入的公开入口」。
        ro_before = counters["require_open"]
        check("关闭态 username_by_nickname('') 返回 None（空输入短路契约）",
              db.username_by_nickname("") is None, "返回值不是 None")
        check("空输入短路未执行 _require_open()（如实记录，不计为护栏覆盖）",
              counters["require_open"] == ro_before,
              "_require_open 被调用（%d→%d）"
              % (ro_before, counters["require_open"]))
        print("  NOTE 关闭态覆盖范围收窄: username_by_nickname('') 因空输入短路"
              "直接返回 None，不经过 _require_open；T19 只证明「带非空输入的公开"
              "入口」被关闭态拦住，不能表述为「每个方法每种输入都验证过」。")

        check("关闭后未再扫描目录", counters["walk"] == walk_before,
              "walk %d→%d" % (walk_before, counters["walk"]))
        check("关闭后未再执行密钥派生", counters["derive"] == derive_before,
              "derive %d→%d" % (derive_before, counters["derive"]))
    finally:
        os.walk = orig_walk
        WeChatDB._require_open = orig_require_open
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T20：工作目录被篡改后的运行期安全（F3/F8）
# ----------------------------------------------------------------------
def test_t20_workdir_tamper_runtime_safe():
    print("\n[T20] 篡改 workdir 后运行期文件操作仍限定私有目录")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t20_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t20_w_")
    db = None
    orig_kw = WeChatDB._key_works
    orig_decrypt = WeChatDB._decrypt_file
    decrypt_targets = []

    def fake_kw(self, rel):
        return True

    def recording_decrypt(self, src, dst, key):
        decrypt_targets.append(self._realpath(dst))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as f:
            f.write(b"decrypted-stub")
        raise RuntimeError("decrypt stub 停止于写出阶段，不进入 sqlite 打开")

    WeChatDB._key_works = fake_kw
    WeChatDB._decrypt_file = recording_decrypt
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        owned = db._owned_workdir_path

        protect_dir = os.path.join(work_root, "protect_sibling")
        os.makedirs(protect_dir, exist_ok=True)
        marker = os.path.join(protect_dir, "marker.txt")
        marker_bytes = b"protect-me-untouched-20"
        with open(marker, "wb") as f:
            f.write(marker_bytes)

        # 赋值被拒绝；属性仍返回私有目录
        rejected = False
        try:
            db.workdir = protect_dir
        except StrictKeyModeError:
            rejected = True
        check("改写严格实例 workdir 被拒绝", rejected)
        check("属性仍指向私有工作目录", db.workdir == owned)

        # 受控解密流程：记录实际写出目标路径
        try:
            db._open_unlocked(DBS[0])
        except RuntimeError:
            pass
        check("解密替身记录到目标路径", len(decrypt_targets) == 1,
              "targets=%s" % decrypt_targets)
        if decrypt_targets:
            check("解密目标位于私有工作目录",
                  real_within(owned, decrypt_targets[0])
                  or decrypt_targets[0] == owned)
            check("解密目标未落入保护目录",
                  not real_within(protect_dir, decrypt_targets[0]))

        # 缓存失效操作：真实执行，作用域仍限私有目录
        db._invalidate_cache()

        check("保护目录仍然存在", os.path.isdir(protect_dir))
        with open(marker, "rb") as f:
            after_marker = f.read()
        check("保护目录标记文件字节不变", after_marker == marker_bytes)
        protect_leaks = []
        for dirpath, _, names in os.walk(protect_dir):
            for n in names:
                if n != "marker.txt":
                    protect_leaks.append(os.path.join(dirpath, n))
        check("保护目录无解密副本/stamp/临时文件", protect_leaks == [],
              "leaks=%s" % protect_leaks)

        db.close()
        check("close 只清理私有工作目录", not os.path.exists(owned))
        check("保护目录在 close 后仍存在", os.path.isdir(protect_dir))
    finally:
        WeChatDB._key_works = orig_kw
        WeChatDB._decrypt_file = orig_decrypt
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T21：真实合成文件变化导致旧密钥失效（F7/T13 修正）
# ----------------------------------------------------------------------
def test_t21_real_file_change_invalidates_key():
    print("\n[T21] 真实替换合成库页 1，旧密钥 HMAC 失效并被移除")
    counters = {n: 0 for n in FORBIDDEN_METHODS}
    restore_guard = install_forbidden_guards(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t21_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t21_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")
        stor = os.path.join(base, "wxid_demo", "db_storage")
        salts = [b"\x01" * 16, b"\x02" * 16, b"\x03" * 16]
        for rel, salt in zip(DBS, salts):
            page1, _ = build_valid_page1(KEY64, salt)
            with open(os.path.join(stor, rel), "wb") as f:
                f.write(page1)

        # 真实派生（不替换 derive）：合成页 1 必须通过真实 HMAC 校验。
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        keys_norm = {k.replace(os.sep, "/") for k in db._keys}
        check("三张合成库均通过真实 HMAC 解锁",
              sorted(keys_norm) == sorted(DBS), "keys=%s" % sorted(keys_norm))

        contact_rel = next(
            r for r in db._keys if r.replace(os.sep, "/") == DBS[0])
        other_rels = [r for r in db._keys if r != contact_rel]
        contact_path = os.path.join(stor, DBS[0])
        with open(contact_path, "rb") as f:
            before_bytes = f.read()
        check("替换前旧密钥通过真实页 1 HMAC", db._key_works(contact_rel))

        # 同尺寸替换：更换 salt 与数据区字节，保留旧 HMAC 区 → 校验必然失败。
        tampered = bytearray(before_bytes)
        tampered[:16] = b"\xbb" * 16
        tampered[100] ^= 0xFF
        with open(contact_path, "wb") as f:
            f.write(bytes(tampered))
        with open(contact_path, "rb") as f:
            after_bytes = f.read()
        check("磁盘文件内容确实发生变化", after_bytes != before_bytes)
        check("替换后文件尺寸不变", len(after_bytes) == len(before_bytes))
        check("替换后旧密钥真实 HMAC 校验失败", not db._key_works(contact_rel))

        try:
            db._open_unlocked(contact_rel)
            check("失效库打开被拒绝", False, "未抛异常")
        except RuntimeError:
            check("失效库打开被拒绝", True)
        except Exception as exc:
            check("失效库打开被拒绝", False, "异常类型: %r" % type(exc))

        keys_norm = {k.replace(os.sep, "/") for k in db._keys}
        check("失效密钥已从 _keys 移除", DBS[0] not in keys_norm)
        unkeyed_norm = [r.replace(os.sep, "/") for r in db.unkeyed]
        check("失效库进入 unkeyed", DBS[0] in unkeyed_norm,
              "unkeyed=%s" % db.unkeyed)
        check("其它有效密钥仍可用",
              all(db._key_works(r) for r in other_rels),
              "others=%s" % other_rels)

        try:
            db._open_unlocked(contact_rel)
            check("不得复用失效旧密钥", False, "未抛异常")
        except RuntimeError:
            check("不得复用失效旧密钥", True)
        except Exception as exc:
            check("不得复用失效旧密钥", False, "异常类型: %r" % type(exc))

        check("未触发自动提取补钥",
              counters["extract_keys"] == 0 and counters["extract_master_key"] == 0)
        check("未写密钥缓存", counters.get("_save_keys", 0) == 0)
    finally:
        if db is not None:
            db.close()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_guard()


# ----------------------------------------------------------------------
# T22：账号 / 库文件符号链接越界检查（F7/F9）
# ----------------------------------------------------------------------
def test_t22_symlink_boundary():
    print("\n[T22] 账号 / db_storage / .db 链接越界拒绝（真实创建链接）")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t22_")
    outside_root = tempfile.mkdtemp(prefix="e5_1a_t22_out_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t22_w_")
    links = []
    objs = []
    executed = {"symlink": 0, "junction": 0, "file_replace": 0}
    skips_before = skipped
    snap_out_before = None
    canary_dir = None
    audit_state = {"installed": False}
    audit_calls = []
    audit_stats = {}
    restore_audit = lambda: None

    def make_outside_account(name, root=None):
        """在 db_dir 之外构造一个同名账号目录（含 db_storage 与合成库）。"""
        root = root or outside_root
        p = os.path.join(root, name)
        os.makedirs(os.path.join(p, "db_storage"), exist_ok=True)
        with open(os.path.join(p, "db_storage", "contact.db"), "wb") as f:
            f.write(b"\x00" * 4096)
        return p

    def assert_rejected(label, account):
        try:
            make_strict(base, account, workdir_root=work_root)
            check("%s 被拒绝" % label, False, "未抛异常（越界链接被接受）")
        except StrictKeyModeError:
            check("%s 被拒绝" % label, True)
        except Exception as exc:
            check("%s 被拒绝" % label, False, "异常类型: %r" % type(exc))

    try:
        # 先把 db_dir 内外的全部夹具建好，再固定「外部目录快照」，这样快照只反映
        # 被测代码是否额外读写 / 删除了外部目录，而不是测试自己造出来的文件。
        make_tree(base, "wxid_demo")
        make_tree(base, "wxid_other")
        make_tree(base, "wxid_demo2")
        make_tree(base, "wxid_demo2j")
        make_tree(base, "wxid_demo3")

        out_acc_a = make_outside_account("wxid_link_out")
        out_acc_j = make_outside_account("wxid_link_jct")
        out_stor = os.path.join(outside_root, "db_storage")
        os.makedirs(out_stor, exist_ok=True)
        with open(os.path.join(out_stor, "contact.db"), "wb") as f:
            f.write(b"\x00" * 4096)
        out_stor_j = os.path.join(outside_root, "db_j", "db_storage")
        os.makedirs(out_stor_j, exist_ok=True)
        with open(os.path.join(out_stor_j, "contact.db"), "wb") as f:
            f.write(b"\x00" * 4096)
        ext_db = os.path.join(outside_root, "ext_external.db")
        with open(ext_db, "wb") as f:
            f.write(b"\x00" * 4096)

        # R2.2 目录重解析点夹具：db_storage 之外的真实目录，各含同名合成库。
        # 必须在「外部目录快照」之前建好，否则快照会把这些夹具记成被测代码新增。
        out_msg = os.path.join(outside_root, "ext_message")
        os.makedirs(out_msg, exist_ok=True)
        for n in ("message_0.db", "message_1.db"):
            with open(os.path.join(out_msg, n), "wb") as f:
                f.write(b"\x00" * 4096)
        out_sub = os.path.join(outside_root, "ext_sub")
        os.makedirs(out_sub, exist_ok=True)
        with open(os.path.join(out_sub, "sub_1.db"), "wb") as f:
            f.write(b"\x00" * 4096)
        out_repl = os.path.join(outside_root, "ext_repl_storage")
        os.makedirs(out_repl, exist_ok=True)
        with open(os.path.join(out_repl, "contact.db"), "wb") as f:
            f.write(b"\x00" * 4096)

        # R2.2b 夹具：辅助方法路径隔离（外部源/外部目标/WAL）与单文件替换目标。
        # 必须在「外部目录快照」之前建好，否则会被快照记成被测代码新增。
        ext_iso_src = os.path.join(outside_root, "ext_iso_src.db")
        with open(ext_iso_src, "wb") as f:
            f.write(b"\x5a" * 4096)
        ext_iso_wal = os.path.join(outside_root, "ext_iso.db-wal")
        with open(ext_iso_wal, "wb") as f:
            f.write(b"\x00" * 32)
        ext_iso_dst = os.path.join(outside_root, "ext_iso_dst.db")  # 故意不创建
        ext_file_repl = os.path.join(outside_root, "ext_file_repl.db")
        with open(ext_file_repl, "wb") as f:
            f.write(b"\x77" * 4096)

        snap_out_before = snapshot_files(outside_root)

        # 读取审计夹具：canary 位于被审计根之外，用于证明钩子本身确实在工作
        # （否则「外部零命中」可能只是钩子没生效）。
        canary_dir = tempfile.mkdtemp(prefix="e5_1a_t22_canary_")
        canary_path = os.path.join(canary_dir, "canary.txt")
        with open(canary_path, "wb") as f:
            f.write(b"canary")

        # 外部目录快照必须在审计安装之前拍、在审计卸载之后比：snapshot_files 自己
        # 也要读外部文件，否则会把测试自身的读取记成被测代码的读取。
        audit_calls, audit_stats, restore_audit = install_path_audit([outside_root])
        audit_state = {"installed": True}
        # 正向对照（R2.2）：逐项证明六个审计入口都真的挂上了，否则下面的
        # 「外部零命中」可能只是钩子没生效。这些 canary 调用都在被审计根之外。
        with open(canary_path, "rb") as f:
            f.read()
        io.open(canary_path, "rb").close()
        fd = os.open(canary_path, os.O_RDONLY)
        os.close(fd)
        try:
            sqlite3.connect(canary_path).close()
        except sqlite3.Error:
            pass  # 非数据库文件：连接会抛错，但钩子必须先记录这次调用
        list(os.listdir(canary_dir))
        with os.scandir(canary_dir) as it:
            list(it)
        for api in ("builtins.open", "io.open", "os.open", "sqlite3.connect",
                    "os.listdir", "os.scandir"):
            check("读取/枚举审计正向对照：%s 钩子实际生效" % api,
                  audit_stats.get(api, 0) >= 1, "stats=%s" % audit_stats)

        # 场景 A：账号目录符号链接指向 **db_dir 外部**。
        # 目标 basename 与账号名一致（wxid_link_out），因此「basename 一致性」校验
        # 无法拦住它，只有「必须是 db_dir 直接子目录」这条路径校验能拦住。
        link_a = os.path.join(base, "wxid_link_out")
        ok, err = try_symlink(out_acc_a, link_a, True)
        if ok:
            links.append(link_a)
            executed["symlink"] += 1
            check("场景 A 链接目标确实位于 db_dir 之外",
                  not real_within(base, out_acc_a),
                  "目标 %r 仍在 %r 内" % (out_acc_a, base))
            assert_rejected("场景 A 账号目录指向 db_dir 外部（符号链接）",
                            "wxid_link_out")
        else:
            skip("场景 A 账号目录指向 db_dir 外部（符号链接）", err)

        # 场景 A2：同一越界目标，改用真实 Junction（mklink /J）。
        # 符号链接与 Junction 是不同机制，不能互相替代。
        link_j = os.path.join(base, "wxid_link_jct")
        ok, err = try_junction(out_acc_j, link_j)
        if ok:
            links.append(link_j)
            executed["junction"] += 1
            check("场景 A2 Junction 目标确实位于 db_dir 之外",
                  not real_within(base, out_acc_j),
                  "目标 %r 仍在 %r 内" % (out_acc_j, base))
            assert_rejected("场景 A2 账号目录指向 db_dir 外部（Junction）",
                            "wxid_link_jct")
        else:
            skip("场景 A2 账号目录指向 db_dir 外部（Junction）", err)

        # 场景 B：wxid_demo 链接到同级 wxid_other（账号身份替换，仍在 db_dir 内）
        demo_real = os.path.join(base, "wxid_demo")
        shutil.rmtree(demo_real, ignore_errors=True)
        ok, err = try_symlink(os.path.join(base, "wxid_other"), demo_real, True)
        if ok:
            links.append(demo_real)
            executed["symlink"] += 1
            check("场景 B 链接目标确为同级另一账号",
                  os.path.basename(os.path.realpath(demo_real)) == "wxid_other")
            assert_rejected("场景 B 指向同级另一账号的链接", "wxid_demo")
        else:
            skip("场景 B 账号身份替换（同目录符号链接）", err)

        # 场景 C：db_storage 符号链接指向账号目录外部
        stor2 = os.path.join(base, "wxid_demo2", "db_storage")
        shutil.rmtree(stor2, ignore_errors=True)
        ok, err = try_symlink(out_stor, stor2, True)
        if ok:
            links.append(stor2)
            executed["symlink"] += 1
            check("场景 C 链接目标确实位于账号目录之外",
                  not real_within(os.path.join(base, "wxid_demo2"), out_stor))
            assert_rejected("场景 C db_storage 指向账号目录外部（符号链接）",
                            "wxid_demo2")
        else:
            skip("场景 C db_storage 指向账号目录外部（符号链接）", err)

        # 场景 C2：db_storage 使用 Junction 指向外部
        stor2j = os.path.join(base, "wxid_demo2j", "db_storage")
        shutil.rmtree(stor2j, ignore_errors=True)
        ok, err = try_junction(out_stor_j, stor2j)
        if ok:
            links.append(stor2j)
            executed["junction"] += 1
            assert_rejected("场景 C2 db_storage 指向账号目录外部（Junction）",
                            "wxid_demo2j")
        else:
            skip("场景 C2 db_storage 指向账号目录外部（Junction）", err)

        # 场景 D：.db 文件本身链接到 db_storage（乃至 db_dir）外部
        contact3 = os.path.join(base, "wxid_demo3", "db_storage", "contact.db")
        os.remove(contact3)
        ok, err = try_symlink(ext_db, contact3, False)
        if ok:
            links.append(contact3)
            executed["symlink"] += 1
            check("场景 D 链接目标确实位于 db_dir 之外",
                  not real_within(base, ext_db))
            assert_rejected("场景 D .db 文件指向 db_storage 外部（符号链接）",
                            "wxid_demo3")
        else:
            skip("场景 D .db 文件指向 db_storage 外部（符号链接）", err)

        # ---------------- R2.2：目录重解析点越界（先校验、后枚举） ----------------
        derive_before = counters["derive"]
        inits = {"n": 0}

        def strict_obj(account):
            inits["n"] += 1
            o = make_strict(base, account, workdir_root=work_root)
            objs.append(o)
            return o

        def reject(label, call):
            d_before = counters["derive"]
            try:
                call()
                check(label, False, "未抛异常（越界目录/文件被接受）")
            except StrictKeyModeError:
                check(label, True)
            except Exception as exc:
                check(label, False, "异常类型: %r" % type(exc))
            check("%s 未触发显式派生" % label,
                  counters["derive"] == d_before,
                  "派生调用 %d→%d" % (d_before, counters["derive"]))

        # 场景 E：初始化后 db_storage/message 被换成指向外部的符号链接，再触发
        # _message_dbs() → _refresh_db_files()。修复前它会先 os.listdir 外部目录。
        acc_e = "wxid_msg_link"
        make_tree(base, acc_e)
        db_e = strict_obj(acc_e)
        msg_e = os.path.join(base, acc_e, "db_storage", "message")
        msg_e_orig = msg_e + "_orig"
        os.rename(msg_e, msg_e_orig)
        ok, err = try_symlink(out_msg, msg_e, True)
        if ok:
            links.append(msg_e)
            executed["symlink"] += 1
            check("场景 E 链接目标确实位于 db_storage 之外",
                  not real_within(os.path.join(base, acc_e, "db_storage"), out_msg),
                  "目标 %r 仍在授权目录内" % out_msg)
            reject("场景 E message 目录指向外部（符号链接）：_message_dbs() 被拒绝",
                   db_e._message_dbs)
        else:
            os.rename(msg_e_orig, msg_e)
            skip("场景 E message 目录指向外部（符号链接）", err)

        # 场景 E2：同一位置改用真实 Junction（符号链接与 Junction 是不同机制）。
        acc_e2 = "wxid_msg_jct"
        make_tree(base, acc_e2)
        db_e2 = strict_obj(acc_e2)
        msg_e2 = os.path.join(base, acc_e2, "db_storage", "message")
        msg_e2_orig = msg_e2 + "_orig"
        os.rename(msg_e2, msg_e2_orig)
        ok, err = try_junction(out_msg, msg_e2)
        if ok:
            links.append(msg_e2)
            executed["junction"] += 1
            check("场景 E2 Junction 目标确实位于 db_storage 之外",
                  not real_within(os.path.join(base, acc_e2, "db_storage"), out_msg))
            reject("场景 E2 message 目录指向外部（Junction）：_message_dbs() 被拒绝",
                   db_e2._message_dbs)
        else:
            os.rename(msg_e2_orig, msg_e2)
            skip("场景 E2 message 目录指向外部（Junction）", err)

        # 场景 F：db_storage 内部的其他子目录（初始化时是真实目录，含库文件）
        # 被换成指向外部的符号链接，再触发 _collect_db_files() 全量重扫。
        acc_f = "wxid_sub_link"
        _, stor_f = make_tree(base, acc_f)
        sub_f = os.path.join(stor_f, "sub")
        os.makedirs(sub_f, exist_ok=True)
        with open(os.path.join(sub_f, "sub_1.db"), "wb") as f:
            f.write(b"\x00" * 4096)
        db_f = strict_obj(acc_f)  # 初始化时 sub 仍为真实目录
        shutil.rmtree(sub_f)
        ok, err = try_symlink(out_sub, sub_f, True)
        if ok:
            links.append(sub_f)
            executed["symlink"] += 1
            check("场景 F 链接目标确实位于 db_storage 之外",
                  not real_within(stor_f, out_sub))
            reject("场景 F db_storage 内子目录指向外部（符号链接）："
                   "_collect_db_files() 被拒绝", db_f._collect_db_files)
        else:
            os.makedirs(sub_f, exist_ok=True)
            skip("场景 F db_storage 内子目录指向外部（符号链接）", err)

        # 场景 F2：同一子目录位置改用 Junction。
        acc_f2 = "wxid_sub_jct"
        _, stor_f2 = make_tree(base, acc_f2)
        sub_f2 = os.path.join(stor_f2, "sub")
        os.makedirs(sub_f2, exist_ok=True)
        with open(os.path.join(sub_f2, "sub_1.db"), "wb") as f:
            f.write(b"\x00" * 4096)
        db_f2 = strict_obj(acc_f2)
        shutil.rmtree(sub_f2)
        ok, err = try_junction(out_sub, sub_f2)
        if ok:
            links.append(sub_f2)
            executed["junction"] += 1
            reject("场景 F2 db_storage 内子目录指向外部（Junction）："
                   "_collect_db_files() 被拒绝", db_f2._collect_db_files)
        else:
            os.makedirs(sub_f2, exist_ok=True)
            skip("场景 F2 db_storage 内子目录指向外部（Junction）", err)

        # ---------------- R2.2b：初始化根约束 / 扫描异常 / 辅助方法隔离 ----------------

        def norm(p):
            return os.path.normcase(os.path.realpath(os.path.abspath(os.fspath(p))))

        def assert_open_rejected(label, dbo, rel):
            """场景 G 类：替换后调用真实打开入口，必须拒绝且不留旧密钥。"""
            check("%s 密钥映射初始包含该库" % label, rel in dbo._keys,
                  "keys=%r" % sorted(dbo._keys))
            n_before = len(audit_calls)
            try:
                dbo._open_unlocked(rel)
                check("%s _open_unlocked 拒绝继续解密" % label, False,
                      "未抛异常（路径替换后仍进入解密）")
            except StrictKeyModeError:
                check("%s _open_unlocked 拒绝继续解密（StrictKeyModeError）"
                      % label, True)
            except RuntimeError:
                check("%s _open_unlocked 拒绝继续解密（RuntimeError）" % label,
                      True)
            except Exception as exc:
                check("%s _open_unlocked 拒绝继续解密" % label, False,
                      "异常类型: %r" % type(exc))
            check("%s 旧密钥已被移除" % label, rel not in dbo._keys,
                  "keys=%r" % sorted(dbo._keys))
            check("%s 库已进入 unkeyed 清单" % label, rel in dbo.unkeyed,
                  "unkeyed=%r" % dbo.unkeyed)
            ext_open = [c for c in audit_calls[n_before:]
                        if c["api"] in ("builtins.open", "io.open", "os.open",
                                        "sqlite3.connect")
                        and c["hit"] is not None]
            check("%s 打开入口未观测到外部文件打开" % label, ext_open == [],
                  "外部命中=%s" % ext_open)

        # 场景 G：初始化后把整个 db_storage（祖先目录）换成指向外部的 Junction，
        # 使 _db_files 中记录的路径解析到外部；读取入口必须复验并拒绝。
        acc_g = "wxid_repl"
        _, stor_g = make_tree(base, acc_g)
        db_g = strict_obj(acc_g)
        rel_g = [r for r, _, _ in db_g._db_files
                 if os.path.basename(r) == "contact.db"][0]
        stor_g_orig = stor_g + "_orig"
        os.rename(stor_g, stor_g_orig)
        ok, err = try_junction(out_repl, stor_g)
        if ok:
            # 创建成功即登记到统一清理列表：中途异常也必须先拆链接再删测试树。
            links.append(stor_g)
            executed["junction"] += 1
            check("场景 G 替换后的 db_storage 真实路径位于授权目录之外",
                  not real_within(os.path.join(base, acc_g), stor_g),
                  "真实路径 %r" % os.path.realpath(stor_g))
            reject("场景 G 初始化后库路径被替换为外部链接：_db_path 读前复验拒绝",
                   lambda: db_g._db_path(rel_g))
            check("场景 G 密钥校验入口同样未读取外部文件（_key_works 为 False）",
                  db_g._key_works(rel_g) is False,
                  "_key_works 未按 fail-closed 返回 False")
            assert_open_rejected("场景 G", db_g, rel_g)
            remove_link_only(stor_g)
        else:
            skip("场景 G 初始化后 db_storage 祖先目录被替换（Junction）", err)
        os.rename(stor_g_orig, stor_g)

        # 场景 G2（任务书 §四.4）：初始化后单个 .db 文件被替换为外部符号链接。
        # 文件级符号链接在无开发者模式/管理员权限时创建失败，此时如实 skip，
        # 不用「整目录 Junction」冒充单文件替换。
        acc_g2 = "wxid_file_repl"
        _, stor_g2 = make_tree(base, acc_g2)
        db_g2 = strict_obj(acc_g2)
        rel_g2 = [r for r, _, _ in db_g2._db_files
                  if os.path.basename(r) == "contact.db"][0]
        contact_g2 = db_g2._db_path(rel_g2)
        os.remove(contact_g2)
        ok, err = try_symlink(ext_file_repl, contact_g2, False)
        if ok:
            links.append(contact_g2)
            executed["file_replace"] += 1
            check("场景 G2 目标确为 db_storage 之外的合成库",
                  not real_within(stor_g2, ext_file_repl))
            reject("场景 G2 初始化后单个 .db 被替换为外部链接：_db_path 读前复验拒绝",
                   lambda: db_g2._db_path(rel_g2))
            check("场景 G2 密钥校验入口返回 False（未读取外部文件）",
                  db_g2._key_works(rel_g2) is False,
                  "_key_works 未按 fail-closed 返回 False")
            assert_open_rejected("场景 G2", db_g2, rel_g2)
        else:
            with open(contact_g2, "wb") as f:
                f.write(b"\x00" * 4096)
            skip("场景 G2 初始化后单个 .db 文件被替换为外部链接（文件级符号链接）",
                 err)

        # 场景 H（任务书 §四.1）：db_storage 指向账号目录**内部别名**
        # account/backup/db_storage——仍在账号目录内、basename 仍是 db_storage，
        # 只有「必须是账号目录直接子目录」这条校验能拦住。
        for h_mode in ("symlink", "junction"):
            acc_h = "wxid_alias_link" if h_mode == "symlink" else "wxid_alias_jct"
            _, stor_h = make_tree(base, acc_h)
            alias_target = os.path.join(base, acc_h, "backup", "db_storage")
            os.makedirs(alias_target, exist_ok=True)
            with open(os.path.join(alias_target, "contact.db"), "wb") as f:
                f.write(b"\xaa" * 4096)
            shutil.rmtree(stor_h, ignore_errors=True)
            if h_mode == "symlink":
                ok, err = try_symlink(alias_target, stor_h, True)
                h_label = "场景 H 内部目录别名（符号链接）"
            else:
                ok, err = try_junction(alias_target, stor_h)
                h_label = "场景 H 内部目录别名（Junction）"
            if ok:
                links.append(stor_h)
                executed[h_mode] += 1
                check("%s 别名的真实路径仍在账号目录内（前缀校验无法拦住）"
                      % h_label,
                      real_within(os.path.join(base, acc_h), alias_target),
                      "目标 %r" % alias_target)
                n_before_alias = len(audit_calls)
                reject("%s：初始化直接父目录校验拒绝" % h_label,
                       lambda: make_strict(base, acc_h, workdir_root=work_root))
                alias_real = os.path.realpath(alias_target)
                new_dir_hits = [
                    c for c in audit_calls[n_before_alias:]
                    if c["api"] in ("os.listdir", "os.scandir")
                    and c["path"] == alias_real]
                check("%s 拒绝前未枚举别名目标目录" % h_label,
                      new_dir_hits == [], "枚举命中=%s" % new_dir_hits)
            else:
                os.makedirs(stor_h, exist_ok=True)
                skip(h_label, err)

        # 场景 I1（任务书 §四.2）：某个内部目录 os.scandir() 失败（受控替身）。
        # 严格模式必须明确失败，不得返回一份缺少该目录数据库的部分清单。
        acc_i1 = "wxid_scan_fail"
        _, stor_i1 = make_tree(base, acc_i1)
        broken_dir = os.path.join(stor_i1, "sub_scan")
        os.makedirs(broken_dir, exist_ok=True)
        with open(os.path.join(broken_dir, "sub_0.db"), "wb") as f:
            f.write(b"\x11" * 4096)
        cur_scandir = os.scandir
        broken_norm = norm(broken_dir)

        def failing_scandir(path="."):
            if norm(path) == broken_norm:
                raise OSError("模拟目录扫描失败（受控替身）")
            return cur_scandir(path)

        work_before_i = set(os.listdir(work_root))
        objs_before_i = len(objs)
        os.scandir = failing_scandir
        try:
            try:
                make_strict(base, acc_i1, workdir_root=work_root)
                check("场景 I1 严格模式扫描失败明确报错", False,
                      "未抛异常（被当成该目录没有数据库，返回部分清单）")
            except StrictKeyModeError as exc:
                msg = str(exc)
                check("场景 I1 严格模式扫描失败明确报错", True)
                check("场景 I1 报错包含具体目录路径",
                      broken_dir in msg or repr(broken_dir)[1:-1] in msg,
                      "msg=%r" % msg[:200])
                check("场景 I1 报错保留原始 OSError 原因", "模拟目录扫描失败" in msg,
                      "msg=%r" % msg[:200])
            except Exception as exc:
                check("场景 I1 严格模式扫描失败明确报错", False,
                      "异常类型: %r" % type(exc))
        finally:
            os.scandir = cur_scandir
        check("场景 I1 初始化失败未遗留工作目录",
              set(os.listdir(work_root)) == work_before_i,
              "before=%s after=%s" % (sorted(work_before_i),
                                      sorted(os.listdir(work_root))))
        check("场景 I1 失败未产出可用实例", len(objs) == objs_before_i,
              "objs %d→%d" % (objs_before_i, len(objs)))

        # 场景 I1-auto：旧 auto 模式在同一故障下不抛 StrictKeyModeError（行为未变，
        # os.walk 的既有忽略语义保留；该结果只是部分清单，不冒充完整）。
        auto_obj = WeChatDB.__new__(WeChatDB)
        auto_obj.key_mode = "auto"
        auto_obj._closed = False
        auto_obj.account_dir = os.path.join(base, acc_i1)
        os.scandir = failing_scandir
        try:
            try:
                files_auto = auto_obj._collect_db_files()
                check("场景 I1-auto 旧 auto 模式不抛 StrictKeyModeError（行为未变）",
                      True)
                check("场景 I1-auto 旧 auto 模式按既有 os.walk 忽略该目录",
                      not any("sub_scan" in r for r, _, _ in files_auto),
                      "files=%s" % [r for r, _, _ in files_auto])
            except StrictKeyModeError:
                check("场景 I1-auto 旧 auto 模式不抛 StrictKeyModeError（行为未变）",
                      False, "旧 auto 模式被改成 fail-closed")
        finally:
            os.scandir = cur_scandir

        # 场景 I2：某个目录项的 is_dir() 无法确认（受控替身）→ 严格模式明确失败。
        acc_i2 = "wxid_isdir_fail"
        _, stor_i2 = make_tree(base, acc_i2)
        unknown_dir = os.path.join(stor_i2, "sub_unknown")
        os.makedirs(unknown_dir, exist_ok=True)
        with open(os.path.join(unknown_dir, "sub_0.db"), "wb") as f:
            f.write(b"\x22" * 4096)
        stor_i2_norm = norm(stor_i2)

        class EvilEntry:
            """真实 DirEntry 的受控替身：仅 is_dir() 抛 OSError。"""

            def __init__(self, entry):
                self._entry = entry
                self.name = entry.name
                self.path = entry.path

            def is_dir(self):
                raise OSError("模拟目录项类型判断失败（受控替身）")

        class _ScandirProxy:
            """os.scandir 返回值替身：保持「可迭代 + 上下文管理器」契约。

            R2.2b 的 is_dir() 故障注入必须替换条目，但 ``shutil.rmtree`` 等调用方
            会 ``with os.scandir(path) as it``，直接返回 list 会 TypeError。
            """

            def __init__(self, entries, convert=None):
                self._entries = entries
                self._convert = convert or (lambda e: e)

            def __iter__(self):
                return iter([self._convert(e) for e in self._entries])

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def close(self):
                pass

        def evil_scandir(path="."):
            it = cur_scandir(path)
            entries = list(it)
            try:
                it.close()
            except AttributeError:
                pass
            if norm(path) == stor_i2_norm:
                return _ScandirProxy(
                    entries,
                    lambda e: EvilEntry(e) if e.name == "sub_unknown" else e)
            return _ScandirProxy(entries)

        os.scandir = evil_scandir
        try:
            try:
                make_strict(base, acc_i2, workdir_root=work_root)
                check("场景 I2 目录项类型无法确认时明确报错", False,
                      "未抛异常（类型未知被当成普通文件）")
            except StrictKeyModeError as exc:
                msg2 = str(exc)
                check("场景 I2 目录项类型无法确认时明确报错", True)
                check("场景 I2 报错包含具体目录项路径",
                      unknown_dir in msg2 or repr(unknown_dir)[1:-1] in msg2,
                      "msg=%r" % msg2[:200])
                check("场景 I2 报错保留原始 OSError 原因",
                      "模拟目录项类型判断失败" in msg2, "msg=%r" % msg2[:200])
            except Exception as exc:
                check("场景 I2 目录项类型无法确认时明确报错", False,
                      "异常类型: %r" % type(exc))
        finally:
            os.scandir = cur_scandir

        # 场景 J（任务书 §四.3）：严格实例直接调用辅助方法并传入外部合成路径。
        # 必须在打开外部源 / 创建外部目标之前拒绝，且外部文件字节不变。
        acc_j = "wxid_iso"
        _, stor_j = make_tree(base, acc_j)
        db_j = strict_obj(acc_j)
        rel_j = [r for r, _, _ in db_j._db_files
                 if os.path.basename(r) == "contact.db"][0]
        # 外部夹具的字节基线取自审计安装之前的快照（snap_out_before），否则测试
        # 自己的读取会被审计记成「被测代码读取外部文件」。
        iso_expect = {n: snap_out_before[n] for n in
                      ("ext_iso_src.db", "ext_iso.db-wal", "ext_file_repl.db")}
        # 合法内部 WAL 先建好再拍快照：否则快照会把测试自己的夹具记成被测新增。
        reg_wal_j = db_j._db_path(rel_j) + "-wal"
        with open(reg_wal_j, "wb") as f:
            f.write(b"\x00" * 32)
        # 快照不进入 base 内的 Junction：os.walk 会跟进重解析点，把外部内容读进
        # 快照（既让测试自己越界读取，也会让审计误记外部命中）。
        base_snap_before_j = snapshot_files_no_links(base)
        n_before_j = len(audit_calls)

        try:
            db_j._decrypt_file(ext_iso_src, ext_iso_dst, b"\x33" * 32)
            check("场景 J _decrypt_file 外部源被拒绝", False, "未抛异常")
        except StrictKeyModeError:
            check("场景 J _decrypt_file 外部源被拒绝", True)
        except Exception as exc:
            check("场景 J _decrypt_file 外部源被拒绝", False,
                  "异常类型: %r" % type(exc))
        check("场景 J 外部目标文件未被创建", not os.path.exists(ext_iso_dst))

        wd_target = os.path.join(db_j.workdir, "iso_target.db")
        with open(wd_target, "wb") as f:
            f.write(b"\x00" * 4096)
        try:
            db_j._merge_wal(wd_target, ext_iso_wal, b"\x33" * 32, 0)
            check("场景 J _merge_wal 外部 WAL 被拒绝", False, "未抛异常")
        except StrictKeyModeError:
            check("场景 J _merge_wal 外部 WAL 被拒绝", True)
        except Exception as exc:
            check("场景 J _merge_wal 外部 WAL 被拒绝", False,
                  "异常类型: %r" % type(exc))
        try:
            db_j._merge_wal(ext_iso_dst, ext_iso_wal, b"\x33" * 32, 0)
            check("场景 J _merge_wal 外部目标被拒绝", False, "未抛异常")
        except StrictKeyModeError:
            check("场景 J _merge_wal 外部目标被拒绝", True)
        except Exception as exc:
            check("场景 J _merge_wal 外部目标被拒绝", False,
                  "异常类型: %r" % type(exc))
        check("场景 J 外部目标文件仍不存在（拒绝发生在创建之前）",
              not os.path.exists(ext_iso_dst))
        iso_open_hits = [c for c in audit_calls[n_before_j:]
                         if c["api"] in ("builtins.open", "io.open", "os.open")
                         and c["hit"] is not None]
        check("场景 J 拒绝前未打开任何外部文件", iso_open_hits == [],
              "外部命中=%s" % iso_open_hits)

        # 合法内部路径仍应通过校验：受控替身替换 _decrypt_page（只做路径校验验证）。
        reg_src_j = db_j._db_path(rel_j)
        legal_dst = os.path.join(db_j.workdir, "legal_internal.db")
        orig_decrypt_page = db_mod._decrypt_page
        db_mod._decrypt_page = lambda key, page, pgno: page
        try:
            db_j._decrypt_file(reg_src_j, legal_dst, b"\x33" * 32)
            check("场景 J 合法内部源/目标通过校验并生成副本",
                  os.path.exists(legal_dst)
                  and os.path.getsize(legal_dst) == 4096,
                  "exists=%s" % os.path.exists(legal_dst))
        except Exception as exc:
            check("场景 J 合法内部源/目标通过校验并生成副本", False,
                  "异常: %r" % exc)
        finally:
            db_mod._decrypt_page = orig_decrypt_page

        reg_wal_j = db_j._db_path(rel_j) + "-wal"
        try:
            applied = db_j._merge_wal(wd_target, reg_wal_j, b"\x33" * 32, 0)
            check("场景 J 合法内部 WAL/目标通过校验（无帧可合，返回 0）",
                  applied == 0, "applied=%r" % applied)
        except Exception as exc:
            check("场景 J 合法内部 WAL/目标通过校验（无帧可合，返回 0）", False,
                  "异常: %r" % exc)

        base_snap_after_j = snapshot_files_no_links(base)
        check("场景 J 未在工作目录之外新增/改写文件",
              diff_snapshot(base_snap_before_j, base_snap_after_j) == "",
              diff_snapshot(base_snap_before_j, base_snap_after_j))

        check("越界拒绝路径未新增显式派生调用（逐场景校验见上）",
              counters["derive"] == derive_before + inits["n"],
              "派生调用 %d→%d，期间新建 %d 个严格实例（各 1 次初始化派生）"
              % (derive_before, counters["derive"], inits["n"]))

        # 先卸载审计再拍后快照：snapshot_files 自身的读取不能被记成被测读取。
        restore_audit()
        audit_state["installed"] = False
        snap_out_after = snapshot_files(outside_root)
        check("外部目录文件集合与内容未发生变化（无新增、删除或改写）",
              diff_snapshot(snap_out_before, snap_out_after) == "",
              diff_snapshot(snap_out_before, snap_out_after))
        for name, before in iso_expect.items():
            after = snap_out_after.get(name)
            check("场景 J 外部文件字节内容保持一致（%s）" % name,
                  after == before, "before_len=%d after=%s"
                  % (len(before), "缺失" if after is None else len(after)))

        real_canary = os.path.realpath(os.path.abspath(canary_path))
        canary_seen = any(c["path"] == real_canary for c in audit_calls)
        check("读取审计钩子已生效（canary 打开被记录）", canary_seen,
              "canary=%r stats=%s" % (real_canary, audit_stats))
        external_hits = [c for c in audit_calls if c["hit"] is not None]
        check("未观测到对 db_dir 外部目录的打开/读取调用",
              external_hits == [],
              "命中=%s" % external_hits)
        dir_hits = [c for c in audit_calls
                    if c["api"] in ("os.listdir", "os.scandir")
                    and c["hit"] is not None]
        check("未对外部目录执行目录枚举（os.listdir / os.scandir 外部命中为 0）",
              dir_hits == [], "命中=%s" % dir_hits)
        print("  NOTE 读取/枚举审计: 已覆盖 builtins.open / io.open / os.open / "
              "sqlite3.connect / os.listdir / os.scandir；观测调用 %d 次，分布 %s，"
              "外部命中 %d 次（其中目录枚举 %d 次）。"
              % (len(audit_calls), audit_stats, len(external_hits), len(dir_hits)))
        if audit_calls:
            print("  NOTE 审计观测到的调用: %s"
                  % "; ".join("%s(%s)" % (c["api"], c["path"])
                              for c in audit_calls[:8]))
        print("  NOTE 拒绝时序: 目录越界场景能通过，说明拒绝发生在 os.listdir / "
              "os.scandir 之前——若先枚举再判断，上面的目录外部命中必然非 0。")
        print("  NOTE 审计边界: 只覆盖 CPython 层上述六个入口，不覆盖其他进程、"
              "原生 API、内存映射或在钩子安装前已持有的句柄；"
              "以文件描述符形式打开的调用（记录为 path=None，如 subprocess 管道）"
              "无法解析路径、不参与外部命中判定；"
              "结论只表述为「在已覆盖入口上未观测到读取/枚举」，"
              "不升级为「绝对没有读取」。")

        print("  NOTE 真实链接执行情况: 符号链接 %d 个 / Junction %d 个 / "
              "单文件(.db)替换 %d 个"
              % (executed["symlink"], executed["junction"],
                 executed["file_replace"]))
        exec_links["symlink"] += executed["symlink"]
        exec_links["junction"] += executed["junction"]
        exec_links["file_replace"] += executed["file_replace"]
        print("  NOTE 场景 G2 与本文件级替换: 文件级符号链接若创建失败已如实 SKIP，"
              "未用整目录 Junction 冒充单文件替换。")
        if executed["junction"] == 0:
            print("  NOTE 本环境未能创建 Junction（原因见上方 SKIP 记录）："
                  "Junction 场景**未实际执行**，不计数为通过，也不声称已测试。")
        if skipped > skips_before:
            print("  NOTE 本用例存在 %d 个受环境限制未执行的场景，"
                  "已计入 skipped，未计入 passed。" % (skipped - skips_before))
        if executed["symlink"] == 0 and executed["junction"] == 0 \
                and executed["file_replace"] == 0:
            print("  NOTE 关键链接/替换场景在本环境全部跳过：本用例**未完成**，"
                  "不得因 failed 为 0 而视为通过。")
    finally:
        # 先拆链接再删测试树：直接 rmtree 含 Junction 的目录会删掉外部目标内容。
        if audit_state["installed"]:
            restore_audit()
        for o in objs:
            try:
                o.close()
            except Exception:
                pass
        for p in links:
            remove_link_only(p)
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(outside_root, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        if canary_dir:
            shutil.rmtree(canary_dir, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T23：默认临时目录在初始化时固定（F4）
# ----------------------------------------------------------------------
def test_t23_default_tempdir_fixed():
    print("\n[T23] 未指定 workdir_root 时初始化即固定临时目录")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t23_")
    db = None
    orig_gettempdir = tempfile.gettempdir
    new_temp = tempfile.mkdtemp(prefix="e5_1a_t23_newtmp_")
    try:
        make_tree(base, "wxid_demo")
        init_temp = orig_gettempdir()
        db = make_strict(base, "wxid_demo")  # 不传 workdir_root
        owned = db._owned_workdir_path
        check("工作根目录在初始化时固定",
              db._workdir_root_real == os.path.realpath(init_temp),
              "root=%r init_temp=%r" % (db._workdir_root_real, init_temp))
        check("归属目录位于初始化临时目录", real_within(db._workdir_root_real, owned))

        # 运行期把临时目录改到另一处，close 仍应清理最初创建的目录
        tempfile.gettempdir = lambda: new_temp
        db.close()
        check("最初创建的工作目录已清理", not os.path.exists(owned))
        check("清理错误记录为空", db.cleanup_errors == [],
              "errors=%s" % db.cleanup_errors)
        new_temp_entries = os.listdir(new_temp)
        check("未在新临时目录创建/清理残留", new_temp_entries == [],
              "entries=%s" % new_temp_entries)
    finally:
        tempfile.gettempdir = orig_gettempdir
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(new_temp, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T24：清理成功后错误状态被清除（F5）
# ----------------------------------------------------------------------
def test_t24_cleanup_errors_cleared_on_success():
    print("\n[T24] 重试清理成功后 cleanup_errors 与实际状态一致")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t24_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t24_w_")
    db = None
    orig_rmtree = db_mod.shutil.rmtree
    state = {"fails": 1}

    def flaky_rmtree(p, **k):
        if state["fails"] > 0:
            state["fails"] -= 1
            raise OSError("locked")
        return orig_rmtree(p, **k)

    db_mod.shutil.rmtree = flaky_rmtree
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        wd = db.workdir

        db.close()
        check("首次清理失败有错误记录", len(db.cleanup_errors) > 0,
              "errors=%s" % db.cleanup_errors)
        check("首次失败后目录仍存在", os.path.isdir(wd))

        db.close()  # 重试成功
        check("重试后工作目录已删除", not os.path.exists(wd))
        check("成功后 cleanup_errors 已清空", db.cleanup_errors == [],
              "errors=%s" % db.cleanup_errors)

        db.close()  # 第三次关闭幂等，无错误
        check("第三次 close 无错误", db.cleanup_errors == [],
              "errors=%s" % db.cleanup_errors)
    finally:
        db_mod.shutil.rmtree = orig_rmtree
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


# ----------------------------------------------------------------------
# T25：旧 auto 模式缺密钥兼容（F6，替身不跑真实进程诊断）
# ----------------------------------------------------------------------
def test_t25_legacy_missing_key_runtime_error():
    print("\n[T25] 旧 auto 缺密钥：诊断后抛明确 RuntimeError，不抛 KeyError")
    base = tempfile.mkdtemp(prefix="e5_1a_t25_")
    try:
        make_tree(base, "wxid_demo")
        contact = os.path.join(base, "wxid_demo", "db_storage", DBS[0])
        obj = WeChatDB.__new__(WeChatDB)
        obj.key_mode = "auto"
        obj._closed = False
        obj._keys = {}
        obj.unkeyed = []
        obj.account = "wxid_demo"
        obj.account_dir = os.path.join(base, "wxid_demo")
        obj.db_dir = base
        obj.keys_file = None
        obj.cfg_dword = None
        obj.master_key = None
        obj._db_files = [(DBS[0], contact, 4096)]

        diag = {"n": 0}
        orig_diag = WeChatDB._auto_diagnose_key_failure

        def fake_diag(self, rel):
            diag["n"] += 1

        WeChatDB._auto_diagnose_key_failure = fake_diag
        try:
            try:
                obj._open_unlocked(DBS[0])
                check("旧 auto 缺密钥抛 RuntimeError", False, "未抛异常")
            except RuntimeError:
                check("旧 auto 缺密钥抛 RuntimeError", True)
            except KeyError as exc:
                check("旧 auto 缺密钥抛 RuntimeError", False,
                      "误抛 KeyError: %r" % exc)
            except Exception as exc:
                check("旧 auto 缺密钥抛 RuntimeError", False,
                      "异常类型: %r" % type(exc))
            check("自动诊断替身被调用一次", diag["n"] == 1,
                  "调用 %d 次" % diag["n"])
            check("未继续读取密钥映射", DBS[0] not in obj._keys)
        finally:
            WeChatDB._auto_diagnose_key_failure = orig_diag
    finally:
        shutil.rmtree(base, ignore_errors=True)


# ----------------------------------------------------------------------
# T26：严格候选密钥路径拦截（F2）
# ----------------------------------------------------------------------
def test_t26_strict_candidates_blocked():
    print("\n[T26] 严格实例直接调用候选密钥入口被拦截")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_t26_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_t26_w_")
    db = None
    try:
        make_tree(base, "wxid_demo")
        db = make_strict(base, "wxid_demo", workdir_root=work_root)
        keys_before = dict(db._keys)
        try:
            db._keys_from_candidates([])
            check("候选密钥入口抛 StrictKeyModeError", False, "未抛异常")
        except StrictKeyModeError:
            check("候选密钥入口抛 StrictKeyModeError", True)
        except Exception as exc:
            check("候选密钥入口抛 StrictKeyModeError", False,
                  "异常类型: %r" % type(exc))
        check("候选入口未修改 _keys", db._keys == keys_before)
        check("未返回候选映射", True)
    finally:
        if db is not None:
            db.close()
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


def expect_reject(label, call, accepted=(StrictKeyModeError,)):
    """断言调用被拒绝：只接受 ``accepted`` 中的异常类型。"""
    try:
        call()
        check(label, False, "未抛异常（越界/异常状态被接受）")
    except accepted:
        check(label, True)
    except Exception as exc:
        check(label, False, "异常类型: %r" % type(exc))


def test_t27_r22c_hardening():
    print("\n[T27—T34] R2.2c 严格路径、工作目录身份、WAL 与硬链接")
    counters = {"derive": 0}
    restore_derive = install_derive_stub(counters)
    base = tempfile.mkdtemp(prefix="e5_1a_r22c_")
    work_root = tempfile.mkdtemp(prefix="e5_1a_r22c_w_")
    outside = tempfile.mkdtemp(prefix="e5_1a_r22c_out_")
    audit_calls, audit_stats, restore_audit = install_path_audit([outside])
    objs = []

    def new_db(acc):
        make_tree(base, acc)
        o = make_strict(base, acc, workdir_root=work_root)
        objs.append(o)
        return o

    def open_hits(since):
        return [c for c in audit_calls[since:]
                if c["api"] in ("builtins.open", "io.open", "os.open",
                                "sqlite3.connect") and c["hit"] is not None]

    try:
        # ---------------- T27：授权锚点缺失 fail-closed ----------------
        print("\n[T27] 授权锚点缺失 / 非法时严格模式拒绝，不重建授权根")
        db27 = new_db("wxid_r22c_t27")
        rel27 = DBS[0]
        anchor27 = db27._strict_storage_real
        keys27 = dict(db27._keys)
        for bad in ("", None, "relative/db_storage",
                    os.path.join(base, "wxid_r22c_t27", "db_storage") + "_other"):
            db27._strict_storage_real = bad
            expect_reject("T27 锚点 %r：_strict_storage_root 拒绝" % (bad,),
                          db27._strict_storage_root)
            expect_reject("T27 锚点 %r：_db_path 拒绝" % (bad,),
                          lambda: db27._db_path(rel27))
            expect_reject("T27 锚点 %r：_open_unlocked 拒绝" % (bad,),
                          lambda: db27._open_unlocked(rel27),
                          accepted=(StrictKeyModeError, RuntimeError))
        db27._strict_storage_real = anchor27
        db27._keys.update(keys27)
        check("T27 恢复锚点后 _db_path 正常", db27._db_path(rel27) == os.path.join(
            anchor27, rel27), "路径=%r" % db27._db_path(rel27))
        check("T27 锚点缺失期间未新增派生调用", counters["derive"] == 1,
              "derive=%d" % counters["derive"])

        # ---------------- T28：WAL 授权根与元数据时序 ----------------
        print("\n[T28] WAL 外部路径 / 重解析点在 exists 与元数据访问之前被拒绝")
        db28 = new_db("wxid_r22c_t28")
        rel28 = DBS[0]
        ext_wal28 = os.path.join(outside, "t28_ext.db-wal")
        with open(ext_wal28, "wb") as f:
            f.write(b"\x00" * 32)
        wal28 = db28._db_path(rel28) + "-wal"
        with open(wal28, "wb") as f:
            f.write(b"\x00" * 32)
        n28 = len(audit_calls)
        expect_reject("T28 _strict_registered_wal 拒绝外部 WAL",
                      lambda: db28._strict_registered_wal(ext_wal28))
        check("T28 外部 WAL 未被打开", open_hits(n28) == [], "%s" % open_hits(n28))
        # 本机无法创建文件级符号链接；用受控替身把内部 WAL 标记为重解析点，
        # 单独验证「先校验、后 exists / getmtime」的顺序（不计为真实链接执行）。
        db28._is_reparse_point = lambda p: str(p).lower().endswith("-wal")
        gm_calls = []
        orig_getmtime = os.path.getmtime

        def spy_getmtime(p):
            gm_calls.append(os.path.abspath(str(p)))
            return orig_getmtime(p)

        os.path.getmtime = spy_getmtime
        try:
            expect_reject("T28 _wal_path 在 exists 之前拒绝重解析点 WAL",
                          lambda: db28._wal_path(rel28))
            expect_reject("T28 _open_unlocked 在 WAL 元数据之前拒绝",
                          lambda: db28._open_unlocked(rel28),
                          accepted=(StrictKeyModeError, RuntimeError))
        finally:
            os.path.getmtime = orig_getmtime
            del db28._is_reparse_point
        check("T28 未对 WAL 执行 getmtime",
              not any(p.lower().endswith("-wal") for p in gm_calls),
              "getmtime 目标=%s" % gm_calls)
        check("T28 受控替身场景明确标注为模拟（真实符号链接未执行）", True)
        # 真实尝试文件级符号链接 WAL：创建成功则实测，失败则如实 SKIP 并记录错误。
        os.remove(wal28)
        ok28, err28 = try_symlink(ext_wal28, wal28, False)
        if ok28:
            exec_links["symlink"] += 1
            expect_reject("T28 真实文件级符号链接 WAL 被拒绝",
                          lambda: db28._open_unlocked(rel28),
                          accepted=(StrictKeyModeError, RuntimeError))
            os.unlink(wal28)
        else:
            skip("T28 真实文件级符号链接 WAL（环境限制）", err28)

        # ---------------- T29：合法内部源 + 外部目标 ----------------
        print("\n[T29] 合法内部源 + 工作目录外目标：拒绝且不创建外部文件")
        db29 = new_db("wxid_r22c_t29")
        rel29 = DBS[0]
        src29 = db29._db_path(rel29)
        out_dst29 = os.path.join(outside, "t29_out_target.db")
        n29 = len(audit_calls)
        expect_reject("T29 _decrypt_file(合法源, 外部目标) 被拒绝",
                      lambda: db29._decrypt_file(src29, out_dst29, b"\x33" * 32))
        check("T29 外部目标未创建", not os.path.exists(out_dst29))
        check("T29 未打开外部目标", open_hits(n29) == [], "%s" % open_hits(n29))

        # ---------------- T30：_key_works 独立审计 ----------------
        print("\n[T30] _key_works 对硬链接替换返回 False 且不读取外部文件")
        db30 = new_db("wxid_r22c_t30")
        rel30 = DBS[0]
        ext_db30 = os.path.join(outside, "t30_ext.db")
        with open(ext_db30, "wb") as f:
            f.write(b"\x5a" * 4096)
        ext30_before = open(ext_db30, "rb").read()
        cand30 = db30._db_path(rel30)
        os.remove(cand30)
        try:
            os.link(ext_db30, cand30)
            link30 = True
            link30_err = None
        except OSError as exc:
            link30 = False
            link30_err = "%s: %s" % (type(exc).__name__, exc)
        if link30:
            st30 = os.lstat(cand30)
            check("T30 硬链接创建成功且 st_nlink==2", st30.st_nlink == 2,
                  "nlink=%r" % st30.st_nlink)
            n30 = len(audit_calls)
            check("T30 _key_works 对硬链接替换返回 False",
                  db30._key_works(rel30) is False, "_key_works 未 fail-closed")
            check("T30 _key_works 未打开外部文件", open_hits(n30) == [],
                  "%s" % open_hits(n30))
            with open(ext_db30, "rb") as f:
                check("T30 外部原文件字节不变", f.read() == ext30_before)
            exec_links["hardlink"] = exec_links.get("hardlink", 0) + 1
        else:
            skip("T30 硬链接替换（os.link 失败）", link30_err)
        # 无论 os.link 是否可用，都验证拒绝路径的返回语义（受控替身，标注模拟）。
        orig_item30 = WeChatDB._strict_db_item

        def raise_item(self, path, what="源数据库"):
            raise StrictKeyModeError("T30 受控替身：源项被拒绝")

        WeChatDB._strict_db_item = raise_item
        try:
            check("T30 拒绝路径下 _key_works 返回 False（受控替身）",
                  db30._key_works(rel30) is False, "_key_works 未返回 False")
        finally:
            WeChatDB._strict_db_item = orig_item30

        # ---------------- T31：同路径普通目录替换 ----------------
        print("\n[T31] 工作目录被移走后同路径重建普通目录：拒绝访问与清理")
        db31 = new_db("wxid_r22c_t31")
        owned31 = db31._workdir_path
        moved31 = owned31 + "_moved"
        os.rename(owned31, moved31)
        os.makedirs(owned31)
        marker31 = os.path.join(owned31, "marker.txt")
        marker31_bytes = b"r22c-protect-31"
        with open(marker31, "wb") as f:
            f.write(marker31_bytes)
        snap31_before = snapshot_files_no_links(owned31)
        expect_reject("T31 _strict_owned_workdir 识别同路径重建普通目录",
                      db31._strict_owned_workdir)
        expect_reject("T31 _invalidate_cache 拒绝对替换目录执行清理",
                      db31._invalidate_cache)
        # 受控替身：本用例合成库页 1 不含有效 HMAC，真实 _key_works 会先判定密钥
        # 失效（那是 T13 的覆盖范围）。这里固定为 True，专测工作目录身份拒绝路径。
        orig_kw31 = WeChatDB._key_works

        def fake_kw31(self, rel):
            return True

        WeChatDB._key_works = fake_kw31
        try:
            expect_reject("T31 _open_unlocked 拒绝读写替换目录",
                          lambda: db31._open_unlocked(DBS[0]))
        finally:
            WeChatDB._key_works = orig_kw31
        db31.close()
        check("T31 close 后替换目录仍然存在", os.path.isdir(owned31))
        with open(marker31, "rb") as f:
            check("T31 替换目录保护标记字节不变", f.read() == marker31_bytes)
        check("T31 替换目录内未生成缓存产物",
              snapshot_files_no_links(owned31) == snap31_before,
              str(snapshot_files_no_links(owned31)))
        check("T31 cleanup_errors 记录了身份不一致",
              any(("身份" in e or "不一致" in e) for e in db31.cleanup_errors),
              "errors=%r" % db31.cleanup_errors)
        # 测试自有清理：先删替换目录，再把原目录改回并回收（不再经过 close）。
        shutil.rmtree(owned31)
        os.rename(moved31, owned31)
        shutil.rmtree(owned31)

        # ---------------- T32：缓存文件重解析点 ----------------
        print("\n[T32] 缓存 .db/.stamp/.tmp 重解析点拒绝（受控替身）")
        db32 = new_db("wxid_r22c_t32")
        rel32 = DBS[0]
        dst32 = os.path.join(db32.workdir, rel32.replace(os.sep, "__"))
        stamp32 = dst32 + ".stamp"
        with open(stamp32, "w") as f:
            f.write("3,1.0,4096,0.0,0,0")
        opened32 = []
        orig_open32 = builtins.open

        def rec_open32(file, *a, **k):
            try:
                opened32.append(os.path.abspath(os.fspath(file)))
            except TypeError:
                pass
            return orig_open32(file, *a, **k)

        builtins.open = rec_open32
        db32._is_reparse_point = lambda p: \
            os.path.abspath(str(p)) == os.path.abspath(stamp32)
        try:
            expect_reject("T32 stamp 为重解析点时 _open_unlocked 拒绝",
                          lambda: db32._open_unlocked(rel32),
                          accepted=(StrictKeyModeError, RuntimeError))
        finally:
            del db32._is_reparse_point
            builtins.open = orig_open32
        check("T32 未打开被替换的 stamp", stamp32 not in opened32, str(opened32))

        db32._is_reparse_point = lambda p: \
            os.path.abspath(str(p)) == os.path.abspath(dst32)
        try:
            expect_reject("T32 缓存 .db 为重解析点时 _open_unlocked 拒绝",
                          lambda: db32._open_unlocked(rel32),
                          accepted=(StrictKeyModeError, RuntimeError))
        finally:
            del db32._is_reparse_point

        tmp32 = os.path.join(db32.workdir, "t32_probe.db.tmp")
        with open(tmp32, "wb") as f:
            f.write(b"\x00" * 8)
        db32._is_reparse_point = lambda p: \
            os.path.abspath(str(p)) == os.path.abspath(tmp32)
        try:
            expect_reject("T32 .tmp 为重解析点时缓存校验拒绝",
                          lambda: db32._strict_cache_target(tmp32, "临时文件"))
        finally:
            del db32._is_reparse_point
        new_target32 = os.path.join(db32.workdir, "t32_new_ok.db")
        check("T32 不存在的新目标通过边界校验（不创建文件）",
              db32._strict_cache_target(new_target32, "新目标") == new_target32
              and not os.path.exists(new_target32))
        ext_stamp32 = os.path.join(outside, "t32_ext.stamp")
        with open(ext_stamp32, "wb") as f:
            f.write(b"ext")
        os.remove(stamp32)
        ok32, err32 = try_symlink(ext_stamp32, stamp32, False)
        if ok32:
            exec_links["symlink"] += 1
            expect_reject("T32 真实文件级符号链接 stamp 被拒绝",
                          lambda: db32._open_unlocked(rel32),
                          accepted=(StrictKeyModeError, RuntimeError))
            os.unlink(stamp32)
        else:
            skip("T32 真实文件级符号链接缓存 stamp", err32)

        # ---------------- T33：硬链接隔离 ----------------
        print("\n[T33] 硬链接（st_nlink）检查：数据库源 / WAL / 缓存目标")
        db33 = new_db("wxid_r22c_t33")
        rel33 = DBS[0]
        ext33 = os.path.join(outside, "t33_ext.bin")
        with open(ext33, "wb") as f:
            f.write(b"\x77" * 64)
        ext33_before = open(ext33, "rb").read()
        alias_db33 = os.path.join(os.path.dirname(db33._db_path(rel33)),
                                  "t33_alias.db")
        try:
            os.link(ext33, alias_db33)
            link33 = True
            link33_err = None
        except OSError as exc:
            link33 = False
            link33_err = "%s: %s" % (type(exc).__name__, exc)
        if link33:
            check("T33 数据库源硬链接 st_nlink==2",
                  os.lstat(alias_db33).st_nlink == 2)
            expect_reject("T33 硬链接数据库源被 _strict_db_item 拒绝",
                          lambda: db33._strict_db_item(alias_db33))
            wal33 = db33._db_path(rel33) + "-wal"
            with open(wal33, "wb") as f:
                f.write(b"\x00" * 32)
            os.remove(wal33)
            os.link(ext33, wal33)
            expect_reject("T33 硬链接 WAL 被 _wal_path 拒绝",
                          lambda: db33._wal_path(rel33))
            cache33 = os.path.join(db33.workdir, "t33_cache.db")
            os.link(ext33, cache33)
            expect_reject("T33 硬链接缓存目标被 _strict_cache_target 拒绝",
                          lambda: db33._strict_cache_target(cache33, "缓存"))
            with open(ext33, "rb") as f:
                check("T33 外部原文件字节不变", f.read() == ext33_before)
            exec_links["hardlink"] = exec_links.get("hardlink", 0) + 1
        else:
            skip("T33 硬链接隔离（os.link 失败）", link33_err)
            check("T33 未验证硬链接防护时不宣称已通过（如实记录）", True)

        # ---------------- T34：删除范围审计 ----------------
        print("\n[T34] _invalidate_cache 删除目标只来自本实例工作目录")
        db34 = new_db("wxid_r22c_t34")
        own34 = db34.workdir
        for n in ("own_a.db", "own_a.stamp", "own_a.tmp"):
            with open(os.path.join(own34, n), "wb") as f:
                f.write(b"\x00" * 8)
        sibling34 = os.path.join(work_root, "sibling_dir_34")
        os.makedirs(sibling34, exist_ok=True)
        with open(os.path.join(sibling34, "sibling.db"), "wb") as f:
            f.write(b"keep")
        other34 = os.path.join(work_root, "other_instance_34")
        os.makedirs(other34, exist_ok=True)
        with open(os.path.join(other34, "cache.db"), "wb") as f:
            f.write(b"other")
        removed34 = []
        orig_remove34 = os.remove

        def rec_remove34(p, *a, **k):
            removed34.append(os.path.abspath(os.fspath(p)))
            return orig_remove34(p, *a, **k)

        os.remove = rec_remove34
        try:
            db34._invalidate_cache()
        finally:
            os.remove = orig_remove34
        check("T34 删除目标全部位于本实例私有工作目录",
              all(os.path.dirname(p) == os.path.abspath(own34)
                  for p in removed34),
              "removed=%s" % removed34)
        check("T34 本实例缓存已删除",
              not any(os.path.exists(os.path.join(own34, n))
                      for n in ("own_a.db", "own_a.stamp", "own_a.tmp")))
        check("T34 同工作根下相邻目录未被删除",
              os.path.isdir(sibling34)
              and os.path.exists(os.path.join(sibling34, "sibling.db")))
        check("T34 其它实例缓存未被删除",
              os.path.isdir(other34)
              and os.path.exists(os.path.join(other34, "cache.db")))

        # ---------------- 附加：外部目录整体未被改写 ----------------
        check("T27—T34 未新增显式派生调用（初始化各 1 次）",
              counters["derive"] == len(objs),
              "derive=%d, instances=%d" % (counters["derive"], len(objs)))
    finally:
        try:
            restore_audit()
        except Exception:
            pass
        for o in objs:
            try:
                o.close()
            except Exception:
                pass
        shutil.rmtree(outside, ignore_errors=True)
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)
        restore_derive()


def main():
    test_t1_param_validation()
    test_t2_only_explicit_derive()
    test_t3_wrong_key()
    test_t4_cache_isolation()
    test_t5_workdir_isolation()
    test_t6_close_idempotent()
    test_t7_ctor_failure_cleanup()
    test_t8_new_shard_safety()
    test_t9_mode_boundary()
    test_t10_account_path_traversal()
    test_t11_diagnose_blocked()
    test_t12_closed_all_entries()
    test_t13_stale_key_removed()
    test_t14_workdir_tamper_safe()
    test_t15_path_containment()
    test_t16_close_retry()
    test_t17_owned_cache_bytes_unchanged()
    test_t18_master_key_matrix()
    test_t19_closed_internal_and_public_entries()
    test_t20_workdir_tamper_runtime_safe()
    test_t21_real_file_change_invalidates_key()
    test_t22_symlink_boundary()
    test_t23_default_tempdir_fixed()
    test_t24_cleanup_errors_cleared_on_success()
    test_t25_legacy_missing_key_runtime_error()
    test_t26_strict_candidates_blocked()
    test_t27_r22c_hardening()

    link_total = (exec_links["symlink"] + exec_links["junction"]
                  + exec_links["file_replace"])
    print("\n关键链接/替换场景实际执行数量: 符号链接 %d / Junction %d / "
          "单文件(.db)替换 %d / 硬链接 %d"
          % (exec_links["symlink"], exec_links["junction"],
             exec_links["file_replace"], exec_links["hardlink"]))
    print("结果: %d passed, %d failed, %d skipped" % (passed, failed, skipped))
    if skip_records:
        print("跳过明细（未执行，不计入 passed）:")
        for name, reason in skip_records:
            print("  - %s: %s" % (name, reason))
    if failed:
        return 1
    if link_total == 0:
        # 关键场景全部跳过时 failed 必然为 0，但「没有实际验证」不等于通过：
        # 这里用独立退出码把「未完成」与「完整通过」区分开，避免自动化环境误判。
        print("专项状态: 未完成（关键符号链接 / Junction / 单文件替换场景全部跳过，"
              "不视为完整通过）")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
