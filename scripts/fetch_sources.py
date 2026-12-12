"""Snapshot official source evidence without reading any other project."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs' / 'upstream'
OUT.mkdir(parents=True, exist_ok=True)

def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'subject-point-tracking-setup'})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()

def fetch_repo(item):
    name, repo, files = item
    rev = json.loads(get(f'https://api.github.com/repos/{repo}/commits/HEAD'))['sha']
    record = {'repo': repo, 'revision': rev, 'files': {}}
    for f in files:
        data = get(f'https://raw.githubusercontent.com/{repo}/{rev}/{f}')
        (OUT / (name + '-' + f.replace('/', '_'))).write_bytes(data)
        record['files'][f] = hashlib.sha256(data).hexdigest()
    return name, record

repos = [
    ('sam2', 'facebookresearch/sam2', ['README.md', 'LICENSE', 'setup.py', 'sam2/sam2_video_predictor.py', 'sam2/utils/misc.py']),
    ('cotracker', 'facebookresearch/co-tracker', ['README.md', 'LICENSE.md', 'hubconf.py', 'cotracker/predictor.py', 'online_demo.py', 'setup.py']),
    ('eagle', 'NVlabs/Eagle', ['Embodied/README.md']),
    ('bytetrack', 'FoundationVision/ByteTrack', ['README.md', 'LICENSE']),
    ('botsort', 'NirAharon/BoT-SORT', ['README.md', 'LICENSE']),
]
records = {}
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
    for future in [pool.submit(fetch_repo, x) for x in repos]:
        try:
            name, record = future.result()
            records[name] = record
        except Exception as e:
            print(type(e).__name__, str(e))
for name, repo in [('locate', 'nvidia/LocateAnything-3B'), ('sam_weights', 'facebook/sam2.1-hiera-base-plus'), ('point_weights', 'facebook/cotracker3')]:
    try:
        info = json.loads(get('https://huggingface.co/api/models/' + repo))
        records[name] = {'repo': repo, 'revision': info['sha'], 'files': [x['rfilename'] for x in info.get('siblings', [])]}
        (OUT / (name + '-info.json')).write_text(json.dumps(info, indent=2), encoding='utf-8')
        if name == 'locate':
            (OUT / 'locate-README.md').write_bytes(get(f'https://huggingface.co/{repo}/raw/{info["sha"]}/README.md'))
    except Exception as e:
        records[name] = {'error': str(e)}
(OUT / 'revisions.json').write_text(json.dumps(records, indent=2), encoding='utf-8')
print(json.dumps(records, indent=2))
