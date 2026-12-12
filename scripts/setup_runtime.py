"""Idempotent isolated WSL installation; never changes system Python/drivers."""
import os
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
os.environ.update(UV_CACHE_DIR=str(root / '.cache/uv'), UV_PYTHON_INSTALL_DIR=str(root / '.runtime/python'), HF_HOME=str(root / '.cache/huggingface'), SAM2_BUILD_CUDA='0')
uv = root / '.bootstrap/bin/uv'
python = root / '.venv/bin/python'
def run(args):
    subprocess.run([str(x) for x in args], check=True, cwd=root)

if not python.exists():
    run([uv, 'venv', '--python', '3.12', root / '.venv'])
run([uv, 'pip', 'install', '--python', python, 'torch==2.10.0', 'torchvision==0.25.0', '--index-url', 'https://download.pytorch.org/whl/rocm7.1'])
run([python, root / 'scripts/finish_setup.py'])
if Path('/dev/dxg').exists():
    run([python, root / 'scripts/repair_wsl_runtime.py'])
