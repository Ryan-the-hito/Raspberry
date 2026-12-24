# -*- coding: utf-8 -*-
"""The Mac parts every app of the family has, in one place (2026-11-28).

Ryan 2026-11-28: launch at login "所有的都要有"; "点 Dock 可叫回窗口，防止同时开两个…其他所有的软件都需要";
system notifications, the log file and the rest "全部统一成 Broccoli 的做法"; "解决一个问题，其他几个也要解决问题".
Master copy: shared/app_desktop.py — every app carries an identical copy (shared/check_copies.py). Each .app is
complete by itself: nothing here reads or writes another app's files; everything is written only under
~/Library/Application Support/<bundle id>/ and (launch at login) ~/Library/LaunchAgents/.

  install_error_log(folder, name)      the log file (Tomato's: <name>_errors.log beside the data folder),
                                       kept small; uncaught errors and hard crashes are written into it too.
  LoginItem(bundle_id)                 "Launch at login": a LaunchAgent that opens the app with "autostart"
                                       in the background; started_at_login() tells such a start apart.
  SingleInstance(bundle_id, folder)    one copy at a time: a second copy asks the first to show its window and quits.
  install_reopen_handler(callback)     a click on the Dock icon (and "open" of the running app) calls callback.
  Notifier(app_name)                   real system notifications (UNUserNotificationCenter, Broccoli's way).
  write_text_atomic / write_json_atomic / read_json   settings files that are never left half written.
  keep_window_on_its_spaces(ns_window) right before a window marked "on every Space" is shown: one the system
                                       took off every Space meanwhile is put back, or it would not be drawn.
  system_ui_language(available)        "Follow the system": the first of the Mac's languages the app has.
No Qt widgets here; Qt Core / Network only where needed.
"""
import faulthandler
import hashlib
import json
import logging
import logging.handlers
import os
import sys
import tempfile
import threading
import time

LOG_MAX_BYTES = 1024 * 1024
LOG_BACKUPS = 2
_CRASH_FILES = []


