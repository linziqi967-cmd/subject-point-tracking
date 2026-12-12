"""Fetch only inference package files, avoiding large Git/archive transfers."""
import concurrent.futures
import json
from pathlib import Path
import time
import urllib.request

root = Path(__file__).resolve().parents[1]
revs = json.loads((root / 'docs/upstream/revisions.json').read_text())
def get(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return response.read()
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1)
def fetch(item):
    url, path = item
    if path.exists() and path.stat().st_size:
        return
    data = get(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
for key, package in [('sam2','sam2'), ('cotracker','cotracker')]:
    info = revs[key]
    tree = json.loads(get(f'https://api.github.com/repos/{info["repo"]}/git/trees/{info["revision"]}?recursive=1'))
    paths = [x['path'] for x in tree['tree'] if x['type']=='blob' and
             (x['path'].startswith(package+'/') or x['path'] in ['setup.py','pyproject.toml','README.md','LICENSE','LICENSE.md'])]
    tasks = [(f'https://raw.githubusercontent.com/{info["repo"]}/{info["revision"]}/{p}',root/'vendor'/(key+'-source')/p) for p in paths]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(fetch,tasks))
    print(key,len(tasks),'files ready',flush=True)
