"""Record the inspected reference/short-clip evidence without promoting mask quality."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
def update(name, values):
    path = root / 'docs' / name
    data = json.loads(path.read_text(encoding='utf-8'))
    data.update(values)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
update('locate-tracking-validation.json', {
    'visual_review': {
        'status': 'TARGET_IDENTITY_PASSED_MASK_REVIEW_REQUIRED',
        'observations': 'Inspected frames 0, 11, 23 on black/white plus final overlay. Correct left woman, no man/child identity switch. Small detached hand-area fragment at frame 23; not production matting acceptance.',
        'coverage': '24-frame clip; browser played to end at 1x. Contact-sheet review is sampled. Reference frame 0 does not exercise nonzero backward propagation.'
    }
})
update('locate-upgrade-validation.json', {
    'status': 'RUNTIME_TESTED',
    'tracking_validation': 'docs/locate-tracking-validation.json',
    'service_restart': 'runs/desktop/ui-restart.json',
    'acceptance_scope': 'Functional and two-reference localization benchmarks verified; 24-frame SAM integration verified. Sample mask fragment remains REVIEW_REQUIRED; no production or general accuracy certification.'
})
path = root / 'docs/LOCALIZATION.md'
text = path.read_text(encoding='utf-8')
text += '\n## 本次验证结果\n\n串行实测：女人素材冷启动 287.914 秒、模型复用 80.439 秒、结果缓存 0.428 秒；苹果分别为 188.183、10.378、0.209 秒。首次模型加载仍慢，不能承诺秒级首次定位。hybrid 在两基准产生重复或误选候选且未达到提速门槛，默认保留 slow。\n\n复杂描述定位确认后，目标 ID 3、帧 0、区间 0–23、both 设置正确进入 SAM；24 帧完整输出并以 1 倍速播放至结尾。黑白背景抽查帧 0、11、23：主体身份正确，末帧手部有小块残片，蒙版仍需复核。记录见 `docs/locate-tracking-validation.json`；功能测试、性能测量与视觉检查分开记录。\n'
path.write_text(text, encoding='utf-8')
print('Validation records finalized')
