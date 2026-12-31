# -*- coding: utf-8 -*-
"""本地回填来源日期：为快照中缺日期、或仅以「收录日」占位的条目补抓真实发布日期。

用法：
    python scripts/backfill_dates.py            # 只补好的牙等可回查详情的条目
    python scripts/backfill_dates.py --all      # 全部来源重新采集一次（等同 refresh_snapshot）

设计：好的牙详情页的「发表时间」是真实发布日期；抓取成功后写回
data/snapshot.json 与 data.js，之后每 30 分钟采集会直接复用，不再重复请求详情页。
仍无法取得真实发布日的条目（如厂商产品目录页）保留 dateEst 收录日标记。
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import collector  # noqa: E402

HEAD = ("/* 可选：取消下行注释并填入已部署站点的接口地址，即可让本地 HTML 也每 30 分钟联网刷新\n"
        "   window.__LIVE_API__='https://your-project.vercel.app/api/feed';\n"
        "*/\n")


def write_js(data):
    (ROOT / 'public' / 'data.js').write_text(
        HEAD + 'window.__SNAPSHOT__=' + json.dumps(
            {'items': data['items'], 'sources': data['sources'], 'time': data['time'],
             'meta': data.get('meta', collector.SOURCE_META), 'cats': data.get('cats', collector.CATS)},
            ensure_ascii=False, separators=(',', ':')) + ';', 'utf8')


def main():
    if '--all' in sys.argv:
        os.system(f'"{sys.executable}" "{ROOT / "scripts" / "refresh_snapshot.py"}"')
        return
    data = collector.snapshot()
    todo = [u for u, v in data['items'].items()
            if v.get('via', '').startswith('好的牙') and (not v.get('date') or v.get('dateEst'))]
    print('待补抓真实发布日：', len(todo))
    got = 0
    if todo:
        with ThreadPoolExecutor(2) as pool:
            for u, d in pool.map(lambda u: (u, collector.gd_detail_date(u)), todo):
                if d:
                    v = data['items'][u]
                    v['date'] = d
                    v.pop('dateEst', None)
                    got += 1
    t = collector.now()
    for v in data['items'].values():
        if not v.get('date'):
            v['date'] = (v.get('first') or t)[:10]
            v['dateEst'] = 1
    data['time'] = data.get('time') or t
    collector.save(data)
    write_js(data)
    print('补抓成功：', got, '| 仍为收录日：',
          sum(1 for v in data['items'].values() if v.get('dateEst')))


if __name__ == '__main__':
    main()
