"""Check real 1x browser playback and prepare a six-view visual review sheet."""
import json
import time
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
JOB = '00000000000000000000000000000002'
out = ROOT / 'output/playwright'
with sync_playwright() as p:
    browser = p.chromium.launch(channel='chrome', headless=True)
    page = browser.new_page(viewport={'width': 1400, 'height': 1000})
    page.goto('http://127.0.0.1:8765/?job=' + JOB)
    page.wait_for_function("document.querySelector('#preview').readyState >= 2", timeout=30000)
    start = time.monotonic()
    page.eval_on_selector('#preview', 'async v => {v.muted=true;v.currentTime=0;v.playbackRate=1;await v.play()}')
    page.wait_for_function("document.querySelector('#preview').ended", timeout=15000)
    playback = page.eval_on_selector('#preview', 'v => ({duration:v.duration,current_time:v.currentTime,rate:v.playbackRate,ended:v.ended})')
    playback['wall_seconds'] = time.monotonic() - start
    assert playback['ended'] and playback['rate'] == 1
    page.locator('#preview').screenshot(path=str(out / 'locate-tracking-playback.png'))
    browser.close()
sheet = Image.new('RGB', (900, 850), '#dddddd')
draw = ImageDraw.Draw(sheet)
for col, frame in enumerate((0, 11, 23)):
    for row, bg in enumerate(('black', 'white')):
        im = Image.open(ROOT / 'runs' / JOB / f'review-{frame:08d}-{bg}.png').convert('RGB')
        im.thumbnail((290, 390))
        sheet.paste(im, (col*300, row*425+25))
        draw.text((col*300+5,row*425+5), f'frame {frame} / {bg}', fill='black')
sheet.save(out / 'locate-tracking-review.png')
report_path = ROOT / 'docs/locate-tracking-validation.json'
report = json.loads(report_path.read_text(encoding='utf-8'))
report['normal_speed_playback'] = playback
report['visual_sheet'] = 'output/playwright/locate-tracking-review.png'
report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(playback))
