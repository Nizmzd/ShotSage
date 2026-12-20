# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成 dist/ShotSage/ShotSage.exe（onedir 绿色目录，ShotSage）。"""
from PyInstaller.utils.hooks import collect_all, collect_submodules
import os

# SPECPATH 由 PyInstaller 注入（本文件所在目录），项目根目录 = packaging 的上一级
PROJ = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = [(PROJ + r"\app\web", "app/web"), (PROJ + r"\scripts\model_sources.json", "app")]
binaries = []
hiddenimports = []

for pkg in ("webview", "lancedb", "rawpy"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception as e:
        print("collect_all fail", pkg, e)

hiddenimports += collect_submodules("uvicorn")
hiddenimports += ["exifread"]
hiddenimports += [
    "websockets", "websockets.legacy", "websockets.legacy.server",
    "uvicorn.logging", "uvicorn.loops", "uvicorn.loops.auto",
    "uvicorn.protocols", "uvicorn.protocols.http", "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan", "uvicorn.lifespan.on", "uvicorn.lifespan.off",
]

a = Analysis(
    [PROJ + r"\desktop\main.py"],
    pathex=[PROJ],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["torch", "onnxruntime", "faster_whisper", "ctranslate2", "tkinter", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ShotSage",
    icon=PROJ + r"\app\web\icon.ico",
    debug=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ShotSage",
)
