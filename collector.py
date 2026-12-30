# -*- coding: utf-8 -*-
"""瓷研社 · 数据采集核心

供 Vercel Python 入口（app.py，Flask 路由 /api/feed、/api/cron、/api/update）与本地脚本共同导入。
数据源以「每 5 分钟检查」与「每日检查」两档运行；结果优先持久化到
Upstash Redis REST（跨实例共享），本地运行时回写 data/snapshot.json。

v4：依据《口腔行业平台的最新资讯》与《义齿口腔企业最新动态》两份资料，
新增中文产业媒体、学会/协会、厂商资讯与亚洲/国际 RSS 源，并建立 7 类分类体系。
"""
import base64
import datetime as dt
import json
import os
import re
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from urllib.parse import quote, urljoin
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
STORE = ROOT / 'data' / 'snapshot.json'
TZ = dt.timezone(dt.timedelta(hours=8))

# 前端与采集共用的分类编号（与 app.js 的 names 保持一致）
CATS = {1: '材料产品', 2: '学术论文', 3: '专利技术', 4: '行业资讯',
        5: '企业动态', 6: '政策监管', 7: '展会数据'}


def now():
    return dt.datetime.now(TZ).isoformat(timespec='seconds')


def ts(value):
    try:
        return dt.datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return 0


# 全站统一的规范日期：YYYY-MM-DD
DATE_ISO = re.compile(r'(20\d{2})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?')
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
HEADERS = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}


