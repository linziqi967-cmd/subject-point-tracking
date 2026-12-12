"""Windows entry point; argument arrays preserve Unicode and spaces without a shell."""
import os
import json
from pathlib import Path
import subprocess
import sys

root = Path(os.environ.get('SPT_ROOT', Path(__file__).resolve().parents[1])).resolve()
runtime_file = root / 'configs/runtime.json'
runtime = json.loads(runtime_file.read_text()) if runtime_file.exists() else {}
if os.name == 'nt' and runtime.get('platform') == 'windows-cpu':
    os.environ.update(SPT_ROOT=str(root), PYTHONPATH=str(root / 'src'),
                      HF_HOME=str(root / '.cache/huggingface'), TORCH_HOME=str(root / '.cache/torch'))
    command = [str(root / '.venv-win/Scripts/python.exe'), '-m', 'subject_point_tracking.cli', *sys.argv[1:]]
elif os.name == 'nt':
    distro = os.environ.get('SPT_WSL_DISTRO', 'Ubuntu-ROCm')
    if root.drive and len(root.drive) == 2:
        linux = '/mnt/' + root.drive[0].lower() + '/' + root.as_posix()[3:]
    else:
        linux = subprocess.check_output(['wsl.exe', '-d', distro, '--exec', 'wslpath', '-a', str(root)],
                                        text=True, stdin=subprocess.DEVNULL, timeout=20).strip()
    command = ['wsl.exe', '-d', distro, '--exec', 'env', 'SPT_ROOT=' + linux,
               'HF_HOME=' + linux + '/.cache/huggingface', 'HF_MODULES_CACHE=' + linux + '/.cache/hf-modules',
               'TORCH_HOME=' + linux + '/.cache/torch', 'PYTHONPATH=' + linux + '/src',
               linux + '/.venv/bin/python', '-m', 'subject_point_tracking.cli', *sys.argv[1:]]
else:
    command = [str(root / '.venv/bin/python'), '-m', 'subject_point_tracking.cli', *sys.argv[1:]]
raise SystemExit(subprocess.call(command, stdin=None if sys.argv[1:2] == ['mcp'] else subprocess.DEVNULL))
