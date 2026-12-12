import json
from pathlib import Path
from subject_point_tracking import core

root=Path(__file__).resolve().parents[1]
v=core.read(root/'docs/validation.json')
v['visual_review']={'scope':'Opened SAM final overlay and CoTracker final trajectory frame; opened annotation UI and exercised box selection; browser playback exercised at 1x.',
    'observed':'SAM sample final outline follows apple without obvious background takeover. Point sample final points remain on apple.',
    'limits':'Static samples do not establish drift-free motion, occlusion identity, flicker or long-video stability. Full human normal-speed quality acceptance pending.'}
core.atomic(root/'docs/validation.json',v)
c=core.model_config()
for key in ['sam2','cotracker_offline','cotracker_online']:
    c[key]['validation_status']='RUNTIME_TESTED_CPU_SHORT_CLIP'
c['locate']['validation_status']='BLOCKED_GPU_RUNTIME'
core.atomic(root/'configs/models.json',c)
print(json.dumps({'status':'PARTIAL_RUNTIME_VERIFIED','manual_sam':True,'point_offline_online':True,'locate':False}))
