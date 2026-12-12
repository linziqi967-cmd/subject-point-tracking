"""Real supervisor lifecycle with a tiny fake model; no GPU or source changes."""
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch


def fake_engine(pipe):
    from subject_point_tracking import localization_jobs as j
    while True:
        task_id = pipe.recv()
        path = j.task_path(task_id)
        task = j.read(path / 'task.json')
        phrase = task['request']['phrase']
        if phrase == 'crash':
            os._exit(3)
        with j.file_lock(j.ROOT / 'runs/worker.lock'):
            time.sleep(10 if phrase == 'timeout' else 1)
            task.update(content_key=j.digest(phrase), stage='ready', model_load_count=1)
            j.atomic(path / 'task.json', task)
            (path / 'reference.png').write_bytes(b'fixture')
            j.atomic(path / 'candidates.json', {'candidates': [] if phrase == 'empty' else [{'box': [1,2,3,4]}]})
        pipe.send(None)


def wait(j, task_id):
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        state = j.status(task_id)
        if state['status'] in j.TERMINAL:
            return state
        time.sleep(.1)
    raise AssertionError('Unbounded task')


def main():
    with tempfile.TemporaryDirectory(prefix='spt-locate-test-') as folder:
        os.environ['SPT_ROOT'] = folder
        from subject_point_tracking import localization_jobs as j
        source = Path(folder) / 'video.mp4'
        source.write_bytes(b'fixture source')
        real_popen = subprocess.Popen
        def launch(args, **kwargs):
            return real_popen([sys.executable, str(Path(__file__).resolve()), '--supervisor'], **kwargs)
        real_owned = j.owned_process
        # Test subprocess has this file as its entrypoint, so retain PID/create-time validation with its own command identity.
        def test_owned(receipt):
            import psutil
            try:
                p = psutil.Process(receipt['pid'])
                return p if abs(p.create_time()-receipt['create_time'])<.01 and p.status()!=psutil.STATUS_ZOMBIE else None
            except psutil.Error:
                return None
        with patch.object(j, 'backend_binding', return_value={'fixture': True}), patch.object(j.subprocess, 'Popen', side_effect=launch), patch.object(j, 'owned_process', side_effect=test_owned):
            try:
                with ThreadPoolExecutor(4) as pool:
                    results = list(pool.map(lambda _: j.submit(str(source),0,'人物','person'), range(4)))
                assert len({r['task_id'] for r in results}) == 1
                first = wait(j, results[0]['task_id'])
                assert first['status'] == 'completed', (first, (j.SERVICE/'supervisor.log').read_text())
                for phrase, expected in [('empty','empty'), ('crash','failed'), ('timeout','timed_out')]:
                    r = j.submit(str(source),0,phrase,phrase)
                    assert wait(j,r['task_id'])['status'] == expected, phrase
                r = j.submit(str(source),0,'cancel','person')
                time.sleep(.3)
                j.cancel(r['task_id'])
                assert wait(j,r['task_id'])['status'] == 'cancelled'
                with j.file_lock(j.ROOT/'runs/worker.lock'):
                    try:
                        j.submit(str(source),0,'busy','person')
                    except RuntimeError as exc:
                        assert 'GPU_BUSY' in str(exc)
                    else:
                        raise AssertionError('Busy GPU accepted')
                r = j.submit(str(source),0,'recovery','person')
                assert wait(j,r['task_id'])['status'] == 'completed'
                j.prepare_tracking()
                print('PASS: 4 concurrent submissions, empty, crash, timeout, cancel, GPU busy, recovery, idle shutdown')
            finally:
                receipt = j.SERVICE/'supervisor.json'
                if receipt.exists() and (p:=test_owned(j.read(receipt))):
                    (j.SERVICE/'stop.request').touch()
                    p.wait(8)


if __name__ == '__main__':
    if '--supervisor' in sys.argv:
        from subject_point_tracking import localization_jobs as j
        import psutil
        def own(receipt):
            try:
                p=psutil.Process(receipt['pid'])
                return p if abs(p.create_time()-receipt['create_time'])<.01 and p.status()!=psutil.STATUS_ZOMBIE else None
            except psutil.Error:
                return None
        j.owned_process=own
        j.engine=fake_engine
        j.TIMEOUT=8
        j.supervise()
    else:
        main()
