"""Enable the existing WSL route only after a real GPU tensor succeeds."""
import json
from pathlib import Path
import shutil
import torch

root = Path(__file__).resolve().parents[1]
assert torch.cuda.is_available(), 'GPU_NOT_AVAILABLE'
value = (torch.ones(3, 3, device='cuda') @ torch.ones(3, 3, device='cuda')).sum().item()
assert value == 27
p = root/'configs/runtime.json'
backup = root/'configs/runtime.cpu-backup.json'
if not backup.exists():
    shutil.copy2(p, backup)
data = {'platform': 'wsl-rocm', 'gpu_status': 'TENSOR_TEST_PASSED',
        'gpu_name': torch.cuda.get_device_name(0), 'torch': torch.__version__,
        'hip': torch.version.hip, 'tensor_result': value,
        'repair': 'Plugin venv libhsa-runtime64.so replaced with /opt/rocm/lib/libhsa-runtime64.so.1; original preserved as .so.pre-wsl-backup'}
p.write_text(json.dumps(data, indent=2), encoding='utf-8')
(root/'docs/gpu-runtime.json').write_text(json.dumps(data, indent=2), encoding='utf-8')
print(json.dumps(data))
