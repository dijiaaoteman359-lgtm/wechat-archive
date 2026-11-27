# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_submodules

project_root = os.path.dirname(os.path.dirname(os.path.abspath(SPEC)))
hiddenimports = collect_submodules('wechatauto') + [
    'export',
    'search',
    'exporters.xlsx_exporter',
    'exporters.media_archiver',
]

datas = [
    (os.path.join(project_root, 'assets', 'app.ico'), 'assets'),
    (os.path.join(project_root, 'assets', 'app.png'), 'assets'),
    (os.path.join(project_root, 'assets', 'chevron_down.png'), 'assets'),
    (os.path.join(project_root, 'README.md'), '.'),
    (os.path.join(project_root, 'docs', '使用说明.txt'), '.'),
    (os.path.join(project_root, 'LICENSE'), '.'),
    (os.path.join(project_root, 'wechatauto', 'LICENSE'), os.path.join('wechatauto')),
]

a = Analysis(
    [os.path.join(project_root, 'gui', 'main.py')],
    pathex=[project_root],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PySide6.QtWebEngineWidgets',
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineQuick',
        'PySide6.QtQuick',
        'PySide6.QtQml',
        'PySide6.Qt3DCore',
        'PySide6.Qt3DRender',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='微信档案',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(project_root, 'assets', 'app.ico'),
    version=os.path.join(os.path.dirname(os.path.abspath(SPEC)), 'version_info_v1.3.2.txt'),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='微信档案',
)
