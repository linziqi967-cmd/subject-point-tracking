"""Real decoder/cache and variable-timestamp export checks without GPU inference."""
import json
import subprocess
import uuid
from subject_point_tracking.core import ROOT, atomic, probe
from subject_point_tracking.pipeline import prepared_segments
from subject_point_tracking.worker import check_cancel, preview

parent = ROOT/'runs'/uuid.uuid4().hex
parent.mkdir()
source = ROOT/'runs/imports/00000000000000000000000000000007/source.mp4'
m = {'request':{'video':str(source)}, 'source_width':1280, 'source_height':720}
folder, _, cache, reused = list(prepared_segments(parent,m,[(0,0,1)],check_cancel))[0]
assert not reused and len(cache)==2
atomic(parent/'manifest.json', {'input_cache':cache})
revision = ROOT/'runs'/uuid.uuid4().hex
revision.mkdir()
m['reuse'] = {'parent_job_id':parent.name}
other, _, _, reused = list(prepared_segments(revision,m,[(0,0,1)],check_cancel))[0]
assert reused
assert all((folder/f'{i:08d}.jpg').read_bytes()==(other/f'{i:08d}.jpg').read_bytes() for i in range(2))

video = revision/'vfr.mkv'
subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=64x48:rate=10',
    '-frames:v','3','-vf',"settb=1/1000,setpts='if(eq(N,0),0,if(eq(N,1),100,350))'",
    '-fps_mode','vfr','-enc_time_base:v','1:1000','-c:v','ffv1',str(video)],check=True)
info = probe(video)
(revision/'tracks.jsonl').write_text(''.join(json.dumps({'frame_index':i,'tracking_state':'needs_annotation',
    'quality_flags':['REINITIALIZATION_REQUIRED_AFTER_CUT']})+'\n' for i in range(3)),encoding='utf-8')
manifest = info | {'request':{},'source_video':str(video),'processing_range':[0,2], 'detected_cut_frames':[]}
preview(revision,manifest)
output = probe(revision/'preview.mp4')
assert output['frame_count']==3,output
assert all(abs(a-b)<.001 for a,b in zip(info['timestamps'],output['timestamps'])), (info,output)
atomic(ROOT/'docs/upgrade-pipeline-validation.json',{'status':'RUNTIME_TESTED','cache_reused':True,
       'vfr_source_timestamps':info['timestamps'],'preview_timestamps':output['timestamps'],
       'job_dir':str(revision),'preview_frame_count':3})
print('PASS: bounded decode, verified JPEG cache reuse, exact VFR frame count and timestamps')
