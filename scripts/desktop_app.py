"""Local Windows app window; reuse the canonical service and GPU environment."""
import ctypes
import json
import msvcrt
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
URL = 'http://127.0.0.1:8765/'
STATE = ROOT / 'runs/desktop'
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ready():
    try:
        with OPENER.open(URL, timeout=2) as response:
            page = response.read(131072)
    except urllib.error.HTTPError as exc:
        raise RuntimeError('端口 8765 返回异常响应，请查看服务日志。') from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return False
    if b'<title>Subject &amp; Point Tracking' not in page and b'<title>Subject & Point Tracking' not in page:
        raise RuntimeError('端口 8765 已被其他服务占用；未打开未知页面。')
    return True


def browser_path():
    for base, relative in [
        ('ProgramFiles', 'Google/Chrome/Application/chrome.exe'),
        ('ProgramFiles(x86)', 'Microsoft/Edge/Application/msedge.exe'),
        ('ProgramFiles', 'Microsoft/Edge/Application/msedge.exe'),
        ('LOCALAPPDATA', 'Google/Chrome/Application/chrome.exe'),
    ]:
        path = Path(os.environ.get(base, '')) / relative
        if path.is_file():
            return path
    raise RuntimeError('需要安装 Microsoft Edge 或 Google Chrome。')


def ensure_service():
    STATE.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + 90
    with (STATE / 'startup.lock').open('a+b') as lock:
        if lock.tell() == 0:
            lock.write(b'0')
            lock.flush()
        while True:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RuntimeError('另一个启动过程尚未结束，请稍后重试。')
                time.sleep(0.5)
        try:
            if ready():
                return 'reused'
            python = Path(sys.executable).with_name('python.exe')
            with (STATE / 'service.log').open('ab') as log:
                process = subprocess.Popen(
                    [str(python), str(ROOT / 'scripts/launch.py'), 'ui'],
                    cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                    creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
                )
            while time.monotonic() < deadline:
                if ready():
                    return 'started'
                if process.poll() is not None:
                    raise RuntimeError(f'服务启动失败，退出码 {process.returncode}。')
                time.sleep(0.5)
            raise RuntimeError('等待服务启动超过 90 秒，请检查 WSL。')
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def main():
    browser = browser_path()
    service = ensure_service()
    if '--check' not in sys.argv:
        # ponytail: installed browser app mode; use WebView2 only if native UI integration is needed.
        subprocess.Popen([
            str(browser), f'--app={URL}', f'--user-data-dir={STATE / "browser-profile"}',
            '--no-first-run', '--no-default-browser-check', '--window-size=1440,960',
        ], creationflags=subprocess.CREATE_NO_WINDOW)
    receipt = {'time': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'service': service,
               'url': URL, 'browser': str(browser), 'window_requested': '--check' not in sys.argv}
    (STATE / 'last-launch.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    if sys.stdout:
        print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        STATE.mkdir(parents=True, exist_ok=True)
        message = f'{exc}\n\n日志：{STATE / "service.log"}'
        (STATE / 'last-error.txt').write_text(message, encoding='utf-8')
        if '--check' in sys.argv:
            raise
        ctypes.windll.user32.MessageBoxW(None, message, 'Subject & Point Tracking 启动失败', 0x10)
        sys.exit(1)
