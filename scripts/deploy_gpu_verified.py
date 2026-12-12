"""Deploy only after full-video outputs and sampled visual review pass."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
evidence=json.loads((root/'docs/gpu-full-validation.json').read_text())
assert evidence['status']=='RUNTIME_TESTED_GPU_FULL_VIDEO'
assert evidence['visual_review']=='SAMPLED_VISUAL_REVIEW_PASSED'
assert evidence['mask_count']==438
upgrade=json.loads((root/'docs/upgrade-validation.json').read_text(encoding='utf-8'))
results=json.loads((root/'docs/upgrade-results-validation.json').read_text(encoding='utf-8'))
assert upgrade['visual_review']==results['visual_review']=='SAMPLED_VISUAL_REVIEW_PASSED'
assert upgrade['mask_iou_min']>.98 and results['retained_masks_byte_identical']==12
config=root/'configs/models.json'
models=json.loads(config.read_text())
models['sam2']['validation_status']='RUNTIME_TESTED_GPU_FULL_VIDEO'
config.write_text(json.dumps(models,indent=2),encoding='utf-8')
p=root/'docs/validation.json'
validation=json.loads(p.read_text())
validation['tests']['sam2_gpu_full_video']=evidence
validation['tests']['upgrade_performance']=upgrade
validation['tests']['upgrade_multi_and_correction']=results
validation['tests']['locate']['detail']='GPU runtime restored; LocateAnything model inference remains unvalidated.'
p.write_text(json.dumps(validation,ensure_ascii=False,indent=2),encoding='utf-8')
creator=Path.home()/'.codex/skills/.system/plugin-creator/scripts'
for command in [
    [sys.executable,str(creator/'validate_plugin.py'),str(root)],
    [sys.executable,str(creator/'update_plugin_cachebuster.py'),str(root)],
    [sys.executable,str(root/'scripts/package_plugin.py'),'--install']
]:
    subprocess.run(command,check=True,cwd=root)
version=json.loads((root/'.codex-plugin/plugin.json').read_text())['version']
cache=Path.home()/'.codex/plugins/cache/personal/subject-point-tracking'/version
for name in ['src/subject_point_tracking/web.html','src/subject_point_tracking/worker.py','src/subject_point_tracking/pipeline.py','src/subject_point_tracking/editor-ui.js','src/subject_point_tracking/schema.py','src/subject_point_tracking/core.py','src/subject_point_tracking/ui.py','scripts/launch.py','assets/logo.png','configs/runtime.json']:
    assert hashlib.sha256((root/name).read_bytes()).digest()==hashlib.sha256((cache/name).read_bytes()).digest(),name
result=subprocess.run([sys.executable,str(cache/'scripts/launch.py'),'doctor'],env=dict(__import__('os').environ,SPT_ROOT=str(root)),capture_output=True,text=True,encoding='utf-8',check=True,cwd=Path.home(),timeout=30)
doctor=json.loads(result.stdout)
assert Path(doctor['root']).name==root.name,doctor['root']
assert doctor['platform'].startswith('Linux')
receipt={'version':version,'installed_path':str(cache),'cache_hashes':'PASSED','installed_entrypoint':'PASSED','runtime_root':doctor['root']}
(root/'docs/upgrade-deployment.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
print(json.dumps(receipt,indent=2))