# ── the log file ──────────────────────────────────────────────────────────────────────────────────────
def install_error_log(folder: str, name: str, level=logging.INFO) -> str:
    """<folder>/<name>_errors.log (Tomato's place and name, 2026-11): every logging message from INFO up, the
    traceback of an error nobody caught (main thread or another thread) and, after a hard crash, where every
    thread was (<name>_crash.log). At most ~1 MB plus two older parts. Returns the log's path."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, '%s_errors.log' % name)
    root = logging.getLogger()
    if not any(getattr(handler, '_app_error_log', False) for handler in root.handlers):
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS,
                                                       encoding='utf-8')
        handler._app_error_log = True
        handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(threadName)s - %(message)s'))
        root.addHandler(handler)
        if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
                   for h in root.handlers):
            root.addHandler(logging.StreamHandler())
        if root.level == logging.NOTSET or root.level > level:
            root.setLevel(level)
    previous_hook = sys.excepthook

    def excepthook(kind, value, trace):
        logging.getLogger().error('Uncaught error', exc_info=(kind, value, trace))
        if previous_hook not in (None, sys.__excepthook__):
            try:
                previous_hook(kind, value, trace)
            except Exception:
                pass

    if not getattr(sys.excepthook, '_app_error_log', False):
        excepthook._app_error_log = True
        sys.excepthook = excepthook

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        logging.getLogger().error('Uncaught error in thread %s', getattr(args.thread, 'name', '?'),
                                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    threading.excepthook = thread_hook
    try:
        crash = os.path.join(folder, '%s_crash.log' % name)
        if os.path.exists(crash) and os.path.getsize(crash) > LOG_MAX_BYTES:
            os.replace(crash, crash + '.1')
        handle = open(crash, 'a', encoding='utf-8')
        handle.write('\n=== started %s (pid %d) ===\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), os.getpid()))
        handle.flush()
        _CRASH_FILES.append(handle)                 # kept open: faulthandler writes into it when the app dies
        faulthandler.enable(file=handle, all_threads=True)
    except Exception:
        logging.exception('The crash log could not be opened.')
    return path


# ── files that are never half written ─────────────────────────────────────────────────────────────────
def write_text_atomic(path: str, text: str, encoding: str = 'utf-8'):
    """The new text goes into a file beside the old one, is flushed to disk and then takes the old one's
    place in one step: a crash or a full disk while writing leaves the old file, never half of the new one
    (Broccoli's settings store, 2026-10-14)."""
    folder = os.path.dirname(os.path.abspath(path)) or '.'
    os.makedirs(folder, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix='.' + os.path.basename(path) + '.', suffix='.tmp', dir=folder)
    try:
        with os.fdopen(handle, 'w', encoding=encoding, newline='') as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        try:
            os.chmod(temporary, os.stat(path).st_mode & 0o777)
        except OSError:
            os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


def write_json_atomic(path: str, data, **dump_options):
    options = {'ensure_ascii': False, 'indent': 2}
    options.update(dump_options)
    write_text_atomic(path, json.dumps(data, **options))


def read_json(path: str, default=None):
    """The file's data; `default` when it is missing or cannot be read (a damaged file is kept beside it as
    <name>.damaged-<time> so nothing is lost, and the app starts with the default instead of failing)."""
    if not os.path.exists(path):
        return default
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            return json.load(handle)
    except Exception:
        logging.exception('Could not read %s; starting from the default.', path)
        try:
            os.replace(path, '%s.damaged-%s' % (path, time.strftime('%Y%m%d-%H%M%S')))
        except OSError:
            pass
        return default


# ── launch at login ───────────────────────────────────────────────────────────────────────────────────
AUTOSTART_ARGUMENT = 'autostart'


def running_app_bundle() -> str:
    """The .app this program runs from ('' when it runs from source)."""
    if not getattr(sys, 'frozen', False):
        return ''
    path = os.path.abspath(sys.executable)
    while path and path != os.path.dirname(path):
        if path.endswith('.app'):
            return path
        path = os.path.dirname(path)
    return ''


def started_at_login() -> bool:
    """True when this start came from "Launch at login" (the LaunchAgent passes "autostart")."""
    return AUTOSTART_ARGUMENT in sys.argv[1:]


class LoginItem:
    """"Launch at login" = ~/Library/LaunchAgents/<bundle id>.plist (the label Broccoli and Raspberry already
    used, so a switch that was on stays on). It opens the app where it really is (not a fixed /Applications
    path), in the background, with "autostart" — the app then stays in the menu bar and opens no window
    (Ryan 2026-11-28)."""

    def __init__(self, bundle_id: str, log_folder: str = ''):
        self.label = bundle_id
        self.log_folder = log_folder

    @property
    def path(self) -> str:
        return os.path.join(os.path.expanduser('~'), 'Library', 'LaunchAgents', self.label + '.plist')

    def is_enabled(self) -> bool:
        return os.path.exists(self.path)

    def program_arguments(self) -> list:
        bundle = running_app_bundle()
        if bundle:
            return ['/usr/bin/open', '-g', bundle, '--args', AUTOSTART_ARGUMENT]
        main = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ''
        return [sys.executable, main, AUTOSTART_ARGUMENT] if main else [sys.executable, AUTOSTART_ARGUMENT]

    def payload(self) -> dict:
        data = {'Label': self.label, 'ProgramArguments': self.program_arguments(), 'RunAtLoad': True,
                'KeepAlive': False, 'LimitLoadToSessionType': 'Aqua', 'ProcessType': 'Interactive'}
        if self.log_folder:
            data['StandardOutPath'] = os.path.join(self.log_folder, 'start_on_login.out.log')
            data['StandardErrorPath'] = os.path.join(self.log_folder, 'start_on_login.err.log')
        return data

    def set_enabled(self, enabled: bool):
        import plistlib
        if enabled:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            if self.log_folder:
                os.makedirs(self.log_folder, exist_ok=True)
            write_text_atomic(self.path, plistlib.dumps(self.payload()).decode('utf-8'))
        elif os.path.exists(self.path):
            os.remove(self.path)

    def refresh(self):
        """When it is on: point it at where the app is now (the app was moved, or an older version wrote a
        fixed path or another form). Only the packaged app does it: a start from source must not point the real
        login item at the source files (Raspberry agent, 2026-11-28)."""
        if not self.is_enabled() or not running_app_bundle():
            return
        import plistlib
        try:
            with open(self.path, 'rb') as handle:
                current = plistlib.load(handle)
        except Exception:
            current = {}
        if current.get('ProgramArguments') != self.program_arguments() or current.get('Label') != self.label:
            try:
                self.set_enabled(True)
            except Exception:
                logging.exception('Launch at login could not be brought up to date.')


# ── one copy at a time ────────────────────────────────────────────────────────────────────────────────
class SingleInstance:
    """The first copy holds a lock file in its data folder and listens on a local socket; a second copy
    (another copy of the .app, `open -n`, a start from the terminal) finds the lock, asks the first one to
    show its window and quits. The socket's name carries the data folder, so a test with its own data
    folder never reaches the real app."""

    def __init__(self, bundle_id: str, data_folder: str, lock_name: str = '.instance.lock'):
        self.bundle_id = bundle_id
        self.data_folder = data_folder
        self.lock_name = lock_name            # Broccoli keeps its older '.broccoli-instance.lock'
        digest = hashlib.md5(os.path.abspath(data_folder).encode('utf-8')).hexdigest()[:8]
        # a full, short path: Qt would put a bare name into $TMPDIR, and a long TMPDIR (test runs) went past the
        # 104 characters a socket path may have. Only this user can connect (UserAccessOption).
        self.socket_name = '/tmp/ryanthehito-%s-%s-%d.sock' % (bundle_id.split('.')[-1], digest, os.getuid())
        self._lock = None
        self._server = None
        self._callback = None

    def acquire(self, timeout_ms: int = 0) -> bool:
        """True = this is the only copy (keep the returned object alive). False = another copy runs: it was
        asked to show itself; quit now."""
        from PyQt6.QtCore import QLockFile
        os.makedirs(self.data_folder, exist_ok=True)
        lock = QLockFile(os.path.join(self.data_folder, self.lock_name))
        lock.setStaleLockTime(0)
        if not lock.tryLock(timeout_ms):
            self._wake_other()
            return False
        self._lock = lock
        return True

    def _wake_other(self):
        try:
            from PyQt6.QtNetwork import QLocalSocket
            socket = QLocalSocket()
            socket.connectToServer(self.socket_name)
            if socket.waitForConnected(1500):
                socket.write(b'show\n')
                socket.flush()
                socket.waitForBytesWritten(1000)
                socket.disconnectFromServer()
        except Exception:
            logging.exception('Could not reach the copy that already runs.')

    def listen(self, callback):
        """callback() on the main thread when a second copy asks this one to show itself."""
        from PyQt6.QtNetwork import QLocalServer
        self._callback = callback
        server = QLocalServer()
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self.socket_name)          # a socket file left by a copy that died
        if not server.listen(self.socket_name):
            logging.warning('Single instance: cannot listen on %s: %s', self.socket_name, server.errorString())
            return
        server.newConnection.connect(self._on_connection)
        self._server = server

    def _on_connection(self):
        server = self._server
        while server is not None and server.hasPendingConnections():
            socket = server.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._on_message(s))
            socket.disconnected.connect(socket.deleteLater)

    def _on_message(self, socket):
        data = bytes(socket.readAll())
        if b'show' in data and self._callback is not None:
            try:
                self._callback()
            except Exception:
                logging.exception('Showing the window for a second copy failed.')

    def release(self):
        if self._server is not None:
            self._server.close()
            self._server = None
        if self._lock is not None:
            self._lock.unlock()
            self._lock = None


