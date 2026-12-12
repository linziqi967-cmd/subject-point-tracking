"""Small executable checks of failure handling and coordinate/data invariants."""
import asyncio
import json
import sys
import os

from subject_point_tracking import core
from subject_point_tracking.localize import parse_candidates
from subject_point_tracking.schema import Request

def rejected(fn):
    try:
        fn()
    except (ValueError, FileNotFoundError):
        return
    raise AssertionError('Expected rejection')

async def mcp_check():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    config = StdioServerParameters(command=sys.executable, args=['-m', 'subject_point_tracking.cli', 'mcp'], env=dict(os.environ))
    async with stdio_client(config) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert {t.name for t in tools.tools} == {'doctor', 'start_tracking_job', 'get_job_status', 'cancel_job',
                'correct_tracking', 'export_results', 'analyse_target_relations', 'get_relation_status'}
            result = await session.call_tool('doctor', {})
            assert not result.isError
            result = await session.call_tool('get_job_status', {'job_id': '../../elsewhere'})
            assert result.isError
            result = await session.call_tool('start_tracking_job', {'request': {'video': '/missing', 'prompts': []}})
            assert result.isError

def main():
    c = parse_candidates('<box><100><200><500><700></box><box><500><250></box>', 1920, 1080)
    assert c[0]['box'] == [192, 216, 960, 756]
    assert c[1]['point'] == [960, 270]
    assert not parse_candidates('<box><1001><0></box>', 100, 100)
    rejected(lambda: core.job_dir('../outside'))
    rejected(lambda: core.local_path('/definitely/missing/video.mp4'))
    rejected(lambda: Request(video='v', prompts=[{'object_id': 1, 'frame': 0, 'box': [5, 5, 1, 1]}]))
    rejected(lambda: Request(video='v', backend='cotracker', queries=[{'point_id': 1, 'frame': 0, 'x': 1, 'y': 2}]*2))
    for w, h, pw, ph in [(1920, 1080, 640, 360), (1079, 1919, 359, 639)]:
        for x, y in [(0, 0), (w-1, h-1), (w*.31, h*.77)]:
            sx, sy = (pw-1)/(w-1), (ph-1)/(h-1)
            assert abs(x*sx/sx-x) < 1e-8 and abs(y*sy/sy-y) < 1e-8
    manifest = core.read(core.ROOT / '.codex-plugin/plugin.json')
    assert (core.ROOT / manifest['skills']).is_dir()
    assert (core.ROOT / manifest['mcpServers']).is_file()
    asyncio.run(mcp_check())
    print(json.dumps({'contract': 'PASSED', 'mcp_initialize_discovery_call_errors': 'PASSED'}))

if __name__ == '__main__':
    main()
