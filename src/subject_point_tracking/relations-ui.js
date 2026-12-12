// RelateAnything consumes user selected regions; suggestions never rewrite masks.
const relationLabels={'beside':'旁边','in front of':'前方','behind':'后方','above':'上方','below':'下方','inside':'里面','on':'上面','to the left of':'左侧','to the right of':'右侧','holding':'拿着','carrying':'携带','riding':'骑着','wearing':'穿着','using':'使用','looking at':'看着','sitting on':'坐在','standing beside':'站在旁边'};
let relationTask=null, relationContext=null, relationResult=null, relationEpoch=0;
const relationButton=$('analyseRelations'), relationStatus=$('relationStatus');
function relationRegions(){
  commit();
  const map=new Map();
  for(const row of reviewMasks){if(row.bbox&&!['lost','out_of_frame'].includes(row.tracking_state))map.set(row.object_id,{object_id:row.object_id,box:row.bbox,name:targetFor(row.object_id).name})}
  for(const p of parsePrompts().filter(p=>p.frame===reference&&p.box))map.set(p.object_id,{object_id:p.object_id,box:p.box,name:targetFor(p.object_id).name});
  return [...map.values()].filter(r=>!hiddenTargets.has(r.object_id));
}
function relationSignature(){return JSON.stringify([source,reference,relationRegions()])}
function clearRelations(){relationEpoch++;relationTask=null;relationResult=null;$('relationList').replaceChildren();relationStatus.textContent='标注至少两个目标，分析它们在当前帧的关系。';relationButton.disabled=false}
function renderRelations(result){
  relationResult=result;$('relationList').replaceChildren();
  relationStatus.textContent=`${result.relations.length} 条关系 · ${result.cache_hit?'复用计算':'新计算'} · ${result.timings.worker_ms.toFixed(0)} ms · 当前帧辅助判断`;
  for(const relation of result.relations){
    const row=document.createElement('div');row.className='relation-row';
    for(const [id,name] of [[relation.subject_id,relation.subject_name],[relation.object_id,relation.object_name]]){
      const button=document.createElement('button');button.textContent=name;button.title='选中目标 '+id;
      button.onclick=()=>{commit();$('objectId').value=id;renderTargets();draw()};row.append(button);
      if(id===relation.subject_id){const label=document.createElement('span');label.textContent=' → '+(relationLabels[relation.predicate]||relation.predicate)+' → ';row.append(label)}
    }
    const score=document.createElement('span');score.className='muted';score.textContent=(relation.score*100).toFixed(0)+'%';score.title='校准后的关系分数，不是身份置信度';row.append(score);$('relationList').append(row);
  }
  if(!result.relations.length){const p=document.createElement('p');p.className='muted';p.textContent='当前阈值下没有关系。可降低显示阈值或更换关系词。';$('relationList').append(p)}
  $('relationExport').hidden=false;
}
relationButton.onclick=async()=>{
  if(!source||busy||running||relationTask)return;
  const epoch=++relationEpoch;
  try{
    const regions=relationRegions();if(regions.length<2)throw Error('请在当前帧为至少两个目标画框，或打开多目标追踪结果。');
    relationContext=relationSignature();relationButton.disabled=true;relationStatus.textContent='正在分析，仍可检查画面和标注…';
    const custom=$('relationVocabulary').value.trim(),presets=$('relationPreset').value;
    const all=Object.keys(relationLabels), predicates=custom?custom.split(/[,，\n]/).map(x=>x.trim()).filter(Boolean):presets==='spatial'?all.slice(0,9):presets==='interaction'?all.slice(9):all;
    const task=await api('relations/submit',{video:source,frame:reference,regions,predicates,threshold:+$('relationThreshold').value,topk:12});
    relationTask=task.task_id;
    while(epoch===relationEpoch){
      const state=await api('relations/status',{task_id:task.task_id});
      if(state.status==='completed'){
        if(relationContext!==relationSignature())throw Error('标注或参考帧已改变，请重新分析当前画面。');
        renderRelations(state.result);break;
      }
      if(['failed','timed_out'].includes(state.status))throw Error(state.error||'分析未完成');
      await new Promise(resolve=>setTimeout(resolve,350));
    }
  }catch(error){if(epoch===relationEpoch)relationStatus.textContent=error.message}
  finally{if(epoch===relationEpoch){relationTask=null;relationButton.disabled=false}}
};
$('relationThreshold').oninput=()=>{$('relationThresholdValue').textContent=Number($('relationThreshold').value).toFixed(2)};
$('relationExport').onclick=()=>{if(!relationResult)return;const blob=new Blob([JSON.stringify(relationResult,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='frame-'+relationResult.frame+'-relations.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
const beforeRelationLoad=loadReference;loadReference=async function(...args){clearRelations();return beforeRelationLoad(...args)};
const beforeRelationReset=reset;reset=function(){clearRelations();return beforeRelationReset()};
// Source preview changes are coalesced; only the final slider position is decoded.
let seekTimer=null;
$('scrub').oninput=()=>{const index=+$('scrub').value;$('frame').value=index;clearTimeout(seekTimer);seekTimer=setTimeout(()=>{if(!busy&&!running)seek(index)},180)};
document.addEventListener('keydown',event=>{if(event.target.closest('input,textarea,select')||event.ctrlKey||event.metaKey||event.altKey)return;if(event.key==='ArrowLeft'||event.key==='ArrowRight'){event.preventDefault();seek(reference+(event.key==='ArrowRight'?1:-1)*(event.shiftKey?10:1))}});
const beforeCacheApi=api;api=async function(action,data){const result=await beforeCacheApi(action,data);if(action==='frame'&&result.interaction)$('cacheStatus').textContent=(result.interaction.cache_hit?'已复用无损帧':'已缓存无损帧')+' · '+result.interaction.elapsed_ms.toFixed(0)+' ms';return result};