# ── a click on the Dock icon ──────────────────────────────────────────────────────────────────────────
_REOPEN = {'handler': None, 'callback': None}


def install_reopen_handler(callback) -> bool:
    """callback() whenever macOS sends the app "reopen": a click on its Dock icon, or opening it again while it
    runs (Finder, Spotlight, Launchpad). Qt's own application delegate is left as it is (replacing it — as
    Raspberry did — kept code after app.exec() from running); only this one Apple event gets our handler.
    Returns False when it could not be installed."""
    if sys.platform != 'darwin':
        return False
    try:
        import objc
        from Foundation import NSAppleEventManager, NSObject
    except Exception:
        return False
    _REOPEN['callback'] = callback
    if _REOPEN['handler'] is None:
        class _AppReopenHandler(NSObject):
            def handleReopen_withReply_(self, event, reply):
                function = _REOPEN.get('callback')
                if function is None:
                    return
                try:
                    from PyQt6.QtCore import QTimer
                    QTimer.singleShot(0, function)
                except Exception:
                    logging.exception('Reopen (Dock click) handling failed.')
            handleReopen_withReply_ = objc.selector(handleReopen_withReply_, signature=b'v@:@@')

        _REOPEN['handler'] = _AppReopenHandler.alloc().init()
    try:
        NSAppleEventManager.sharedAppleEventManager().setEventHandler_andSelector_forEventClass_andEventID_(
            _REOPEN['handler'], 'handleReopen:withReply:', _four_cc('aevt'), _four_cc('rapp'))
        return True
    except Exception:
        logging.exception('The Dock-click handler could not be installed.')
        return False


