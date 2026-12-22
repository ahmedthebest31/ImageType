# -*- mode: python ; coding: utf-8 -*-
"""One folder, not one file.

A onefile build unpacks itself into a temporary folder on every launch, which
makes the window slow to appear and leaves nothing on disk to look at when
something goes wrong. The folder is what the installer copies and what the
portable zip holds.
"""

import sys
from pathlib import Path

# The version comes from the one file that holds it, so the bundle cannot
# disagree with the installer or the update manifest.
sys.path.insert(0, SPECPATH)
from version import APP_VERSION  # noqa: E402

is_windows = sys.platform == "win32"
is_macos = sys.platform == "darwin"
# Stripping is a Linux saving only. On Windows the build is left alone: the
# strip tool that happens to be on a Windows PATH is not for PE files, and a
# stripped Windows build did not start at all.
is_linux = sys.platform.startswith("linux")

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('languages/*.json', 'languages'),
        ('themes/*.qss', 'themes'),
        ('fonts/Amiri/*.ttf', 'fonts/Amiri'),
        ('fonts/cairo/*.ttf', 'fonts/cairo'),
        ('templates/*.json', 'templates'),
        ('assets/icon_64.png', 'assets'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Never reached by this program: it is a window and a picture editor,
        # with no test runner, no network server and no REPL.
        'tkinter', 'turtle', 'turtledemo', 'idlelib', 'curses',
        'unittest', 'doctest', 'pydoc', 'pdb', 'bdb', 'profile', 'pstats',
        'xmlrpc', 'lib2to3', 'distutils', 'setuptools', 'pip', 'ensurepip',
        'test', 'sqlite3', 'dbm', 'mailbox', 'smtpd', 'smtplib',
        # Nothing here imports it: QtNetwork's TLS backend is the only reason
        # PyInstaller collects it, and QtNetwork goes too.
        'cryptography',
    ],
    noarchive=False,
    optimize=0,
)
# Prune what the program never loads: Qt ships translations for every language
# and plugins for features this app does not use. The app carries its own five
# language files, so no .qm file is ever read, and it has no database, no
# multimedia framework, no printing and no QML.
_DROP = (
    '/Qt/translations/',
    '/Qt/plugins/sqldrivers/',
    '/Qt/plugins/multimedia/',
    '/Qt/plugins/mediaservice/',
    '/Qt/plugins/printsupport/',
    '/Qt/qml/',
    '/Qt/plugins/wayland',
    '/Qt/plugins/egldeviceintegrations/',
    '/Qt/plugins/generic/',
    '/Qt/plugins/networkinformation/',
    '/Qt/plugins/tls/',
    '/PySide6/QtQuick',
    '/PySide6/QtQml',
    '/PySide6/QtVirtualKeyboard',
    # Qt libraries that only those modules need. The window is plain Widgets.
    '/Qt/lib/libQt6Quick',
    '/Qt/lib/libQt6Qml',
    '/Qt/lib/libQt6VirtualKeyboard',
    '/Qt/lib/libQt6Pdf',
    '/Qt/plugins/imageformats/libqpdf',
    '/Qt/plugins/platformthemes/',
)


# The libraries that only the dropped modules need, by the name they are
# collected under. On Linux PyInstaller writes a link called libQt6Qml.so.6
# beside the folder that holds the real file, so dropping the file alone leaves
# a link pointing at nothing.
_DROP_LIBRARIES = (
    'libQt6Quick', 'libQt6Qml', 'libQt6VirtualKeyboard', 'libQt6Pdf',
    'Qt6Quick', 'Qt6Qml', 'Qt6VirtualKeyboard', 'Qt6Pdf',
    # The update check is Python's requests, not Qt's network stack.
    'libQt6Network', 'Qt6Network',
    # GTK is only reached by the platform theme plugin, which is dropped.
    'libgtk-3', 'libgtk', 'libgdk-3', 'libgdk_pixbuf',
)


def _keep(entry):
    dest = str(entry[0]).replace('\\', '/')
    if any(part in dest for part in _DROP):
        return False
    name = dest.rsplit('/', 1)[-1]
    return not any(name.startswith(library) for library in _DROP_LIBRARIES)


a.datas = [d for d in a.datas if _keep(d)]
a.binaries = [b for b in a.binaries if _keep(b)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ImageType',
    debug=False,
    bootloader_ignore_signals=False,
    strip=is_linux,
    # No UPX: it trips antivirus scanners and slows the first launch.
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    # A crash dialog is no use to the user this program is written for, and it
    # hangs any script that starts the program: the traceback goes to stderr
    # instead, where it can be read and attached to a bug report.
    disable_windowed_traceback=True,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon_64.ico' if is_windows else 'assets/icon_64.png',
    version='file_version_info.txt' if is_windows else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=is_linux,
    upx=False,
    upx_exclude=[],
    name='ImageType',
)

if is_macos:
    # macOS needs a real bundle: without one there is no app to open, no icon
    # in the Dock, and no way past the unsigned-app warning.
    app = BUNDLE(
        coll,
        name='ImageType.app',
        icon=None,
        bundle_identifier='com.ahmedsamy.imagetype',
        version=APP_VERSION,
        info_plist={
            'CFBundleName': 'ImageType',
            'CFBundleDisplayName': 'ImageType',
            'CFBundleShortVersionString': APP_VERSION,
            'CFBundleVersion': APP_VERSION,
            'NSHighResolutionCapable': True,
            'LSMinimumSystemVersion': '12.0',
        },
    )
