"""Pinned downloads into this project only. No model executes during setup."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import time
import urllib.request
import sys

root = Path(__file__).resolve().parents[1]
revs = json.loads((root / 'docs/upstream/revisions.json').read_text())
def download(url, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        return
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=120) as response, target.with_suffix(target.suffix + '.part').open('wb') as f:
                while data := response.read(4 * 1024 * 1024):
                    f.write(data)
            target.with_suffix(target.suffix + '.part').replace(target)
            return
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)

config = {}
acknowledged = '--acknowledge-noncommercial-research' in sys.argv
for name, revision_key, filename, code_key, license_name in [
    ('sam2', 'sam_weights', 'sam2.1_hiera_base_plus.pt', 'sam2', 'Apache-2.0'),
    ('cotracker_offline', 'point_weights', 'scaled_offline.pth', 'cotracker', 'CC-BY-NC-4.0'),
    ('cotracker_online', 'point_weights', 'scaled_online.pth', 'cotracker', 'CC-BY-NC-4.0'),
]:
    r = revs[revision_key]
    config[name] = {'enabled': name == 'sam2' or acknowledged, 'license': license_name, 'code_source': 'https://github.com/' + revs[code_key]['repo'],
                    'code_revision': revs[code_key]['revision'], 'weight_repo': r['repo'], 'weight_revision': r['revision'],
                    'weights': 'models/' + filename, 'validation_status': 'NOT_TESTED'}
r = revs['locate']
config['locate'] = {'enabled': acknowledged, 'license': 'NVIDIA academic/non-profit research only; Qwen Research License component',
                    'code_source': 'https://huggingface.co/nvidia/LocateAnything-3B', 'code_revision': r['revision'],
                    'weight_repo': r['repo'], 'weight_revision': r['revision'], 'weights': 'models/locate',
                    'remote_code_review': 'PENDING', 'validation_status': 'NOT_TESTED'}
for name in ['bytetrack', 'botsort']:
    config[name] = {'status': 'OPTIONAL_NOT_CONFIGURED', 'requires': 'external detector results; no detector bundled'}
(root / 'configs').mkdir(exist_ok=True)
if not (root / 'configs/models.json').exists():
    (root / 'configs/models.json').write_text(json.dumps(config, indent=2))
if acknowledged and not (root / 'docs/license-acknowledgment.json').exists():
    (root / 'docs/license-acknowledgment.json').write_text(json.dumps({
        'accepted_at': time.time(), 'confirmation': '--acknowledge-noncommercial-research',
        'commercial_authorization': False, 'enablement': 'explicit per-backend local config'}, indent=2))
config = json.loads((root / 'configs/models.json').read_text())
tasks = []
for name in ['sam2', 'cotracker_offline', 'cotracker_online']:
    c = config[name]
    if not c['enabled']:
        continue
    tasks.append((f'https://huggingface.co/{c["weight_repo"]}/resolve/{c["weight_revision"]}/{Path(c["weights"]).name}', root / c['weights']))
for filename in r['files']:
    if not config['locate']['enabled']:
        break
    if filename.endswith(('.py', '.json', '.safetensors', '.txt', '.toml')) or filename == 'LICENSE':
        if filename in {'all_results.json', 'trainer_state.json'}:
            continue
        tasks.append((f'https://huggingface.co/{r["repo"]}/resolve/{r["revision"]}/{filename}', root / 'models/locate' / filename))
# Official SAM sample; provenance remains recorded separately from model license.
tasks.append((f'https://raw.githubusercontent.com/facebookresearch/sam2/{revs["sam2"]["revision"]}/notebooks/videos/bedroom/00000.jpg', root / 'examples/inputs/bedroom-first.jpg'))
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
    futures = {pool.submit(download, url, path): (url, path) for url, path in tasks}
    records = []
    for f in concurrent.futures.as_completed(futures):
        url, path = futures[f]
        try:
            f.result()
            with path.open('rb') as stream:
                sha = hashlib.file_digest(stream, 'sha256').hexdigest()
            records.append({'url': url, 'path': str(path.relative_to(root)), 'sha256': sha, 'bytes': path.stat().st_size})
            print('OK', path.name, path.stat().st_size, flush=True)
        except Exception as e:
            records.append({'url': url, 'error': str(e)})
            print('FAILED', path.name, str(e), flush=True)
(root / 'docs/downloads.json').write_text(json.dumps(records, indent=2))