def _four_cc(code: str) -> int:
    return int.from_bytes(code.encode('ascii'), 'big')


# ── system notifications ──────────────────────────────────────────────────────────────────────────────
_NOTIFIER = {'current': None}


def _notification_delegate_class():
    if '_cls' in _NOTIFIER:
        return _NOTIFIER['_cls']
    cls = None
    try:
        from Foundation import NSObject

        class _AppNotificationDelegate(NSObject):
            def userNotificationCenter_willPresentNotification_withCompletionHandler_(self, center, notification,
                                                                                      completionHandler):
                # a banner also while the app is in front; sound only when the notification has one
                try:
                    from UserNotifications import (UNNotificationPresentationOptionBanner,
                                                   UNNotificationPresentationOptionList,
                                                   UNNotificationPresentationOptionSound)
                    completionHandler(int(UNNotificationPresentationOptionBanner)
                                      | int(UNNotificationPresentationOptionList)
                                      | int(UNNotificationPresentationOptionSound))
                except Exception:
                    try:
                        completionHandler(0)
                    except Exception:
                        pass

            def userNotificationCenter_didReceiveNotificationResponse_withCompletionHandler_(self, center, response,
                                                                                             completionHandler):
                try:
                    info = response.notification().request().content().userInfo()
                    data = {}
                    if info is not None:
                        for key in info:
                            data[str(key)] = str(info[key])
                    notifier = _NOTIFIER.get('current')
                    if notifier is not None:
                        notifier._clicked(data)
                except Exception:
                    logging.exception('Notification click handling failed.')
                try:
                    completionHandler()
                except Exception:
                    pass

        cls = _AppNotificationDelegate
    except Exception:
        cls = None
    _NOTIFIER['_cls'] = cls
    return cls


