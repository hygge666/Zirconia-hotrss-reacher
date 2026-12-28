# -*- coding: utf-8 -*-
"""GET /api/cron —— 每 5 分钟由 Vercel Schedules/Cron 或 GitHub Actions 调用。

配置 CRON_SECRET 后，Vercel 会以 `Authorization: Bearer <CRON_SECRET>` 调用本接口；
GitHub Actions 也用同一密钥触发，作为 Hobby 计划（Cron 仅支持每天一次）的替代方案。
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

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
    h.send_header('Cache-Control', 'no-store')
    h.end_headers()
    h.wfile.write(body)


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        secret = os.getenv('CRON_SECRET')
        if secret and self.headers.get('Authorization') != 'Bearer ' + secret:
            respond(self, 401, {'ok': False, 'error': 'Unauthorized'})
            return
        q = parse_qs(urlparse(self.path).query)
        force = q.get('force', ['1'])[0] != '0'
        try:
            result = collector.update(force=force)
            data = collector.read()
            respond(self, 200, {'ok': True, 'result': result,
                                'time': data.get('time', ''),
                                'total': len(data.get('items', {})),
                                'shared': collector.shared,
                                'warning': None if collector.shared else
                                '未配置 Upstash Redis，更新仅在当前实例内存生效，建议配置环境变量以持久化'})
        except Exception as e:
            respond(self, 500, {'ok': False, 'error': type(e).__name__ + ': ' + str(e)[:150]})

    def log_message(self, *args):
        pass
