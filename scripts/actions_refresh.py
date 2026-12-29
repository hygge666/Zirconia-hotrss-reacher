# -*- coding: utf-8 -*-
"""GitHub Actions 专用：执行一次真实增量采集，并更新工作区内的 data/snapshot.json。

工作流会先把 snapshot 分支的最新快照检出到 data/snapshot.json 作为基线，
因此每次采集都在线上面已有数据的基础上合并，不会丢失历史条目。
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.pop('VERCEL', None)          # 确保走本地文件写入
import collector  # noqa: E402

base = collector.snapshot()
print('基线快照时间：', base.get('time') or '（无）', '| 条目：', len(base.get('items', {})))

result = collector.update(force=True, max_age=0)
data = collector.read()
summary = '采集完成：新增 {added} 条，共 {total} 条，{checked} 个来源，{failed} 个来源异常，快照时间 {time}'.format(
    added=result.get('added', 0), total=len(data.get('items', {})),
    checked=result.get('total', 0), failed=len(result.get('failed', [])), time=data.get('time'))
print(summary)
if result.get('failed'):
    print('异常来源：', '、'.join(result['failed']))
step_summary = os.getenv('GITHUB_STEP_SUMMARY')
if step_summary:
    with open(step_summary, 'a', encoding='utf-8') as f:
        f.write('### 瓷研社数据采集\n\n- ' + summary + '\n')
print(json.dumps(result, ensure_ascii=False))