class Notifier:
    """Real system notifications (Broccoli's way, 2026-10): they come from the app (its name and icon in the
    packaged .app; started from source they are attributed to Python), Focus modes and the user's settings in
    System Settings › Notifications apply, a click calls on_click(info) on the main thread. Posting never waits
    (no osascript, nothing blocks the interface)."""

    def __init__(self, app_name: str, category: str = '', open_title: str = ''):
        self.app_name = app_name
        self.category = category or (app_name.upper() + '_NOTICE')
        self.open_title = open_title
        self.on_click = None
        self._center = None
        self._delegate = None
        self._ready = False

    def setup(self, on_click=None) -> bool:
        self.on_click = on_click
        if self._ready:
            return True
        if sys.platform != 'darwin':
            return False
        cls = _notification_delegate_class()
        if cls is None:
            return False
        try:
            from Foundation import NSSet
            from UserNotifications import (UNUserNotificationCenter, UNNotificationAction, UNNotificationCategory,
                                           UNAuthorizationOptionAlert, UNAuthorizationOptionSound,
                                           UNNotificationActionOptionForeground, UNNotificationCategoryOptionNone)
            center = UNUserNotificationCenter.currentNotificationCenter()
            if center is None:
                return False
            self._delegate = cls.alloc().init()
            center.setDelegate_(self._delegate)
            actions = []
            if self.open_title:
                actions.append(UNNotificationAction.actionWithIdentifier_title_options_(
                    'OPEN', self.open_title, UNNotificationActionOptionForeground))
            category = UNNotificationCategory.categoryWithIdentifier_actions_intentIdentifiers_options_(
                self.category, actions, [], UNNotificationCategoryOptionNone)
            center.setNotificationCategories_(NSSet.setWithObject_(category))
            center.requestAuthorizationWithOptions_completionHandler_(
                int(UNAuthorizationOptionAlert) | int(UNAuthorizationOptionSound), lambda granted, error: None)
            self._center = center
            self._ready = True
            _NOTIFIER['current'] = self
            return True
        except Exception:
            logging.exception('System notifications could not be set up.')
            return False

    @property
    def ready(self) -> bool:
        return self._ready

    def post(self, title: str, body: str = '', info: dict = None, sound: bool = False) -> bool:
        if not self._ready or self._center is None:
            return False
        try:
            from UserNotifications import UNMutableNotificationContent, UNNotificationRequest
            content = UNMutableNotificationContent.alloc().init()
            content.setTitle_(str(title or self.app_name))
            content.setBody_(str(body or ''))
            content.setCategoryIdentifier_(self.category)
            content.setUserInfo_({str(k): str(v) for k, v in (info or {}).items()})
            if sound:
                from UserNotifications import UNNotificationSound
                content.setSound_(UNNotificationSound.defaultSound())
            ident = '%s-%d' % (self.category.lower(), int(time.time() * 1000))
            request = UNNotificationRequest.requestWithIdentifier_content_trigger_(ident, content, None)
            self._center.addNotificationRequest_withCompletionHandler_(request, None)
            return True
        except Exception:
            logging.exception('A system notification could not be posted.')
            return False

    def _clicked(self, info):
        callback = self.on_click
        if callback is None:
            return
        try:
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, lambda: callback(info))
        except Exception:
            logging.exception('Notification click handling failed.')


# ── windows marked "on every Space": shown again after the system took them off every Space ─────────────
# Ryan 2026-12-03 (Raspberry): 「主界面打开显示不出来…顶部…这个遮盖是已经出来的，但是下面这个最主要的部分，它根本就出不来」.
# His launcher — marked for every Space, hidden for a day — was on NO Space at all. Such a window is not drawn
# when it is shown: AppKit and Qt say "visible", the system has nothing to draw it on (it places plain windows
# on the Space being looked at when they are shown; one marked for every Space it does not place). What took
# it off is not known (the screen going off and on does not; seen on the same Mac 2026-12-03 20:59: when a window
# left full screen, every "all Spaces" window was left on one Space only). Every app of the family has the
# switch "Show on all Spaces" and hides its windows for long — so every one asks here, right before such a window
# is shown.
#   Told apart from "never shown yet" (which the system also answers with "on no Space"): only a window that this
# program has itself seen shown before counts, and only when the system answers "none" to both ways of asking (the
# second, widest way names the Space being looked at for most hidden windows that are simply not placed yet — but
# not always: for a never-shown window of an app with a Dock icon, while another app's full-screen Space is being
# looked at, it says "none" too; measured 2026-12-04, Watermelon — hence our own memory of "shown before").
#   What is done: the window is shown WITHOUT its "every Space" marks — a plain window, which the system places by
# its own rules — and the marks are put on again as soon as it is up; it is then on every Space it may be on
# (tried 2026-12-04, launcher / strip / About, a full-screen Space being looked at). Putting the marks off and on
# while it stays hidden does nothing for this state (tried). The system's own call that puts a window on given
# Spaces (put_on_spaces) works too, but it puts the window where it is told, whatever the system's rules — so it
# is kept for the last resort only: a window that is up and still on no Space (Raspberry's look after opening).
_SPACES_API = {}
_SPACE_MARKS = (1 << 0) | (1 << 8)      # can join all Spaces | allowed beside a full-screen app
_MOVE_TO_ACTIVE_SPACE = 1 << 1
_LAST_SEEN_ON_SPACES = {}               # window number → when it was last found on its Spaces (for the log)


