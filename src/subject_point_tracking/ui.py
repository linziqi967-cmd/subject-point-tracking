"""Loopback-only annotation UI. Same backend as CLI; no cloud or shell API."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import urllib.parse
import re

from . import core
from .interaction_cache import frame_cached, review_rows

def serve(port=8765):
    token = secrets.token_urlsafe(32)
    assets = {}
    class Handler(BaseHTTPRequestHandler):
        def send_asset(self, asset):
            size = asset.stat().st_size
            start, end, code = 0, size - 1, 200
            requested = self.headers.get('Range')
            if requested:
                match = re.fullmatch(r'bytes=(\d*)-(\d*)', requested)
                if not match or not any(match.groups()):
                    self.send(416, {'error': 'INVALID_RANGE'})
                    return
                if match[1]:
                    start = int(match[1])
                    end = min(int(match[2]), size - 1) if match[2] else size - 1
                else:
                    start = max(0, size - int(match[2]))
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header('Content-Range', f'bytes */{size}')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                code = 206
            self.send_response(code)
            self.send_header('Content-Type', 'video/mp4' if asset.suffix == '.mp4' else 'image/png')
            self.send_header('Content-Length', str(end - start + 1))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Cache-Control', 'private, max-age=300' if asset.suffix == '.png' else 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            if code == 206:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.end_headers()
            try:
                with asset.open('rb') as stream:
                    stream.seek(start)
                    remaining = end - start + 1
                    while remaining:
                        chunk = stream.read(min(remaining, 256 * 1024))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def send(self, status, data, content_type='application/json'):
            if isinstance(data, dict):
                data = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(data)

        def valid_host(self):
            return self.headers.get('Host') == f'127.0.0.1:{port}'

        def do_GET(self):
            if not self.valid_host():
                self.send(403, {'error': 'LOOPBACK_HOST_REQUIRED'})
                return
            url = urllib.parse.urlparse(self.path)
            try:
                if url.path == '/':
                    data = Path(__file__).with_name('web.html').read_text(encoding='utf-8').replace('__TOKEN__', token)
                    self.send(200, data.encode(), 'text/html; charset=utf-8')
                elif url.path == '/source.zip':
                    self.send(200, (core.ROOT / 'dist/subject-point-tracking-0.3.0-source.zip').read_bytes(), 'application/zip')
                elif url.path in {'/localize-ui.js', '/relations-ui.js'}:
                    self.send(200, Path(__file__).with_name(url.path[1:]).read_bytes(), 'text/javascript; charset=utf-8')
                elif url.path in {'/logo.png', '/favicon.ico'}:
                    self.send(200, (core.ROOT / 'assets/logo.png').read_bytes(), 'image/png')
                elif url.path.startswith('/asset/'):
                    asset = assets[url.path.removeprefix('/asset/')]
                    self.send_asset(asset)
                else:
                    self.send(404, {'error': 'NOT_FOUND'})
            except (KeyError, OSError) as e:
                self.send(404, {'error': str(e)})

        def do_POST(self):
            if not self.valid_host() or self.headers.get('X-SPT-Token') != token:
                self.send(403, {'error': 'INVALID_LOCAL_SESSION'})
                return
            try:
                length = int(self.headers.get('Content-Length', 0))
                if self.path == '/api/import':
                    if not 0 < length <= 2 * 1024**3:
                        raise ValueError('请选择非空视频。超过 2 GB 的视频请使用完整路径加载。')
                    filename = Path(urllib.parse.unquote(self.headers.get('X-Filename', 'video.mp4'))).name
                    suffix = Path(filename).suffix.lower()
                    if suffix not in {'.mp4', '.mov', '.mkv', '.avi', '.webm', '.m4v', '.mts', '.m2ts'}:
                        raise ValueError('不支持的文件类型，请选择 MP4、MOV、MKV 等视频文件。')
                    folder = core.ROOT / 'runs/imports' / secrets.token_hex(16)
                    folder.mkdir(parents=True)
                    target = folder / ('source' + suffix)
                    try:
                        with target.open('xb') as f:
                            remaining = length
                            while remaining:
                                chunk = self.rfile.read(min(1024 * 1024, remaining))
                                if not chunk:
                                    raise ValueError('视频传输中断，请重新选择文件。')
                                f.write(chunk)
                                remaining -= len(chunk)
                        info = core.probe(target)
                    except Exception:
                        target.unlink(missing_ok=True)
                        raise
                    core.atomic(folder / 'import.json', {'original_filename': filename, 'local_copy': str(target),
                                                       'bytes': length, 'frame_count': info['frame_count']})
                    self.send(200, {'video': str(target), 'filename': filename, 'frame_count': info['frame_count']})
                    return
                if length > 1024 * 1024:
                    raise ValueError('REQUEST_TOO_LARGE')
                data = json.loads(self.rfile.read(length))
                action = self.path
                if action == '/api/config':
                    runtime = core.read(core.ROOT / 'configs/runtime.json')
                    result = {'cpu_only': os.name == 'nt',
                              'gpu_name': runtime.get('gpu_name'), 'models': core.models()}
                elif action == '/api/frame':
                    source = core.local_path(data['video'])
                    frame = data['frame']
                    target, info, interaction = frame_cached(str(source), frame)
                    asset_id = target.stem
                    assets[asset_id] = target
                    result = {'image': '/asset/' + asset_id, 'video': str(source), 'width': info['source_width'], 'height': info['source_height'],
                              'timestamp': info['timestamps'][frame], 'frame_count': info['frame_count'], 'interaction': interaction}
                elif action == '/api/start':
                    core.local_path(data.get('video', ''))
                    result = core.start(data)
                elif action == '/api/review':
                    folder = core.job_dir(data['job_id'])
                    frame = int(data['frame'])
                    rows = review_rows(folder, frame)
                    for rec in rows:
                        if rec.get('mask_path'):
                            mask = (folder / rec['mask_path']).resolve()
                            if not mask.is_relative_to(folder.resolve()):
                                raise ValueError('UNSAFE_RESULT_PATH')
                            key = data['job_id'] + '-' + str(rec.get('object_id')) + '-' + str(frame)
                            assets[key] = mask
                            rec['mask_url'] = '/asset/' + key
                    result = {'frame': frame, 'records': rows}
                elif action == '/api/relations/submit':
                    from .relations import submit
                    result = submit(data['video'], data['frame'], data['regions'], data.get('predicates'),
                                    data.get('threshold', 0.4), data.get('topk', 12))
                elif action == '/api/relations/status':
                    from .relations import status
                    result = status(data['task_id'])
                elif action == '/api/status':
                    result = core.status(data['job_id'])
                    result.pop('timestamps', None)
                    result.pop('outputs', None)
                    result.pop('reuse', None)
                    result.pop('input_cache', None)
                    anomaly_file = core.job_dir(data['job_id']) / 'anomalies.json'
                    result['anomalies'] = core.read(anomaly_file)['events'] if anomaly_file.exists() else []
                    preview = core.job_dir(data['job_id']) / 'preview.mp4'
                    if preview.exists() and result['status'] == 'completed':
                        assets[data['job_id']] = preview
                        result['preview_url'] = '/asset/' + data['job_id']
                        result['background_reviews'] = []
                        for review in sorted(preview.parent.glob('review-*.png')):
                            key = data['job_id'] + '-' + review.name
                            assets[key] = review
                            result['background_reviews'].append({'name': review.name, 'url': '/asset/' + key})
                elif action == '/api/cancel':
                    result = core.cancel(data['job_id'])
                elif action == '/api/correct':
                    result = core.correct(data['job_id'], data['prompts'], data.get('target_ids'), data.get('start_frame'), data.get('end_frame'))
                elif action == '/api/open':
                    path = core.job_dir(data['job_id'])
                    if os.name == 'nt':
                        os.startfile(path)
                    else:
                        windows_path = subprocess.check_output(['wslpath', '-w', str(path)], text=True).strip()
                        subprocess.Popen(['explorer.exe', windows_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    result = {'result_path': str(path)}
                elif action == '/api/locate':
                    from .localize import locate
                    result = locate(data['video'], int(data['frame']), data['original_request'], data['phrase'])
                elif action == '/api/locate/submit':
                    from .localization_jobs import submit
                    result = submit(data['video'], data['frame'], data['original_request'], data['phrase'])
                elif action == '/api/locate/status':
                    from .localization_jobs import status
                    result = status(data['task_id'])
                elif action == '/api/locate/cancel':
                    from .localization_jobs import cancel
                    result = cancel(data['task_id'])
                elif action == '/api/locate/confirm':
                    from .localize import confirm
                    result = confirm(data['localization_id'], data['candidate_id'], data['video'], data['frame'], data['object_id'])
                elif action == '/api/select':
                    from .localize import select
                    result = select(data['localization_id'], int(data['candidate_id']), data.get('end_frame'))
                else:
                    self.send(404, {'error': 'UNKNOWN_ACTION'})
                    return
                self.send(200, result)
            except Exception as e:
                self.send(400, {'error': type(e).__name__, 'message': str(e)})
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    print(f'Subject & Point Tracking: http://127.0.0.1:{port}', flush=True)
    server.serve_forever()
