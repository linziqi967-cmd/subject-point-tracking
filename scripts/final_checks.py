"""Run focused engineering checks, then the real inference suite."""
import os
from pathlib import Path
import subprocess
import time

root = Path(__file__).resolve().parents[1]
os.environ['PYTHONPATH'] = str(root / 'src')
while not (root / 'requirements.lock.txt').exists():
    time.sleep(2)
python = root / '.venv/bin/python'
for name, command in [
    ('lint', [root / '.venv/bin/ruff', 'check', '--fix', root / 'src', root / 'tests', root / 'scripts']),
    ('typecheck', [root / '.venv/bin/ty', 'check', root / 'src/subject_point_tracking/schema.py']),
    ('wheel', [python, '-m', 'build', '--wheel', '--no-isolation', root]),
]:
    with (root / 'docs' / (name + '.log')).open('w') as f:
        r = subprocess.run(list(map(str, command)), stdout=f, stderr=subprocess.STDOUT, cwd=root)
    print(name, r.returncode, flush=True)
subprocess.run([str(python), str(root / 'scripts/verify_runtime.py')], cwd=root, check=True, env=os.environ)
