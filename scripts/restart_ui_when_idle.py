"""Restart only the canonical local UI after owned work has ended. Run via WSL venv."""
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import psutil
from subject_point_tracking import core

processes=[]
for p in psutil.process_iter(['pid','cmdline','status']):
    cmd=p.info['cmdline'] or []
    if 'subject_point_tracking.cli' not in cmd or p.info['status']==psutil.STATUS_ZOMBIE:
        continue
    if '_worker' in cmd:
        raise SystemExit('TRACKING_ACTIVE: existing worker preserved')
    if 'ui' in cmd and Path(cmd[0]).resolve()==Path(sys.executable).resolve():
        processes.append(p)
from subject_point_tracking import localization_jobs as jobs
task=jobs.current_task()
if task and task['status'] not in jobs.TERMINAL:
    raise SystemExit('LOCALIZATION_ACTIVE: existing worker preserved')
if len(processes)>1:
    raise SystemExit('AMBIGUOUS_UI_IDENTITY')
for p in processes:
    p.terminate()
    p.wait(10)
folder=core.ROOT/'runs/desktop'
folder.mkdir(parents=True,exist_ok=True)
with (folder/'service.log').open('ab') as log:
    proc=subprocess.Popen([sys.executable,'-m','subject_point_tracking.cli','ui'],cwd=core.ROOT,
                          stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for _ in range(100):
    try:
        with opener.open('http://127.0.0.1:8765/localize-ui.js',timeout=1) as response:
            assert b'locate/submit' in response.read()
            core.atomic(folder/'ui-restart.json',{'time':time.time(),'pid':proc.pid,'replaced':[p.pid for p in processes],'async_ui_http':200})
            print('Async localization UI ready: HTTP 200')
            break
    except OSError:
        if proc.poll() is not None:
            raise SystemExit('UI_FAILED: see runs/desktop/service.log')
        time.sleep(.1)
else:
    raise SystemExit('UI_STARTUP_TIMEOUT')
