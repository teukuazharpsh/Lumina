# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec untuk Lumina (PySide6 + Fluent Widgets) — build mode ONEDIR.

Cara pakai (dari folder proyek, di venv 64-bit yang bersih):
    pip install -r requirements.txt pyinstaller
    pyinstaller --clean --noconfirm Lumina.spec

Profil build lewat environment variable:
    LUMINA_FULL=1  -> ikut sertakan PyMuPDF + Google API client
                      (preview PDF & upload Drive aktif)
    (default 0)    -> build Lite, ukuran paling kecil

Contoh (Windows cmd):
    set LUMINA_FULL=1
    pyinstaller --clean --noconfirm Lumina.spec

Hasil: dist/Lumina/Lumina.exe (folder onedir).
File credentials.json / token.json TIDAK dibundel — letakkan di samping .exe.
"""

import os

PROJECT_DIR = globals().get('SPECPATH', os.path.abspath('.'))

try:
    from PyInstaller.utils.hooks import collect_data_files
    qfw_datas = collect_data_files('qfluentwidgets')
except Exception:
    qfw_datas = []

LUMINA_FULL = os.environ.get('LUMINA_FULL', '0') == '1'

# ------------------------------------------------------------
# Modul yang dibuang untuk memperkecil ukuran
# ------------------------------------------------------------
excludes = [
    # stdlib yang tidak dipakai
    'unittest', 'pydoc', 'doctest', 'test', 'lib2to3',
    'distutils', 'setuptools', 'pip', 'wheel',
    # library berat yang tidak dipakai aplikasi ini
    'numpy', 'pandas', 'matplotlib', 'scipy', 'IPython', 'pytest',
    # paket berat yang memang tidak dipakai (sisa dependensi PyMuPDF 2.x dsb.)
    'onnxruntime', 'pymupdf_layout', 'pymupdf4llm', 'networkx', 'tabulate',
    # modul Qt berat yang tidak dipakai (hemat puluhan-ratusan MB)
    'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick',
    'PySide6.QtWebChannel', 'PySide6.QtWebSockets',
    'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets', 'PySide6.QtQuick3D',
    'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.Qt3DInput',
    'PySide6.Qt3DLogic', 'PySide6.Qt3DExtras', 'PySide6.Qt3DAnimation',
    'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
    'PySide6.QtCharts', 'PySide6.QtDataVisualization', 'PySide6.QtGraphs',
    'PySide6.QtDesigner', 'PySide6.QtUiTools',
    'PySide6.QtBluetooth', 'PySide6.QtNfc',
    'PySide6.QtLocation', 'PySide6.QtPositioning',
    'PySide6.QtNetworkAuth', 'PySide6.QtSql', 'PySide6.QtTest',
    'PySide6.QtOpenGL', 'PySide6.QtOpenGLWidgets',
    'PySide6.QtPdf', 'PySide6.QtPdfWidgets',
    'PySide6.QtSensors', 'PySide6.QtSerialPort', 'PySide6.QtSerialBus',
    'PySide6.QtRemoteObjects', 'PySide6.QtHelp',
]

if not LUMINA_FULL:
    excludes += [
        'google', 'googleapiclient',
        'google_auth_oauthlib', 'google_auth_httplib2',
        'google_auth', 'httplib2', 'oauthlib',
        'pymupdf', 'fitz',
        # requests hanya dibutuhkan google-auth-oauthlib pada build Full
        'requests', 'requests_oauthlib',
        'urllib3', 'certifi', 'charset_normalizer', 'idna',
    ]

datas = [
    (os.path.join(PROJECT_DIR, 'logo.ico'), '.'),
    (os.path.join(PROJECT_DIR, 'logo.png'), '.'),
] + qfw_datas

a = Analysis(
    [os.path.join(PROJECT_DIR, 'Lumina.py')],
    pathex=[PROJECT_DIR],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Lumina',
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
    icon=os.path.join(PROJECT_DIR, 'logo.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Lumina',
)
