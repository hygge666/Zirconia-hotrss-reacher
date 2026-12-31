# -*- coding: utf-8 -*-
"""瓷研社 · 数据采集核心

供 Vercel Python 入口（app.py，Flask 路由 /api/feed、/api/cron、/api/update）与本地脚本共同导入。
采集周期为每 30 分钟一轮（GitHub Actions 常驻循环触发）；结果写入 data/snapshot.json，
部署到 Vercel 后由 snapshot 分支与 /api/feed 跨实例共享。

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
from urllib.parse import quote, unquote, urljoin, urlparse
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
      '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36')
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


def get(_url, timeout=(4, 10), **params):
    for attempt in range(2):
        try:
            r = requests.get(_url, params=params, timeout=timeout, headers=HEADERS)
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
    r'市场规模|榜单|征稿|'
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
DENTAL_PAPER_RE = re.compile(
    r'zirconia|ceramic|lithium disilicate|glass ceramic|prosthodont|dental material|'
    r'crown|denture|implant|cad.?cam|3d print|resin composite|veneer', re.I)


def patent_url(code):
    """专利公开链接：中国专利直达国家知识产权局「专利公布公告」详情页
    （http://epub.cnipa.gov.cn/patent/公开号，官方、免登录、国内手机可直接打开）；
    其他国家和地区专利回退到 Espacenet 检索页。全站不出现任何 Google 系链接。"""
    code = re.sub(r'\s+', '', (code or '')).upper()
    if re.fullmatch(r'CN\d{6,}[A-Z]\d?', code):
        return 'http://epub.cnipa.gov.cn/patent/' + code
    return 'https://worldwide.espacenet.com/patent/search?q=pn%3D' + quote(code)


# 国内无法访问的 Google 系域名（新闻聚合 / 专利检索 / 学术 / 静态资源等）
_GOOGLE_HOST = re.compile(
    r'(^|\.)google\.(com|cn|com\.hk|com\.tw|com\.sg|co\.jp|co\.uk|de|fr|ca|com\.au|it|es|nl|ru|com\.br|co\.in|co\.kr)$'
    r'|(^|\.)(goo\.gl|googleusercontent\.com|gstatic\.com|googleapis\.com)$')


def blocked_url(url):
    """国内无法访问的 Google 系链接（丢弃或改写，保证站内「查看原文」均可打开）。"""
    host = (urlparse(url or '').netloc or '').lower().split(':')[0]
    return bool(host and _GOOGLE_HOST.search(host))


# 牙科陶瓷 / 氧化锆 / 义齿修复领域近期中国专利精选：公开号、公开日、名称、申请人
# 链接由 patent_url() 生成，直接指向国家知识产权局「专利公布公告」详情页（epub.cnipa.gov.cn）
PATENT_LIB = [
    ('CN123341626A', '2026-12-25', '一种牙科修复体邻面接触指示用可涂布着色剂及其涂布装置', '王立家'),
    ('CN123341623A', '2026-12-25', '一种具有渐变复合工作端的牙科粘结剂清理抛光用陶瓷车针', '上海惠而顺精密工具股份有限公司'),
    ('CN123329492A', '2026-12-22', '一种牙齿粉生产用氧化锆粉末制备方法', '山东盛太锆业资源有限公司'),
    ('CN123309024A', '2026-12-18', '一种用于氧化锆瓷块的复合成型方法及氧化锆瓷块', '深圳市翔通光电技术有限公司'),
    ('CN123257172A', '2026-12-11', '一种硼铝硅基纳米微晶齿科饰面瓷粉及其制备方法与应用', '爱迪特（秦皇岛）科技股份有限公司'),
    ('CN123249967A', '2026-12-11', '一种抑制晶粒异常长大的陶瓷牙烧结制备方法及应用', '肯朗(苏州)技术有限公司'),
    ('CN123244494A', '2026-12-08', '齿科修复体设计方法', '先临三维科技股份有限公司'),
    ('CN123233155A', '2026-12-08', '一种光固化纳米氧化锆陶瓷及其制备方法', '深圳玉汝成口腔材料有限公司'),
    ('CN123233154A', '2026-12-08', '一种牙科氧化锆复合粉体、烧结体及其制备方法', '山东国瓷功能材料股份有限公司'),
    ('CN123193204A', '2026-12-01', '一种高强高塑钛锆合金的短流程制备方法', '中科锐金(山东)钛业科技有限公司'),
    ('CN122963078B', '2026-12-01', '五轴牙科铣床双模式分层补偿校准方法及五轴牙科铣床', '数智德派科技(深圳)有限公司'),
    ('CN123151688A', '2026-11-24', '一种氧化锆组合物、预烧体、齿科修复体及制备方法', '湖南清皓普众科技有限公司'),
    ('CN123131150A', '2026-11-20', '氧化锆层叠体及其制备方法、牙科用产品', '辽宁爱尔创生物材料有限公司'),
    ('CN123127090A', '2026-11-20', '一种分层结构树脂盘及其制备方法应用', '爱迪特（秦皇岛）科技股份有限公司'),
    ('CN123127089A', '2026-11-20', '一种易注射、抗溃散、抗氧化的硅酸钙基牙科糊剂材料及其制备方法和应用', '常州大学'),
    ('CN123114107A', '2026-11-17', '牙科炉温度控制方法、设备、介质及产品', '爱迪特（秦皇岛）科技股份有限公司'),
    ('CN123101407A', '2026-11-17', '一种具有抗染色性能的树脂预成冠及其制备方法', '重庆豪迟义齿制作有限公司'),
    ('CN123093056A', '2026-11-13', '料库的空间自动分配与管理方法、装置、设备及存储介质', '深圳市翔通光电技术有限公司'),
    ('CN123059195A', '2026-11-10', '着色剂和透明度调节剂一体化的牙科用种植体比色液组合物', '谛美克思(重庆)口腔技术有限公司'),
    ('CN123043371A', '2026-11-06', '一种钛钼锆预合金粉末及其制备方法、齿科修复体及其制备方法', '南京铖联激光科技有限公司'),
    ('CN123026378A', '2026-11-03', '一种用于齿科修复的纳米增韧复合玻璃粉及其制备方法', '江苏秋正新材料科技有限公司'),
    ('CN117731432B', '2026-10-27', '一种实现烧结一致性的高性能梯度义齿的制备方法', '哈尔滨工业大学（深圳）'),
    ('CN122878128A', '2026-10-09', '一种基于碳界面修饰转化法制备氧化锆纳米线强韧氧化锆生物陶瓷材料的方法与应用', '西安医学院'),
    ('CN122828174A', '2026-09-29', '一种氮化硅义齿基托及其制备方法与牙科修复材料', '中材高新氮化物陶瓷有限公司'),
    ('CN121758168B', '2026-06-23', '氧化锆复合粉体及其制备方法、氧化锆陶瓷和牙科修复体', '北京大学口腔医学院'),
    ('CN121270238A', '2026-01-06', '一种无胶型多层渐变氧化锆瓷块的制备工艺', '湖南泽尔顿新材料有限公司'),
]


def patent_library():
    """专利文献库 · 牙科陶瓷专利：精选近期中国专利，链接直达国知局公布公告详情页。"""
    for code, date, title, applicant in PATENT_LIB:
        yield item(3, title, patent_url(code), applicant or '中国专利 · 精选',
                   date, '公开号 %s；申请人：%s' % (code, applicant or '—'), code=code)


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


def _rss_text(entry, names):
    """按本地标签名取子元素文本（兼容 RSS 2.0 / Atom / RSS 1.0 RDF 的命名空间）。"""
    for child in entry:
        tag = child.tag.split('}')[-1].lower()
        if tag in names:
            txt = (child.text or '').strip()
            if txt:
                return txt
    return ''


def rss(url, name, cat=None, with_info=False, limit=15, only=None):
    """通用 RSS/Atom/RDF 解析；cat 为 None 时按标题智能分类，only 可限定标题关键词。"""
    root = ElementTree.fromstring(get(url).content)
    entries = [e for e in root.iter() if e.tag.split('}')[-1].lower() in ('item', 'entry')]
    for entry in entries[:limit]:
        title = clean_text(_rss_text(entry, ('title',)))
        link = ''
        for ch in entry:
            if ch.tag.split('}')[-1].lower() != 'link':
                continue
            txt, href, rel = (ch.text or '').strip(), (ch.get('href') or '').strip(), ch.get('rel')
            if txt.startswith(('http://', 'https://')):
                link = link or txt
            elif href and rel in (None, 'alternate'):
                link = link or href
        if not title or not link.startswith(('http://', 'https://')) or blocked_url(link):
            continue
        if only is not None and not only.search(title):
            continue
        date = (pub_date(_rss_text(entry, ('pubdate', 'published', 'date', 'updated'))) or
                norm_date(_rss_text(entry, ('source',))))
        desc = _rss_text(entry, ('description', 'summary', 'content', 'encoded'))
        info = clean_text(desc)[:180] if with_info else ''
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
    soup = BeautifulSoup(get('https://www.dentalgoodnews.cn/', timeout=(6, 30)).content, 'html.parser')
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
# 官方新闻媒体口腔资讯：覆盖面比 INDUSTRY 略宽（含牙齿/牙周/牙膏/口腔护理等大众健康报道）
ORAL_NEWS_RE = re.compile(
    r'口腔|牙科|牙医|牙齿|牙周|牙龈|牙髓|牙体|牙隐裂|龋齿|缺牙|种牙|种植牙|义齿|正畸|矫治|'
    r'瓷块|氧化锆|全瓷|齿科|牙膏|牙刷|漱口水|假牙|根管|智齿|洗牙|'
    r'dental|tooth|teeth|oral\s*(?:health|care|hygiene)|dentist|orthodont|zirconia|aligner', re.I)
# 上市公司 / 产业财经：财报、融资、并购、监管问询等
BIZ_FIN_RE = re.compile(
    r'口腔|牙科|义齿|种植牙|正畸|齿科|瓷块|氧化锆|牙膏|登康|时代天使|爱迪特|美亚光电|正海生物', re.I)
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


# ---------------------------------------------------------------- 中文资讯 / 产业源
# 用 360 资讯检索替代 Google News：链接直达国内媒体原文，国内网络可直接打开。
# 360 对短时间高频请求会弹验证码，所以全局串行 + 间隔 1.2 秒，并做重试。
_CJK_SPACE = re.compile(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff，。、：；！？（）《》“”‘’])|(?<=[，。、：；！？（）《》“”‘’])\s+(?=[\u4e00-\u9fff])')
SO_SPAM_TITLE = re.compile(
    r'怎么选|哪家|排行榜|排名|价格表|多少钱|攻略|推荐|品牌故事|参考[:：]?|口碑|地址|电话|预约|'
    r'优惠|福利|套餐|费用|融资净偿还|融资买入|融资余额|获融资|中标公告|采购合同|招标|'
    r'医院怎么样|门诊部|口腔医院哪|看牙|种植牙多少钱|矫正多少钱|'
    r'的专利技术是什么|专利技术是什么类型|丰胸|隆鼻|整形|美白牙|种植牙价格|牙套价格|'
    r'股价|涨停|跌停|基金|持股|主力资金|龙虎榜|收盘|涨幅|跌幅|融资净买入|访企拓岗|校园招聘')
SO_SPAM_HOST = ('henan.china.com', 'hea.china.com', '3g.china.com', 'act.china.com',
                'bendibao.com', '360kuai.com')
# 政府网站上的行政审批 / 备案类公示（噪声）
GOV_SPAM_TITLE = re.compile(
    r'执业登记|拟执业|医疗广告|广告审查|备案的公示|备案公示|受理.{0,16}(?:申请|登记|许可)|'
    r'注销|停业|校验|听证|环境影响|环评|行政处罚|设置审批|拟设置|撤销|变更登记|许可证|生态环境局|卫生健康局关于')
# 政府网站只保留有政策含量的条目（方案 / 规划 / 通知 / 医保 / 集采 / 标准等）
GOV_POLICY_TITLE = re.compile(
    r'方案|规划|通知|意见|办法|政策|解读|医保|集采|价格|支付|标准|规范|行动|改革|试点|条例|规定|征求意见|指南|目录')
_so_lock = threading.Lock()
_SO_BLOCKED = {'until': 0.0}


def so360(term, cat, relevant, must=None, limit=10):
    """360 资讯搜索（按时间排序）：返回带日期、来源与直达原文链接的资讯条目。
    cat 传 None 时按标题自动归类（官方媒体源用）。
    遇到验证码时本轮熔断 10 分钟，后续查询直接失败（避免整轮采集被拖到数分钟）。"""
    if time.time() < _SO_BLOCKED['until']:
        raise RuntimeError('360 news temporarily blocked')
    for attempt in range(3):
        with _so_lock:
            time.sleep(1.35)
            r = get('https://news.so.com/ns', q=term, rank='pdate', src='sort_time')
        soup = BeautifulSoup(r.content, 'html.parser')
        if '访问异常' in (soup.title.get_text() if soup.title else ''):
            if attempt >= 2:
                _SO_BLOCKED['until'] = time.time() + 600
                raise RuntimeError('360 news captcha/blocked')
            time.sleep(7 * (attempt + 1))
            continue
        rows = []
        for li in soup.select('li.res-list')[:limit * 3]:
            h3, a = li.select_one('h3'), li.find('a', href=True)
            if not h3 or not a:
                continue
            url = (a.get('href') or '').strip()
            title = _CJK_SPACE.sub('', clean_text(h3.get_text(' ', strip=True)))
            if len(title) < 8 or not url.startswith(('http://', 'https://')):
                continue
            host = urlparse(url).netloc.lower()
            if blocked_url(url) or any(h in host for h in SO_SPAM_HOST):
                continue
            # 地方政府网站大量「执业登记 / 医疗广告审查 / 备案」公示属行政噪声，非行业资讯
            if host.endswith('gov.cn') and (GOV_SPAM_TITLE.search(title) or not GOV_POLICY_TITLE.search(title)):
                continue
            if SO_SPAM_TITLE.search(title):
                continue
            if relevant is not None and not relevant.search(title):
                continue
            if must and not all(x.search(title) for x in must):
                continue
            src, tm = li.select_one('.sitename'), li.select_one('.time')
            sname = clean_text(src.get_text(' ', strip=True)) if src else '360资讯'
            date = norm_date(tm.get_text(strip=True)) if tm else ''
            rows.append(item(classify(title, 4) if cat is None else cat,
                             title, url, sname, date))
            if len(rows) >= limit:
                break
        return rows
    raise RuntimeError('360 news captcha/blocked')


MATERIAL_QUERY_RE = re.compile(
    r'瓷块|氧化锆|全瓷|玻璃陶瓷|二硅酸锂|齿科材料|牙科材料|口腔材料|新材料|新品|'
    r'推出|上市|发布|量产|launch|introduc', re.I)


# ---------------------------------------------------------------- 官方新闻媒体
# 官方媒体口腔资讯：链接直达人民网 / 新华网 / 光明网 / 健康报等原站，国内可直接访问。
# 频道首页逐条过滤 + 部分媒体提供官方 RSS；另用 360 站内检索（site:域名）补齐专题报道。
OFFICIAL_MEDIA = {
    '光明网卫生': {
        'url': 'https://health.gmw.cn/',
        'href': re.compile(r'/content_\d+\.htm'),
        'date': re.compile(r'/(20\d{2})-(\d{1,2})/(\d{1,2})/'),
    },
    '人民网健康': {
        'url': 'http://health.people.com.cn/',
        'href': re.compile(r'/n1/(20\d{2})/(\d{2})(\d{2})/c\d+-\d+\.html'),
        'date': re.compile(r'/n1/(20\d{2})/(\d{2})(\d{2})/'),
    },
    '新华网健康': {
        'url': 'https://www.news.cn/health/',
        'href': re.compile(r'/health/(20\d{2})(\d{2})(\d{2})/[0-9a-f]+/c\.html'),
        'date': re.compile(r'/health/(20\d{2})(\d{2})(\d{2})/'),
    },
    '健康报': {
        'url': 'https://www.jkb.com.cn/',
        'href': re.compile(r'/(20\d{2})/(\d{2})(\d{2})/\d+\.html'),
        'date': re.compile(r'/(20\d{2})/(\d{2})(\d{2})/\d+\.html'),
    },
    '消费日报': {
        'url': 'https://www.xfrb.com.cn/',
        'href': re.compile(r'/content/(20\d{2})(\d{2})/(\d{2})/c\d+\.html'),
        'date': re.compile(r'/content/(20\d{2})(\d{2})/(\d{2})/'),
    },
}


def official_list(name, limit=12):
    """官方媒体健康/卫生频道首页：抓取口腔相关报道，日期取自原文 URL。"""
    cfg = OFFICIAL_MEDIA[name]
    soup = BeautifulSoup(get(cfg['url']).content, 'html.parser')
    out, seen = [], set()
    for a in soup.find_all('a', href=True):
        href = urljoin(cfg['url'], (a['href'] or '').strip())
        if href in seen or not cfg['href'].search(href):
            continue
        m = cfg['date'].search(href)
        if not m:
            continue
        title = clean_text(a.get_text(' ', strip=True))
        if len(title) < 6 or not ORAL_NEWS_RE.search(title) or SO_SPAM_TITLE.search(title):
            continue
        seen.add(href)
        date = '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))
        out.append(item(classify(title, 4), title, href, name, date))
    return out[:limit]


def official_rss(url, name, limit=120):
    """官方媒体 RSS 中筛出口腔相关报道。"""
    return list(rss(url, name, cat=None, with_info=True, limit=limit, only=ORAL_NEWS_RE))


def official_media(term, default=4, limit=8):
    """360 站内检索权威媒体域名（site:news.cn 等），自动归类并保留原文直链。"""
    return so360(term, None, ORAL_NEWS_RE, limit=limit)


# 官方媒体域名逐个检索（site:域名 口腔）：每家媒体单独取 10 条，比多家合并更均衡；
# 结果按域名缓存，同一次采集中每个域名只请求 1 次，避免触发 360 验证码。
OFFICIAL_DOMAINS = ('news.cn', 'cnr.cn', 'gmw.cn', 'ce.cn', 'cn-healthcare.com',
                    'yicai.com', 'nbd.com.cn', 'jiemian.com', 'stcn.com',
                    'cqn.com.cn', 'chinanews.com.cn', 'china.com.cn', 'gov.cn',
                    'chinadaily.com.cn', '36kr.com', 'dxy.cn', 'xinhuanet.com')
_official_group_cache = {}
_official_group_lock = threading.Lock()


def official_group(term, limit=15):
    key = (term, limit)
    with _official_group_lock:
        if key in _official_group_cache:
            hit = _official_group_cache[key]
            if isinstance(hit, Exception):
                raise hit
            return hit
        try:
            rows = so360(term, None, ORAL_NEWS_RE, limit=limit)
        except Exception as e:
            _official_group_cache[key] = e
            raise
        _official_group_cache[key] = rows
        return rows


def official_media_from(domain, term=None, limit=12):
    """按媒体域名检索并拆分条目，item.source 仍显示各媒体真实名称。"""
    term = term or ('site:%s 口腔' % domain)
    host = domain.lower()
    return [r for r in official_group(term, limit)
            if host in urlparse(r['url']).netloc.lower()]


def people_search():
    """人民网站内搜索 API：官方媒体口腔/牙科报道，含频道、发布时间与直达链接。"""
    out, seen = [], set()
    for kw in ('口腔', '牙科', '种植牙', '正畸', '氧化锆', '义齿', '口腔医学'):
        body = {'key': kw, 'page': 1, 'limit': 10, 'hasTitle': True, 'hasContent': False,
                'isFuzzy': False, 'type': 0, 'sortType': 0, 'startTime': 0, 'endTime': 0}
        data = {}
        for attempt in range(2):
            try:
                r = requests.post('http://search.people.cn/search-platform/front/search',
                                  json=body, timeout=(5, 15),
                                  headers=dict(HEADERS, **{
                                      'Content-Type': 'application/json',
                                      'Origin': 'http://search.people.cn',
                                      'Referer': 'http://search.people.cn/'}))
                data = (r.json() or {}).get('data') or {}
                break
            except Exception:
                time.sleep(1.2)
        for rec in data.get('records') or []:
            title = _CJK_SPACE.sub('', clean_text(rec.get('title') or ''))
            url = (rec.get('url') or '').strip()
            if len(title) < 6 or url in seen or not url.startswith(('http://', 'https://')):
                continue
            if not ORAL_NEWS_RE.search(title):
                continue
            ts = rec.get('displayTime') or rec.get('inputTime') or ''
            date = norm_date(int(ts) // 1000) if str(ts).isdigit() else ''
            src = clean_text(rec.get('originName') or '') or '人民网'
            info = clean_text(rec.get('contentOriginal') or rec.get('content') or '')[:140]
            seen.add(url)
            out.append(item(classify(title, 4), title, url, src, date, info))
    return out


def cctv_search():
    """央视网搜索（web）：官方媒体报道，日期取自原文 URL（/YYYY/MM/DD/）。"""
    out, seen = [], set()
    for kw in ('口腔', '牙科', '种植牙', '正畸', '氧化锆', '义齿'):
        soup = BeautifulSoup(get('https://search.cctv.com/search.php',
                                 qtext=kw, type='web').content, 'html.parser')
        for a in soup.find_all('a', href=True):
            href = a.get('href') or ''
            if 'targetpage=' not in href:
                continue
            real = unquote(href.split('targetpage=', 1)[1].split('&', 1)[0])
            m = re.search(r'/(20\d{2})/(\d{1,2})/(\d{1,2})/', real)
            title = _CJK_SPACE.sub('', clean_text(a.get_text(' ', strip=True)))
            if not m or real in seen or len(title) < 6 or not ORAL_NEWS_RE.search(title):
                continue
            seen.add(real)
            date = '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))
            out.append(item(classify(title, 4), title, real, '央视网', date))
    return out


def yucera_news():
    """玉汝成官网新闻（氧化锆瓷块厂商，链接到官方公众号原文，国内可直接访问）。"""
    soup = BeautifulSoup(get('https://www.yucera.com/cn/news/').content, 'html.parser')
    n = 0
    for a in soup.find_all('a', href=True):
        if 'mp.weixin.qq.com' not in a['href']:
            continue
        text = clean_text(a.get_text(' ', strip=True))
        m = re.search(r'(20\d{2}-\d{1,2}-\d{1,2})\s*$', text)
        if not m:
            continue
        title = clean_text(text[:m.start()])
        if len(title) < 8:
            continue
        yield item(classify(title, 5), title, a['href'], '玉汝成', norm_date(m.group(1)))
        n += 1
        if n >= 12:
            break


def sinocera_news():
    """国瓷材料（氧化锆粉体上游）公司新闻。"""
    soup = BeautifulSoup(get('https://www.sinocera.cn/news/1/').content, 'html.parser')
    for a in soup.find_all('a', href=True):
        if not re.match(r'^/news/\d+\.html$', a['href']):
            continue
        text = clean_text(a.get_text(' ', strip=True))
        m = re.search(r'发布时间\s*[:：]\s*(20\d{2})\s*-\s*(\d{1,2})\s*-\s*(\d{1,2})', text)
        if not m:
            continue
        title = clean_text(re.sub(r'发布时间.*$', '', text))
        if len(title) < 6:
            continue
        date = '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))
        yield item(classify(title, 1), title, urljoin('https://www.sinocera.cn', a['href']),
                   '国瓷材料', date)


def angelalign_news():
    """时代天使（隐形矫治龙头）企业新闻。"""
    soup = BeautifulSoup(get('https://www.angelalign.com/news.html').content, 'html.parser')
    n = 0
    for a in soup.find_all('a', href=True):
        if not re.match(r'^/news/\d+\.html$', a['href']):
            continue
        text = clean_text(a.get_text(' ', strip=True))
        m = re.search(r'(20\d{2})/(\d{1,2})/(\d{1,2})\s*$', text)
        if not m:
            continue
        title = clean_text(text[:m.start()])
        if len(title) < 8:
            continue
        date = '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))
        yield item(classify(title, 5), title, urljoin('https://www.angelalign.com', a['href']),
                   '时代天使', date)
        n += 1
        if n >= 12:
            break


def dsc_news():
    """华南国际口腔展官网新闻（展会动态 / 预登记 / 展后报告）。"""
    soup = BeautifulSoup(get('https://www.dentalsouthchina.com/').content, 'html.parser')
    seen = set()
    for a in soup.find_all('a', href=True):
        href = a['href']
        if 'article_id=' not in href or href in seen:
            continue
        seen.add(href)
        title = clean_text(a.get_text(' ', strip=True))
        if len(title) < 8:
            continue
        date = ''
        try:
            page = BeautifulSoup(get(href).content, 'html.parser').get_text(' ', strip=True)
            m = re.search(r'(20\d{2})-(\d{1,2})-(\d{1,2})', page)
            if m:
                date = norm_date(m.group(0))
        except Exception:
            pass
        yield item(7, title, href, '华南国际口腔展', date)
        if len(seen) >= 10:
            break


# ---------------------------------------------------------------- 厂商官网 / 公众号
DATE_CN_DOT = re.compile(r'(20\d{2})\s*[.·/-]\s*(\d{1,2})\s*[.·/-]\s*(\d{1,2})\s*$')


def besmile_news():
    """贝施美（成都）官网新闻与新品推荐：条目直达企业官方微信公众号原文。"""
    out, seen = [], set()
    for page in ('https://www.cdbesmile.com/news.html', 'https://www.cdbesmile.com/news/7.html'):
        try:
            soup = BeautifulSoup(get(page).content, 'html.parser')
        except Exception:
            continue
        is_new = page.endswith('/7.html')
        for a in soup.find_all('a', href=True):
            href = (a.get('href') or '').strip()
            if 'mp.weixin.qq.com/s' not in href or href in seen:
                continue
            text = clean_text(a.get_text(' ', strip=True))
            m = DATE_CN_DOT.search(text)
            if not m:
                continue
            title = clean_text(text[:m.start()])
            if len(title) < 6:
                continue
            seen.add(href)
            date = '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))
            out.append(item(1 if is_new else classify(title, 5), title, href, '贝施美', date,
                            '官方公众号原文'))
    return out


def decor_news():
    """江西德锆美瓷官网技术新闻（氧化锆瓷块、烧结工艺与比色）。"""
    soup = BeautifulSoup(get('https://www.dcmzir.com/news/').content, 'html.parser')
    out, seen = [], set()
    for a in soup.find_all('a', href=True):
        href = urljoin('https://www.dcmzir.com/news/', a['href']).split('#')[0]
        if '/news/' not in href or href.rstrip('/') == 'https://www.dcmzir.com/news' or href in seen:
            continue
        title = clean_text(a.get_text(' ', strip=True))
        if len(title) < 8 or title.startswith('阅读更多'):
            continue
        box = a.find_parent(['article', 'li', 'div']) or a
        m = re.search(r'(20\d{2})-(\d{1,2})-(\d{1,2})', box.get_text(' ', strip=True))
        if not m:
            continue
        seen.add(href)
        out.append(item(classify(title, 1), title, href, '江西德锆美瓷',
                        '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))))
    return out[:12]


def _detail_date(url, pattern):
    try:
        html = get(url).text
        m = re.search(pattern, html)
        if m:
            return '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))
    except Exception:
        pass
    return ''


def heygears_news():
    """黑格科技（齿科 3D 打印）公司动态：列表无日期，进入详情页读取 datePublished。"""
    soup = BeautifulSoup(get('https://www.heygears.com/cn').content, 'html.parser')
    cards, seen = [], set()
    for a in soup.find_all('a', href=True):
        href = a['href']
        if not re.match(r'^/cn/news/\d+$', href) or href in seen:
            continue
        h = a.find(['h1', 'h2', 'h3', 'h4'])
        title = clean_text((h or a).get_text(' ', strip=True))
        if len(title) < 6 or re.search(r'招聘|校园|众筹|消费级|HeyVerse', title, re.I):
            continue
        seen.add(href)
        cards.append((title, urljoin('https://www.heygears.com', href)))
    cards = cards[:8]
    with ThreadPoolExecutor(4) as pool:
        dates = list(pool.map(lambda c: _detail_date(
            c[1], r'datePublished"?\s*[:=]\s*"?(20\d{2})-(\d{2})-(\d{2})'), cards))
    return [item(classify(t, 1), t, u, '黑格科技', d) for (t, u), d in zip(cards, dates)]


def upcera_news():
    """爱尔创官网媒体中心（公司活动 / 材料方案）：详情页标注发布日期。"""
    base = 'https://www.upcera-dental.com'
    soup = BeautifulSoup(get(base + '/zh-CN/company/articles').content, 'html.parser')
    cards, seen = [], set()
    for a in soup.find_all('a', href=True):
        href = a['href']
        if not re.match(r'^/zh-CN/company/articles/\d+$', href) or href in seen:
            continue
        title, par = '', a
        for _ in range(5):
            par = par.parent
            if par is None:
                break
            h = par.find(['h1', 'h2', 'h3', 'h4'])
            if h:
                title = clean_text(h.get_text(' ', strip=True))
                break
        if len(title) < 6 or title in ('媒体中心', '公司活动', '公共信息'):
            continue
        seen.add(href)
        cards.append((title, base + href))
    cards = cards[:8]
    # 详情页日期为站点统一的占位日期（非真实发布日），按「首次收录日」展示更诚实
    return [item(classify(t, 5), t, u, '爱尔创', '') for t, u in cards]


def wp_posts(api, name, per_page=20, only=None, default=4, cat=None):
    """WordPress REST API 文章列表（沪鸽等上游厂商官网 / 上海口腔展、西部口腔展等展会官网），
    比 RSS 获取更全且日期精确到日；cat 为 None 时按标题智能归类。"""
    data = get(api, per_page=per_page, _fields='date,link,title').json()
    items = data if isinstance(data, list) else []
    for p in items:
        title = clean_text((p.get('title') or {}).get('rendered') or '')
        link = (p.get('link') or '').strip()
        if len(title) < 6 or not link.startswith(('http://', 'https://')) or blocked_url(link):
            continue
        if only is not None and not only.search(title):
            continue
        date = norm_date((p.get('date') or '')[:10])
        mat = re.search(r'材料|瓷块|粘接|水门汀|树脂牙|氧化锆|全瓷|贴面|义齿|树脂|修复', title)
        yield item(cat if cat is not None else classify(title, 1 if mat else default),
                   title, link, name, date)


def wp_json(api, name, cat, limit=20, default=7):
    """WordPress 展会官网文章（上海口腔展 / 西部口腔展 / AEEDC）：cat 传 None 时按标题归类，否则强制板块。"""
    data = get(api, per_page=limit, _fields='date,link,title').json()
    for p in (data if isinstance(data, list) else [])[:limit]:
        title = clean_text((p.get('title') or {}).get('rendered') or '')
        link = (p.get('link') or '').strip()
        date = norm_date((p.get('date') or '')[:10])
        if len(title) < 8 or not date or not link.startswith(('http://', 'https://')) or blocked_url(link):
            continue
        yield item(classify(title, default) if cat is None else cat, title, link, name, date)


def szdental_news():
    """深圳亚太口腔医学高新技术博览会（SDHE 深圳国际口腔展）官网「展会资讯」列表。"""
    base = 'http://www.szdental.com.cn/'
    soup = BeautifulSoup(get(base).content, 'html.parser')
    out, seen = [], set()
    for li in soup.select('ul.index_news li'):
        a, span = li.find('a', href=True), li.find('span')
        if not a or not span:
            continue
        url = urljoin(base, (a.get('href') or '').strip())
        title = _CJK_SPACE.sub('', clean_text(a.get_text(' ', strip=True)))
        date = norm_date(clean_text(span.get_text(' ', strip=True)))
        if len(title) < 8 or not date or url in seen:
            continue
        seen.add(url)
        out.append(item(7, title, url, '深圳亚太口腔展', date))
    return out[:15]


def chamlion_news():
    """南京铖联科技（齿科金属 3D 打印 / 可摘义齿数字化）：首页新闻，含日期与摘要。"""
    soup = BeautifulSoup(get('https://www.chamlion.com/cn/home/').content, 'html.parser')
    out, seen = [], set()
    for a in soup.select('a[href*="/cn/news/"]'):
        href = urljoin('https://www.chamlion.com', a.get('href') or '')
        h4, d = a.select_one('h4'), a.select_one('.date')
        if not h4 or not d or href in seen:
            continue
        date = norm_date(d.get_text(' ', strip=True))
        title = clean_text(h4.get_text(' ', strip=True))
        if not date or len(title) < 6:
            continue
        seen.add(href)
        h5 = a.select_one('h5')
        info = clean_text(h5.get_text(' ', strip=True))[:140] if h5 else ''
        out.append(item(classify(title, 5), title, href, '铖联科技', date, info))
    return out[:12]


def ktj_news():
    """康泰健（齿科材料 / 活动义齿）：首页新闻列表日期 + 详情页完整标题。"""
    base = 'http://www.ktjdental.com'
    soup = BeautifulSoup(get(base + '/index.aspx').content, 'html.parser')
    cards, seen = [], set()
    for a in soup.find_all('a', href=True):
        href = a['href']
        if 'info_id=' not in href or href in seen:
            continue
        m = re.search(r'(20\d{2}-\d{1,2}-\d{1,2})\s*$', clean_text(a.get_text(' ', strip=True)))
        if not m:
            continue
        seen.add(href)
        cards.append((urljoin(base, href), norm_date(m.group(1))))
    cards = cards[:8]

    def title_of(card):
        try:
            t = BeautifulSoup(get(card[0]).content, 'html.parser').title
            return clean_text(t.get_text()) if t else ''
        except Exception:
            return ''

    with ThreadPoolExecutor(4) as pool:
        titles = list(pool.map(title_of, cards))
    return [item(classify(t, 5), t, u, '康泰健', d)
            for (u, d), t in zip(cards, titles) if len(t) >= 8]


DENTAL_BIZ_RE = re.compile(
    r'口腔|牙科|牙|齿科|印模|义齿|正畸|种植|扫描仪|三维扫描|3D\s*打印|增材|Aoralscan|EinScan|dental|intraoral', re.I)


def shining3d_news():
    """先临三维（口腔数字印模仪 / 齿科 3D 扫描）：官网资讯列表带日期，保留齿科与扫描相关。"""
    base = 'https://www.shining3d.cn/news/'
    soup = BeautifulSoup(get(base).content, 'html.parser')
    out, seen = [], set()
    for a in soup.find_all('a', href=True):
        href = urljoin(base, a['href'])
        if not re.search(r'/news/article_\d+', href) or href in seen:
            continue
        tm, tt = a.select_one('p.time'), a.select_one('p.tit')
        if not tm or not tt:
            continue
        date = norm_date(tm.get_text(' ', strip=True))
        title = _CJK_SPACE.sub('', clean_text(tt.get_text(' ', strip=True)))
        if not date or len(title) < 8 or not DENTAL_BIZ_RE.search(title):
            continue
        seen.add(href)
        desc = a.select_one('p.desc')
        info = clean_text(desc.get_text(' ', strip=True))[:140] if desc else ''
        out.append(item(classify(title, 5), title, href, '先临三维', date, info))
    return out[:12]


def uniontech_news():
    """联泰科技（齿科光固化 3D 打印）：官网新闻列表 + 详情页 JSON-LD 发布日期。"""
    base = 'https://www.uniontech3d.cn/list-news.html'
    soup = BeautifulSoup(get(base).content, 'html.parser')
    cards, seen = [], set()
    for a in soup.find_all('a', href=True):
        href = urljoin(base, a['href'])
        if not re.search(r'/show-\d+\.html', href) or href in seen:
            continue
        title = _CJK_SPACE.sub('', clean_text(a.get_text(' ', strip=True)))
        if len(title) < 8 or not DENTAL_BIZ_RE.search(title):
            continue
        seen.add(href)
        cards.append((href, title))
    cards = cards[:8]

    def date_of(card):
        try:
            txt = get(card[0]).text
            m = re.search(r'"datePublished"\s*:\s*"(20\d{2}-\d{2}-\d{2})', txt)
            return norm_date(m.group(1)) if m else ''
        except Exception:
            return ''

    with ThreadPoolExecutor(4) as pool:
        dates = list(pool.map(date_of, cards))
    return [item(classify(t, 5), t, u, '联泰科技', d)
            for (u, t), d in zip(cards, dates) if d]


# ---------------------------------------------------------------- 任务表
# 每个资讯板块都配备专属实时来源，保证「有更新就出现在对应板块」：
#   材料产品 ← 上游厂商官网 / 新材料检索；学术论文 ← Europe PMC 论文 + 预印本 + 期刊 RSS；
#   专利技术 ← 360 口腔/义齿专利检索（链接统一 Espacenet）；企业动态 ← 好的牙 / 厂商官网 / 收购检索；
#   政策监管 ← 官方媒体 / 学会官网 / 政策检索；展会数据 ← 展会官网 / 会议检索；
#   行业资讯 ← 官方新闻媒体 / 国际媒体 RSS / 主题聚合。
jobs = {
    # 学术论文 / 预印本 / 国际期刊 RSS
    'Europe PMC · 论文': lambda: epmc(),
    'Europe PMC · 预印本': lambda: epmc(preprints=True),
    '专利文献库 · 牙科陶瓷专利': patent_library,
    'Frontiers · 牙科医学': lambda: rss('https://www.frontiersin.org/journals/dental-medicine/rss',
                                     'Frontiers in Dental Medicine', cat=2, with_info=True,
                                     limit=30, only=DENTAL_PAPER_RE),
    'Frontiers · 口腔健康': lambda: rss('https://www.frontiersin.org/journals/oral-health/rss',
                                     'Frontiers in Oral Health', cat=2, with_info=True, limit=12),
    'MDPI Dentistry Journal · RSS': lambda: rss('https://www.mdpi.com/rss/journal/dentistry',
                                                'Dentistry Journal (MDPI)', cat=2, with_info=True, limit=12),
    'BDJ · 英国牙科杂志 RSS': lambda: rss('https://www.nature.com/bdj.rss', 'British Dental Journal',
                                       cat=2, with_info=True, limit=10),
    'J Clin Periodontol · Wiley RSS': lambda: rss(
        'https://onlinelibrary.wiley.com/feed/1600051X/most-recent', 'Journal of Clinical Periodontology',
        cat=2, with_info=True, limit=12, only=DENTAL_PAPER_RE),
    'MDPI JFB · 牙科材料': lambda: rss(
        'https://www.mdpi.com/rss/journal/jfb', 'J Funct Biomater (MDPI)',
        cat=2, with_info=True, limit=40, only=DENTAL_PAPER_RE),
    # 展会与政策：官方展会 / 学会站点
    'FDI · 口腔新闻': lambda: rss('https://www.fdiworlddental.org/rss.xml', 'FDI World Dental Federation',
                                cat=6, with_info=True),
    '华南国际口腔展 · 新闻': dsc_news,
    '上海口腔展 DenTech · 展会资讯': lambda: wp_json(
        'https://www.dentech.com.cn/wp-json/wp/v2/posts', '上海口腔展 DenTech', None, limit=20, default=4),
    '西部口腔展 CWD · 展会资讯': lambda: wp_json(
        'https://www.wcise.com/wp-json/wp/v2/posts', '西部口腔展 CWD', 7, limit=20),
    '深圳亚太口腔展 SDHE · 展会资讯': szdental_news,
    'AEEDC Dubai · 展会新闻': lambda: wp_json(
        'https://aeedc.com/wp-json/wp/v2/posts', 'AEEDC Dubai', 7, limit=15),
    # 中文产业媒体 / 学会
    '好的牙 · 产业资讯': goodnews,
    '口腔文化网 · RSS': lambda: rss('http://www.zgkqwh.com/?feed=rss2', '口腔文化网', with_info=True),
    '中华口腔医学会 · RSS': lambda: rss('https://www.cndent.com/feed', '中华口腔医学会', with_info=True),
    '山东沪鸽 · 材料资讯': lambda: wp_posts('https://www.hugedental.cn/wp-json/wp/v2/posts',
                                           '山东沪鸽', per_page=20),
    # 产业厂商：材料上新 / 企业动态 / 官方公众号文章
    '玉汝成 · 企业新闻': yucera_news,
    '贝施美 · 公众号与新品': besmile_news,
    '爱尔创 · 媒体中心': upcera_news,
    '黑格科技 · 公司动态': heygears_news,
    '德锆美瓷 · 技术新闻': decor_news,
    '国瓷材料 · 公司新闻': sinocera_news,
    '时代天使 · 企业新闻': angelalign_news,
    '爱迪特 · 产品目录': aidite,
    '铖联科技 · 齿科3D打印': chamlion_news,
    '康泰健 · 企业动态': ktj_news,
    '先临三维 · 企业资讯': shining3d_news,
    '联泰科技 · 新闻资讯': uniontech_news,
    # 国际行业媒体
    'Dental Tribune · 氧化锆': lambda: news('zirconia'),
    'Dental Tribune · 新闻': lambda: rss('https://www.dental-tribune.com/news/feed/', 'Dental Tribune'),
    'Dentistry UK · 新闻': lambda: rss('https://dentistry.co.uk/feed/', 'Dentistry UK'),
    # 360 资讯检索：替代 Google News，链接直达国内媒体原文，按时间倒序
    '360资讯 · 口腔医疗器械': lambda: so360('口腔 医疗器械', 4, INDUSTRY),
    '360资讯 · 口腔数字化': lambda: so360('口腔 数字化', 4, INDUSTRY),
    '360资讯 · 氧化锆瓷块': lambda: so360('氧化锆 瓷块', 1, MATERIAL_QUERY_RE),
    '360资讯 · 牙科新材料': lambda: so360('牙科 新材料', 1, MATERIAL_QUERY_RE),
    '360资讯 · 隐形正畸': lambda: so360('隐形正畸', 4, INDUSTRY),
    '360资讯 · 牙科收购': lambda: so360('牙科 收购', 5, BIZ_RE, must=(INDUSTRY,)),
    '360资讯 · 口腔政策': lambda: so360('口腔 政策', 6, INDUSTRY),
    '360资讯 · 口腔医保': lambda: so360('口腔 医保', 6, INDUSTRY),
    '360资讯 · 口腔注册': lambda: so360('口腔 医疗器械 注册', 6, INDUSTRY),
    '360资讯 · 口腔集采': lambda: so360('口腔 集采', 6, INDUSTRY),
    '360资讯 · 口腔展': lambda: so360('口腔展', 7, EXPO_NEWS_RE, limit=15),
    '360资讯 · 2027口腔展': lambda: so360('2027 口腔展', 7, EXPO_NEWS_RE, limit=15),
    '360资讯 · 口腔学术会议': lambda: so360('口腔 学术会议', 7, EXPO_NEWS_RE),
    '360资讯 · 口腔博览会': lambda: so360('口腔 博览会', 7, EXPO_NEWS_RE),
    '360资讯 · 口腔年会': lambda: so360('口腔 年会', 7, EXPO_NEWS_RE),
    '360资讯 · 口腔峰会': lambda: so360('口腔 峰会', 7, EXPO_NEWS_RE),
    '360资讯 · 口腔行业报告': lambda: so360('口腔 行业报告', 7, EXPO_NEWS_RE,
                                     must=(INDUSTRY,), limit=12),
    '360资讯 · 口腔白皮书': lambda: so360('口腔 白皮书', 7, EXPO_NEWS_RE,
                                     must=(INDUSTRY,), limit=12),
    '360资讯 · 口腔专利': lambda: so360('口腔 专利', 3, PATENT_NEWS_RE,
                                     must=(PATENT_NEWS_RE, DENTAL_RE), limit=20),
    '360资讯 · 义齿专利': lambda: so360('义齿 专利', 3, PATENT_NEWS_RE,
                                     must=(PATENT_NEWS_RE, DENTAL_RE), limit=15),
    '360资讯 · 牙科专利': lambda: so360('牙科 专利', 3, PATENT_NEWS_RE,
                                     must=(PATENT_NEWS_RE, DENTAL_RE), limit=20),
    '360资讯 · 正畸专利': lambda: so360('正畸 专利', 3, PATENT_NEWS_RE,
                                     must=(PATENT_NEWS_RE, DENTAL_RE), limit=15),
    '360资讯 · 口腔3D打印': lambda: so360('口腔 3D打印', 4, INDUSTRY),
    '360资讯 · 口腔出海': lambda: so360('口腔 医疗器械 出海', 4, INDUSTRY),
    '360资讯 · 口腔护理': lambda: so360('口腔护理 市场', 4, INDUSTRY),
    '360资讯 · 义齿加工': lambda: so360('义齿 加工', 4, INDUSTRY),
    # 官方新闻媒体：人民网/央视网走官方站内检索，其余权威媒体按域名逐个检索（链接直达原文）
    '官方媒体 · 人民网': people_search,
    '官方媒体 · 央视网': cctv_search,
    '官方媒体 · 新华网': lambda: official_media_from('news.cn') + official_media_from('xinhuanet.com'),
    '官方媒体 · 央广网': lambda: official_media_from('cnr.cn'),
    '官方媒体 · 光明网': lambda: official_media_from('gmw.cn'),
    '官方媒体 · 中国经济网': lambda: official_media_from('ce.cn'),
    '官方媒体 · 健康界': lambda: official_media_from('cn-healthcare.com'),
    '官方媒体 · 第一财经': lambda: official_media_from('yicai.com'),
    '官方媒体 · 每日经济新闻': lambda: official_media_from('nbd.com.cn'),
    '官方媒体 · 界面新闻': lambda: official_media_from('jiemian.com'),
    '官方媒体 · 证券时报': lambda: official_media_from('stcn.com'),
    '官方媒体 · 中国质量新闻网': lambda: official_media_from('cqn.com.cn'),
    '官方媒体 · 中国新闻网': lambda: official_media_from('chinanews.com.cn'),
    '官方媒体 · 中国网': lambda: official_media_from('china.com.cn'),
    '官方媒体 · 中国政府网': lambda: official_media_from('gov.cn'),
    '官方媒体 · 中国日报': lambda: official_media_from('chinadaily.com.cn'),
    '36氪 · 创投资讯': lambda: official_media_from('36kr.com'),
    '丁香园 · 口腔医学': lambda: official_media_from('dxy.cn'),
    '光明网卫生 · 口腔': lambda: official_list('光明网卫生'),
    '新华网健康 · 口腔': lambda: official_list('新华网健康'),
    '健康报 · 口腔': lambda: official_list('健康报'),
    '消费日报 · 口腔': lambda: official_list('消费日报'),
    '中国新闻网 · 健康RSS': lambda: official_rss('https://www.chinanews.com.cn/rss/health.xml', '中国新闻网', 50),
    '中国质量报 · RSS': lambda: official_rss('http://www.cqn.com.cn/rss.xml', '中国质量报', 200),
}

# 来源元数据：用于「数据来源」弹窗展示来源类别、地区与官网入口
SOURCE_META = {
    'Europe PMC · 论文': {'cat': 2, 'region': '国际', 'kind': '学术检索', 'url': 'https://europepmc.org/'},
    'Europe PMC · 预印本': {'cat': 2, 'region': '国际', 'kind': '学术检索', 'url': 'https://europepmc.org/'},
    'Frontiers · 牙科医学': {'cat': 2, 'region': '国际', 'kind': '学术期刊',
                         'url': 'https://www.frontiersin.org/journals/dental-medicine'},
    'Frontiers · 口腔健康': {'cat': 2, 'region': '国际', 'kind': '学术期刊',
                         'url': 'https://www.frontiersin.org/journals/oral-health'},
    'MDPI Dentistry Journal · RSS': {'cat': 2, 'region': '国际', 'kind': '学术期刊',
                                     'url': 'https://www.mdpi.com/journal/dentistry'},
    'BDJ · 英国牙科杂志 RSS': {'cat': 2, 'region': '英国', 'kind': '学术期刊',
                             'url': 'https://www.nature.com/bdj'},
    'J Clin Periodontol · Wiley RSS': {'cat': 2, 'region': '国际', 'kind': '学术期刊',
                                       'url': 'https://onlinelibrary.wiley.com/journal/1600051X'},
    'FDI · 口腔新闻': {'cat': 6, 'region': '国际', 'kind': '行业组织',
                     'url': 'https://www.fdiworlddental.org/latest-news'},
    '华南国际口腔展 · 新闻': {'cat': 7, 'region': '中国', 'kind': '展会官网',
                         'url': 'https://www.dentalsouthchina.com/'},
    '上海口腔展 DenTech · 展会资讯': {'cat': 7, 'region': '中国', 'kind': '展会官网',
                              'url': 'https://www.dentech.com.cn/'},
    '西部口腔展 CWD · 展会资讯': {'cat': 7, 'region': '中国', 'kind': '展会官网',
                            'url': 'https://www.wcise.com/'},
    '深圳亚太口腔展 SDHE · 展会资讯': {'cat': 7, 'region': '中国', 'kind': '展会官网',
                              'url': 'http://www.szdental.com.cn/'},
    'AEEDC Dubai · 展会新闻': {'cat': 7, 'region': '国际', 'kind': '展会官网',
                            'url': 'https://aeedc.com/news/'},
    '专利文献库 · 牙科陶瓷专利': {'cat': 3, 'region': '中国', 'kind': '专利检索',
                           'url': 'http://epub.cnipa.gov.cn/'},
    'MDPI JFB · 牙科材料': {'cat': 2, 'region': '国际', 'kind': '学术期刊',
                        'url': 'https://www.mdpi.com/journal/jfb'},
    '好的牙 · 产业资讯': {'cat': 5, 'region': '中国', 'kind': '深度新媒体', 'url': 'https://www.dentalgoodnews.cn/'},
    '口腔文化网 · RSS': {'cat': 4, 'region': '中国', 'kind': '综合门户', 'url': 'http://www.zgkqwh.com/'},
    '中华口腔医学会 · RSS': {'cat': 6, 'region': '中国', 'kind': '学术组织', 'url': 'https://www.cndent.com/'},
    '山东沪鸽 · 材料资讯': {'cat': 1, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.hugedental.cn/'},
    '玉汝成 · 企业新闻': {'cat': 1, 'region': '中国', 'kind': '公众号 · 厂商官网', 'url': 'https://www.yucera.com/cn/news/'},
    '贝施美 · 公众号与新品': {'cat': 1, 'region': '中国', 'kind': '公众号 · 厂商官网', 'url': 'https://www.cdbesmile.com/news.html'},
    '爱尔创 · 媒体中心': {'cat': 1, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.upcera-dental.com/zh-CN/company/articles'},
    '黑格科技 · 公司动态': {'cat': 1, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.heygears.com/cn'},
    '德锆美瓷 · 技术新闻': {'cat': 1, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.dcmzir.com/news/'},
    '国瓷材料 · 公司新闻': {'cat': 1, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.sinocera.cn/news/1/'},
    '时代天使 · 企业新闻': {'cat': 5, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.angelalign.com/news.html'},
    '爱迪特 · 产品目录': {'cat': 1, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.aidite.com/zh/'},
    '铖联科技 · 齿科3D打印': {'cat': 1, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.chamlion.com/cn/home/'},
    '康泰健 · 企业动态': {'cat': 5, 'region': '中国', 'kind': '厂商官网', 'url': 'http://www.ktjdental.com/'},
    '先临三维 · 企业资讯': {'cat': 5, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.shining3d.cn/news/'},
    '联泰科技 · 新闻资讯': {'cat': 5, 'region': '中国', 'kind': '厂商官网', 'url': 'https://www.uniontech3d.cn/list-news.html'},
    'Dental Tribune · 氧化锆': {'cat': 4, 'region': '国际', 'kind': '行业媒体', 'url': 'https://www.dental-tribune.com/'},
    'Dental Tribune · 新闻': {'cat': 4, 'region': '国际', 'kind': '行业媒体', 'url': 'https://www.dental-tribune.com/'},
    'Dentistry UK · 新闻': {'cat': 4, 'region': '英国', 'kind': '行业媒体', 'url': 'https://dentistry.co.uk/'},
    # 官方新闻媒体
    '官方媒体 · 新华网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.news.cn/'},
    '官方媒体 · 人民网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'http://www.people.com.cn/'},
    '官方媒体 · 央广网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.cnr.cn/'},
    '官方媒体 · 央视网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.cctv.com/'},
    '官方媒体 · 健康界': {'cat': 4, 'region': '中国', 'kind': '医疗垂直媒体', 'url': 'https://www.cn-healthcare.com/'},
    '官方媒体 · 光明网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://health.gmw.cn/'},
    '官方媒体 · 第一财经': {'cat': 4, 'region': '中国', 'kind': '财经媒体', 'url': 'https://www.yicai.com/'},
    '官方媒体 · 每日经济新闻': {'cat': 4, 'region': '中国', 'kind': '财经媒体', 'url': 'https://www.nbd.com.cn/'},
    '官方媒体 · 界面新闻': {'cat': 4, 'region': '中国', 'kind': '财经媒体', 'url': 'https://www.jiemian.com/'},
    '官方媒体 · 证券时报': {'cat': 4, 'region': '中国', 'kind': '财经媒体', 'url': 'https://www.stcn.com/'},
    '官方媒体 · 中国经济网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'http://www.ce.cn/'},
    '官方媒体 · 中国质量新闻网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.cqn.com.cn/'},
    '官方媒体 · 中国新闻网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.chinanews.com.cn/'},
    '官方媒体 · 中国网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'http://www.china.com.cn/'},
    '官方媒体 · 中国政府网': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.gov.cn/'},
    '官方媒体 · 中国日报': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://cn.chinadaily.com.cn/'},
    '36氪 · 创投资讯': {'cat': 4, 'region': '中国', 'kind': '科技创投媒体', 'url': 'https://36kr.com/'},
    '丁香园 · 口腔医学': {'cat': 4, 'region': '中国', 'kind': '医疗垂直媒体', 'url': 'https://www.dxy.cn/'},
    '光明网卫生 · 口腔': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://health.gmw.cn/'},
    '新华网健康 · 口腔': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.news.cn/health/'},
    '健康报 · 口腔': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.jkb.com.cn/'},
    '消费日报 · 口腔': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.xfrb.com.cn/'},
    '中国新闻网 · 健康RSS': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.chinanews.com.cn/'},
    '中国质量报 · RSS': {'cat': 4, 'region': '中国', 'kind': '官方媒体', 'url': 'https://www.cqn.com.cn/'},
}
for _n in list(jobs):
    if _n.startswith('360资讯'):
        _c = (1 if any(k in _n for k in ('瓷块', '新材料')) else
              5 if any(k in _n for k in ('收购', '并购', '上市公司')) else
              6 if any(k in _n for k in ('政策', '医保', '注册', '集采')) else
              7 if any(k in _n for k in ('展', '会议', '博览会', '报告', '年会', '峰会', '白皮书', '市场规模', '市场')) else
              3 if '专利' in _n else 4)
        SOURCE_META[_n] = {'cat': _c, 'region': '中国', 'kind': '资讯聚合', 'url': 'https://news.so.com/'}
    elif _n not in SOURCE_META:
        SOURCE_META[_n] = {'cat': 4, 'region': '中国', 'kind': '其他来源', 'url': ''}

# 每日检查一次的源（其余均每 30 分钟检查）
DAILY = {'爱迪特 · 产品目录', '国瓷材料 · 公司新闻', '时代天使 · 企业新闻',
         '贝施美 · 公众号与新品', '爱尔创 · 媒体中心', '黑格科技 · 公司动态',
         '德锆美瓷 · 技术新闻', '铖联科技 · 齿科3D打印', '康泰健 · 企业动态',
         '先临三维 · 企业资讯', '联泰科技 · 新闻资讯'}
NEVER = set()  # 手工精选已并入专利文献库
# 允许「本期暂无口腔相关新内容」的源：不视为采集失败，保留历史条目即可
OPTIONAL = {n for n in jobs if n.startswith('官方媒体 ·') or n in (
    '光明网卫生 · 口腔', '新华网健康 · 口腔', '健康报 · 口腔',
    '消费日报 · 口腔', '中国新闻网 · 健康RSS', '中国质量报 · RSS', '36氪 · 创投资讯', '丁香园 · 口腔医学',
    # 展会 / 报告 / 专利类：单期无新内容属正常（历史条目保留）
    '上海口腔展 DenTech · 展会资讯', '西部口腔展 CWD · 展会资讯', '深圳亚太口腔展 SDHE · 展会资讯',
    'AEEDC Dubai · 展会新闻',
    '360资讯 · 2027口腔展', '360资讯 · 口腔行业报告', '360资讯 · 口腔白皮书',
    '360资讯 · 牙科专利', '360资讯 · 正畸专利',
    '360资讯 · 口腔出海', '360资讯 · 口腔护理', '360资讯 · 义齿加工')}


def run(name):
    try:
        rows = list(jobs[name]())
        if not rows and name not in OPTIONAL:
            raise AssertionError('empty result')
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
    _official_group_cache.clear()
    # 只保留「当前仍启用的来源」且链接可访问（非 Google 系）的历史条目：
    # 旧版本遗留的 Google News / Google Patents 链接与已下线来源（如 Europe PMC 年代分桶）不再残留；
    # 360 聚合源按现行去噪规则再过滤一次，清掉早期混入的营销稿 / 行情稿。
    def stale(u, v):
        via = v.get('via') or ''
        if not u.startswith(('http://', 'https://')) or blocked_url(u) or via not in jobs:
            return True
        return via.startswith('360资讯') and bool(SO_SPAM_TITLE.search(v.get('title') or ''))
    kept = {u: v for u, v in old['items'].items() if not stale(u, v)}
    data = {'items': kept, 'sources': {k: v for k, v in old['sources'].items() if k in jobs}, 'time': t}
    # 仅把「真实发布日期」视为已知，收录日（dateEst）不参与，便于下轮继续补抓真实日期
    _known_dates = {u: v['date'] for u, v in kept.items()
                    if v.get('date') and not v.get('dateEst')}
    failed = []
    # 同一来源下标题相同的条目（如新华网 / 光明网在主站与地方频道重复发布）只保留一条
    norm_title = lambda s: re.sub(r'[\W_]+', '', s or '')
    seen_titles = {(v.get('via'), norm_title(v.get('title'))) for v in data['items'].values()}
    with ThreadPoolExecutor(12) as pool:
        for k, (rows, error) in zip(names, pool.map(run, names)):
            for row in rows:
                u = row['url']
                if not u.startswith(('http://', 'https://')):
                    continue
                tk = (k, norm_title(row.get('title')))
                if tk in seen_titles:
                    continue
                if blocked_url(u):
                    # 专利条目改写到国内可访问的 Espacenet；其余 Google 链接直接丢弃
                    if row.get('cat') == 3 and row.get('code'):
                        row['url'] = u = patent_url(row['code'])
                    else:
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
                seen_titles.add(tk)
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
