"""Record verified source identity and check supplied logo before packaging."""
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
p = root/'docs/ui-v2-validation.json'
data = json.loads(p.read_text(encoding='utf-8'))
data['source_sha256'] = hashlib.sha256((root/data['source']).read_bytes()).hexdigest()
data['figma'] = 'https://www.figma.com/design/6jsNsNGpLKUA2eeLPN6pbk?node-id=1-2'
data['logo_sha256'] = hashlib.sha256((root/'assets/logo.png').read_bytes()).hexdigest()
p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
assert 'mcp.figma.com' not in (root/'src/subject_point_tracking/web.html').read_text(encoding='utf-8')
print('Recorded source and logo hashes; production page has no capture script.')
