import hashlib
import json
from pathlib import Path
import urllib.request

root = Path(__file__).resolve().parents[1]
rev = json.loads((root / 'docs/upstream/revisions.json').read_text())['cotracker']['revision']
url = f'https://raw.githubusercontent.com/facebookresearch/co-tracker/{rev}/assets/apple.mp4'
path = root / 'examples/inputs/apple.mp4'
if not path.exists():
    with urllib.request.urlopen(url, timeout=90) as r:
        path.write_bytes(r.read())
with path.open('rb') as f:
    sha = hashlib.file_digest(f, 'sha256').hexdigest()
(path.parent / 'provenance.json').write_text(json.dumps({'source': url, 'sha256': sha,
    'use': 'official CoTracker demo, local noncommercial validation only', 'redistribute': False}, indent=2))
print(path)
