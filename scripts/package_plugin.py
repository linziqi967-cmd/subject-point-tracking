"""Build a small archive and an installable source copy; exclude runtime/media."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile

root = Path(__file__).resolve().parents[1]
allowed = ['.codex-plugin', '.mcp.json', 'skills', 'src', 'scripts', 'configs', 'tests', 'assets',
           'pyproject.toml', 'README.md', 'THIRD_PARTY_NOTICES.md', '.gitignore', 'spt.cmd', 'Start-UI.cmd', 'requirements.lock.txt',
           'requirements-win.lock.txt','docs/validation.json','docs/ui-v2-validation.json','docs/gpu-runtime.json','docs/gpu-full-validation.json','docs/gpu-repair-notes.json','docs/ui-v1-backup/web.html','docs/runtime-blocker.json','docs/upstream/revisions.json',
           'examples/sam-request.json','examples/points-request.json']
def files():
    for name in allowed:
        p = root / name
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in p.rglob('*'):
                if f.is_file() and '__pycache__' not in f.parts and not f.name.endswith('.pyc'):
                    yield f

allowed += ['docs/UPGRADE.md','examples/upgrade-short.json','examples/upgrade-full.json','examples/upgrade-multi-full.json'] + [p.relative_to(root).as_posix() for p in (root/'docs').glob('upgrade-*.json') if not p.name.endswith('deployment.json')]
allowed += ['vendor/relateanything-06766fdf', 'docs/RELATIONS-0.3.md', 'docs/relations-model-install.json'] + [p.relative_to(root).as_posix() for p in (root/'docs').glob('relations-*validation.json')]
version = json.loads((root/'.codex-plugin/plugin.json').read_text(encoding='utf-8'))['version'].split('+')[0]
archive = root / f'dist/subject-point-tracking-{version}.zip'
archive.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
    for f in files():
        relative = f.relative_to(root).as_posix()
        if relative == 'configs/models.json':
            config = json.loads(f.read_text())
            for key in ['cotracker_offline', 'cotracker_online', 'locate']:
                config[key]['enabled'] = False
            config['locate']['remote_code_review'] = 'PENDING'
            z.writestr(relative, json.dumps(config, indent=2))
        else:
            z.write(f, relative)
print(archive)
if '--install' in sys.argv:
    creator = Path.home() / '.codex/skills/.system/plugin-creator/scripts/create_basic_plugin.py'
    market = Path.home() / '.agents/plugins/marketplace.json'
    backup = root / '.install/backups'
    backup.mkdir(parents=True, exist_ok=True)
    for f in [market, Path.home() / '.codex/config.toml']:
        if f.exists():
            shutil.copy2(f, backup / (f.name + '.' + str(time.time_ns())))
    destination = Path.home() / 'plugins/subject-point-tracking'
    existing = json.loads(market.read_text(encoding='utf-8')) if market.exists() else {}
    if not any(p['name'] == 'subject-point-tracking' for p in existing.get('plugins', [])):
        subprocess.run([sys.executable, str(creator), 'subject-point-tracking', '--with-marketplace'], check=True)
    for f in files():
        target = destination / f.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, target)
    market_name = json.loads(market.read_text(encoding='utf-8'))['name']
    codex = shutil.which('codex.cmd') or shutil.which('codex')
    result = subprocess.run([codex, 'plugin', 'add', 'subject-point-tracking@' + market_name, '--json'], capture_output=True, text=True)
    (root / '.install/registration.json').write_text(json.dumps({'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr}, indent=2))
    print(result.stdout, result.stderr)
    raise SystemExit(result.returncode)
