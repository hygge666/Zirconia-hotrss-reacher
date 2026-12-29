# -*- coding: utf-8 -*-
"""瓷研社 · Vercel Python 入口（Flask）

Vercel 新版 Python 运行时按 WSGI/ASGI 应用识别入口（app.py 导出 app），
因此后端改为单个 Flask 应用，静态站点（index.html / app.js / assets 等）放在 public/。

路由：
  GET /api/feed    聚合资讯 JSON（数据超过 285 秒自动触发一次增量采集）
  GET /api/update  前端「立即刷新」按钮：60 秒防抖的公开更新端点
  GET /api/cron    定时任务端点（每 5 分钟由 GitHub Actions 调用；配置 CRON_SECRET 后校验 Bearer）
  GET /api/health  健康检查（部署后可用于自检）
"""
import json
import os
import sys
from pathlib import Path

from flask import Flask, Response, request

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import collector  # noqa: E402

app = Flask(__name__)


def json_response(payload, code=200, cors=False):
    body = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    resp = Response(body, status=code, mimetype='application/json; charset=utf-8')
    resp.headers['Cache-Control'] = 'no-store, max-age=0'
    if cors:
        resp.headers['Access-Control-Allow-Origin'] = '*'
    return resp


@app.get('/api/feed')
def feed():
    try:
        data = collector.ensure_fresh()
    except Exception:
        data = collector.snapshot()
    return json_response(data, cors=True)


@app.get('/api/update')
def update():
    try:
        result = collector.update(force=False, max_age=60)
        data = collector.read()
        return json_response({
            'ok': True,
            'added': result.get('added', 0),
            'failed': result.get('failed', []),
            'checked': result.get('total') or len(
                [n for n in collector.jobs if n not in collector.NEVER]),
            'recent': bool(result.get('recent') or result.get('busy')),
            'time': data.get('time', ''),
            'total': len(data.get('items', {})),
            'shared': collector.shared,
        }, cors=True)
    except Exception as e:
        return json_response({'ok': False, 'error': type(e).__name__ + ': ' + str(e)[:150]},
                             500, cors=True)


@app.get('/api/cron')
def cron():
    secret = os.getenv('CRON_SECRET')
    if secret and request.headers.get('Authorization') != 'Bearer ' + secret:
        return json_response({'ok': False, 'error': 'Unauthorized'}, 401)
    force = request.args.get('force', '1') != '0'
    try:
        result = collector.update(force=force)
        data = collector.read()
        return json_response({
            'ok': True,
            'result': result,
            'time': data.get('time', ''),
            'total': len(data.get('items', {})),
            'shared': collector.shared,
            'warning': None if collector.shared else
            '未配置 Upstash Redis，更新仅在当前实例内存生效，建议配置环境变量以持久化',
        })
    except Exception as e:
        return json_response({'ok': False, 'error': type(e).__name__ + ': ' + str(e)[:150]}, 500)


@app.get('/api/health')
def health():
    data = collector.read()
    return json_response({
        'ok': True,
        'time': data.get('time', ''),
        'total': len(data.get('items', {})),
        'sources': len(data.get('sources', {})),
        'shared': collector.shared,
        'rev': 'deploy-check-1',
    })
