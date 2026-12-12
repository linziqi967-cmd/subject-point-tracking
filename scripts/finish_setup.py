"""Run after GPU wheel install: dependencies, pinned source and package."""
import os
from pathlib import Path
import subprocess
import json

root = Path(__file__).resolve().parents[1]
os.environ.update(UV_CACHE_DIR=str(root / '.cache/uv'), SAM2_BUILD_CUDA='0')
uv, python = root / '.bootstrap/bin/uv', root / '.venv/bin/python'
def run(args):
    subprocess.run(list(map(str, args)), check=True, cwd=root)

packages = ['numpy==2.2.6', 'pillow==11.3.0', 'opencv-python-headless==4.12.0.88', 'huggingface-hub==0.34.4',
            'hydra-core==1.3.2', 'iopath==0.1.10', 'tqdm==4.67.1', 'mcp==1.13.1', 'ruff==0.12.10', 'build==1.3.0',
            'setuptools==80.9.0', 'einops==0.8.1', 'timm==1.0.19', 'imageio==2.37.0', 'imageio-ffmpeg==0.6.0',
            'pyyaml==6.0.2', 'psutil==7.0.0', 'transformers==4.57.1', 'lmdb==1.7.5', 'decord==0.6.0',
            'accelerate==1.10.1', 'peft==0.17.1', 'ty==0.0.1a19']
run([uv, 'pip', 'install', '--python', python, *packages])
revisions = json.loads((root / 'docs/upstream/revisions.json').read_text())
for key in ['sam2', 'cotracker']:
    info, target = revisions[key], root / 'vendor' / key
    if not target.exists():
        run(['git', 'clone', '--filter=blob:none', 'https://github.com/' + info['repo'], target])
    run(['git', '-C', target, 'checkout', '--detach', info['revision']])
    run([uv, 'pip', 'install', '--python', python, '--no-build-isolation', '--no-deps', '-e', target])
run([uv, 'pip', 'install', '--python', python, '--no-deps', '-e', root])
with (root / 'requirements.lock.txt').open('w') as f:
    subprocess.run([str(uv), 'pip', 'freeze', '--python', str(python)], stdout=f, check=True)
