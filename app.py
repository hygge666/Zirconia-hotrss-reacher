# -*- coding: utf-8 -*-
"""瓷研社 · Vercel Python 入口（Flask）

Vercel 新版 Python 运行时按 WSGI/ASGI 应用识别入口（app.py 导出 app），
因此后端为单个 Flask 应用，静态站点（index.html / app.js / assets 等）放在 public/。

数据流（解决 Serverless 无持久化导致「更新是假的」问题）：
  1. GitHub Actions 每 30 分钟运行采集脚本，把最新快照提交到仓库的 snapshot 分支（单提交，不触发重新部署）；
  2. /api/feed 优先读取 snapshot 分支的原始 JSON（跨实例全局一致），失败时回退到实例内存 / 内置快照；
  3. /api/update（「立即刷新」按钮与 30 分钟自动轮询）在快照足够新时直接返回，
     否则在当前实例内实时采集一次（基于最新快照增量合并）并把最新数据直接返回给前端。
"""
import os
import threading
import time
import sys
from pathlib import Path

import requests
from flask import Flask, Response, request
import json

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import collector  # noqa: E402

app = Flask(__name__)

REPO = os.getenv('GITHUB_REPO', 'hygge666/Zirconia-hotrss-reacher')
SNAPSHOT_BRANCH = os.getenv('SNAPSHOT_BRANCH', 'snapshot')
RAW_URL = 'https://raw.githubusercontent.com/%s/%s/data/snapshot.json' % (REPO, SNAPSHOT_BRANCH)
REMOTE_TTL = 6          # 秒：同一实例内对远端快照的短缓存
MANUAL_MAX_AGE = 45     # 秒：手动点「立即刷新」时，快照超过该秒数才重新采集
AUTO_MAX_AGE = 1500     # 秒：页面自动轮询时，快照超过该秒数才重新采集（30 分钟采集节奏下的兜底）


def json_response(payload, code=200, cors=False):
    body = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    resp = Response(body, status=code, mimetype='application/json; charset=utf-8')
    resp.headers['Cache-Control'] = 'no-store, max-age=0'
    if cors:
        resp.headers['Access-Control-Allow-Origin'] = '*'
    return resp


_remote = {'at': 0.0, 'data': None}
_remote_lock = threading.Lock()


def fetch_remote(max_age=REMOTE_TTL):
    """读取 GitHub snapshot 分支上的最新快照；加时间戳参数绕过 CDN 缓存。"""
    with _remote_lock:
        cached, at = _remote['data'], _remote['at']
    if cached is not None and time.time() - at < max_age:
        return cached
    try:
        r = requests.get(RAW_URL, params={'t': str(int(time.time() * 1000))},
                         timeout=(3, 6), headers={'User-Agent': collector.UA, 'Cache-Control': 'no-cache'})
        r.raise_for_status()
        d = r.json()
        if not isinstance(d, dict) or not isinstance(d.get('items'), dict) or not d.get('time'):
            raise ValueError('bad snapshot')
        d.setdefault('meta', collector.SOURCE_META)
        d.setdefault('cats', collector.CATS)
        with _remote_lock:
            _remote['at'] = time.time()
            _remote['data'] = d
        return d
    except Exception:
        # 远端暂不可用时，沿用本实例上次读到的远端快照（可能稍旧但比内置新）
        with _remote_lock:
            return _remote['data']


def local_state():
    """当前实例内最近一次采集结果（内存 / 本地文件）。"""
    return collector._state


def latest(force_remote=False):
    """取最新可用快照：远端 snapshot 分支 / 本实例内存 / 内置快照，按时间取最新。"""
    remote = fetch_remote(0 if force_remote else REMOTE_TTL)
    local = local_state()
    bundled = collector.snapshot()
    cands = [x for x in (remote, local, bundled) if x and x.get('time')]
    if not cands:
        return bundled
    return max(cands, key=lambda d: collector.ts(d.get('time')))


