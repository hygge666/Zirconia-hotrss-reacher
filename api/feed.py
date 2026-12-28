# -*- coding: utf-8 -*-
"""GET /api/feed —— 返回聚合资讯 JSON。

前端每 5 分钟轮询本接口；若数据超过 285 秒未更新，顺带触发一次增量采集。
无 Upstash Redis 时以部署包内的 data/snapshot.json 为基线，尽力即时刷新。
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


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            data = collector.ensure_fresh()
        except Exception:
            data = collector.snapshot()
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store, max-age=0')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store, max-age=0')
        self.end_headers()

    def log_message(self, *args):
        pass
