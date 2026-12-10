"""Automatic backups of an app's own data — the copy shared by Tomato and Raspberry (shared/app_backup.py;
change it there, then `python3 shared/check_copies.py --copy`).

2026-12-04, Ryan: 「Tomato 现在需要一个自动备份的功能，你看备份最近多少份吧，比如说 20 份也是可以的」 and, for
Raspberry, 「现在的分组排序，最好加一个自动备份的功能」. (Broccoli, Watermelon and Strawberry keep their own.)

The rules, the same in every app that uses this file:
  • at most one automatic backup a day, and only when something changed since the last one — so the newest
    KEEP are KEEP different days' states, not KEEP copies of the same thing;
  • the newest KEEP (20) stay, older ones are removed — only ones this file made (a name that is the time
    stamp it writes); anything else in the folder is never touched;
  • a backup is whole or not there: it is written under a name that ends in ".part" and takes its place in
    one step; a backup that fails removes nothing, and nothing is backed up when there is nothing to back up
    (an emptied data folder never pushes a good backup out);
  • the work runs in a thread of its own (Checker): the app says "look now" (at its start, every hour) and
    never waits.

Two shapes:
  folder_backup(source, folder)   a whole data folder → folder/<stamp>.zip       (Tomato)
  files_backup(files, folder)     a few files         → folder/<stamp>/<names>    (Raspberry: the shape its
                                                                                   "Restore backups" reads)
No Qt in here: the app owns the timer that calls Checker.check()."""
import datetime
import fnmatch
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import zipfile

KEEP = 20                       # Ryan 2026-12-04
STATE_FILE = 'state.json'       # {"version", "day": the day of the newest automatic backup, "signature", "at"}
PART = '.part'
ZIP = '.zip'
_STAMP = '%Y-%m-%d %H.%M.%S'
_NAME = re.compile(r'^\d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2}$')
_LOCK = threading.Lock()        # one backup at a time in this program


# ── what is there ──
def _stamp_of(name: str) -> str:
    """The time stamp of one of this file's backups ('' for anything else in the folder)."""
    stem = name[:-len(ZIP)] if name.endswith(ZIP) else name
    return stem if _NAME.match(stem) else ''


def names(folder: str) -> list:
    """The automatic backups in the folder, oldest first (file / folder names). Only what this file made:
    a zip or a real folder whose name is a time stamp."""
    try:
        found = os.listdir(folder)
    except OSError:
        return []
    out = []
    for name in found:
        if not _stamp_of(name):
            continue
        path = os.path.join(folder, name)
        if os.path.islink(path):
            continue
        if (name.endswith(ZIP) and os.path.isfile(path)) or (not name.endswith(ZIP) and os.path.isdir(path)):
            out.append(name)
    return sorted(out, key=_stamp_of)


def listing(folder: str) -> list:
    """[{'name', 'path', 'at': '2026-12-04 17:30:05', 'bytes'}], newest first (for a tool)."""
    out = []
    for name in reversed(names(folder)):
        path = os.path.join(folder, name)
        stamp = _stamp_of(name)
        out.append({'name': name, 'path': path, 'at': stamp[:10] + ' ' + stamp[11:].replace('.', ':'),
                    'bytes': _size(path)})
    return out


def _size(path: str) -> int:
    try:
        if os.path.isfile(path):
            return os.path.getsize(path)
        return sum(os.path.getsize(os.path.join(directory, name))
                   for directory, _dirs, files in os.walk(path) for name in files)
    except OSError:
        return 0


# ── what goes in ──
def tree_entries(source: str, skip=()) -> list:
    """[(name inside the backup, full path)] of every file under source, sorted. Left out: names that start
    with a dot (Finder's .DS_Store, the temporary name of a file being written, a syncing tool's markers),
    links, and — at the top of source only — the names / patterns in skip (the backups themselves…)."""
    out = []
    source = os.path.abspath(source)
    for directory, dirs, files in os.walk(source):
        top = directory == source
        dirs[:] = sorted(name for name in dirs
                         if not name.startswith('.') and not os.path.islink(os.path.join(directory, name))
                         and not (top and _skipped(name, skip)))
        for name in sorted(files):
            path = os.path.join(directory, name)
            if name.startswith('.') or os.path.islink(path) or (top and _skipped(name, skip)):
                continue
            out.append((os.path.relpath(path, source).replace(os.sep, '/'), path))
    return out


def _skipped(name: str, skip) -> bool:
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in skip or ())


def file_entries(files) -> list:
    """[(file name, full path)] of the listed files that exist."""
    return [(os.path.basename(path), str(path)) for path in files or () if os.path.isfile(path)]


def signature(entries) -> str:
    """What the files look like now (names, sizes, times of the last change — nothing is read)."""
    digest = hashlib.sha1()
    for name, path in entries:
        try:
            status = os.stat(path)
        except OSError:
            continue
        digest.update(('%s\0%d\0%d\n' % (name, status.st_size, status.st_mtime_ns)).encode('utf-8', 'surrogatepass'))
    return digest.hexdigest()