def norm_date(value):
    """把各种日期写法归一为 YYYY-MM-DD；无法识别返回空串。"""
    if value is None or value == '':
        return ''
    if isinstance(value, (int, float)):
        try:
            return dt.datetime.fromtimestamp(value, TZ).date().isoformat()
        except (OSError, ValueError, OverflowError):
            return ''
    s = re.sub(r'\s+', ' ', str(value)).strip()
    if not s:
        return ''
    m = DATE_ISO.search(s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return ''
    # 凡科 CMS 的 MM/DDYYYY 写法，例如 02/062026 → 2026-02-06
    m = re.fullmatch(r'(\d{1,2})/(\d{1,2})(20\d{2})', s)
    if m:
        try:
            return dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
        except ValueError:
            return ''
    nowd = dt.datetime.now(TZ).date()
    for word, off in (('今天', 0), ('今日', 0), ('昨天', 1), ('昨日', 1), ('前天', 2)):
        if word in s:
            return (nowd - dt.timedelta(days=off)).isoformat()
    m = re.search(r'(\d+)\s*(分钟|小时|天|周)前', s)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        delta = {'分钟': dt.timedelta(minutes=n), '小时': dt.timedelta(hours=n),
                 '天': dt.timedelta(days=n), '周': dt.timedelta(weeks=n)}[unit]
        return (dt.datetime.now(TZ) - delta).date().isoformat()
    return ''


def pub_date(value):
    """RSS/Atom 的 pubDate（RFC 822 或 ISO）→ 北京时间 YYYY-MM-DD。"""
    if not value:
        return ''
    s = str(value).strip()
    try:
        d = parsedate_to_datetime(s)
        if d:
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
            return d.astimezone(TZ).date().isoformat()
    except (TypeError, ValueError, IndexError, OverflowError):
        pass
    return norm_date(s)


def get(_url, **params):
    for attempt in range(2):
        try:
            r = requests.get(_url, params=params, timeout=(4, 10), headers=HEADERS)
            if r.status_code not in (502, 503, 504):
                r.raise_for_status()
                return r
            if attempt == 1:
                r.raise_for_status()
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 1:
                raise
        time.sleep(2 ** attempt)


def item(cat, title, url, source, date='', info='', code='', pic=''):
    return dict(cat=cat, title=title, url=url, source=source, date=date,
                info=info, code=code, pic=pic)


# ---------------------------------------------------------------- 智能分类
# 注意：展会/报告类的关键词要足够具体，避免把「研究报告」「生成报告」等普通资讯误分到展会数据
EXPO = re.compile(
    r'展会|口腔展|牙科展|参展|博览会|展位|学术会议|学术年会|年会|峰会|论坛|研讨会|'
    r'IDS|CDS|AEEDC|DenTech|白皮书|蓝皮书|市场报告|行业报告|研究报告|市场分析|数据洞察|行业洞察|'
    r'市场规模|榜单|投融资事件|年度盘点|盘点|征稿|'
    r'congress|symposium|conference|exhibition|trade\s+show|market\s+report|white\s+paper|market\s+size', re.I)
POLICY = re.compile(
    r'药监局|NMPA|监管|政策|集采|医保|指导原则|国家标准|行业标准|法规|注册审查|'
    r'行政处罚|合规|卫健委|市监总局|获批上市|器械注册|飞检|征求意见|管理办法|实施细则|'
    r'FDA|MDR|CE\s*mark|regulation|regulatory|guideline|legislation|reimbursement', re.I)
COMPANY = re.compile(
    r'融资|收购|并购|投资|战投|战略合作|签约|IPO|港交所|科创板|创业板|北交所|'
    r'财报|年报|季报|营收|净利|股权|中标|集团|企业动态|代理商|渠道|扩张|建厂|'
    r'acquisition|acquir|merger|partner|invest|funding|appoint|earnings|revenue|'
    r'expansion|distribution|joint\s+venture', re.I)
NEW_PRODUCT = re.compile(
    r'launch|introduc|unveil|new product|new series|new material|new dental|releas|debut|'
    r'新品|推出|新品上市|产品上市|亮相|瓷块|新材料|新设备|新系统|新系列|解决方案|'
    r'量产|首台|首发|上新|全新', re.I)


def classify(title, default=4):
    """按标题把资讯归入 1/4/5/6/7 五类动态；论文与专利由数据源直接指定。"""
    if EXPO.search(title):
        return 7
    if COMPANY.search(title):
        return 5
    if NEW_PRODUCT.search(title):
        return 1
    if POLICY.search(title):
        return 6
    return default


# ---------------------------------------------------------------- 学术 / 专利
def epmc(pat=False, year=None, preprints=False):
    today = now()[:10]
    if pat:
        q = ('SRC:PAT AND (TITLE_ABS:zirconia OR TITLE_ABS:"lithium disilicate" '
             'OR TITLE_ABS:"dental ceramic") AND (TITLE_ABS:dental OR TITLE_ABS:denture '
             'OR TITLE_ABS:crown)')
    elif preprints:
        # 预印本（medRxiv / bioRxiv 等）比正式期刊更早出现，保证学术板块有新内容可更新
        q = ('(SRC:PPR) AND (TITLE_ABS:zirconia OR TITLE_ABS:"lithium disilicate" '
             'OR TITLE_ABS:"glass ceramic" OR TITLE_ABS:"dental ceramic") '
             'AND (TITLE_ABS:dental OR TITLE_ABS:dentistry OR TITLE_ABS:crown OR TITLE_ABS:denture) '
             'AND FIRST_PDATE:[2022-01-01 TO ' + today + ']')
    else:
        # 标题或摘要命中即可：比只查标题覆盖更多新发表的牙科陶瓷 / 氧化锆研究
        q = ('(TITLE_ABS:zirconia OR TITLE_ABS:"lithium disilicate" OR TITLE_ABS:"glass ceramic" '
             'OR TITLE_ABS:"dental ceramic") AND (TITLE_ABS:dental OR TITLE_ABS:dentistry '
             'OR TITLE_ABS:crown OR TITLE_ABS:denture OR TITLE_ABS:prosthodontic) '
             'AND SRC:MED AND FIRST_PDATE:[2020-01-01 TO ' + today + ']')
    if year:
        q = q.split('FIRST_PDATE:')[0] + f'FIRST_PDATE:[{year}-01-01 TO {year}-12-31]'
    rows = get('https://www.ebi.ac.uk/europepmc/webservices/rest/search',
               query=q + ' sort_date:y', format='json', pageSize=80).json()['resultList']['result']
    for r in rows:
        title = r.get('title') or ''
        if not title:
            continue
        if re.match(r'^\s*(corrigendum|erratum|retraction|comment on|reply to|editorial|expression of concern)', title, re.I):
            continue
        yield item(3 if pat else 2, title,
                   'https://europepmc.org/article/' + r['source'] + '/' + r['id'],
                   r.get('journalTitle') or 'Europe PMC',
                   norm_date(r.get('firstPublicationDate', '')) or
                   norm_date(r.get('electronicPublicationDate', '')),
                   r.get('authorString', ''), r.get('doi') or r['id'])


def compact_date(value):
    """YYYYMMDD / YYYY-MM-DD → YYYY-MM-DD。"""
    s = str(value or '').strip()
    m = re.match(r'(20\d{2})(\d{2})(\d{2})', s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return ''
    return norm_date(s)


PATENT_REL = re.compile(
    r'zirconia|zircon|ceramic|porcelain|dental|denture|crown|prosthe|lithium\s+disilicate|'
    r'氧化锆|陶瓷|全瓷|义齿|牙科|口腔|齿科|瓷块|修复体', re.I)
DENTAL_RE = re.compile(
    r'dental|dentistry|denture|tooth|teeth|oral|prosthodont|orthodont|'
    r'牙科|口腔|齿科|义齿|牙齿|牙冠|烤瓷|全瓷|瓷块|修复体', re.I)


def gpatents(query, country=None, num=40):
    """Google Patents 最新公开/授权专利（按公开日倒序），补齐专利技术板块的实时来源。"""
    parts = ['q=' + quote(query), 'sort=new', 'num=%d' % num]
    if country:
        parts.append('country=' + country)
    j = get('https://patents.google.com/xhr/query', **{'url': '&'.join(parts), 'exp': ''}).json()
    res = j.get('results') or {}
    for cluster in res.get('cluster') or []:
        for row in cluster.get('result') or []:
            p = row.get('patent') or {}
            pn = clean_text(p.get('publication_number') or '')
            title = clean_text(p.get('title') or '')
            if not pn or not title:
                continue
            assignee = clean_text(p.get('assignee') or '')
            blob = ' '.join([title, assignee, clean_text(p.get('snippet') or '')])
            # 必须同时命中「陶瓷/氧化锆」与「牙科/口腔」语境，避免混入心脏瓣膜等无关专利
            if not PATENT_REL.search(blob) or not DENTAL_RE.search(blob):
                continue
            yield item(3, title,
                       'https://patents.google.com/patent/%s/%s' % (pn, 'zh' if country == 'CN' else 'en'),
                       assignee or 'Google Patents',
                       compact_date(p.get('publication_date') or ''),
                       '公开号 ' + pn, code=pn)


def manual():
    for code, date, title in [
        ('CN121758168B', '2026-06-23', '氧化锆复合粉体及其制备方法、氧化锆陶瓷和牙科修复体'),
        ('CN121270238A', '2026-01-06', '一种无胶型多层渐变氧化锆瓷块的制备工艺'),
        ('CN117731432B', '2026-10-27', '一种实现烧结一致性的高性能梯度义齿的制备方法'),
        ('CN112047733B', '2021-09-24', '一种义齿用仿生玻璃陶瓷复合材料及其制备方法'),
    ]:
        yield item(3, title, 'https://patents.google.com/patent/' + code + '/zh',
                   'Google Patents', date, code=code)


# ---------------------------------------------------------------- 媒体 / 产品
def news(term):
    page = BeautifulSoup(get('https://www.dental-tribune.com/', s=term).content, 'html.parser')
    for card in page.select('.search-card'):
        parts = card.get_text('|', strip=True).split('|')
        if len(parts) < 3 or not re.search(
                'zirconia|disilicate|glass.ceramic|zirtooth|amber mill|lisi-poz|zolid', parts[2], re.I):
            continue
        try:
            date = dt.datetime.strptime(parts[1].split(' ', 1)[1].strip(), '%d. %B %Y').date().isoformat()
        except (ValueError, IndexError):
            date = norm_date(parts[1])
        yield item(1 if parts[0] == 'Prod' or 'New IPS' in parts[2] else 4,
                   parts[2], urljoin('https://www.dental-tribune.com/',
                                     card.select_one('a[href]')['href']),
                   'Dental Tribune', date)


def aidite():
    soup = BeautifulSoup(get('https://www.aidite.com/').content, 'html.parser')
    for a in soup.select('a[href*="/product/detail/"]'):
        url = a['href']
        name = url.split('/')[-1].split('.')[0].replace('_', ' ')
        if re.search('zir|ezneer|lisi', name, re.I):
            yield item(1, 'Aidite ' + name, urljoin('https://www.aidite.com/', url), '爱迪特 Aidite')


def ivoclar():
    url = 'https://www.ivoclar.com/en_us/products/digital-processes/ips-e.max-cad'
    title = BeautifulSoup(get(url).content, 'html.parser').title.get_text(strip=True)
    if 'e.max' in title:
        yield item(1, title, url, 'Ivoclar', pic='20')


def clean_text(s):
    return re.sub(r'\s+', ' ', unescape(BeautifulSoup(s or '', 'html.parser').get_text(' ', strip=True))).strip()


def rss(url, name, cat=None, with_info=False, limit=15):
    """通用 RSS 解析；cat 为 None 时按标题智能分类。"""
    root = ElementTree.fromstring(get(url).content)
    for entry in root.findall('.//item')[:limit]:
        title = clean_text(entry.findtext('title'))
        link = (entry.findtext('link') or '').strip()
        if not title or not link.startswith(('http://', 'https://')):
            continue
        date = (pub_date(entry.findtext('pubDate')) or
                pub_date(entry.findtext('{http://purl.org/dc/elements/1.1/}date')) or
                pub_date(entry.findtext('{http://www.w3.org/2005/Atom}published')))
        info = clean_text(entry.findtext('description'))[:180] if with_info else ''
        yield item(cat if cat is not None else classify(title, 4),
                   title, link, name, date, info)


# 好的牙：首页卡片多数不渲染时间，需进入详情页读取「发表时间」
_gd_dates = {}      # 运行期缓存：详情页 URL -> YYYY-MM-DD
_known_dates = {}   # 上一轮快照里已知的真实发布日期（避免每轮重复抓详情页）
RE_PUBLISH = re.compile(r'发表时间[：:]\s*(20\d{2}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2})')


def gd_detail_date(url):
    """读取好的牙详情页「发表时间」。站点对密集请求会返回 204/429，故降速重试。"""
    if not url:
        return ''
    if url in _gd_dates:
        return _gd_dates[url]
    if _known_dates.get(url):
        return _known_dates[url]
    d = ''
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=(4, 12),
                             headers=dict(HEADERS, Referer='https://www.dentalgoodnews.cn/'))
            if r.status_code == 200 and r.content:
                r.encoding = r.apparent_encoding or 'utf-8'
                html = r.text
                m = RE_PUBLISH.search(html)
                d = norm_date(m.group(1)) if m else ''
                if not d:
                    m = re.search(r'datePublished["\']?\s*[:=]\s*["\']([^"\']{6,30})', html)
                    d = norm_date(m.group(1)) if m else ''
                if d:
                    break
            elif r.status_code in (403, 429, 503):
                time.sleep(1.2 * (attempt + 1))
                continue
        except Exception:
            time.sleep(0.8 * (attempt + 1))
    if d:
        _gd_dates[url] = d
    return d


def goodnews():
    """好的牙（dentalgoodnews.cn）首页产业资讯：政策、投融资、并购、数据。"""
    soup = BeautifulSoup(get('https://www.dentalgoodnews.cn/').content, 'html.parser')
    entries, seen = [], set()
    for box in soup.select('.m_news_content'):
        a = box.select_one('a.article_title[title]')
        if not a or not a.get('href'):
            continue
        url = a['href'].strip()
        if url in seen:
            continue
        seen.add(url)
        title = clean_text(a.get('title'))
        t = (box.select_one('.news_time .normal_time') or box.select_one('.normal_time')
             or box.select_one('.news_time'))
        date = norm_date(clean_text(t.get_text())) if t else ''
        s = box.select_one('.news_summary')
        info = clean_text(s.get_text())[:180] if s else ''
        entries.append([classify(title, 5), title, url, '好的牙', date, info])
    missing = [e for e in entries if not e[4]]
    if missing:
        with ThreadPoolExecutor(4) as pool:
            for e, d in zip(missing, pool.map(gd_detail_date, [x[2] for x in missing])):
                e[4] = d
    for e in entries:
        yield item(*e)


RELEVANT = re.compile(
    r'zirconia|zirconium|氧化锆|义齿|全瓷|瓷块|烧结|disilicate|glass.?ceramic|'
    r'CAD.?CAM|denture|crown|dental ceramic|zolid|katana|e\.max|prettau|'
    r'3d print.*ceramic|陶瓷.*打印', re.I)
INDUSTRY = re.compile(
    r'口腔|牙科|义齿|种植|正畸|瓷块|氧化锆|全瓷|齿科|牙医|牙病|'
    r'dental|dentist|implant|orthodont|prosthodont|zirconia|ceramic', re.I)
# 板块专属检索的「标题必须命中」关键词，避免 Google News 的 OR 查询混入无关资讯
BIZ_RE = re.compile(
    r'融资|收购|并购|投资|战略合作|签约|IPO|上市申请|拟上市|港股|A股|科创板|创业板|北交所|挂牌上市|'
    r'财报|年报|季报|营收|净利|股权|中标|集团|扩张|建厂|'
    r'acquisition|acquir|merger|merge|funding|invest|partner|earnings|revenue|profit|appoint|'
    r'expansion|distribution|joint\s+venture|stake|raises?\b', re.I)
PROD_RE = re.compile(
    r'launch|introduc|unveil|new product|new series|new material|new dental|new zirconia|releas|debut|'
    r'瓷块|新品|推出|上市|亮相|新材料|新设备|新系统|新系列|解决方案|量产|首台|首发|上新|全新', re.I)
EXPO_NEWS_RE = re.compile(
    r'展会|展览|口腔展|牙科展|参展|博览会|展位|会议|年会|峰会|论坛|研讨会|大会|'
    r'congress|symposium|conference|exhibition|trade\s+show|IDS|CDS|AEEDC|DenTech|'
    r'report|white\s*paper|market\s+size|白皮书|蓝皮书|报告|榜单|市场规模|洞察', re.I)
PATENT_NEWS_RE = re.compile(r'专利|patent|知识产权', re.I)


def gnews(name, term, hl='en-US', gl='US', ceid='US:en', relevant=RELEVANT, cat=None, limit=40):
    """Google News RSS 关键词检索；relevant 决定标题过滤范围，cat 指定时强制归入该板块。"""
    root = ElementTree.fromstring(
        get('https://news.google.com/rss/search', q=term, hl=hl, gl=gl, ceid=ceid).content)
    for entry in root.findall('.//item')[:limit]:
        title = (entry.findtext('title') or '').strip()
        link = (entry.findtext('link') or '').strip()
        source = (entry.findtext('source') or name).strip()
        if not title or not link.startswith('https://') or not relevant.search(title):
            continue
        date = pub_date(entry.findtext('pubDate'))
        yield item(cat if cat is not None else classify(title, 4), title, link, source, date)


# ---------------------------------------------------------------- 任务表
# 每个资讯板块都配备专属实时来源，保证「有更新就出现在对应板块」：
#   材料产品 ← 厂商官网 / 新品发布检索；学术论文 ← Europe PMC 论文 + 预印本；
#   专利技术 ← Google Patents 最新公开（中/英）+ EPMC 历史专利 + 手工精选；
#   企业动态 ← 好的牙 / 融资并购检索；政策监管 ← 学会官网 / 政策检索；
#   展会数据 ← 展会会议 / 市场报告检索；行业资讯 ← 国际媒体 RSS / 主题聚合。
jobs = {
    'Europe PMC · 论文': lambda: epmc(),
    'Europe PMC · 预印本': lambda: epmc(preprints=True),
    'Google Patents · 氧化锆牙科': lambda: gpatents('zirconia dental'),
    'Google Patents · 牙科陶瓷': lambda: gpatents('dental ceramic'),
    'Google Patents · 中国专利': lambda: gpatents('氧化锆 牙科', country='CN'),
    'Dental Tribune · 氧化锆': lambda: news('zirconia'),
    'Dental Tribune · 玻璃陶瓷': lambda: news('lithium disilicate'),
    '爱迪特 · 产品目录': aidite,
    'Ivoclar · 产品页': ivoclar,
    'Europe PMC · 历史专利': lambda: epmc(True),
    '中国专利 · 手工收录': manual,
    # 英文媒体 / 产品 RSS
    'Dental Tribune · 新闻': lambda: rss('https://www.dental-tribune.com/news/feed/', 'Dental Tribune'),
    'Dental Products Report': lambda: rss('https://www.dentalproductsreport.com/rss', 'Dental Products Report'),
    'Dental News': lambda: rss('https://www.dentalnews.com/feed/', 'Dental News'),
    'Dentistry UK': lambda: rss('https://dentistry.co.uk/feed/', 'Dentistry UK'),
    'Dentistry UK · 氧化锆': lambda: rss('https://dentistry.co.uk/tag/zirconia/feed/', 'Dentistry UK'),
    'Dentistry Today': lambda: rss('https://www.dentistrytoday.com/feed/', 'Dentistry Today'),
    'Dental Asia · 亚洲牙科': lambda: rss('https://dentalasia.net/feed/', 'Dental Asia', with_info=True),
    'AO 骨整合学会': lambda: rss('https://osseo.org/feed/', 'Academy of Osseointegration', with_info=True),
    # 依据两份 PDF 新增的中文权威资讯源
    '好的牙 · 产业资讯': goodnews,
    '口腔文化网 · RSS': lambda: rss('http://www.zgkqwh.com/?feed=rss2', '口腔文化网', with_info=True),
    '中华口腔医学会 · RSS': lambda: rss('https://www.cndent.com/feed', '中华口腔医学会', with_info=True),
    '山东沪鸽 · 材料资讯': lambda: rss('https://www.hugedental.cn/feed', '山东沪鸽', with_info=True),
    # Google News 主题聚合（行业资讯）
    'Google News · 氧化锆义齿': lambda: gnews('Google News', 'zirconia dental crown OR dental zirconia OR zirconia denture'),
    'Google News · 全瓷与 CAD/CAM': lambda: gnews('Google News', 'dental CAD/CAM zirconia OR lithium disilicate OR glass ceramic crown'),
    'Google News · 中文义齿氧化锆': lambda: gnews('Google 新闻', '氧化锆 义齿 OR 全瓷冠 OR 氧化锆 瓷块', 'zh-CN', 'CN', 'CN:zh-Hans'),
    'Google News · 3D 打印陶瓷': lambda: gnews('Google News', '3D printed zirconia dental OR additive manufacturing dental ceramic'),
    'Google News · 种植与氧化锆': lambda: gnews('Google News', 'zirconia implant OR zirconia abutment dental'),
    'Google News · 中文口腔产业': lambda: gnews('Google 新闻', '口腔 医疗器械 获批 OR 牙科 融资 OR 口腔 集采 OR 义齿 加工', 'zh-CN', 'CN', 'CN:zh-Hans', INDUSTRY),
    # Google News 主题聚合（材料产品板块专属：新品 / 新材料 / 新设备）
    'Google News · 厂商新品': lambda: gnews('Google News', 'zirconia dental product launch OR new zirconia block OR multilayer zirconia',
                                        cat=1, relevant=PROD_RE),
    'Google News · 材料新品发布': lambda: gnews('Google News', 'dental zirconia block launch OR new dental ceramic material OR dental material launch OR new dental product',
                                          cat=1, relevant=PROD_RE),
    'Google News · 中文材料上新': lambda: gnews('Google 新闻', '氧化锆 瓷块 新品 OR 牙科 新材料 发布 OR 口腔 材料 上市 OR 全瓷 新品 OR 义齿 新品',
                                          'zh-CN', 'CN', 'CN:zh-Hans', cat=1, relevant=PROD_RE),
    # Google News 主题聚合（企业动态板块专属：融资 / 并购 / 合作 / 财报）
    'Google News · 国际企业动态': lambda: gnews('Google News', 'dental company acquisition OR dental partnership OR dental FDA clearance',
                                          cat=5, relevant=BIZ_RE),
    'Google News · 企业融资与并购': lambda: gnews('Google News', 'dental acquisition OR dental merger OR dental funding OR dental partnership OR dental earnings',
                                          cat=5, relevant=BIZ_RE),
    'Google News · 中文企业动态': lambda: gnews('Google 新闻', '口腔 融资 OR 口腔 并购 OR 牙科 收购 OR 义齿 上市 OR 口腔 财报 OR 口腔 战略合作 OR 口腔 企业',
                                          'zh-CN', 'CN', 'CN:zh-Hans', cat=5, relevant=BIZ_RE),
    # Google News 主题聚合（政策监管）
    'Google News · 政策与展会': lambda: gnews('Google News', 'dental regulation OR dental association guideline OR IDS Cologne OR dental market report', relevant=INDUSTRY),
    # Google News 主题聚合（展会数据板块专属：展会 / 会议 / 市场报告）
    'Google News · 展会与会议': lambda: gnews('Google News', 'dental exhibition OR dental trade show OR dental congress OR IDS Cologne OR AEEDC OR dental conference',
                                        cat=7, relevant=EXPO_NEWS_RE),
    'Google News · 中文口腔展会': lambda: gnews('Google 新闻', '口腔展 OR 牙科展 OR 口腔 学术年会 OR 口腔 博览会 OR 口腔 论坛',
                                          'zh-CN', 'CN', 'CN:zh-Hans', cat=7, relevant=EXPO_NEWS_RE),
    'Google News · 市场报告': lambda: gnews('Google News', 'dental market report OR dental industry report OR dental market size OR dental white paper',
                                       cat=7, relevant=EXPO_NEWS_RE),
    # Google News 主题聚合（专利技术板块专属）
    'Google News · 专利动态': lambda: gnews('Google News', 'dental zirconia patent OR dental ceramic patent OR lithium disilicate patent',
                                       cat=3, relevant=PATENT_NEWS_RE),
}

# 来源元数据：用于「数据来源」弹窗展示来源类别、地区与官网入口
SOURCE_META = {
    'Europe PMC · 论文': {'cat': 2, 'region': '国际', 'kind': '学术检索', 'url': 'https://europepmc.org/'},
    'Europe PMC · 预印本': {'cat': 2, 'region': '国际', 'kind': '学术检索', 'url': 'https://europepmc.org/'},
    'Europe PMC · 历史专利': {'cat': 3, 'region': '国际', 'kind': '专利检索', 'url': 'https://europepmc.org/'},
    'Google Patents · 氧化锆牙科': {'cat': 3, 'region': '国际', 'kind': '专利检索', 'url': 'https://patents.google.com/'},
    'Google Patents · 牙科陶瓷': {'cat': 3, 'region': '国际', 'kind': '专利检索', 'url': 'https://patents.google.com/'},
    'Google Patents · 中国专利': {'cat': 3, 'region': '中国', 'kind': '专利检索', 'url': 'https://patents.google.com/'},
    '中国专利 · 手工收录': {'cat': 3, 'region': '中国', 'kind': '手工精选', 'url': 'https://patents.google.com/'},
    '爱迪特 · 产品目录': {'cat': 1, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.aidite.com/zh/'},
    'Ivoclar · 产品页': {'cat': 1, 'region': '列支敦士登', 'kind': '厂商官网', 'url': 'https://www.ivoclar.com/'},
    'Dental Tribune · 氧化锆': {'cat': 4, 'region': '国际', 'kind': '行业媒体', 'url': 'https://www.dental-tribune.com/'},
    'Dental Tribune · 玻璃陶瓷': {'cat': 4, 'region': '国际', 'kind': '行业媒体', 'url': 'https://www.dental-tribune.com/'},
    'Dental Tribune · 新闻': {'cat': 4, 'region': '国际', 'kind': '行业媒体', 'url': 'https://www.dental-tribune.com/'},
    'Dental Products Report': {'cat': 4, 'region': '美国', 'kind': '行业媒体', 'url': 'https://www.dentalproductsreport.com/'},
    'Dental News': {'cat': 4, 'region': '国际', 'kind': '行业媒体', 'url': 'https://www.dentalnews.com/'},
    'Dentistry UK': {'cat': 4, 'region': '英国', 'kind': '行业媒体', 'url': 'https://dentistry.co.uk/'},
    'Dentistry UK · 氧化锆': {'cat': 4, 'region': '英国', 'kind': '行业媒体', 'url': 'https://dentistry.co.uk/'},
    'Dentistry Today': {'cat': 4, 'region': '美国', 'kind': '行业媒体', 'url': 'https://www.dentistrytoday.com/'},
    'Dental Asia · 亚洲牙科': {'cat': 4, 'region': '亚洲', 'kind': '行业媒体', 'url': 'https://dentalasia.net/'},
    'AO 骨整合学会': {'cat': 5, 'region': '美国', 'kind': '学术组织', 'url': 'https://osseo.org/'},
    '好的牙 · 产业资讯': {'cat': 5, 'region': '中国', 'kind': '深度新媒体', 'url': 'https://www.dentalgoodnews.cn/'},
    '口腔文化网 · RSS': {'cat': 4, 'region': '中国', 'kind': '综合门户', 'url': 'http://www.zgkqwh.com/'},
    '中华口腔医学会 · RSS': {'cat': 6, 'region': '中国', 'kind': '学术组织', 'url': 'https://www.cndent.com/'},
    '山东沪鸽 · 材料资讯': {'cat': 1, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.hugedental.cn/'},
    # 板块专属的 Google News 检索（显式标注分类，不依赖标题智能分类）
    'Google News · 专利动态': {'cat': 3, 'region': '国际', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
    'Google News · 厂商新品': {'cat': 1, 'region': '国际', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
    'Google News · 材料新品发布': {'cat': 1, 'region': '国际', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
    'Google News · 中文材料上新': {'cat': 1, 'region': '中国', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
    'Google News · 国际企业动态': {'cat': 5, 'region': '国际', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
    'Google News · 企业融资与并购': {'cat': 5, 'region': '国际', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
    'Google News · 中文企业动态': {'cat': 5, 'region': '中国', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
    'Google News · 展会与会议': {'cat': 7, 'region': '国际', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
    'Google News · 中文口腔展会': {'cat': 7, 'region': '中国', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
    'Google News · 市场报告': {'cat': 7, 'region': '国际', 'kind': '主题聚合', 'url': 'https://news.google.com/'},
}
for _n in list(jobs):
    if _n.startswith('Google News') and _n not in SOURCE_META:
        _zh = 'Google 新闻' in _n or '中文' in _n
        SOURCE_META[_n] = {'cat': 5 if ('企业' in _n or '厂商' in _n) else 6 if '政策' in _n else 4,
                           'region': '中国' if _zh else '国际', 'kind': '主题聚合',
                           'url': 'https://news.google.com/'}

# 每日检查一次的源（其余均每 5 分钟检查）
DAILY = {'爱迪特 · 产品目录', 'Ivoclar · 产品页', 'Europe PMC · 历史专利'}
NEVER = {'中国专利 · 手工收录'}  # 手工精选，不做实时采集


def run(name):
    try:
        rows = list(jobs[name]())
        assert rows, 'empty result'
        return rows, ''
    except Exception as e:
        return [], (type(e).__name__ + ': ' + str(e))[:150]


# ---------------------------------------------------------------- 持久化
cloud = bool(os.getenv('VERCEL'))
endpoint = os.getenv('UPSTASH_REDIS_REST_URL') or os.getenv('KV_REST_API_URL')
token = os.getenv('UPSTASH_REDIS_REST_TOKEN') or os.getenv('KV_REST_API_TOKEN')
shared = bool(endpoint and token)
key = 'ciyan:v4:' + os.getenv('VERCEL_ENV', 'local')
lock = threading.Lock()


def redis(*args):
    r = requests.post(endpoint, json=args, headers={'Authorization': 'Bearer ' + token}, timeout=8)
    r.raise_for_status()
    return r.json()['result']


_bundled = None


def snapshot():
    """读取随代码打包的基线快照（部署包内的 data/snapshot.json）。"""
    global _bundled
    if _bundled is None:
        try:
            d = json.loads(STORE.read_text('utf8'))
        except (OSError, ValueError):
            d = {'items': {}, 'sources': {}, 'time': ''}
        d.setdefault('meta', SOURCE_META)
        d.setdefault('cats', CATS)
        _bundled = d
    return _bundled


_state = None


def read():
    global _state
    if shared:
        try:
            s = redis('GET', key)
            if s:
                d = json.loads(zlib.decompress(base64.b64decode(s)))
                d.setdefault('meta', SOURCE_META)
                d.setdefault('cats', CATS)
                return d
        except Exception:
            pass
    # 无共享存储时，同一实例内保留本轮采集结果（Serverless 惰性刷新靠它生效）
    if _state is not None:
        return _state
    return snapshot()


def save(data):
    global _state
    data['meta'] = SOURCE_META
    data['cats'] = CATS
    data['sources'] = {k: v for k, v in data.get('sources', {}).items() if k in jobs}
    raw = json.dumps(data, ensure_ascii=False).encode()
    if shared:
        redis('SET', key, base64.b64encode(zlib.compress(raw)).decode())
    elif not cloud:
        tmp = STORE.with_suffix('.tmp')
        tmp.write_bytes(raw)
        tmp.replace(STORE)
    _state = data


def merge(old, names):
    global _known_dates
    t = now()
    data = {'items': old['items'].copy(), 'sources': old['sources'].copy(), 'time': t}
    # 仅把「真实发布日期」视为已知，收录日（dateEst）不参与，便于下轮继续补抓真实日期
    _known_dates = {u: v['date'] for u, v in old['items'].items()
                    if v.get('date') and not v.get('dateEst')}
    failed = []
    with ThreadPoolExecutor(12) as pool:
        for k, (rows, error) in zip(names, pool.map(run, names)):
            for row in rows:
                u = row['url']
                if not u.startswith(('http://', 'https://')):
                    continue
                prev = data['items'].get(u, {})
                fresh_date = norm_date(row.get('date', ''))
                date = fresh_date or prev.get('date') or ''
                est = 0 if fresh_date else (1 if (prev.get('dateEst') or not date) else 0)
                merged = dict(row, date=date, first=prev.get('first', t), checked=t, via=k)
                if est:
                    merged['dateEst'] = 1
                else:
                    merged.pop('dateEst', None)
                data['items'][u] = merged
            if error:
                failed.append(k)
            data['sources'][k] = dict(checked=t, count=len(rows), error=error,
                                      success=old['sources'].get(k, {}).get('success', '') if error else t)
    # 全站兜底：任何仍缺日期的条目（如厂商产品目录页本身不标发布日期），
    # 统一用「首次收录日期」补足并写入 dateEst 标记，前端显示为具体某一天（收录日）。
    for u, v in data['items'].items():
        nd = norm_date(v.get('date', ''))
        if nd:
            v['date'] = nd
        else:
            v['date'] = (v.get('first') or t)[:10]
            v['dateEst'] = 1
    added_urls = [u for u in data['items'] if u not in old['items']]
    by_cat = {}
    for u in added_urls:
        c = str(data['items'][u].get('cat') or 4)
        by_cat[c] = by_cat.get(c, 0) + 1
    data['result'] = dict(added=len(added_urls), byCat=by_cat, failed=failed,
                          total=len(names), time=t)
    return data


def update(force=False, max_age=285, base=None):
    """执行一次增量采集；max_age 秒内重复调用自动跳过（除非 force）。

    base 可由调用方传入更新鲜的基线快照（如 Vercel 从 snapshot 分支读取的最新数据），
    默认读取本地/实例内已有快照。
    """
    if not lock.acquire(False):
        return {'busy': True}
    lease = os.urandom(12).hex()
    owned = False
    try:
        if shared:
            owned = bool(redis('SET', key + ':lock', lease, 'NX', 'EX', 100))
            if not owned:
                return {'busy': True}
        old = base if base is not None else read()
        old.setdefault('items', {})
        old.setdefault('sources', {})
        if not force and old.get('time') and time.time() - ts(old['time']) < max_age:
            return {'recent': True, 'time': old['time']}
        today = now()[:10]
        names = [n for n in jobs
                 if n not in NEVER and (force or n not in DAILY or
                                        not old['sources'].get(n, {}).get('success', '').startswith(today))]
        data = merge(old, names)
        save(data)
        return data['result']
    finally:
        lock.release()
        if owned:
            try:
                redis('EVAL', "if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('del',KEYS[1]) end return 0",
                      1, key + ':lock', lease)
            except Exception:
                pass


def ensure_fresh(max_age=285):
    """读数据；超过 max_age 秒则顺带触发一次增量采集（惰性刷新）。"""
    data = read()
    if time.time() - ts(data.get('time')) > max_age:
        try:
            update(max_age=max_age)
        except Exception:
            pass
        data = read()
    return data
