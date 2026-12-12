"""Exercise content-bound cache and candidate confirmation without loading models."""
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

with tempfile.TemporaryDirectory(prefix='spt-cache-') as folder:
    os.environ['SPT_ROOT']=folder
    from subject_point_tracking import localization_jobs as j, localize as loc
    root=Path(folder); source=root/'video.mp4';source.write_bytes(b'original video')
    binding={'config':{'weights':'models'}}
    j.atomic(root/'docs/remote-code-review.json',{'sha256':{}})
    request=dict(video=str(source),frame=0,phrase='woman',original_request='追踪女人')
    content_key=j.digest([j.fingerprint(source),0,'woman',binding,j.PARAMETERS])
    old_id='a'*32;new_id='b'*32
    old=j.task_path(old_id);new=j.task_path(new_id)
    old.mkdir(parents=True);new.mkdir(parents=True)
    (old/'reference.png').write_bytes(b'reference fixture')
    result=dict(localization_id=old_id,source_video=str(source),source_fingerprint=j.fingerprint(source),
                frame=0,candidates=[{'candidate_id':0,'box':[1,2,10,20]}],selected_candidate=None)
    j.atomic(old/'candidates.json',result);j.atomic(old/'task.json',{'status':'completed'})
    j.atomic(j.SERVICE/'cache'/(content_key+'.json'),dict(task_id=old_id,result_sha256=j.fingerprint(old/'candidates.json'),reference_sha256=j.fingerprint(old/'reference.png')))
    task=dict(task_id=new_id,request=request,binding=binding,parameters=j.PARAMETERS,source_stamp=j.source_stamp(source),
              status='running',stage='preparing',timings={},model_load_count=0,created_at=time.time())
    j.atomic(new/'task.json',task)
    with patch.object(j,'backend_binding',return_value=binding):
        loc.Runtime().run(new_id)
        updated=j.read(new/'task.json')
        assert updated['cache_hit'] and updated['model_load_count']==0
        assert j.read(new/'candidates.json')['localization_id']==new_id
        updated['status']='completed';j.atomic(new/'task.json',updated)
        accepted=loc.confirm(new_id,0,str(source),0,3)
        assert accepted['prompt']['object_id']==3 and tuple(accepted['prompt']['box'])==(1.0,2.0,10.0,20.0)
        updated['status']='cancelled';j.atomic(new/'task.json',updated)
        try:loc.select(new_id,0)
        except ValueError as e:assert str(e)=='LOCALIZATION_NOT_COMPLETED'
        else:raise AssertionError('Legacy select accepted cancelled localization')
        updated['status']='completed';j.atomic(new/'task.json',updated)
        for args in [(new_id,0,str(source),1,3),(new_id,9,str(source),0,3)]:
            try:loc.confirm(*args)
            except ValueError:pass
            else:raise AssertionError('Stale/missing candidate accepted')
        (old/'reference.png').write_bytes(b'changed reference')
        j.atomic(new/'task.json',task)
        with patch.object(loc,'probe',side_effect=ValueError('CACHE_REJECTED')):
            try:loc.Runtime().run(new_id)
            except ValueError as e:assert str(e)=='CACHE_REJECTED'
            else:raise AssertionError('Corrupt cached artifact reused')
        source.write_bytes(b'changed video')
        try:loc.confirm(old_id,0,str(source),0,3)
        except ValueError as e:assert str(e)=='SOURCE_CHANGED'
        else:raise AssertionError('Changed source accepted')
        from subject_point_tracking import core
        try:core._start({'video':str(source),'localization_id':old_id,'prompts':[{'object_id':3,'frame':0,'box':[1,2,10,20]}]})
        except ValueError as e:assert str(e)=='SOURCE_CHANGED_SINCE_LOCALIZATION'
        else:raise AssertionError('Tracking accepted changed localization source')
        try:loc.Runtime().run(new_id)
        except ValueError as e:assert 'SOURCE_CHANGED' in str(e)
        else:raise AssertionError('Changed submitted source accepted')
    print('PASS: verified cache hit without model, current target binding, stale frame/id rejection, artifact and source invalidation')
