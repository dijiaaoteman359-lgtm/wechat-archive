# -*- coding: utf-8 -*-
"""统一配置管理。"""
import os
import tempfile
from PySide6.QtCore import QSettings

APP_ORG = "WeChatExportTool"
APP_NAME = "WeChatExport"
KEY_OUTPUT_DIR = "output_dir"
KEY_WECHAT_DB_DIR = "wechat_db_dir"
KEY_WECHAT_ACCOUNT = "wechat_account"


def _settings():
    return QSettings(APP_ORG, APP_NAME)


def get_output_dir() -> str:
    return _settings().value(KEY_OUTPUT_DIR, "")


def get_wechat_db_dir() -> str:
    return str(_settings().value(KEY_WECHAT_DB_DIR, "") or "").strip()


def get_wechat_account() -> str:
    return str(_settings().value(KEY_WECHAT_ACCOUNT, "") or "").strip()


def is_valid_source_dir(path: str) -> tuple[bool, str]:
    """微信数据目录只需存在且可读，不对原始目录做写入探测。"""
    if not path or not path.strip():
        return False, "路径为空"
    p = path.strip()
    if not os.path.exists(p):
        return False, "目录不存在"
    if not os.path.isdir(p):
        return False, "不是目录"
    try:
        os.listdir(p)
    except OSError as e:
        return False, "目录不可访问: %s" % e
    return True, ""


def test_dir_writable(path: str) -> tuple[bool, str]:
    fd = -1
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=path, prefix=".wt_")
        with os.fdopen(fd, "w") as f:
            f.write("")
        fd = -1
    except OSError as e:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        return False, f"目录不可写: {e}"
    if tmp and os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError as e:
            return False, f"临时文件清理失败: {e}"
    return True, ""


def is_valid_dir(path: str) -> tuple[bool, str]:
    if not path or not path.strip():
        return False, "路径为空"
    p = path.strip()
    if not os.path.exists(p):
        return False, "目录不存在"
    if not os.path.isdir(p):
        return False, "不是目录"
    return test_dir_writable(p)


def set_output_dir(path: str) -> tuple[bool, str]:
    ok, reason = is_valid_dir(path)
    if not ok:
        return False, reason
    s = _settings()
    old = s.value(KEY_OUTPUT_DIR, "")
    s.setValue(KEY_OUTPUT_DIR, path.strip())
    s.sync()
    if s.status() != QSettings.NoError:
        s.setValue(KEY_OUTPUT_DIR, old)
        s.sync()
        return False, "QSettings 写入失败"
    return True, ""


def set_wechat_settings(db_dir: str, account: str) -> tuple[bool, str]:
    """保存真实微信数据源配置；空值表示自动检测/自动选择。"""
    db_dir = (db_dir or "").strip()
    account = (account or "").strip()
    if db_dir:
        ok, reason = is_valid_source_dir(db_dir)
        if not ok:
            return False, reason
    s = _settings()
    old_dir = s.value(KEY_WECHAT_DB_DIR, "")
    old_account = s.value(KEY_WECHAT_ACCOUNT, "")
    if db_dir:
        s.setValue(KEY_WECHAT_DB_DIR, db_dir)
    else:
        s.remove(KEY_WECHAT_DB_DIR)
    if account:
        s.setValue(KEY_WECHAT_ACCOUNT, account)
    else:
        s.remove(KEY_WECHAT_ACCOUNT)
    s.sync()
    if s.status() != QSettings.NoError:
        if old_dir:
            s.setValue(KEY_WECHAT_DB_DIR, old_dir)
        else:
            s.remove(KEY_WECHAT_DB_DIR)
        if old_account:
            s.setValue(KEY_WECHAT_ACCOUNT, old_account)
        else:
            s.remove(KEY_WECHAT_ACCOUNT)
        s.sync()
        return False, "QSettings 写入失败"
    return True, ""
