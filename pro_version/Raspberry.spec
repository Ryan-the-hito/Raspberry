# -*- mode: python ; coding: utf-8 -*-


block_cipher = None

# Last synced from the source folder 2026-12-24: Raspberry/pro/Raspberry_v1.0.2 (= 1.0.1new2 + the version: "System Language"
# reads the Mac's language list, the look flips between light and dark in a growing circle (glass_kit), tools the person
# switched off are not offered to other programs (app_mcp_host)). Nothing new to bundle, nothing new to sign.
# Replaced files: ~/Downloads/Raspberrynew_backup_20261224_1.0.2.
# 2026-12-09 (1.0.1): bundled since then: app_backup.py (next to Raspberry.py) and ten more translations
# (de es fr it pt_BR tr ru th ko zh_TW .qm).
# 1.0.0 is built in two steps: `pyinstaller --clean --noconfirm Raspberry.spec` (→ dist/Raspberry Agent.app), then
# `./make_raspberry_app.sh dist` (→ dist/Raspberry.app = what is shipped); the signing commands are at the top of
# make_raspberry_app.sh.
# 2026-11-28: com.ryanthehito.raspberry.plist is no longer bundled — "Start on login" (app_desktop.LoginItem)
# writes ~/Library/LaunchAgents/com.ryanthehito.raspberry.plist itself, with the app's real path + "autostart".

# The version comes from Raspberry.py's VERSION (same folder): the one-click update compares the
# installed app's version with the release, so the two must never differ.
import os, re
with open(os.path.join(SPECPATH, 'Raspberry.py'), encoding='utf-8') as _handle:
    __version__ = re.search(r'^VERSION\s*=\s*["\']([0-9.]+)["\']', _handle.read(), re.M).group(1)

info_plist = {
    # no Dock icon at the very start: Raspberry shows it itself (show_dock_icon) at once when "Show on all Spaces"
    # is off; with it on (2026-11-29) never — the outer Raspberry.app is the Dock icon (make_raspberry_app.sh)
    'LSUIElement': True,
    #'LSBackgroundOnly': True,
    'NSHumanReadableCopyright': 'Copyright © 2025 Yixiang SHEN. All rights reserved.',
    # the build number only ever grows: major × 10000 + minor × 100 + last (0.0.16 was 16 and 0.0.20 is 20, as
    # before; 1.0.0 = 10000 — the last number alone would have made 1.0.0 build 0, below the released 0.0.20)
    'CFBundleVersion': str(sum(int(part) * weight for part, weight in zip(__version__.split('.'), (10000, 100, 1)))),
    'CFBundleShortVersionString': __version__,
    "LSApplicationCategoryType": "public.app-category.productivity",
    "com.apple.security.app-sandbox": True,
    "NSPrincipalClass": "NSApplication",
    "LSMinimumSystemVersion": "15.0",
    'NSHighResolutionCapable': True,
    "ITSAppUsesNonExemptEncryption": False,
    "CFBundleDisplayName": "Raspberry", 
    "CFBundleName": "Raspberry", 
    'NSAppleEventsUsageDescription': 'This app sends AppleEvents to control other applications.'
}

a = Analysis(
    ['Raspberry.py'],
    pathex=[SPECPATH],
    binaries=[],
    # Raspberry_menu.icns = the menu-bar icon (Ryan's picture, 2026-11-29; with "Show on all Spaces" on)
    # Raspberry_desk2.icns = the glass Dock icon (Actions › Dock icon, 2026-11-29; make_raspberry_app.sh also puts it
    # into the Dock tile plug-in)
    datas=[('Raspberry_desk.icns', '.'), ('Raspberry_desk2.icns', '.'), ('Raspberry_menu.png', '.'), ('Raspberry_menu.icns', '.'), ('wechat50.png', '.'), ('wechat20.png', '.'), ('wechat10.png', '.'), ('wechat5.png', '.'), ('alipay50.png', '.'), ('alipay20.png', '.'), ('alipay10.png', '.'), ('alipay5.png', '.'), ('lporg', '.'),
           # the translations go to Resources/i18n (Raspberry copies that folder out on every start); config.yml is lporg's.
           # 2026-12-09: twelve (English has none) — the interface languages of the Language menu
           ('zh_CN.qm', 'i18n'), ('ja_JP.qm', 'i18n'), ('zh_TW.qm', 'i18n'), ('ko.qm', 'i18n'), ('de.qm', 'i18n'),
           ('es.qm', 'i18n'), ('fr.qm', 'i18n'), ('it.qm', 'i18n'), ('pt_BR.qm', 'i18n'), ('tr.qm', 'i18n'),
           ('ru.qm', 'i18n'), ('th.qm', 'i18n'), ('config.yml', '.')],
    # 2026-11-16 (Liquid Glass): glass_kit.py, raspberry_ui.py and smooth_widgets.py lie next to Raspberry.py
    # (the main file imports them).
    hiddenimports=['subprocess', 'AppKit', 'Quartz', 'Foundation', 'objc', 'PyQt6.sip', 'glass_kit', 'raspberry_ui', 'smooth_widgets',
                   # 2026-11-23: the tools for an assistant app (imported inside a function at start; app_mcp_host is
                   # also the --mcp-stdio bridge, imported at the very top of Raspberry.py)
                   'app_mcp_host', 'raspberry_mcp',
                   'PyQt6.QtTest',    # glass_kit lets go of the right mouse button after a native menu with it
                   # 2026-11-28 (shared Mac parts): app_desktop = start on login, one copy at a time (QLockFile +
                   # QLocalServer from QtNetwork), Dock click, system notifications (pyobjc's UserNotifications,
                   # imported inside functions), the error log; glass_kit now imports numpy (the soft shadow)
                   'app_desktop', 'PyQt6.QtNetwork', 'UserNotifications', 'numpy',
                   # 2026-12-04: the automatic backup of the groups and the order (app_backup.py lies next to
                   # Raspberry.py, the copy shared with Tomato)
                   'app_backup'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', '_tkinter', 'tcl', 'tk'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Raspberry',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Raspberry',
)
# 2026-11-29 (Ryan's way, so Raspberry opens over full-screen apps from the Dock): what PyInstaller builds is the
# program itself, "Raspberry Agent.app" (no Dock icon, its own bundle id). make_raspberry_app.sh then puts it into
# Raspberry.app/Contents/Helpers/ — the outer Raspberry.app (bundle id com.ryanthehito.raspberry, the one the
# one-click update and the Dock know) is only the small Dock shell (raspberry-dock.c). Ship the OUTER app.
app = BUNDLE(
    coll,
    name='Raspberry Agent.app',
    icon='Raspberry_desk.icns',
    info_plist=info_plist,
    bundle_identifier='com.ryanthehito.raspberry.agent',
    version=__version__,
)
