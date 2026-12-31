# -*- coding: utf-8 -*-
"""本地运行：抓取最新数据并重建静态快照，使 index.html 双击即看到最新内容。

用法： python scripts/refresh_snapshot.py
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import collector  # noqa: E402

result = collector.update(force=True)
data = collector.read()
head = ("/* 可选：取消下行注释并填入已部署站点的接口地址，即可让本地 HTML 也每 30 分钟联网刷新\n"
        "   window.__LIVE_API__='https://your-project.vercel.app/api/feed';\n"
        "*/\n")
(ROOT / 'public' / 'data.js').write_text(
    head + 'window.__SNAPSHOT__=' + json.dumps(
        {'items': data['items'], 'sources': data['sources'], 'time': data['time'],
         'meta': data.get('meta', {}), 'cats': data.get('cats', {})},
        ensure_ascii=False, separators=(',', ':')) + ';', 'utf8')
print(json.dumps(result, ensure_ascii=False))
print('快照条目：', len(data['items']), '| 来源：', len(data['sources']),
      '| data/snapshot.json 与 data.js 已更新')