def _spaces_api():
    if not _SPACES_API:
        _SPACES_API['ok'] = False
        if sys.platform != 'darwin':
            return None
        try:
            import objc
            from Foundation import NSBundle
            objc.loadBundleFunctions(NSBundle.bundleWithPath_('/System/Library/Frameworks/CoreGraphics.framework'), _SPACES_API, [
                ('CGSMainConnectionID', b'i'), ('CGSCopySpacesForWindows', b'@ii@'), ('CGSCopyManagedDisplaySpaces', b'@i')])
            _SPACES_API['ok'] = True
        except Exception:
            logging.exception('The Spaces functions could not be loaded')
        try:        # apart: everything else works without it
            import objc
            from Foundation import NSBundle
            objc.loadBundleFunctions(NSBundle.bundleWithPath_('/System/Library/PrivateFrameworks/SkyLight.framework'), _SPACES_API, [
                ('SLSAddWindowsToSpaces', b'vi@@')])
        except Exception:
            logging.exception('The function that puts a window on Spaces could not be loaded')
    return _SPACES_API if _SPACES_API.get('ok') else None


def window_spaces(ns_window, widest=False):
    """The Spaces the system has this window on; None when not known. [] is given for a window that was never
    shown AND for one the system took off every Space; `widest` asks the second way (see above)."""
    api = _spaces_api()
    if api is None or ns_window is None:
        return None
    try:
        return sorted(int(x) for x in (api['CGSCopySpacesForWindows'](api['CGSMainConnectionID'](), 0x7fffffff if widest else 7,
                                                                       [int(ns_window.windowNumber())]) or []))
    except Exception:
        return None


def on_no_space(ns_window) -> bool:
    """The system answers "none" to both ways of asking where this window is."""
    return window_spaces(ns_window) == [] and window_spaces(ns_window, widest=True) == []


def taken_off_every_space(ns_window) -> bool:
    """Shown before (this program saw it up, or on its Spaces) and now on no Space at all: what the system did
    to Ryan's launcher. A window that was never shown is never this."""
    try:
        seen = int(ns_window.windowNumber()) in _LAST_SEEN_ON_SPACES
    except Exception:
        return False
    return seen and on_no_space(ns_window)


def put_on_spaces(ns_window, spaces) -> bool:
    """The system's own call that puts a window on these Spaces, whatever its rules say (the last resort, see
    above). False when it is not there or failed — the caller asks again where the window is."""
    api = _spaces_api()
    add = api.get('SLSAddWindowsToSpaces') if api is not None else None
    if add is None or ns_window is None or not spaces:
        return False
    try:
        add(api['CGSMainConnectionID'](), [int(ns_window.windowNumber())], [int(x) for x in spaces])
        return True
    except Exception:
        logging.exception('Putting a window on its Spaces failed')
        return False


def seen_on_spaces(ns_window, note=None) -> str:
    """Remembers "found up, or on its Spaces, just now" (`note` True) — that is also how a window counts as
    "shown before" (taken_off_every_space) — / says when that last was (for the log)."""
    try:
        number = int(ns_window.windowNumber())
    except Exception:
        return 'not known'
    if note:
        _LAST_SEEN_ON_SPACES[number] = time.time()
        return ''
    at = _LAST_SEEN_ON_SPACES.get(number)
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(at)) if at else 'not since this start'


def show_without_space_marks(ns_window, label='window') -> bool:
    """A hidden window that the system took off every Space, about to be shown: its "every Space" marks are
    taken off, so that the system places it, as any plain window, when it is shown. The marks are to be put on
    again as soon as it is up (mark_for_every_space; keep_window_on_its_spaces does both). Written down."""
    try:
        ns_window.setCollectionBehavior_(int(ns_window.collectionBehavior()) & ~_SPACE_MARKS)
    except Exception:
        logging.exception('%s: the Spaces marks could not be taken off', label)
        return False
    logging.warning('%s had been taken off every Space by the system (last seen on its Spaces: %s): shown without its '
                    '"every Space" marks so that the system places it, marked again once it is up', label, seen_on_spaces(ns_window))
    return True


def mark_for_every_space(ns_window) -> bool:
    try:
        behavior = int(ns_window.collectionBehavior())
        wanted = (behavior & ~_MOVE_TO_ACTIVE_SPACE) | _SPACE_MARKS
        if wanted != behavior:
            ns_window.setCollectionBehavior_(wanted)
        return True
    except Exception:
        return False


def _later(function):
    try:
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, function)
    except Exception:
        logging.exception('A step after showing a window could not be planned')


