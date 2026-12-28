# -*- coding: utf-8 -*-
"""GET /api/update —— 前端「立即刷新」按钮调用的公开更新端点。

与 /api/cron 的区别：不需要 CRON_SECRET，带 60 秒防抖，
返回本次实际新增条数，便于前端提示「本次新增 N 条」。
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler

for p in (os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
          '/var/task', os.getcwd()):
    if p and p not in sys.path:
        sys.path.insert(0, p)
import collector  # noqa: E402


def respond(h, code, payload):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    h.send_response(code)
    h.send_header('Content-Type', 'application/json; charset=utf-8')
    h.send_header('Content-Length', str(len(body)))
    h.send_header('Cache-Control', 'no-store, max-age=0')
    h.send_header('Access-Control-Allow-Origin', '*')
    h.end_headers()
    h.wfile.write(body)


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            result = collector.update(force=False, max_age=60)
            data = collector.read()
            respond(self, 200, {
                'ok': True,
                'added': result.get('added', 0),
                'failed': result.get('failed', []),
                'checked': result.get('total') or len([n for n in collector.jobs if n not in collector.NEVER]),
                'recent': bool(result.get('recent') or result.get('busy')),
                'time': data.get('time', ''),
                'total': len(data.get('items', {})),
                'shared': collector.shared,
            })
        except Exception as e:
            respond(self, 500, {'ok': False, 'error': type(e).__name__ + ': ' + str(e)[:150]})

    def log_message(self, *args):
        pass
