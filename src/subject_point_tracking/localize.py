"""Pinned NVIDIA reference-frame grounding; explicit selection before SAM."""
import re
import subprocess
import uuid
import gc
import shutil
import time

from PIL import Image
from .core import ROOT, atomic, fingerprint, local_path, probe, read, require_model, start

def parse_candidates(answer, width, height):
    candidates = []
    for match in re.finditer(r'<box>((?:<\d+>){2}|(?:<\d+>){4})</box>', answer):
        coords = [int(x) for x in re.findall(r'<(\d+)>', match.group(1))]
        if any(x < 0 or x > 1000 for x in coords):
            continue
        pixels = [v / 1000 * (width if i % 2 == 0 else height) for i, v in enumerate(coords)]
        if len(pixels) == 4 and (pixels[2] <= pixels[0] or pixels[3] <= pixels[1]):
            continue
        candidates.append({'candidate_id': len(candidates), 'normalized_1000': coords,
                           'box' if len(coords) == 4 else 'point': pixels, 'confidence': None})
    return candidates

def locate(video, frame, original_request, phrase):
    """Compatibility API: wait for the same supervised task used by the UI."""
    from . import localization_jobs as jobs
    task = jobs.submit(video, frame, original_request, phrase)
    while True:
        state = jobs.status(task['task_id'])
        if state['status'] in {'completed', 'empty'}:
            return state['result']
        if state['status'] in jobs.TERMINAL:
            raise RuntimeError(state['error'] or state['status'])
        time.sleep(.25)


class Runtime:
    def __init__(self):
        self.model = self.processor = self.tokenizer = None
        self.binding = None

    def run(self, task_id):
        from . import localization_jobs as jobs
        path = jobs.task_path(task_id)
        task = read(path / 'task.json')
        request = task['request']
        source = local_path(request['video'])
        frame = request['frame']
        timings = task['timings']
        stage_started = time.monotonic()

        def stage(name):
            nonlocal stage_started
            previous = task['stage']
            timings[previous + '_seconds'] = timings.get(previous + '_seconds', 0) + time.monotonic()-stage_started
            task['stage'] = name
            task['stage_started_at'] = time.time()
            stage_started = time.monotonic()
            atomic(path / 'task.json', task)

        if jobs.backend_binding() != task['binding']:
            raise ValueError('BACKEND_CHANGED_AFTER_SUBMISSION')
        cfg = task['binding']['config']
        model_dir = ROOT / cfg['weights']
        for name, sha in read(ROOT / 'docs/remote-code-review.json')['sha256'].items():
            if fingerprint(model_dir / name) != sha:
                raise ValueError('REMOTE_CODE_HASH_CHANGED: ' + name)
        if jobs.source_stamp(source) != task['source_stamp']:
            raise ValueError('SOURCE_CHANGED_AFTER_SUBMISSION')
        source_hash = fingerprint(source)
        if jobs.source_stamp(source) != task['source_stamp']:
            raise ValueError('SOURCE_CHANGED_DURING_HASH')
        task['source_fingerprint'] = source_hash
        task['content_key'] = jobs.digest([source_hash, frame, request['phrase'], task['binding'], task['parameters']])
        cached = jobs.SERVICE / 'cache' / (task['content_key'] + '.json')
        if task.get('use_cache', True) and cached.exists():
            entry = read(cached)
            old = jobs.task_path(entry['task_id'])
            if all((old / n).is_file() for n in ('task.json', 'candidates.json', 'reference.png')) and \
                    read(old / 'task.json')['status'] == 'completed' and \
                    fingerprint(old / 'candidates.json') == entry['result_sha256'] and \
                    fingerprint(old / 'reference.png') == entry['reference_sha256']:
                result = read(old / 'candidates.json')
                shutil.copy2(old / 'reference.png', path / 'reference.png')
                result.update(localization_id=task_id, source_video=str(source), original_request=request['original_request'],
                              reference_path=str(path / 'reference.png'), selected_candidate=None)
                task.update(cache_hit=True, cached_from=entry['task_id'])
                atomic(path / 'candidates.json', result)
                stage('ready')
                return
        info = probe(source)
        if not 0 <= frame < info['frame_count']:
            raise ValueError('REFERENCE_FRAME_OUT_OF_BOUNDS')
        subprocess.run(['ffmpeg', '-v', 'error', '-i', str(source), '-vf', f'select=eq(n\\,{frame})',
                        '-frames:v', '1', str(path / 'reference.png')], check=True)
        stage('loading_model')
        import torch
        from transformers import AutoModel, AutoProcessor, AutoTokenizer
        if not torch.cuda.is_available():
            raise ValueError('BACKEND_UNAVAILABLE: LocateAnything GPU required')
        torch.set_num_threads(8)
        if self.binding != task['binding']:
            self.model = self.processor = self.tokenizer = None
            gc.collect()
            self.tokenizer = AutoTokenizer.from_pretrained(str(model_dir), trust_remote_code=True, local_files_only=True)
            self.processor = AutoProcessor.from_pretrained(str(model_dir), trust_remote_code=True, local_files_only=True)
            self.model = AutoModel.from_pretrained(str(model_dir), torch_dtype=torch.bfloat16, attn_implementation='sdpa',
                                                  trust_remote_code=True, local_files_only=True).eval()
            self.binding = task['binding']
            task['model_load_count'] = 1
        self.model.to('cuda')
        stage('inference')
        with Image.open(path / 'reference.png') as opened:
            image = opened.convert('RGB')
        prompt = f"Locate all the instances that match the following description: {request['phrase']}."
        messages = [{'role': 'user', 'content': [{'type': 'image', 'image': image}, {'type': 'text', 'text': prompt}]}]
        text = self.processor.py_apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        images, videos = self.processor.process_vision_info(messages)
        inputs = self.processor(text=[text], images=images, videos=videos, return_tensors='pt').to('cuda')
        torch.manual_seed(task['parameters']['seed'])
        with torch.inference_mode():
            response = self.model.generate(pixel_values=inputs['pixel_values'].to(torch.bfloat16), input_ids=inputs['input_ids'],
                attention_mask=inputs['attention_mask'], image_grid_hws=inputs.get('image_grid_hws'), tokenizer=self.tokenizer,
                max_new_tokens=task['parameters']['max_new_tokens'], use_cache=True,
                generation_mode=task['parameters']['generation_mode'], do_sample=False, verbose=False)
        torch.cuda.synchronize()
        stage('organizing')
        answer = response[0] if isinstance(response, tuple) else response
        if not isinstance(answer, str):
            raise ValueError('UNEXPECTED_OFFICIAL_RESPONSE_TYPE')
        if jobs.source_stamp(source) != task['source_stamp'] or fingerprint(source) != source_hash:
            raise ValueError('SOURCE_CHANGED_DURING_LOCALIZATION')
        result = dict(localization_id=task_id, source_video=str(source), source_fingerprint=source_hash,
            frame=frame, source_timestamp=info['timestamps'][frame], original_request=request['original_request'],
            actual_prompt=prompt, raw_answer=answer, backend_revision=cfg['code_revision'],
            candidates=parse_candidates(answer, *image.size), selected_candidate=None, status='CANDIDATE_REVIEW_REQUIRED',
            reference_path=str(path / 'reference.png'), limitation='Single-frame grounding cannot establish temporal relationships.')
        atomic(path / 'candidates.json', result)
        stage('releasing_gpu')
        self.model.to('cpu')
        del inputs, response
        gc.collect()
        torch.cuda.empty_cache()
        task['gpu_allocated_after_release'] = torch.cuda.memory_allocated()
        stage('ready')


