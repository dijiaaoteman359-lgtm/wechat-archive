# -*- coding: utf-8 -*-
"""E5 T43 静态守卫：SearchPage 不得残留演示数据与直接数据源调用。

原始目标：E3 结束前删除旧 `_run_demo` 和硬编码会话列表。

本守卫只读取源码 AST/文本，不实例化 GUI，不连接数据源，不访问真实微信数据库。
边界：
- 能证明 SearchPage 源码不存在名为 `_run_demo` 的函数/方法；
- 能证明 SearchPage 模块/类级没有包含 `username` 键的字面量会话列表；
- 能证明 SearchPage 不直接导入 `wechatauto.db`/`sqlite3`，不直接调用数据源列表/消息读取接口；
- 不能证明运行时通过动态字符串或外部注入构造的演示数据；该风险由运行时测试与工厂契约覆盖。
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "gui", "pages", "search_page.py")

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  OK  %s" % name)
    else:
        failed += 1
        print("  FAIL %s  %s" % (name, detail))


def walk_nodes(tree):
    for node in ast.walk(tree):
        yield node


def main():
    print("E5-T43 SearchPage 静态守卫")
    print("TARGET=%s" % TARGET)
    if not os.path.isfile(TARGET):
        print("FAIL 目标文件不存在")
        return 1
    with open(TARGET, encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source, filename=TARGET)

    func_names = set()
    class_names = set()
    assignments = []
    imports = []
    calls = []
    for node in walk_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            func_names.add(node.name)
        elif isinstance(node, ast.ClassDef):
            class_names.add(node.name)
        elif isinstance(node, ast.Assign):
            assignments.append(node)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            imports.append(node.module or "")
        elif isinstance(node, ast.Call):
            calls.append(node)

    # 1. 旧 _run_demo 必须完全删除。
    check("没有 _run_demo 函数/方法", "_run_demo" not in func_names and "_run_demo" not in source)
    check("没有 demo 命名的函数/方法",
          not any("demo" in name.lower() for name in func_names),
          "functions=%r" % sorted(func_names))

    # 2. 模块/类级不得有包含 username 的字面量会话列表。
    literal_chat_lists = []
    for node in assignments:
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            continue
        for elt in node.value.elts:
            if not isinstance(elt, ast.Dict):
                continue
            keys = []
            hardcoded_username = False
            for k, v in zip(elt.keys, elt.values):
                if isinstance(k, ast.Constant) and isinstance(k.value, str):
                    keys.append(k.value)
                    if k.value == "username" and isinstance(v, ast.Constant) and isinstance(v.value, str):
                        hardcoded_username = True
            if hardcoded_username:
                literal_chat_lists.append(ast.get_source_segment(source, node) or ast.dump(node))
                break
    check("没有字面量 username 会话列表", not literal_chat_lists,
          "found=%r" % literal_chat_lists)

    # 3. 不直接导入真实数据层/数据库。
    bad_imports = [
        m for m in imports
        if m == "sqlite3" or m == "wechatauto" or m.startswith("wechatauto.")
        or m == "wechatauto.db"
    ]
    check("不直接导入 wechatauto.db/sqlite3", not bad_imports, "imports=%r" % bad_imports)

    # 4. SearchPage 不直接调用数据源业务读取接口。
    forbidden_calls = {"list_message_chats", "list_message_chats_with_diagnostics", "get_messages"}
    direct_data_calls = []
    for node in calls:
        if isinstance(node.func, ast.Attribute) and node.func.attr in forbidden_calls:
            direct_data_calls.append("%s at line %s" % (node.func.attr, node.lineno))
    check("不直接调用数据源列表/消息接口", not direct_data_calls,
          "calls=%r" % direct_data_calls)

    # 5. SearchPage 不直接调用 factory.create()；创建只发生在 Loader/Worker 线程。
    factory_create_calls = []
    for node in calls:
        if isinstance(node.func, ast.Attribute) and node.func.attr == "create":
            factory_create_calls.append("create at line %s" % node.lineno)
    check("SearchPage 不直接调用 factory.create()", not factory_create_calls,
          "calls=%r" % factory_create_calls)

    # 6. 搜索链路仍使用真实的 Loader/Worker 类型，而不是内联演示数据。
    check("引用 ChatListLoader", "ChatListLoader" in source)
    check("引用 SearchWorker", "SearchWorker" in source)

    # 7. 不允许用已删除的演示加载入口或直接 db 属性绕过工厂。
    check("没有 self.db 属性", "self.db" not in source)
    check("没有 _load_demo_chats", "_load_demo_chats" not in source)

    print("\nSUMMARY: %d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