# ── when ──
def _state(folder: str) -> dict:
    try:
        with open(os.path.join(folder, STATE_FILE), encoding='utf-8') as handle:
            state = json.load(handle)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _put_state(folder: str, state: dict):
    part = os.path.join(folder, STATE_FILE + PART)
    with open(part, 'w', encoding='utf-8') as handle:
        json.dump(state, handle, ensure_ascii=False)
    os.replace(part, os.path.join(folder, STATE_FILE))


def due(folder: str, mark: str, now=None) -> bool:
    """A backup is to be made now: none is there yet — or none was made today and the files changed since
    the newest one."""
    if not names(folder):
        return True
    state = _state(folder)
    today = (now or datetime.datetime.now()).strftime('%Y-%m-%d')
    return state.get('day') != today and state.get('signature') != mark


# ── making one ──
def folder_backup(source: str, folder: str, keep: int = KEEP, skip=(), now=None):
    """One zip of the data folder `source` in `folder` when one is due. The new file's path, or None."""
    return _backup(tree_entries(source, skip), folder, keep, now, _write_zip, ZIP)


def files_backup(files, folder: str, keep: int = KEEP, now=None):
    """Copies of the listed files in a new folder of `folder` when a backup is due. Its path, or None."""
    return _backup(file_entries(files), folder, keep, now, _write_copies, '')


def _backup(entries, folder, keep, now, write, suffix):
    if not entries:
        return None
    with _LOCK:
        mark = signature(entries)
        now = now or datetime.datetime.now()
        if not due(folder, mark, now):
            return None
        os.makedirs(folder, exist_ok=True)
        _drop_leftovers(folder)
        target = os.path.join(folder, now.strftime(_STAMP) + suffix)
        if os.path.lexists(target):
            return None             # the same second twice
        part = target + PART
        try:
            write(entries, part)
            os.replace(part, target)
        except BaseException:
            _remove(part)
            raise
        _put_state(folder, {'version': 1, 'day': now.strftime('%Y-%m-%d'), 'signature': mark,
                            'at': now.strftime('%Y-%m-%dT%H:%M:%S')})
        _prune(folder, keep)
        return target


def _write_zip(entries, part: str):
    written = 0
    with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED, compresslevel=6, strict_timestamps=False) as out:
        for name, path in entries:
            try:
                out.write(path, name)
                written += 1
            except FileNotFoundError:
                continue            # gone while the backup ran (a note that was deleted just now)
    with zipfile.ZipFile(part) as check:          # a backup that cannot be read back is not kept
        broken = check.testzip()
    if broken is not None or not written:
        raise OSError('The backup could not be read back (%s).' % (broken or 'it is empty'))


def _write_copies(entries, part: str):
    os.makedirs(part)
    written = 0
    for name, path in entries:
        try:
            shutil.copy2(path, os.path.join(part, name))
            written += 1
        except FileNotFoundError:
            continue
    if not written:
        raise OSError('The backup is empty.')


def _remove(path: str):
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        elif os.path.lexists(path):
            os.remove(path)
    except OSError:
        logging.exception('Removing %s failed.', path)


def _drop_leftovers(folder: str):
    """What a backup that was cut off (the app quit meanwhile) left: its ".part"."""
    try:
        found = os.listdir(folder)
    except OSError:
        return
    for name in found:
        if name.endswith(PART) and _stamp_of(name[:-len(PART)]):
            _remove(os.path.join(folder, name))


def _prune(folder: str, keep: int):
    """The newest `keep` automatic backups stay."""
    keep = max(1, int(keep or KEEP))
    for name in names(folder)[:-keep]:
        _remove(os.path.join(folder, name))


# ── the thread the app talks to ──
class Checker:
    """`check()` whenever the app likes (at its start, every hour): one look in a thread of its own; a look
    that still runs is not started a second time. Never raises, never waits.
    work() → the path of the backup it made, or None."""

    def __init__(self, work, name: str = 'backup'):
        self._work = work
        self._name = name
        self._guard = threading.Lock()
        self._thread = None
        self.last = None            # the newest backup made since the app started
        self.failed = False         # the last look ended in an error (it is in the log)

    def check(self, *_ignored) -> bool:
        with self._guard:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._thread = threading.Thread(target=self._run, daemon=True, name=self._name)
            self._thread.start()
            return True

    def _run(self):
        try:
            made = self._work()
            self.failed = False
            if made:
                self.last = made
                logging.info('Automatic backup: %s', made)
        except Exception:
            self.failed = True
            logging.exception('The automatic backup failed.')

    def wait(self, timeout=None) -> bool:
        """For a test: until the look that runs has ended. True when none runs any more."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
            return not thread.is_alive()
        return True
