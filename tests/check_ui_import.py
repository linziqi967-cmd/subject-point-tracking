"""Run against the local UI: python tests/check_ui_import.py."""
import hashlib
import json
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request

root = Path(__file__).resolve().parents[1]
base = 'http://127.0.0.1:8765'
html = urllib.request.urlopen(base).read().decode()
token = re.search(r"'X-SPT-Token':'([^']+)'", html)[1]

def post(action, body, headers=None):
    request = urllib.request.Request(base+'/api/'+action, body,
        {'X-SPT-Token': token, **(headers or {})})
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)

code, result = post('frame', json.dumps({'video': str(root), 'frame': 0}).encode())
assert code == 400 and 'DIRECTORY_NOT_VIDEO' in result['message'], result
assert post('config', b'{}', {'X-SPT-Token': 'invalid'})[0] == 403
assert post('import', b'invalid', {'X-Filename': 'bad.txt'})[0] == 400
original = (root/'examples/inputs/apple.mp4').read_bytes()
code, result = post('import', original, {'X-Filename': urllib.parse.quote('中文 空格视频.mp4')})
assert code == 200 and result['frame_count'] == 50, result
assert hashlib.sha256(Path(result['video']).read_bytes()).digest() == hashlib.sha256(original).digest()
assert result['filename'] == '中文 空格视频.mp4'
code, frame = post('frame', json.dumps({'video': result['video'], 'frame': 0}).encode())
assert code == 200 and (frame['width'], frame['height']) == (1296, 720), frame
assert urllib.request.urlopen(base+frame['image']).status == 200
print('PASS: directory error, session guard, file validation, Chinese filename, byte-exact import, reference frame')
