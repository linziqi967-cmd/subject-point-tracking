"""Run on Windows: py -3.12 tests/check_desktop_app.py (no model inference)."""
import importlib.util
from pathlib import Path
import tempfile
from unittest.mock import MagicMock, patch
import urllib.error

spec = importlib.util.spec_from_file_location('desktop_app', Path(__file__).resolve().parents[1] / 'scripts/desktop_app.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
with patch.object(app.OPENER, 'open') as request:
    request.return_value.__enter__.return_value.read.return_value = b'<title>Subject & Point Tracking'
    assert app.ready()
    request.side_effect = urllib.error.URLError('refused')
    assert not app.ready()
    request.side_effect = None
    request.return_value.__enter__.return_value.read.return_value = b'<title>Other service'
    try:
        app.ready()
    except RuntimeError:
        pass
    else:
        raise AssertionError('Unrelated listener must be rejected')
with tempfile.TemporaryDirectory() as folder, patch.object(app, 'STATE', Path(folder)):
    with patch.object(app, 'ready', return_value=True), patch.object(app.subprocess, 'Popen') as start:
        assert app.ensure_service() == 'reused'
        start.assert_not_called()
    with patch.object(app, 'ready', side_effect=[False, True]), patch.object(app.subprocess, 'Popen') as start:
        assert app.ensure_service() == 'started'
        assert start.call_args.args[0][-2:] == [str(app.ROOT / 'scripts/launch.py'), 'ui']
    with patch.object(app, 'ready', return_value=False), patch.object(app.subprocess, 'Popen') as start:
        start.return_value.poll.return_value = 1
        try:
            app.ensure_service()
        except RuntimeError:
            pass
        else:
            raise AssertionError('Failed startup must not open a browser')
print('PASS: identity, refused connection, reuse, startup and failure paths')
