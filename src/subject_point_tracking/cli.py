import argparse
import json
import os
import sys

from . import core

def main():
    p = argparse.ArgumentParser(description='Independent local Subject & Point Tracking')
    commands = p.add_subparsers(dest='command', required=True)
    d = commands.add_parser('doctor')
    d.add_argument('--tensor-test', action='store_true')
    models = commands.add_parser('models')
    models.add_argument('--download', choices=['sam2', 'cotracker_offline', 'cotracker_online', 'locate'])
    run = commands.add_parser('run')
    run.add_argument('--request', required=True)
    for name in ['status', 'cancel', 'export', 'resume', '_worker']:
        commands.add_parser(name).add_argument('job_id')
    correct = commands.add_parser('correct')
    correct.add_argument('job_id')
    correct.add_argument('--prompts', required=True, help='JSON file containing a prompt array')
    correct.add_argument('--target-ids', type=int, nargs='+')
    correct.add_argument('--start-frame', type=int)
    correct.add_argument('--end-frame', type=int)
    ui = commands.add_parser('ui')
    ui.add_argument('--port', type=int, default=8765)
    commands.add_parser('mcp')
    relation = commands.add_parser('relations')
    relation.add_argument('--request', required=True)
    commands.add_parser('relation-status').add_argument('task_id')
    loc = commands.add_parser('locate')
    loc.add_argument('--video', required=True)
    loc.add_argument('--frame', type=int, default=0)
    loc.add_argument('--request', required=True, help='Original user request')
    loc.add_argument('--phrase', required=True, help='Faithful English reference-frame description')
    sel = commands.add_parser('select')
    sel.add_argument('localization_id')
    sel.add_argument('candidate_id', type=int)
    sel.add_argument('--end-frame', type=int)
    args = p.parse_args()
    try:
        if args.command == 'doctor':
            result = core.doctor(args.tensor_test)
        elif args.command == 'models':
            if args.download:
                from .downloads import download_model
                result = download_model(args.download)
            else:
                result = core.models()
        elif args.command == 'run':
            result = core.start(core.read(core.local_path(args.request)))
        elif args.command == 'correct':
            result = core.correct(args.job_id, core.read(core.local_path(args.prompts)), args.target_ids, args.start_frame, args.end_frame)
        elif args.command in {'status', 'cancel', 'export', 'resume'}:
            result = getattr(core, args.command)(args.job_id)
        elif args.command == '_worker':
            from .worker import execute
            execute(args.job_id)
            return
        elif args.command == 'ui':
            from .ui import serve
            serve(args.port)
            return
        elif args.command == 'mcp':
            from .mcp_server import main as mcp_main
            mcp_main()
            return
        elif args.command == 'locate':
            from .localize import locate
            result = locate(args.video, args.frame, args.request, args.phrase)
        elif args.command == 'select':
            from .localize import select
            result = select(args.localization_id, args.candidate_id, args.end_frame)
        elif args.command == 'relations':
            from .relations import submit
            result = submit(**core.read(core.local_path(args.request)))
        elif args.command == 'relation-status':
            from .relations import status
            result = status(args.task_id)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except Exception as e:
        print(json.dumps({'error': type(e).__name__, 'message': str(e)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)

if __name__ == '__main__':
    os.environ.setdefault('HF_HOME', str(core.ROOT / '.cache/huggingface'))
    os.environ.setdefault('HF_MODULES_CACHE', str(core.ROOT / '.cache/hf-modules'))
    os.environ.setdefault('TORCH_HOME', str(core.ROOT / '.cache/torch'))
    main()
