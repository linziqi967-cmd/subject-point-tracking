import hashlib
import json
from pathlib import Path
import subprocess
import sys
import urllib.request
import zipfile

root = Path(__file__).resolve().parents[1]
upstream = root / 'vendor/relateanything-06766fdf'
upstream.mkdir(parents=True, exist_ok=True)
archive = root / 'relateanything-source.zip'
if archive.exists():
    with zipfile.ZipFile(archive) as z:
        z.extractall(upstream)
assert (upstream / 'deploy/runtime.py').exists(), 'Pinned upstream source required'
venv = root / '.venv-relations'
if not venv.exists():
    subprocess.run([sys.executable, '-m', 'venv', str(venv)], check=True)
python = venv / 'Scripts/python.exe'
subprocess.run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check',
                'onnxruntime==1.24.4', 'numpy==2.2.6', 'opencv-python-headless==4.12.0.88',
                'pillow==11.3.0'], check=True)
revision = '2db90096be5217bdc7a9003c042950f45723d105'
models = root / 'models/relations-vits16plus'
models.mkdir(parents=True, exist_ok=True)
hashes = {}
for name in ['relateanything.onnx', 'relateanything.json', 'predicate_bank.npz', 'calibration.json', 'README.md']:
    target = models / name
    if not target.exists():
        url = f'https://huggingface.co/maelic/relsgg-vits16plus/resolve/{revision}/{name}'
        print('DOWNLOADING', name, flush=True)
        temporary = target.with_name(name + '.download')
        with urllib.request.urlopen(url, timeout=120) as src, temporary.open('wb') as out:
            while chunk := src.read(1024 * 1024):
                out.write(chunk)
        temporary.replace(target)
    hashes[name] = hashlib.file_digest(target.open('rb'), 'sha256').hexdigest()
    print(name, target.stat().st_size, hashes[name], flush=True)
evidence = dict(code_revision='06766fdf56752ca535fc9b971fca99ce563676d0',
                model_repo='maelic/relsgg-vits16plus', model_revision=revision,
                hashes=hashes, python=str(python), upstream=str(upstream))
(root / 'docs/relations-model-install.json').write_text(json.dumps(evidence, indent=2))
print('SETUP_COMPLETE', flush=True)
