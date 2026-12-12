import os
from pathlib import Path
import subprocess
import time

root = Path(__file__).resolve().parents[1]
python = root / '.venv-win/Scripts/python.exe'
os.environ.update(SAM2_BUILD_CUDA='0', PYTHONUTF8='1', PYTHONPATH=str(root/'src'))
deadline = time.monotonic()+600
while True:
    deps = subprocess.run([str(python), '-c', 'import mcp,cv2,hydra,einops,portalocker,ruff'],capture_output=True)
    if deps.returncode == 0 and (root/'vendor/cotracker-source/cotracker/predictor.py').exists():
        break
    if time.monotonic()>deadline:
        raise RuntimeError('Dependencies unavailable: '+deps.stderr.decode(errors='replace')[-500:])
    time.sleep(5)
for folder in ['vendor/sam2-source','vendor/cotracker-source','.']:
    subprocess.run([str(python),'-m','pip','install','--no-build-isolation','--no-deps','-e',str(root/folder)],check=True)
with (root/'requirements-win.lock.txt').open('w') as f:
    subprocess.run([str(python),'-m','pip','freeze'],stdout=f,check=True)
subprocess.run([str(python),str(root/'scripts/verify_native.py')],check=True)