def source_of(data):
    if data is None:
        return 'bundled'
    if data is collector._state:
        return 'local'
    if data is _remote['data']:
        return 'remote'
    return 'bundled'


def do_update(manual=False, deliver_data=True):
    base = latest(force_remote=True)
    old_time = base.get('time', '')
    age = time.time() - collector.ts(old_time)
    max_age = MANUAL_MAX_AGE if manual else AUTO_MAX_AGE
    checked = len([n for n in collector.jobs if n not in collector.NEVER])
    if age < max_age:
        payload = {'ok': True, 'recent': True, 'busy': False, 'added': 0, 'failed': [],
                   'byCat': {}, 'checked': checked, 'time': old_time, 'total': len(base.get('items', {})),
                   'shared': collector.shared, 'mode': 'recent'}
        if deliver_data:
            payload['data'] = base
        return payload
    result = collector.update(force=True, max_age=0, base=base)
    if result.get('busy'):
        payload = {'ok': True, 'recent': True, 'busy': True, 'added': 0, 'failed': [],
                   'byCat': {}, 'checked': checked, 'time': old_time, 'total': len(base.get('items', {})),
                   'shared': collector.shared, 'mode': 'busy'}
        if deliver_data:
            payload['data'] = base
        return payload
    fresh = collector.read()
    payload = {
        'ok': True, 'recent': False, 'busy': False,
        'added': result.get('added', 0),
        'byCat': result.get('byCat', {}),
        'failed': result.get('failed', []),
        'checked': result.get('total') or checked,
        'time': fresh.get('time', ''),
        'total': len(fresh.get('items', {})),
        'shared': collector.shared,
        'mode': 'inline',
    }
    if deliver_data:
        payload['data'] = fresh
    return payload


@app.get('/api/feed')
def feed():
    try:
        data = latest()
    except Exception:
        data = collector.snapshot()
    resp = json_response(data, cors=True)
    # 允许 Vercel 边缘节点短暂缓存（15 秒），国内访问更快更稳；
    # 数据本身由 Actions 每 30 分钟更新，15 秒的缓存不影响时效。
    resp.headers['Cache-Control'] = 'public, max-age=0, s-maxage=15, stale-while-revalidate=60'
    resp.headers['CDN-Cache-Control'] = 'max-age=15, stale-while-revalidate=60'
    return resp


@app.get('/api/update')
def update():
    manual = request.args.get('manual') in ('1', 'true') or request.args.get('force') == '1'
    try:
        return json_response(do_update(manual=manual, deliver_data=True), cors=True)
    except Exception as e:
        # 采集异常不应让前端判定「接口不可用」：回退返回当前可用快照，由前端照常渲染
        try:
            data = latest()
        except Exception:
            data = collector.snapshot()
        return json_response({
            'ok': True, 'recent': True, 'busy': False, 'added': 0, 'failed': [], 'byCat': {},
            'checked': len([n for n in collector.jobs if n not in collector.NEVER]),
            'time': data.get('time', ''), 'total': len(data.get('items', {})),
            'shared': collector.shared, 'mode': 'fallback',
            'error': type(e).__name__ + ': ' + str(e)[:150],
            'data': data,
        }, 200, cors=True)


@app.get('/api/cron')
def cron():
    secret = os.getenv('CRON_SECRET')
    if secret and request.headers.get('Authorization') != 'Bearer ' + secret:
        return json_response({'ok': False, 'error': 'Unauthorized'}, 401)
    try:
        r = do_update(manual=True, deliver_data=False)
        return json_response(r)
    except Exception as e:
        return json_response({'ok': False, 'error': type(e).__name__ + ': ' + str(e)[:150]}, 500)


@app.get('/api/health')
def health():
    data = latest()
    age = int(max(0, time.time() - collector.ts(data.get('time'))))
    return json_response({
        'ok': True,
        'time': data.get('time', ''),
        'age': age,
        'total': len(data.get('items', {})),
        'sources': len(data.get('sources', {})),
        'source': source_of(data),
        'remote': bool(_remote['data']),
        'shared': collector.shared,
    })
