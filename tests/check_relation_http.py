"""Real HTTP frame reuse, video byte ranges, validation and isolated model task."""
import json
import re
import threading
import time
import urllib.error
import urllib.request
from subject_point_tracking import core
from subject_point_tracking.ui import serve

port=8766
threading.Thread(target=serve,args=(port,),daemon=True).start()
base=f'http://127.0.0.1:{port}'
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for i in range(50):
    try:
        html=opener.open(base).read().decode()
        break
    except OSError:
        time.sleep(.1)
token=re.search(r"'X-SPT-Token':'([^']+)'",html)[1]
def api(action,body):
    req=urllib.request.Request(base+'/api/'+action,data=json.dumps(body).encode(),
                              headers={'X-SPT-Token':token,'Content-Type':'application/json'})
    return json.load(opener.open(req,timeout=90))
source=core.ROOT/'examples/inputs/apple.mp4'
one=api('frame',dict(video=str(source),frame=3))
two=api('frame',dict(video=str(source),frame=3))
assert two['interaction']['cache_hit']
assert opener.open(base+one['image']).read()==opener.open(base+two['image']).read()
# The test asset is registered through a completed real tracking job.
folders=[p for p in (core.ROOT/'runs').iterdir() if (p/'manifest.json').exists() and (p/'preview.mp4').exists()]
completed=next(p for p in folders if core.read(p/'manifest.json')['status']=='completed')
data=api('status',dict(job_id=completed.name))
asset=base+data['preview_url']
for requested,first,last in [('bytes=10-29',10,29),('bytes=-20',None,None)]:
    response=opener.open(urllib.request.Request(asset,headers={'Range':requested}))
    expected=(completed/'preview.mp4').read_bytes()[first:last+1] if first is not None else (completed/'preview.mp4').read_bytes()[-20:]
    assert response.status==206 and response.read()==expected
try:
    opener.open(urllib.request.Request(asset,headers={'Range':'bytes=999999999999-'}))
except urllib.error.HTTPError as exc:
    assert exc.code==416
else:
    raise AssertionError('BAD_RANGE_ACCEPTED')
assert b'relationPanel' in html.encode() and b'relationSignature' in opener.open(base+'/relations-ui.js').read()
result=dict(status='PASS',checks=['HTTP lossless frame reuse','video forward and suffix byte ranges',
                                'out of range rejected','relation UI served'],frame=two['interaction'],job=completed.name)
core.atomic(core.ROOT/'docs/relations-http-validation.json',result)
print(json.dumps(result,ensure_ascii=False))
