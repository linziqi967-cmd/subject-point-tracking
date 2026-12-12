"""Independent native CPU fallback when WSL command execution stalls."""
import os
from pathlib import Path
import subprocess
import sys
import venv

root = Path(__file__).resolve().parents[1]
python = root / '.venv-win/Scripts/python.exe'
if not python.exists():
    venv.create(root / '.venv-win', with_pip=True)
os.environ.update(PIP_CACHE_DIR=str(root / '.cache/pip-win'), SAM2_BUILD_CUDA='0')
def run(args):
    if '--sources-only' in sys.argv:
        return
    subprocess.run(list(map(str, args)), cwd=root, check=True, env=os.environ)
run([python, '-m', 'pip', 'install', 'torch==2.10.0+cpu', 'torchvision==0.25.0+cpu', '--index-url', 'https://download.pytorch.org/whl/cpu'])
run([python, '-m', 'pip', 'install', 'numpy==2.2.6', 'pillow==11.3.0', 'opencv-python-headless==4.12.0.88',
     'mcp==1.13.1', 'psutil==7.0.0', 'hydra-core==1.3.2', 'iopath==0.1.10', 'tqdm==4.67.1', 'einops==0.8.1',
     'setuptools==80.9.0', 'wheel==0.45.1', 'huggingface-hub==0.34.4', 'ruff==0.12.10', 'build==1.3.0'])
subprocess.run([sys.executable, str(root / 'scripts/get_source_files.py')], check=True)
for key in ['sam2', 'cotracker']:
    target = root / 'vendor' / (key + '-source')
    run([python, '-m', 'pip', 'install', '--no-build-isolation', '--no-deps', '-e', target])
if '--sources-only' in sys.argv:
    raise SystemExit(0)
run([python, '-m', 'pip', 'install', '--no-deps', '-e', root])
with (root / 'requirements-win.lock.txt').open('w') as f:
    subprocess.run([str(python), '-m', 'pip', 'freeze'], stdout=f, check=True)
print('NATIVE_CPU_READY', flush=True)
