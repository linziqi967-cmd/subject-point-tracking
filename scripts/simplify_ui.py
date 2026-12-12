"""Apply compact controls to the existing workbench generator."""
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
p = root/'scripts/redesign_ui.py'
s = p.read_text(encoding='utf-8')
s = s.replace('<label>点追踪模式</label><select id="mode">', '<label id="modeLabel">点追踪模式</label><select id="mode">')
s = s.replace('<div class="row"><label>起始帧', '<div class="row"><button id="whole" type="button">追踪全片</button><button id="short" type="button">先试 24 帧</button></div><div class="row"><label>起始帧')
s = s.replace('max-height:65vh', 'max-height:48vh')
s = s.replace('.drop{padding:20px;', '.drop{padding:12px;')
s = s.replace('开始追踪 →', '开始追踪')
p.write_text(s, encoding='utf-8')
p = root/'src/subject_point_tracking/import-ui.js'
s = p.read_text(encoding='utf-8')
s = s.replace('function update(){', "function update(){if($('whole')){$('whole').disabled=!source||busy||running;$('short').disabled=!source||busy||running;$('mode').hidden=$('modeLabel').hidden=$('backend').value!=='cotracker';}")
s = s.replace('JSON.stringify(a);box=null', 'JSON.stringify(a);box=null')
s = s.replace("a.push(prompt());", "const p=prompt(),i=a.findIndex(x=>x.object_id===p.object_id&&x.frame===p.frame);if(i>=0)a[i]=p;else a.push(p);")
s = s.replace("$('end').value=Math.min(total-1,23)", "$('end').value=$('cpu').dataset.required==='yes'?Math.min(total-1,23):total-1")
s = s.replace("$('backend').onchange=()=>", "$('tool').onchange=()=>{if($('tool').value==='track')$('backend').value='cotracker';else $('backend').value='sam2';update()};$('backend').onchange=()=>")
s = s.replace("for(const id of ['cpu','startFrame','end','objectId'])$(id).onchange=update;", "for(const id of ['cpu','objectId'])$(id).onchange=update;for(const id of ['startFrame','end'])$(id).onchange=()=>{if(total){$(id).value=Math.max(0,Math.min(total-1,Math.trunc(+$(id).value)||0));if(+$('end').value<+$('startFrame').value)$('end').value=$('startFrame').value;}update()};")
s += """
// Keep a selected reference frame separate from the processing range.
$('whole').onclick=()=>{if(!source)return;$('startFrame').value=0;$('end').value=total-1;if($('cpu').dataset.required==='yes'&&total>60)message('全片共 '+total+' 帧；GPU 尚未就绪，暂不能提交全片。可点击“先试 24 帧”预览。',true);else message('已选择完整视频。主体请在第 1 帧标注，以覆盖全片。');update()};
$('short').onclick=()=>{if(!source)return;$('startFrame').value=reference;$('end').value=Math.min(total-1,reference+23);message('已选择从当前参考帧开始的短测区间。');update()};
history.replaceState(null,'',location.pathname);
"""
# Do not silently call a partial forward run full-video tracking.
s = s.replace("busy=true;update();const r=await api('start'", "if($('backend').value==='sam2'&&!a.some(p=>p.frame===lo))throw Error('请在处理起始帧标注主体，或点击“先试 24 帧”从当前帧开始。');busy=true;update();const r=await api('start'")
p.write_text(s, encoding='utf-8')
subprocess.run([sys.executable,str(root/'scripts/redesign_ui.py')],check=True)
