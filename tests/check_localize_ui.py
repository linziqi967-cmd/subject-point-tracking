"""Browser regression with mocked localization replies; real reference image and editor."""
import json
from pathlib import Path
import time
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
VIDEO=str(ROOT/'examples/inputs/sample.mp4')
result=dict(localization_id='a'*32,source_video=VIDEO,frame=0,candidates=[{'candidate_id':0,'box':[175,1014,666,1920]}])

def main():
    counts={'submit':0,'start':0,'confirm':0,'poll':0}
    mode={'name':'pending'}
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport={'width':1500,'height':1050})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        def route(request):
            action=request.request.url.split('/api/')[-1]
            data=request.request.post_data_json
            if action=='locate/submit':
                counts['submit']+=1
                result['frame']=data['frame'];result['source_video']=data['video']
                payload={'task_id':'a'*32,'status':'queued'}
            elif action=='locate/status':
                counts['poll']+=1
                state=mode['name']
                payload={'status':'running' if state=='pending' else state,'stage':'inference','elapsed_seconds':3.2}
                if state in ('completed','empty'):
                    payload['result']={**result,'candidates':[] if state=='empty' else result['candidates']}
            elif action=='locate/cancel':
                mode['name']='cancelled';payload={'status':'cancellation_requested'}
            elif action=='locate/confirm':
                counts['confirm']+=1
                payload={'prompt':{'object_id':data['object_id'],'frame':data['frame'],'box':result['candidates'][0]['box'],'points':[],'labels':[]}}
            elif action=='start':
                counts['start']+=1
                counts['submitted_request']=data
                request.fulfill(status=400,json={'message':'TEST_ONLY_NO_GPU_START'})
                return
            else:
                request.continue_();return
            request.fulfill(json=payload)
        page.route('**/api/**',route)
        page.goto('http://127.0.0.1:8765/')
        page.wait_for_function('typeof locateTask !== "undefined"')
        page.evaluate('(video)=>loadReference(video,0,true)',VIDEO)
        page.locator('summary').filter(has_text='自然语言选目标').click()
        page.locator('#original').fill('追踪左侧穿绿色外套的女人')
        page.locator('#phrase').fill('the woman on the left wearing a green jacket')
        page.locator('#locate').click()
        page.wait_for_function('locateTask !== null')
        assert page.locator('#locate').is_disabled()
        page.evaluate("document.querySelector('#locate').click()")
        assert counts['submit']==1
        page.locator('#cancelLocate').click()
        page.wait_for_function('!locating')
        assert '已取消' in page.locator('#locateStatus').inner_text()
        assert json.loads(page.locator('#prompts').input_value())==[]
        mode['name']='completed'
        page.locator('#addTarget').click()
        page.locator('#addTarget').click()
        page.locator('#whole').click()
        page.locator('#locate').click()
        page.wait_for_function('!locating')
        assert page.get_by_role('button',name='确认加入当前目标').is_disabled()
        page.get_by_role('button',name='预览候选 1',exact=True).click()
        assert json.loads(page.locator('#prompts').input_value())==[]
        page.get_by_role('button',name='确认加入当前目标').click()
        page.wait_for_function("JSON.parse(document.querySelector('#prompts').value).length===1")
        saved=json.loads(page.locator('#prompts').input_value())
        assert saved[0]['object_id']==3 and saved[0]['frame']==0
        assert counts['start']==0
        page.locator('#start').click()
        page.wait_for_function("document.querySelector('#status').textContent.includes('TEST_ONLY')")
        submitted=counts['submitted_request']
        assert submitted['direction']=='both' and submitted['start_frame']==0 and submitted['end_frame']==248
        assert submitted['prompts'][0]['object_id']==3
        page.locator('#locate').click()
        page.wait_for_function('!locating')
        page.locator('#next').click()
        page.wait_for_function('reference===1 && !busy')
        assert page.locator('#candidates button').count()==0
        mode['name']='empty'
        page.locator('#locate').click()
        page.wait_for_function('!locating')
        assert '未找到' in page.locator('#locateStatus').inner_text()
        assert not errors,errors
        output=ROOT/'output/playwright';output.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(output/'localize-ui-verified.png'),full_page=True)
        evidence={'status':'PASSED','kind':'BROWSER_MOCKED_LOCALIZATION_REAL_EDITOR','checks':['duplicate click blocked','cancel preserves prompts','preview does not commit','confirmation retains target 3','start is explicit','range 0..248 and both preserved','stale candidates cleared','empty result distinct'],'page_errors':errors,'requests':counts}
        (ROOT/'docs/locate-ui-validation.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(evidence,ensure_ascii=False))
        browser.close()

if __name__=='__main__':main()