def _note_if_up(ns_window):
    try:
        if ns_window.isVisible():
            seen_on_spaces(ns_window, note=True)
    except Exception:
        pass


def keep_window_on_its_spaces(ns_window, label='window') -> str:
    """The one call for an app: at EVERY show of a window of its own, right before it is on the screen (after
    its marks were set) — marked for every Space or not: that is also how a window comes to count as "shown
    before". '' = nothing to do (on its Spaces, never shown, not marked, already up, nothing known) / 'lost' =
    marked for every Space and taken off every one by the system: it comes up without its marks, and they are
    put on again as soon as it is up."""
    if ns_window is None or _spaces_api() is None:
        return ''
    try:
        marked = int(ns_window.collectionBehavior()) & _SPACE_MARKS == _SPACE_MARKS
        up = bool(ns_window.isVisible())
    except Exception:
        return ''
    if up:
        seen_on_spaces(ns_window, note=True)
        return ''
    if marked:
        on = window_spaces(ns_window)
        if on:
            seen_on_spaces(ns_window, note=True)
            return ''
        if on is not None and taken_off_every_space(ns_window) and show_without_space_marks(ns_window, label):
            _later(lambda: mark_for_every_space(ns_window))
            return 'lost'
    _later(lambda: _note_if_up(ns_window))      # remembered as "shown before" once it is up
    return ''


# ── the Mac's language ("Follow the system") ─────────────────────────────────────────────────────────────
def preferred_languages() -> list:
    """The Mac's languages in the user's order (System Settings › General › Language & Region; a language chosen
    there for this app alone comes first), e.g. ['zh-Hant-US', 'en-US', 'ja-US'].
    Not QLocale.system().name(): that is the language the running bundle itself is localized into, and from
    source (Python.app) or a .app that declares no localizations it is always English — "Follow the system" then
    stayed English on a Mac set to Chinese (2026-12-19)."""
    try:
        import Foundation
        names = [str(name) for name in (Foundation.NSLocale.preferredLanguages() or [])]
        if names:
            return names
    except Exception:
        pass
    try:
        from PyQt6.QtCore import QLocale
        return [str(name) for name in QLocale.system().uiLanguages()]
    except Exception:
        return []


def _app_language_for(name: str, available) -> str:
    """The one of `available` (codes like 'en', 'de', 'ja_JP', 'pt_BR', 'zh_CN', 'zh_TW') for a system language
    name ('zh-Hant-US', 'zh-HK', 'pt-PT', 'ja-US' …); '' when the app does not have it. Chinese is Traditional
    for a Traditional script or Taiwan / Hong Kong / Macao, and Traditional never stands in for Simplified (or
    back), as on macOS; another language takes the code of the same region when there is one, else its first."""
    parts = str(name or '').replace('-', '_').split('_')
    language = parts[0].lower()
    if not language:
        return ''
    if language == 'zh':
        rest = {part.lower() for part in parts[1:]}
        wanted = 'zh_TW' if rest & {'hant', 'tw', 'hk', 'mo'} else 'zh_CN'
        return wanted if wanted in available else ''
    same = [str(code) for code in available if str(code).split('_')[0].lower() == language]
    regions = {part.upper() for part in parts[1:]}
    for code in same:
        if '_' in code and code.split('_', 1)[1].upper() in regions:
            return code
    return same[0] if same else ''


def system_ui_language(available, fallback: str = 'en') -> str:
    """The interface language for "Follow the system": the first of the Mac's languages (preferred_languages())
    that is one of `available` — macOS's own rule, so when the first is not there the next one in the list is
    taken; `fallback` when none is."""
    for name in preferred_languages():
        code = _app_language_for(name, available)
        if code:
            return code
    return fallback


# ── free space before an update is installed ──────────────────────────────────────────────────────────
def free_bytes(path: str) -> int:
    """Free space on the disk that holds `path` (or its nearest existing folder); -1 when unknown."""
    probe = os.path.abspath(path)
    while probe and not os.path.exists(probe) and probe != os.path.dirname(probe):
        probe = os.path.dirname(probe)
    try:
        stats = os.statvfs(probe or '/')
        return int(stats.f_bavail) * int(stats.f_frsize)
    except OSError:
        return -1
