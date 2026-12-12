"""Repair only this plugin's Linux venv; retain the original HSA library."""
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
source = Path('/opt/rocm/lib/libhsa-runtime64.so.1')
target = root/'.venv/lib/python3.12/site-packages/torch/lib/libhsa-runtime64.so'
assert Path('/dev/dxg').exists() and source.is_file() and target.is_file(), 'WSL_ROCM_REQUIRED'
backup = target.with_suffix('.so.pre-wsl-backup')
if not backup.exists():
    shutil.copy2(target, backup)
shutil.copy2(source, target)
subprocess.run([sys.executable, str(root/'scripts/enable_gpu.py')], check=True)