def confirm(localization_id, candidate_id, video, frame, object_id):
    """Add a reviewed candidate to annotations; never start tracking implicitly."""
    from .localization_jobs import task_path
    from .schema import Prompt
    path = task_path(localization_id)
    result = read(path / 'candidates.json')
    if local_path(video) != local_path(result['source_video']) or frame != result['frame']:
        raise ValueError('STALE_CANDIDATE: 视频或参考帧已改变，请重新定位。')
    if fingerprint(local_path(video)) != result['source_fingerprint']:
        raise ValueError('SOURCE_CHANGED')
    if (path / 'task.json').exists() and read(path / 'task.json')['status'] != 'completed':
        raise ValueError('LOCALIZATION_NOT_COMPLETED')
    candidate = next((c for c in result['candidates'] if c['candidate_id'] == candidate_id), None)
    if candidate is None:
        raise ValueError('INVALID_CANDIDATE')
    p = dict(object_id=object_id, frame=frame)
    if 'box' in candidate:
        p['box'] = candidate['box']
    else:
        p.update(points=[candidate['point']], labels=[1])
    prompt = Prompt.model_validate(p).model_dump(exclude_none=True)
    receipt = dict(localization_id=localization_id, candidate_id=candidate_id, prompt=prompt,
                   source_fingerprint=result['source_fingerprint'], confirmed_at=time.time())
    atomic(path / ('confirmation-' + uuid.uuid4().hex + '.json'), receipt)
    return receipt

def select(localization_id, candidate_id, end_frame=None):
    if not re.fullmatch('[0-9a-f]{32}', localization_id):
        raise ValueError('INVALID_LOCALIZATION_ID')
    path = ROOT / 'runs' / ('locate-' + localization_id)
    result = read(path / 'candidates.json')
    if (path / 'task.json').exists() and read(path / 'task.json')['status'] != 'completed':
        raise ValueError('LOCALIZATION_NOT_COMPLETED')
    if fingerprint(local_path(result['source_video'])) != result['source_fingerprint']:
        raise ValueError('SOURCE_CHANGED')
    candidates = {c['candidate_id']: c for c in result['candidates']}
    if candidate_id not in candidates:
        raise ValueError('INVALID_CANDIDATE')
    c = candidates[candidate_id]
    p = {'object_id': 1, 'frame': result['frame']}
    if 'box' in c:
        p['box'] = c['box']
    else:
        p.update(points=[c['point']], labels=[1])
    request = {'video': result['source_video'], 'backend': 'sam2', 'start_frame': result['frame'],
               'prompts': [p], 'localization_id': localization_id}
    if end_frame is not None:
        request['end_frame'] = end_frame
    job = start(request)
    # Append selection receipt, preserving original candidates and raw request.
    atomic(path / ('selection-' + job['job_id'] + '.json'), {'candidate_id': candidate_id, 'tracking_job': job})
    return job
