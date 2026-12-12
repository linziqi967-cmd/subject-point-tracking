// Candidate preview is separate from committed annotations; only explicit confirmation changes prompts.
let locating=false, locateTask=null, locateEpoch=0, locateResult=null, locatePreview=null, locatePoll=null, lastConfirmedLocate=null;
const locateStages={queued:'准备提交',preparing:'准备参考帧',loading_model:'加载模型',inference:'定位目标',organizing:'整理候选',releasing_gpu:'释放显存',ready:'候选就绪'};
const locateMessage=text=>{$('locateStatus').textContent=text};
function invalidateLocate(){locateEpoch++;locateResult=null;locatePreview=null;$('candidates').replaceChildren()}
const locateOldReset=reset;
reset=function(...args){invalidateLocate();lastConfirmedLocate=null;return locateOldReset(...args)};
const locateOldLoad=loadReference;
loadReference=async function(...args){invalidateLocate();return locateOldLoad(...args)};
const locateOldDraw=draw;
draw=function(){locateOldDraw();if(!img||!locatePreview)return;ctx.save();ctx.setTransform(view.zoom,0,0,view.zoom,view.x,view.y);ctx.strokeStyle='#FF2D55';ctx.lineWidth=3/view.zoom;ctx.setLineDash([8/view.zoom,5/view.zoom]);const c=locatePreview;if(c.box)ctx.strokeRect(c.box[0],c.box[1],c.box[2]-c.box[0],c.box[3]-c.box[1]);if(c.point){ctx.beginPath();ctx.arc(...c.point,9/view.zoom,0,Math.PI*2);ctx.stroke()}ctx.restore()};
const locateOldUpdate=update;
update=function(){locateOldUpdate();$('locate').disabled=$('locate').disabled||locating||!$('phrase').value.trim();$('cancelLocate').hidden=!locating;$('cancelLocate').disabled=!locateTask;if(locating){$('start').disabled=true;$('correct').disabled=true}};
$('phrase').addEventListener('input',update);
function validLocateContext(context){return context.epoch===locateEpoch&&source===context.video&&reference===context.frame&&!busy&&!running}
function renderLocateCandidates(result,context){
  if(!validLocateContext(context)||result.source_video!==context.video||result.frame!==context.frame){locateMessage('视频或参考帧已改变；旧候选未套用，请重新定位。');return}
  locateResult=result;$('candidates').replaceChildren();
  for(const c of result.candidates){
    const preview=document.createElement('button'),confirm=document.createElement('button');
    preview.textContent='预览候选 '+(c.candidate_id+1);confirm.textContent='确认加入当前目标';confirm.disabled=true;
    preview.onclick=()=>{if(!validLocateContext(context))return;locatePreview=c;confirm.disabled=false;draw();locateMessage('粉色虚线为候选；确认后才加入当前目标。')};
    confirm.onclick=async()=>{
      if(!validLocateContext(context)||locatePreview!==c){locateMessage('请在当前参考帧先预览此候选。');return}
      const id=+$('objectId').value;confirm.disabled=true;
      try{
        const r=await api('locate/confirm',{localization_id:result.localization_id,candidate_id:c.candidate_id,video:source,frame:reference,object_id:id});
        if(!validLocateContext(context)||+$('objectId').value!==id)throw Error('目标或参考帧已改变；候选未加入，请重新确认。');
        edit(()=>{commit();const all=parsePrompts().filter(p=>p.object_id!==id||p.frame!==context.frame);all.push(r.prompt);$('prompts').value=JSON.stringify(all);box=null;pts=[];labels=[];targetFor(id);locatePreview=null});
        lastConfirmedLocate={video:context.video,localization_id:result.localization_id};
        locateMessage('已加入目标 '+id+'。可继续调整标注，再点击“开始追踪”。');
      }catch(e){locateMessage(e.message);confirm.disabled=false}
    };
    $('candidates').append(preview,confirm);
  }
  locateMessage(result.candidates.length?'生成 '+result.candidates.length+' 个候选，请预览并确认。':'未找到匹配目标。可补充衣着、位置等描述，或直接框选；不会自动重试。');
}
$('locate').onclick=async()=>{
  if($('locate').disabled||locating)return;
  invalidateLocate();const context={video:source,frame:reference,epoch:locateEpoch};locating=true;locateTask=null;update();locateMessage('正在提交…');
  try{
    const r=await api('locate/submit',{video:context.video,frame:context.frame,original_request:$('original').value,phrase:$('phrase').value});
    locateTask=r.task_id;update();
    const poll=async()=>{
      try{
        const s=await api('locate/status',{task_id:locateTask});
        locateMessage((locateStages[s.stage]||s.status)+' · '+s.elapsed_seconds.toFixed(1)+' 秒'+(s.cache_hit?' · 复用已验证结果':''));
        if(['completed','empty','failed','cancelled','timed_out'].includes(s.status)){
          locating=false;locateTask=null;update();
          if(s.result){renderLocateCandidates(s.result,context);$('locateStatus').textContent+=' 用时 '+s.elapsed_seconds.toFixed(1)+' 秒'+(s.cache_hit?'（结果复用）':'')+'。'}
          else locateMessage(({cancelled:'已取消定位，原标注保留。',timed_out:'定位超过 300 秒，工作进程已终止。可调整描述或直接框选。',failed:'定位失败：'+(s.error||'未知错误')})[s.status]);
          return;
        }
      }catch(e){locateMessage('状态连接暂时失败，将继续查询：'+e.message)}
      locatePoll=setTimeout(poll,1000);
    };
    await poll();
  }catch(e){locating=false;locateTask=null;locateMessage(e.message);update()}
};
$('cancelLocate').onclick=async()=>{if(!locateTask)return;$('cancelLocate').disabled=true;try{await api('locate/cancel',{task_id:locateTask});locateMessage('正在取消并释放定位资源…')}catch(e){locateMessage(e.message);$('cancelLocate').disabled=false}};
const locateOldApi=api;
api=async function(action,data){if(action==='start'&&lastConfirmedLocate?.video===data.video)data={...data,localization_id:lastConfirmedLocate.localization_id};return locateOldApi(action,data)};
update();
