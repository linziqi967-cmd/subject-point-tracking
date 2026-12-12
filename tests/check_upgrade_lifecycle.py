"""Exercise cancellation and invalid-coordinate failure via the real local API."""
import json
from pathlib import Path
import re
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
html=urllib.request.urlopen('http://127.0.0.1:8765/',timeout=10).read().decode()
token=re.search(r"'X-SPT-Token'\s*:\s*'([^']+)'",html)[1]
def api(action,data):
    req=urllib.request.Request('http://127.0.0.1:8765/api/'+action,json.dumps(data).encode(),
        {'Content-Type':'application/json','X-SPT-Token':token})
    with urllib.request.urlopen(req,timeout=30) as response:
        return json.load(response)
record=ROOT/'docs/upgrade-lifecycle-validation.json'
if record.exists():
    jobs=json.loads(record.read_text(encoding='utf-8'))
else:
    request=json.loads((ROOT/'examples/upgrade-short.json').read_text(encoding='utf-8'))
    cancel=api('start',request)
    api('cancel',{'job_id':cancel['job_id']})
    request['prompts']=[{'object_id':1,'frame':3,'box':[-1,20,100,100]}]
    failed=api('start',request)
    jobs={'cancel_job':cancel['job_id'],'invalid_box_job':failed['job_id'],'status':'RUNNING'}
    record.write_text(json.dumps(jobs,indent=2),encoding='utf-8')
deadline=time.monotonic()+120
while time.monotonic()<deadline:
    cancel=api('status',{'job_id':jobs['cancel_job']})
    failed=api('status',{'job_id':jobs['invalid_box_job']})
    if cancel['status']=='cancelled' and failed['status']=='failed':
        assert 'PROMPT_BOX_OUT_OF_BOUNDS' in failed['error'],failed
        jobs.update(status='RUNTIME_TESTED',cancel_status=cancel['status'],failure=failed['error'])
        record.write_text(json.dumps(jobs,indent=2),encoding='utf-8')
        print(json.dumps(jobs))
        break
    time.sleep(2)
else:
    raise AssertionError((cancel['status'],failed['status']))
