import os
from pathlib import Path
import subprocess
import time

root = Path(__file__).resolve().parents[1]
deadline = time.monotonic() + 600
while not (root / 'requirements-win.lock.txt').exists():
    if time.monotonic() > deadline:
        raise RuntimeError('Native setup did not complete within 10 minutes')
    time.sleep(2)
python = root / '.venv-win/Scripts/python.exe'
os.environ.update(PYTHONPATH=str(root / 'src'), PYTHONUTF8='1')
for name, command in [
    ('lint', [python, '-m', 'ruff', 'check', '--fix', root / 'src', root / 'tests', root / 'scripts']),
    ('wheel', [python, '-m', 'build', '--wheel', '--no-isolation', root]),
]:
    with (root / 'docs' / (name + '.log')).open('w') as f:
        r = subprocess.run(list(map(str, command)), stdout=f, stderr=subprocess.STDOUT, cwd=root)
    print(name, r.returncode, flush=True)
subprocess.run([str(python), str(root / 'scripts/verify_runtime.py')], cwd=root, check=True, env=os.environ)
