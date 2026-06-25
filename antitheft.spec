# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Anti-Theft -> single-file AntiTheft.exe (no console)

from PyInstaller.utils.hooks import collect_all

datas = [('web/templates', 'web/templates'), ('web/static', 'web/static')]
binaries = []
hiddenimports = [
    'engineio.async_drivers.threading',   # required by flask-socketio threading mode
    'win32timezone',
]

# bundle the native bits of winsdk (accelerometer), opencv (face + haar cascades),
# and sounddevice (PortAudio dll for the microphone)
for pkg in ('winsdk', 'cv2', 'sounddevice', '_sounddevice_data'):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='AntiTheft',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,        # no console window
    disable_windowed_traceback=False,
    icon='assets/logo.ico',
)
