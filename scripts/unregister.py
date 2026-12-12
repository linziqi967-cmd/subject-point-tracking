"""Remove only this plugin registration; models/runs/sources remain untouched."""
import json
from pathlib import Path
import shutil
import subprocess
import time

root = Path(__file__).resolve().parents[1]
backup = root / '.install/backups'
backup.mkdir(parents=True, exist_ok=True)
market = Path.home() / '.agents/plugins/marketplace.json'
for p in [market, Path.home() / '.codex/config.toml']:
    if p.exists():
        shutil.copy2(p, backup / (p.name + '.' + str(time.time_ns())))
codex = shutil.which('codex.cmd') or shutil.which('codex')
subprocess.run([codex, 'plugin', 'remove', 'subject-point-tracking'], check=True)
if market.exists():
    data = json.loads(market.read_text(encoding='utf-8'))
    data['plugins'] = [p for p in data.get('plugins', []) if p.get('name') != 'subject-point-tracking']
    tmp = market.with_suffix('.spt-tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    tmp.replace(market)
print('Removed this plugin registration. Source, models and results retained.')
