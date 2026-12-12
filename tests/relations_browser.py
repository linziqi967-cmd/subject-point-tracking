"""Headless QA of our local workbench; never attaches to the user's Chrome profile."""
import json
from pathlib import Path
import sys
import time
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
port=int(sys.argv[1]) if len(sys.argv)>1 else 8766
errors=[]
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True)
    page=browser.new_page(viewport={'width':1500,'height':1120},device_scale_factor=1)
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.goto(f'http://127.0.0.1:{port}/')
    page.wait_for_selector('#analyseRelations')
    page.evaluate("async path => {await loadReference(path,0,true);}",str(root/'examples/inputs/apple.mp4'))
    page.evaluate("""()=>{edit(()=>{targets=[{object_id:1,name:'苹果',color:'#007AFF'},{object_id:2,name:'桌面区域',color:'#FF9500'}];
      $('objectId').value=1;$('prompts').value=JSON.stringify([{object_id:1,frame:0,box:[310,125,650,460],points:[],labels:[]},
      {object_id:2,frame:0,box:[200,480,1100,710],points:[],labels:[]}]);box=null;pts=[];labels=[]});} """)
    page.select_option('#relationPreset','spatial')
    page.fill('#relationThreshold','0.1')
    page.click('#analyseRelations')
    page.wait_for_function('relationResult !== null',timeout=120000)
    state=page.evaluate('({relations:relationResult.relations.length,cache_hit:relationResult.cache_hit,timings:relationResult.timings})')
    assert state['relations']>0,state
    old_prompts=page.evaluate("$('prompts').value")
    page.locator('#relationList button').first.click()
    assert page.evaluate("$('prompts').value")==old_prompts
    with page.expect_download() as download:
        page.click('#relationExport')
    path=download.value.path()
    assert json.loads(Path(path).read_text(encoding='utf-8'))['relations']
    page.fill('#relationThreshold','0.2')
    page.click('#analyseRelations')
    page.wait_for_function("!relationTask && relationResult && relationResult.threshold===0.2",timeout=60000)
    assert page.evaluate('relationResult.cache_hit')
    assert page.evaluate('relationResult.timings.inference_ms')==0
    page.evaluate('async()=>{await seek(1);await seek(0);}');page.wait_for_function('!busy')
    assert page.evaluate("$('cacheStatus').textContent.includes('复用')")
    assert page.evaluate('relationResult===null')
    page.evaluate('()=>{view={zoom:2,x:-100,y:-50};draw()}')
    page.locator('#undo').click()
    page.locator('#redo').click()
    assert page.evaluate('parsePrompts().length')==2
    page.evaluate('()=>{view={zoom:1,x:0,y:0};draw()}')
    page.click('#analyseRelations');page.wait_for_function('relationResult !== null',timeout=60000)
    page.screenshot(path=str(root/'docs/relations-ui-desktop.png'),full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),'MOBILE_OVERFLOW'
    page.screenshot(path=str(root/'docs/relations-ui-mobile.png'),full_page=True)
    # A completion from the previous frame must not appear on a different frame.
    page.evaluate("()=>{$('relationThreshold').value='0.15';$('analyseRelations').click();}")
    page.evaluate('async()=>{await seek(2)}')
    page.wait_for_timeout(1500)
    assert page.evaluate('relationResult===null')
    assert not errors,errors
    receipt=dict(status='PASS',port=port,first=state,checks=['real model results displayed','click selects without editing masks',
      'JSON download','threshold reuses raw computation','frame revisits use lossless cache','undo redo retained',
      'mobile width','stale results discarded'],page_errors=errors)
    (root/'docs/relations-browser-validation.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(receipt,ensure_ascii=False))
    browser.close()
