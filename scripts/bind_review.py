"""Record the completed local trust-boundary review of the pinned NVIDIA inference path."""
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
model = root / 'models/locate'
files = list(model.rglob('*.py'))
hashes = {p.relative_to(model).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
review = {'revision': 'c32291ca5e996f5a7a485845b4f57a233936bba0', 'sha256': hashes,
          'scope': 'official AutoModel/AutoProcessor local-file initialization, PIL input branch and slow SDPA generation',
          'findings': ['Processor supports HTTP URL, LMDB and pickle branches; wrapper only passes decoded PIL images, so these branches are not used.',
                       'No shell/subprocess execution found in selected inference modules.',
                       'Optional Magi/Flash paths exist; use SDPA and slow autoregressive mode on this ROCm runtime.',
                       'Auto loaders use local_files_only and a fixed reviewed local directory; every code file is hash-checked before loading.'],
          'not_claimed': 'This is a focused integration review, not a complete security audit.'}
(root / 'docs/remote-code-review.json').write_text(json.dumps(review, indent=2))
config = json.loads((root / 'configs/models.json').read_text())
config['locate']['remote_code_review'] = 'REVIEWED_PINNED'
(root / 'configs/models.json').write_text(json.dumps(config, indent=2))
