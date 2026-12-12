"""Temporarily enable Figma capture; run with --remove immediately afterwards."""
from pathlib import Path
import sys

path = Path(__file__).resolve().parents[1]/'src/subject_point_tracking/web.html'
tag = '<script src="https://mcp.figma.com/mcp/html-to-design/capture.js" async></script>'
text = path.read_text(encoding='utf-8').replace(tag, '')
if '--remove' not in sys.argv:
    text = text.replace('</head>', tag+'</head>')
path.write_text(text, encoding='utf-8')
