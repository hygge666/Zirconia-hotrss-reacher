# -*- coding: utf-8 -*-
"""GitHub Actions 常驻循环：每 30 分钟增量采集一次，并把单提交强制推送到 snapshot 分支。

为什么用常驻循环而不是纯 schedule：
  GitHub 对高频 cron 经常延迟甚至跳过，实测常出现 30 分钟~数小时的空档；
  这里由一个最长运行约 5.5 小时的 job 内部按整 30 分钟循环采集+推送，结束时自续期下一个 job。
  snapshot 分支同时携带 vercel.json（git.deploymentEnabled.snapshot=false），避免每次推送触发 Vercel 部署/失败邮件。
"""
import json
import math
import os
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.pop('VERCEL', None)          # 确保走本地文件写入
import collector  # noqa: E402

INTERVAL = int(os.getenv('REFRESH_INTERVAL', '1800'))      # 秒：每 30 分钟一轮
LIFETIME = int(os.getenv('LOOP_MINUTES', '330')) * 60      # 秒：单 job 循环时长（< 6 小时上限）
GIT = os.getenv('GIT_BIN', 'git')
SNAPSHOT_VERCEL_JSON = '{"git":{"deploymentEnabled":{"snapshot":false}}}\n'


def git(*args, input_text=None, check=False):
    """执行 git 命令，统一以 UTF-8 字节传递输入，避免 Windows 下换行被改写。"""
    p = subprocess.run([GIT, *args],
                       input=(input_text.encode('utf-8') if input_text is not None else None),
                       capture_output=True)
    out = (p.stdout or b'').decode('utf-8', 'replace')
    err = (p.stderr or b'').decode('utf-8', 'replace')
    if check and p.returncode != 0:
        raise RuntimeError('git %s failed: %s' % (' '.join(args), (err or out)[-500:]))
    return p.returncode, out, err


def fetch_base():
    """读取 snapshot 分支上的最新快照作为本轮增量采集的基线。"""
    code, _, _ = git('fetch', '--depth=1', '--force', 'origin', 'snapshot:refs/remotes/origin/snapshot')
    if code != 0:
        return None
    code, out, _ = git('show', 'origin/snapshot:data/snapshot.json')
    if code != 0 or not out.strip():
        return None
    try:
        d = json.loads(out)
        if isinstance(d, dict) and isinstance(d.get('items'), dict):
            return d
    except ValueError:
        pass
    return None


def publish(data):
    """用 commit-tree 生成单提交（无父提交）并强制推送到 snapshot 分支。

    提交树里除 data/snapshot.json 外还放一份 vercel.json（snapshot 分支禁用自动部署），
    让 Vercel 读取该分支配置后直接跳过，不再产生部署失败邮件。
    """
    _, blob, _ = git('hash-object', '-w', 'data/snapshot.json', check=True)
    blob = blob.strip()
    # mktree 不支持嵌套路径：先造 data/ 子树，再造根树
    _, sub, _ = git('mktree', input_text='100644 blob %s\tsnapshot.json\n' % blob, check=True)
    _, vblob, _ = git('hash-object', '-w', '--stdin', input_text=SNAPSHOT_VERCEL_JSON, check=True)
    vblob = vblob.strip()
    _, tree, _ = git('mktree', input_text='040000 tree %s\tdata\n100644 blob %s\tvercel.json\n' % (sub.strip(), vblob), check=True)
    msg = 'chore(snapshot): %d 条 · %s' % (len(data.get('items', {})), data.get('time', ''))
    _, commit, _ = git('-c', 'user.name=ciyanshe-bot',
                       '-c', 'user.email=ciyanshe-bot@users.noreply.github.com',
                       'commit-tree', tree.strip(), input_text=msg + '\n', check=True)
    commit = commit.strip()
    git('push', '--force', 'origin', '%s:refs/heads/snapshot' % commit, check=True)
    return commit[:8]


def renew():
    """当前 job 快结束时用 workflow_dispatch 触发下一个 job，实现 24/7 自续期，不依赖 GitHub 定时器。"""
    token = os.getenv('GITHUB_TOKEN')
    repo = os.getenv('GITHUB_REPOSITORY', 'hygge666/Zirconia-hotrss-reacher')
    if not token:
        print('    续期跳过：缺少 GITHUB_TOKEN', flush=True)
        return False
    try:
        req = urllib.request.Request(
            'https://api.github.com/repos/%s/actions/workflows/refresh.yml/dispatches' % repo,
            data=json.dumps({'ref': 'main'}).encode('utf-8'),
            method='POST',
            headers={'Authorization': 'Bearer ' + token,
                     'Accept': 'application/vnd.github+json',
                     'Content-Type': 'application/json',
                     'User-Agent': 'ciyanshe-loop'})
        with urllib.request.urlopen(req, timeout=20) as r:
            ok = r.status in (200, 204)
        print('    续期触发下一个 job: %s' % ('成功' if ok else '状态异常'), flush=True)
        return ok
    except Exception:
        print('    续期触发失败: ' + traceback.format_exc()[-400:], flush=True)
        return False


def main():
    deadline = time.time() + LIFETIME
    cycle = 0
    print('loop start: interval=%ss lifetime=%smin' % (INTERVAL, LIFETIME // 60), flush=True)
    while time.time() < deadline:
        cycle += 1
        t0 = time.time()
        try:
            base = fetch_base()
            print('[%d] 基线快照: %s | %d 条' % (
                cycle, (base or {}).get('time') or '（内置）', len((base or {}).get('items', {}))), flush=True)
            res = collector.update(force=True, max_age=0, base=base)
            data = collector.read()
            if not data.get('items'):
                raise RuntimeError('采集结果为空，跳过推送')
            sha = publish(data)
            print('[%d] 采集完成 %.1fs | 新增 %s 条 | 失败 %d 源 | 共 %d 条 | 快照 %s | 已推送 %s' % (
                cycle, time.time() - t0, res.get('added', 0), len(res.get('failed', [])),
                len(data.get('items', {})), data.get('time', ''), sha), flush=True)
            if res.get('failed'):
                print('    异常来源: ' + '、'.join(res['failed']), flush=True)
        except Exception:
            print('[%d] 本轮异常:\n%s' % (cycle, traceback.format_exc()[-900:]), flush=True)
        now = time.time()
        if now >= deadline:
            break
        # 对齐到下一个整 30 分钟（偏移 6 秒，避开整点边界竞争）
        nxt = (math.floor(now / INTERVAL) + 1) * INTERVAL + 6
        wait = max(3, min(nxt - now, deadline - now + 1))
        print('    下一轮 %s UTC（等待 %.0fs）' % (time.strftime('%H:%M:%S', time.gmtime(nxt)), wait), flush=True)
        time.sleep(wait)
    print('loop done: %d cycles' % cycle, flush=True)
    # 自续期：最后一个 30 分钟轮次已经对齐执行完，这里触发下一个 5.5 小时 job 无缝接手
    for attempt in range(3):
        if renew():
            break
        time.sleep(10)


if __name__ == '__main__':
    main()
