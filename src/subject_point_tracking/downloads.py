from .core import ROOT, atomic, fingerprint, model_config

def download_model(name):
    from huggingface_hub import hf_hub_download, snapshot_download
    cfg = model_config()[name]
    if not cfg.get('enabled'):
        raise ValueError('BLOCKED_LICENSE')
    target = ROOT / cfg['weights']
    if name == 'locate':
        snapshot_download(cfg['weight_repo'], revision=cfg['weight_revision'], local_dir=target,
                          allow_patterns=['*.py', '*.json', '*.safetensors', '*.txt', 'LICENSE'])
        return {'status': 'DOWNLOADED_REQUIRES_CODE_REVIEW', 'path': str(target)}
    hf_hub_download(cfg['weight_repo'], target.name, revision=cfg['weight_revision'], local_dir=target.parent)
    receipt = {'backend': name, 'revision': cfg['weight_revision'], 'sha256': fingerprint(target), 'path': str(target)}
    atomic(ROOT / 'docs' / (name + '-download.json'), receipt)
    return receipt
