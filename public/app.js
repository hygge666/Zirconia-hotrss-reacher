/* 瓷研社前端 v5：file:// 双击可用（内置快照），HTTP 部署后自动切换为实时接口；
   8 类资讯导航 + 产业链站点目录 + 氧化锆竞品深度分析 + 热度动态封面 + 每 30 分钟自动更新 */
/* 本地存储兜底：个别 WebView 在 file:// 源下禁用 localStorage，这里探测失败即降级为内存存储，避免脚本在首行中断 */
const LS=(()=>{try{const k='__cy_probe__';localStorage.setItem(k,'1');localStorage.removeItem(k);return localStorage;}catch(e){const m=new Map();return{getItem:k=>m.has(k)?m.get(k):null,setItem:(k,v)=>{m.set(k,String(v));},removeItem:k=>{m.delete(k);},clear:()=>{m.clear();},key:i=>{const a=[...m.keys()];return i<a.length?a[i]:null;},get length(){return m.size;}};}})();
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const icon=(path,fill='none')=>`<svg width="20" height="20" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="${fill}">${path}</svg>`;
const mark=b=>icon('<path d="M5 4Q5 2 7 2H17Q19 2 19 4V22L12 17 5 22Z"/>',b?'currentColor':'none');
const CYCLE=1800000; // 每 30 分钟
const SITE_START=new Date('2026-12-01T14:30:00+08:00').getTime(); // 建站时间：2026-12-01 14:30（北京时间）
const SAVED=99;
const names=['首页','材料产品','学术论文','专利技术','行业资讯','企业动态','政策监管','展会数据'];
const catName=c=>c===SAVED?'我的收藏':(names[c]||'资讯');
const catIcon={1:'◈',2:'▤',3:'⬡',4:'◉',5:'↗',6:'⚖',7:'▦'};
const dict={'氧化锆':/zirconia|zirtooth|zir\b|氧化锆|全锆/i,'义齿氧化锆':/氧化锆|zirconia.*(denture|crown|prosthe)|义齿/i,'玻璃陶瓷':/glass.ceramic|disilicate|玻璃陶瓷|二硅酸锂|amber mill/i,'二硅酸锂':/disilicate|二硅酸锂/i,'全瓷冠':/crown|全瓷冠/i,'全锆冠':/monolithic zirconia|全锆/i,'种植修复':/implant|种植/i,'烧结工艺':/sinter|烧结/i,'多层渐变':/multilayer|gradient|多层|渐变/i,'CAD/CAM':/cad.cam|milling|切削/i,'3D 打印':/3d print|additive|打印/i,'透光性':/translucen|透光/i,'抗折强度':/fracture|flexural|抗折/i,'口腔集采':/集采|医保|带量采购/i,'投融资':/融资|投资|收购|并购|IPO|上市/i,'政策监管':/药监局|NMPA|监管|指导原则|国家标准|注册审查|合规/i,'展会会议':/IDS|CDS|口腔展|博览会|年会|学术会议|大会/i,'隐形矫治':/隐形矫治|clear aligner|正畸/i};
const siteCats=window.__SITE_CATS__||['全部','上游材料','中游渠道','下游诊所','行业媒体','学术期刊','监管展会'];
const siteRegions=window.__SITE_REGIONS__||['全部','中国','海外'];
const products=window.__PRODUCTS__||[];
const prodShort=window.__PRODUCT_SHORT__||{};
const brandProfiles=window.__BRAND_PROFILES__||[];
const clinicalScenes=window.__CLINICAL_SCENES__||[];
const insights=window.__INSIGHTS__||[];
const glossary=window.__GLOSSARY__||[];
const prodTiers=['全部','全能渐变','高强功能','高强高透','美学高透','快速烧结'];
const prodRegions=['全部','中国','海外'];
const cmpTabs=[['overview','产品库与横向对比'],['decision','选型评分与临床场景'],['brands','品牌与市场格局'],['insights','技术趋势与洞察']];
const weightDefs=[['strength','抗弯强度','长桥与咬合承力可靠性'],['aesthetic','透光美学','前牙通透与渐变自然度'],['efficiency','烧结效率','快烧 / 椅旁与交付周期'],['coverage','适应症广度','一盘覆盖前后牙与多单位'],['openness','系统兼容与供应','开放系统、供应链与国产交付']];
const weights={strength:4,aesthetic:4,efficiency:3,coverage:4,openness:3};
const photo=[26,29,12,1,27,22];
const heroPhotos=[6,7,8,16];
let rows=[],src={},meta={},saved=new Set((()=>{try{return JSON.parse(LS.getItem('saved')||'[]')||[];}catch(e){return [];}})()),cat=0,limit=12,slide=0,slides=[],
    zh=window.__ZH__||{},sites=window.__SITES__||[],view='feed',siteCat='全部',siteRegion='全部',lastLoad=0,online=false,
    nextAt=Date.now()+CYCLE,busy=false,logs=[],lastAdded=0,lastByCat={},
    prodTier='全部',prodRegion='全部',prodBrand='全部',prodSort=0,compareIds=[],cmpTab='overview',scatterBrand='全部',
    coverStamp='',coverSig='';
let lastData=null,mobLast=innerWidth<=820;

$('#search').innerHTML=icon('<circle cx="10" cy="10" r="7"/><path d="M15 15L21 21"/>')+'<input type="search" placeholder="搜索资讯、企业、政策…">';
$('#siteSearch').innerHTML=icon('<circle cx="10" cy="10" r="7"/><path d="M15 15L21 21"/>')+'<input type="search" placeholder="搜索企业、产品、地区、关键词…">';
$('#saved').innerHTML=mark(false)+'<span>我的收藏</span>';
const input=$('#search input'),siteInput=$('#siteSearch input');
const isMob=()=>innerWidth<=820;
/* 手机端：输入框占位提示更短，避免被裁切 */
function syncHints(){
  input.placeholder=isMob()?'搜索资讯':'搜索资讯、企业、政策…';
  siteInput.placeholder=isMob()?'搜索企业、产品…':'搜索企业、产品、地区、关键词…';
}
syncHints();

/* ---------------- 接口地址 ---------------- */
const IS_APP=/CiyansheApp/.test(navigator.userAgent);            // Android / iOS 原生壳内置标记
const APP_API='https://hy666.cc.cd/api/feed'; // App 默认线上接口（自有域名）
const APP_API_ALT='https://zirconia-hotrss-reacher.vercel.app/api/feed'; // 旧域名兜底
/* App 兜底镜像：线上接口不可达时，经 CDN 直接读取 snapshot 分支的公开快照 */
const APP_MIRRORS=[
  'https://fastly.jsdelivr.net/gh/hygge666/Zirconia-hotrss-reacher@snapshot/data/snapshot.json',
  'https://gcore.jsdelivr.net/gh/hygge666/Zirconia-hotrss-reacher@snapshot/data/snapshot.json',
  'https://cdn.jsdelivr.net/gh/hygge666/Zirconia-hotrss-reacher@snapshot/data/snapshot.json',
  'https://api.github.com/repos/hygge666/Zirconia-hotrss-reacher/contents/data/snapshot.json?ref=snapshot'
];
function apiBase(){
  if(location.protocol!=='file:') return 'api/feed';           // 部署态：同站接口
  return LS.getItem('ciyan_api')||window.__LIVE_API__||(IS_APP?APP_API:''); // 双击态：可配置线上接口；App 壳默认连线上
}
/* 解析镜像返回：CDN 为原始 JSON，GitHub Contents API 为 base64 包装 */
async function mirrorJson(r){
  const j=await r.json();
  if(j&&j.items) return j;
  if(j&&j.encoding==='base64'&&j.content){
    const bin=atob(j.content.replace(/\s/g,''));const buf=new Uint8Array(bin.length);
    for(let i=0;i<bin.length;i++)buf[i]=bin.charCodeAt(i);
    const d=JSON.parse(new TextDecoder('utf-8').decode(buf));
    return d&&d.items?d:null;
  }
  return null;
}
function endpoints(){
  const b=apiBase();let u='';
  if(b){
    const clean=b.split('?')[0].replace(/\/$/,'');
    u=/\/api\/feed$/.test(clean)
      ? clean.replace(/\/api\/feed$/,'/api/update')   // https://xxx.vercel.app/api/feed
      : clean.replace(/api\/feed$/,'')+'api/update';  // 同站相对 api/feed
  }
  return {feed:b,update:u};
}
function settings(){
  const cur=LS.getItem('ciyan_api')||window.__LIVE_API__||'';
  show(`<h2>数据源设置</h2><div class="srcnote">当前：<b>${online?'实时接口（'+esc(apiBase()||'同站 /api/feed')+'）':'内置静态快照'}</b></div><p class="cfgTip">部署到 Vercel 后，把站点地址粘进来（例如 <code>https://xxx.vercel.app/api/feed</code> 或直接填 <code>https://xxx.vercel.app</code>），本机双击打开的 HTML 也会每 30 分钟联网更新。留空则恢复纯离线快照。</p><div class="cfgRow"><input id="cfgUrl" type="text" placeholder="https://your-project.vercel.app/api/feed" value="${esc(cur)}"><button onclick="saveCfg()">保存并立即刷新</button></div><p class="cfgTip">更新机制：页面每秒显示倒计时，到点自动调用 <code>/api/update</code> 触发服务端增量采集，再拉取 <code>/api/feed</code> 渲染；也可随时点「↻ 立即刷新」。服务端另有 GitHub Actions 每 30 分钟兜底。</p>`);
}
function saveCfg(){
  let v=($('#cfgUrl').value||'').trim().replace(/\/$/,'');
  if(v){
    if(!/^https?:\/\//i.test(v)) v='https://'+v;
    if(!/\/api\/feed$/.test(v)) v+='/api/feed';
    LS.setItem('ciyan_api',v);
  }else LS.removeItem('ciyan_api');
  window.__LIVE_API__=v;
  $('dialog').close();
  refresh(true);
}

/* ---------------- 视图与导航 ---------------- */
function renderViews(){
  $('#feedView').hidden=view!=='feed';$('#sitesView').hidden=view!=='sites';$('#compareView').hidden=view!=='compare';
  $('nav').innerHTML=names.map((s,i)=>`<button class="${view==='feed'&&cat===i?'on':''}" onclick="choose(${i})">${s}</button>`).join('')
    +`<button class="${view==='sites'?'on':''}" onclick="sitesPage()">产业链站点</button>`
    +`<button class="${view==='compare'?'on':''}" onclick="comparePage()">竞品分析</button>`;
  $('#saved').className=view==='feed'&&cat===SAVED?'on':'';
  renderMenu();
}
/* ---------------- 手机端抽屉导航 ---------------- */
function renderMenu(){
  const rowsFor=i=>rows.filter(x=>x.cat===i).length;
  $('#mnavBody').innerHTML='<div class="mnavSub">资讯分类</div><div class="mnavGrid">'
    +names.map((s,i)=>`<button class="mItem ${view==='feed'&&cat===i?'on':''}" onclick="choose(${i})"><b>${s}</b><small>${i?rowsFor(i)+' 条':rows.length+' 条'}</small></button>`).join('')
    +`<button class="mItem ${view==='feed'&&cat===SAVED?'on':''}" onclick="choose(${SAVED})"><b>我的收藏</b><small>${saved.size} 条</small></button></div>`
    +'<div class="mnavSub">功能页面</div><div class="mnavGrid two">'
    +`<button class="mItem wide ${view==='sites'?'on':''}" onclick="sitesPage()"><b>产业链站点</b><small>${sites.length} 个站点</small></button>`
    +`<button class="mItem wide ${view==='compare'?'on':''}" onclick="comparePage()"><b>竞品分析</b><small>${products.length} 款氧化锆</small></button>`
    +'</div>';
}
function openMenu(){
  document.body.classList.add('menuOn');
  $('#mnavMask').classList.add('on');$('#mnav').classList.add('on');
  $('#mnav').setAttribute('aria-hidden','false');$('#menuBtn').setAttribute('aria-expanded','true');
  $('#menuBtn').classList.add('x');
  setTimeout(()=>{const b=$('#mnavBody .mItem');if(b&&isMob())b.focus({preventScroll:true})},80);
}
function closeMenu(){
  if(!document.body.classList.contains('menuOn'))return;
  document.body.classList.remove('menuOn');
  $('#mnavMask').classList.remove('on');$('#mnav').classList.remove('on');
  $('#mnav').setAttribute('aria-hidden','true');$('#menuBtn').setAttribute('aria-expanded','false');
  $('#menuBtn').classList.remove('x');
}
function toggleMenu(){document.body.classList.contains('menuOn')?closeMenu():openMenu()}
function choose(n){closeMenu();cat=n;view='feed';input.value='';limit=12;renderViews();draw();scrollTo(0,0)}
function home(){choose(0)}
function sitesPage(c){closeMenu();view='sites';if(c)siteCat=c;renderViews();renderSites();scrollTo(0,0)}
function comparePage(tab){closeMenu();view='compare';if(tab&&cmpTabs.some(t=>t[0]===tab))cmpTab=tab;renderViews();renderProducts();scrollTo(0,0)}
function cmpTabGo(tab){cmpTab=tab;renderCmpTabs();scrollTo(0,0)}
function renderCmpTabs(){
  for(const [id] of cmpTabs){let el=$('#cmpPane'+id[0].toUpperCase()+id.slice(1));if(el)el.hidden=cmpTab!==id}
  $('#cmpTabs').innerHTML=cmpTabs.map(([id,label])=>`<button class="${cmpTab===id?'on':''}" onclick="cmpTabGo('${id}')">${label}</button>`).join('');
}
function keyword(t){closeMenu();view='feed';cat=0;input.value=t;limit=12;renderViews();draw();scrollTo(0,0)}
function toggle(i){let u=rows[i].url;saved.has(u)?saved.delete(u):saved.add(u);try{LS.setItem('saved',JSON.stringify([...saved]));}catch(e){}draw();renderMenu()}
function img(x){return `assets/${x.photo?'h'+x.photo:(x.pic||photo[x.i%6])}.webp`}
function isNew(x,d){return !!(x.first&&d&&d.time&&Math.abs((Date.parse(x.first)||0)-(Date.parse(d.time)||0))<CYCLE)}
function isCN(r){return String(r||'').startsWith('中国')}
/* ---------------- 统一来源日期：全站一律展示到具体某一天 ----------------
   date 为真实发布日期（YYYY-MM-DD）；厂商产品目录等来源页不标发布日时，
   采集端以「首次收录日期」补足并标记 dateEst，前端明确标注「收录」。 */
function dateISO(x){const d=x?.date||'';return /^\d{4}-\d{2}-\d{2}$/.test(d)?d:((x?.first||'').slice(0,10)||'')}
function dateLabel(x){
  const d=dateISO(x);
  if(!d)return '日期待核';
  return x?.dateEst?`${d}<i class="dEst" title="来源页未标注发布日，按首次收录日期展示">收录</i>`:d;
}
function dateDetail(x){
  const d=dateISO(x);
  if(!d)return '日期待核';
  return (x?.date&&!x?.dateEst)?d:`${d}（来源页未标注发布日，按首次收录日期展示）`;
}
/* 「最新发布」排序：有真实发布日的条目优先按日期倒序，仅有收录日的条目排在其后，避免占位日期挤占最新位置 */
function byPub(a,b){return ((b.dateEst?0:1)-(a.dateEst?0:1))||(b.date||'').localeCompare(a.date||'')||(b.first||'').localeCompare(a.first||'')}

/* ---------------- 动态封面：随 30 分钟采集重建 + 每日热度主推 ---------------- */
const HOT_TOPIC=[
  [/氧化锆|zirconia|全锆/i,8],[/多层|渐变|multilayer|gradient/i,6],[/烧结|sinter|快烧/i,5],
  [/透光|translucen|强度|flexural|抗折/i,5],[/获批|注册|NMPA|FDA|集采|医保|政策/i,6],
  [/融资|并购|收购|IPO|财报|营收/i,6],[/新品|发布|launch|上市|亮相/i,5],
  [/IDS|CDS|展会|年会|大会|论坛|报告|白皮书/i,4],[/CAD\/CAM|3D打印|数字化|椅旁/i,4],[/贴面|veneer|种植|implant/i,3]
];
function heat(x,d){
  const t=Date.parse(x.date)||0,nowT=Date.now();
  const age=t?Math.max(0,(nowT-t)/86400000):30;
  const est=!!x.dateEst;
  const recency=est?0:Math.max(0,38*Math.exp(-age/5));
  const fresh=!est&&x.isNew?30:0;
  const firstAge=x.first?Math.max(0,(nowT-(Date.parse(x.first)||nowT))/86400000):30;
  const collected=Math.max(0,10*Math.exp(-firstAge/2));
  const topic=HOT_TOPIC.reduce((a,[re,w])=>a+(re.test(x.text)?w:0),0);
  const catW={1:14,4:12,5:14,6:12,7:10,2:8,3:5}[x.cat]||7;
  const srcW=/好的牙|口腔文化网|中华口腔医学会|Dental Tribune|Frontiers|FDI|华南国际口腔展|玉汝成|贝施美|爱尔创|黑格|德锆|国瓷|时代天使|爱迪特|沪鸽|铖联|康泰健|先临|联泰|泽尔顿|中材|惠而顺|盛太|MDPI|BDJ|新华网|人民网|央广网|央视网|光明网|健康报|健康界|第一财经|每日经济新闻|界面新闻|证券时报|中国经济网|中国质量|中国新闻网|中国网|中国政府网|中国日报|36氪|丁香园|消费日报/.test(x.source||'')?4:0;
  return Math.round(recency+fresh+collected+Math.min(topic,30)+catW+srcW);
}
function buildCover(d){
  rows.forEach(x=>x.heat=heat(x,d));
  const day=new Date().toLocaleDateString('sv-SE');
  let daily=null;try{daily=JSON.parse(LS.getItem('ciyan_daily_cover_v2_v2')||'null')}catch(e){}
  if(!daily||daily.day!==day||!rows.some(x=>x.url===daily.url)){
    const pool=[...rows].sort((a,b)=>b.heat-a.heat).slice(0,10);
    const seed=day.split('-').reduce((a,n)=>a+(+n),0);
    const pick=pool[seed%Math.max(1,Math.min(4,pool.length))];
    daily=pick?{day,url:pick.url,heat:pick.heat}:null;
    if(daily){try{LS.setItem('ciyan_daily_cover_v2_v2',JSON.stringify(daily));}catch(e){}}
  }
  const fresh=rows.filter(x=>x.isNew).sort((a,b)=>b.heat-a.heat);
  const byHeat=[...rows].sort((a,b)=>b.heat-a.heat);
  const chosen=[],seen=new Set();
  const add=(x,badge,note)=>{if(x&&!seen.has(x.url)){seen.add(x.url);chosen.push({x,badge,note})}};
  add(fresh[0]||byHeat[0],'本次采集主推',fresh.length?`本次新增 ${fresh.length} 条 · 热度最高`:'当前热度最高');
  const dItem=daily&&rows.find(x=>x.url===daily.url);
  add(dItem,'今日热度主推',`${day} 每日精选`);
  for(const x of byHeat){if(chosen.length>=6)break;add(x,'热点推荐',`综合热度 ${x.heat}`)}
  slides=chosen.map((o,k)=>{const x=o.x;x.photo=heroPhotos[k%heroPhotos.length];x.coverBadge=o.badge;x.coverNote=o.note;return x});
  coverStamp=d?.time?.slice(11,19)||clock();
  const sig=slides.slice(0,3).map(o=>o.url).join('|');
  if(sig!==coverSig){
    coverSig=sig;slide=0;
    if(slides[0])pushLog(`封面已按最新采集更新 · 主推《${slides[0].head.slice(0,18)}${slides[0].head.length>18?'…':''}》`);
  }
}
function coverRules(){
  show(`<h2>首页封面推荐规则</h2><div class="srcnote">封面不写死，随每次 <b>30 分钟数据采集</b>自动重算；每日另锁定一条「今日热度主推」，兼顾时效与稳定。当前封面更新于 <b>${esc(coverStamp)}</b>（${online?'实时接口':'本地快照'}）。</div><h3 class="srcGroup">热度评分构成 <small>满分约 120</small></h3><p>① 发布时效（越新越高，最高 38 分）＋ ② 本次采集新增（+30 分）＋ ③ 收录时效（最高 10 分）＋ ④ 主题匹配度（氧化锆、多层渐变、烧结、透光、获批、集采、融资、新品、展会等，最高 30 分）＋ ⑤ 分类权重（材料产品/企业动态 14 分，行业资讯/政策 12 分，学术/专利较低）＋ ⑥ 权威产业来源加权（+4 分）。</p><h3 class="srcGroup">当前封面轮播 <small>${slides.length} 张</small></h3>${slides.map((x,i)=>`<div class="source"><b>${i+1}. ${esc(x.coverBadge)}</b> · 热度 ${x.heat}<small>${esc(x.head)}　·　${esc(x.source)}　·　${dateLabel(x)}</small></div>`).join('')}<p>「今日热度主推」按当天日期从前 10 位候选中确定性选取并缓存，当天保持稳定；其余轮播位每 30 分钟随最新采集刷新。点击封面可查看原文详情。</p>`);
}
function hero(n){
  slide=(n+slides.length)%slides.length;let x=slides[slide];
  if(!x){$('#hero').innerHTML=`<img alt="" src="assets/h6.webp"><button class="heroText" onclick="sitesPage()"><span class="badge">✦　焦点精选</span><h1>义齿氧化锆与口腔产业链资讯聚合</h1><div class="meta">论文 · 专利 · 材料产品 · 企业动态 · 政策监管</div></button>`;return}
  $('#hero').innerHTML=`<img alt="" src="assets/h${x.photo}.webp"><button class="heroText" onclick="detail(${x.i})"><div class="heroBadgeRow"><span class="badge">✦　${esc(x.coverBadge||'焦点精选')}</span><span class="type c${x.cat}">${catName(x.cat)}</span><span class="heroHeat">热度 ${x.heat||0}</span></div><h1>${esc(x.head)}</h1><div class="meta">${esc(x.source)}　·　${dateLabel(x)}</div><span class="heroStamp">${esc(x.coverNote||'')} · 封面随 30 分钟采集同步（${coverStamp}）　查看原文 ↗</span></button><div class="ctrl"><div class="dots">${slides.map((_,j)=>`<button aria-label="第${j+1}篇" class="${slide===j?'on':''}" onclick="hero(${j})"></button>`).join('')}</div><button class="arrow" aria-label="上一篇" onclick="hero(slide-1)">‹</button><button class="arrow" aria-label="下一篇" onclick="hero(slide+1)">›</button></div>`;
}
function renderCatCards(){
  const ids=[1,4,5,6,7,2,3];
  $('#catCards').innerHTML=ids.map(i=>`<button class="catCard c${i} ${cat===i?'on':''}" onclick="choose(${i})"><span class="ccIcon">${catIcon[i]}</span><span class="ccBody"><b>${names[i]}</b><small>${rows.filter(x=>x.cat===i).length} 条${lastByCat[i]?` <em class="ccNew">+${lastByCat[i]}</em>`:''}</small></span></button>`).join('');
}
function draw(){
  let q=input.value.trim(),isHome=!q&&!cat;
  $('.columns').style.display=(view==='feed'&&isHome)?'':'none';
  let items=rows.filter(x=>(!cat||(cat===SAVED?saved.has(x.url):cat===x.cat))&&(!q||x.text.includes(q.toLowerCase())||dict[q]?.test?.(x.text)));
  let o=$('#order').selectedIndex;items.sort((a,b)=>o===2?b.score-a.score:(o?(b.first||'').localeCompare(a.first||''):byPub(a,b)));
  $('#heading').textContent=q?`搜索结果 · ${items.length} 条`:cat?catName(cat):'最新资讯';
  $('#chips').innerHTML=cat===SAVED?'':[0,4,1,5,6,7,2,3].map(i=>`<button class="${cat===i?'on':''}" onclick="cat=${i};limit=12;draw()">${i?names[i]:'全部'}</button>`).join('');
  $('#list').innerHTML=items.slice(0,limit).map(x=>`<div class="row"><img alt="主题配图" src="${img(x)}"><button class="body" onclick="detail(${x.i})"><span class="type c${x.cat}">${catName(x.cat)}</span>${x.isNew?'<span class="newTag">NEW</span>':''}<strong class="truncate">${esc(x.head)}</strong><div class="meta">${esc(x.source)}　·　${dateLabel(x)}</div></button><button class="save ${saved.has(x.url)?'on':''}" aria-label="收藏" onclick="toggle(${x.i})">${mark(saved.has(x.url))}</button></div>`).join('')+(items.length>limit?'<button id="more" onclick="limit+=12;draw()">加载更多 ↓</button>':items.length?'':`<p>${cat===SAVED?'还没有匹配的收藏，点击资讯右侧的书签即可收藏。':'未找到匹配的资讯，请更换关键词。'}</p>`);
}
function show(html){$('#content').innerHTML=html;$('dialog').showModal();$('dialog').scrollTop=0}
function stamp(s){return s?s.slice(0,19).replace('T',' '):'暂无'}
function detail(i){
  let x=rows[i];if(!x)return;
  show(`<span class="type c${x.cat}">${catName(x.cat)}</span>${x.isNew?'<span class="newTag">NEW</span>':''}<h2>${esc(x.head)}</h2>${x.title===x.head?'':`<p>${esc(x.title)}</p>`}${x.info?`<p class="abstract">${esc(x.info)}</p>`:''}<b>${esc(x.source)}</b>${(x.via||'').startsWith('官方媒体')?' <span class="srcTag">官方媒体</span>':''}${/mp\.weixin\.qq\.com/.test(x.url||'')?' <span class="srcTag">微信公众号</span>':''}<p>${x.code?`${x.cat===3?'专利号':x.code.startsWith('10.')?'DOI':'PMID'}：${esc(x.code)}<br>`:''}来源日期：${dateDetail(x)}<br>收录渠道：${esc(x.via)}<br>首次收录：${stamp(x.first)}<br>${(x.via||'').includes('手工')?'录入':'最近采集'}时间：${stamp(x.checked)}（北京时间）</p><a class="action" target="_blank" rel="noopener noreferrer" href="${esc(x.url)}">查看原文 ↗</a> ${(x.code||'').startsWith('10.')?`<a target="_blank" rel="noopener" href="https://doi.org/${esc(x.code)}">　DOI ↗</a>`:''}`);
}
function sources(){
  const groups={};
  Object.entries(src).forEach(([s,v])=>{let m=meta[s]||{},k=m.kind||'其他来源';(groups[k]=groups[k]||[]).push([s,v,m])});
  const groupHtml=Object.entries(groups).map(([k,list])=>`<h3 class="srcGroup">${esc(k)} <small>${list.length} 个</small></h3>`+list.map(([s,v,m])=>{const kept=rows.filter(x=>x.via===s).length;return `<div class="source"><a target="_blank" rel="noopener noreferrer" href="${esc(m.url||'#')}">${esc(s)}</a>${m.region?` <span class="srcTag">${esc(m.region)}</span>`:''} · ${v.error?`<span class="err">采集失败</span> · 保留 ${kept} 条`:(v.count?v.count+' 条':'<span class="ok">本期暂无新增</span>')}<small>上次成功：${stamp(v.success)} ${esc(v.error||'')}</small></div>`}).join('')).join('');
  show(`<h2>数据来源与更新</h2><div class="srcnote">共 <b>${Object.keys(src).length}</b> 个采集源，每 30 分钟检查一次（厂商官网与公众号每日检查）。<b>官方新闻媒体</b>覆盖新华网、人民网、央广网、央视网、光明网、中国经济网、中国新闻网、中国网、中国政府网、中国日报、健康报、健康界、第一财经、每日经济新闻、界面新闻、证券时报、中国质量新闻网、消费日报、36氪、丁香园，以及中新网健康 RSS、中国质量报 RSS；<b>产业与厂商</b>包括好的牙、口腔文化网、中华口腔医学会，以及玉汝成、贝施美（条目直达官方微信公众号原文）、山东沪鸽、爱尔创、黑格科技、德锆美瓷、国瓷材料、时代天使、爱迪特、铖联科技、康泰健、先临三维、联泰科技；<b>展会数据</b>直连上海口腔展 DenTech、西部口腔展 CWD、深圳亚太口腔展 SDHE、华南国际口腔展、AEEDC Dubai 等展会官网，并通过 360 资讯聚合口腔展、学术会议、博览会、年会、峰会、行业报告与白皮书；<b>专利技术</b>由「专利文献库」精选牙科陶瓷 / 氧化锆 / 义齿修复中国专利（链接直达国家知识产权局「专利公布公告」epub.cnipa.gov.cn，国内免登录、手机可直接打开），并聚合 360 口腔 / 义齿 / 牙科 / 正畸专利资讯；360 资讯另按发布时间聚合口腔医疗器械、数字化、氧化锆瓷块、牙科新材料、隐形正畸、集采、政策医保、注册、3D打印、出海、护理与义齿加工；国际源包括 Dental Tribune（全球/中国）、Dentistry UK、FDI、Frontiers（牙科医学/口腔健康）、MDPI Dentistry Journal、MDPI JFB、BDJ、Wiley 期刊与 Europe PMC；全站链接均为国内可直接打开的地址，不含 Google News / Google Patents 等不可访问链接；来源无新内容时保留历史条目，异常时保留上次成功数据。当前为${online?'实时接口':'内置静态快照'}模式。</div><button class="action" onclick="this.closest('dialog').close();refresh(true)">↻　立即检查更新</button>${groupHtml}<div class="srcnote">另收录 <b>${sites.length}</b> 个口腔产业链站点（上游材料 / 中游渠道 / 下游诊所 / 媒体 / 学术期刊与数据库 / 监管展会，含重点上游材料企业的官网与官方微博入口），可在「产业链站点」页面直达；封面按热度评分随每 30 分钟采集自动更新。</div><p>热点按发布日期与主题匹配度排序，不代表阅读量。部分英文标题为中文编译，原文见详情。主题配图来自 Dental Tribune 和 Ivoclar，仅作示意。</p>`);
}
function renderSites(){
  const count=c=>c==='全部'?sites.length:sites.filter(s=>s.cat===c).length;
  const chain=[['上游材料','材料 / 设备 / 耗材'],['中游渠道','代理 / 分销 / 配送'],['下游诊所','连锁 / 医院 / 服务']];
  const support=[['行业媒体','资讯 / 观察 / 社区'],['学术期刊','文献 / 期刊 / 专利'],['监管展会','标准 / 协会 / 展会']];
  $('#chainOverview').innerHTML='<div class="chainFlow">'+chain.map((c,i)=>`<button class="chainStep ${siteCat===c[0]?'on':''}" onclick="sitesPage('${c[0]}')"><small>0${i+1}　${esc(c[1])}</small><b>${esc(c[0])}</b><span>${count(c[0])} 家</span></button>`+(i<2?'<i class="arrowFlow">→</i>':'')).join('')+'</div><div class="chainSupport">'+support.map(c=>`<button class="supportStep ${siteCat===c[0]?'on':''}" onclick="sitesPage('${c[0]}')"><b>${esc(c[0])}</b><small>${esc(c[1])} · ${count(c[0])} 个</small></button>`).join('')+'</div>';
  $('#siteChips').innerHTML=siteCats.map(c=>`<button class="${siteCat===c?'on':''}" onclick="siteCat='${c}';renderSites()">${c} <em>${count(c)}</em></button>`).join('');
  $('#siteRegion').innerHTML=siteRegions.map(r=>`<button class="${siteRegion===r?'on':''}" onclick="siteRegion='${r}';renderSites()">${r}</button>`).join('');
  let q=siteInput.value.trim().toLowerCase();
  let list=sites.filter(s=>(siteCat==='全部'||s.cat===siteCat)
    &&(siteRegion==='全部'||(siteRegion==='中国'?isCN(s.region):!isCN(s.region)))
    &&(!q||[s.name,s.en,s.desc,s.region,s.cat,(s.products||[]).join(' '),(s.tags||[]).join(' ')].join(' ').toLowerCase().includes(q)));
  $('#siteCount').textContent=`共 ${list.length} 个站点`;
  $('#siteGrid').innerHTML=list.map(s=>`<div class="siteCard" data-cat="${esc(s.cat)}"><div class="siteTop"><div class="siteLogo">${esc(s.name.slice(0,1))}</div><div><div class="siteName">${esc(s.name)}</div><div class="siteEn">${esc(s.en)} · ${esc(s.region)}</div></div><span class="siteBadge">${esc(s.cat)}</span></div><p class="siteDesc">${esc(s.desc)}</p><div class="siteProducts">${(s.products||[]).map(p=>`<span>${esc(p)}</span>`).join('')}</div><div class="siteFoot"><span>${(s.tags||[]).map(t=>'#'+t).join('　')}</span><a target="_blank" rel="noopener noreferrer" href="${esc(s.url)}">访问官网 ↗</a></div></div>`).join('')||'<p>没有匹配的站点，换个关键词或分类试试。</p>';
}

/* ---------------- 竞品对比分析 ---------------- */
function prodList(){
  let q=($('#prodSearch')?.querySelector('input')?.value||'').trim().toLowerCase();
  let list=products.filter(p=>(prodTier==='全部'||p.tier===prodTier)
    &&(prodRegion==='全部'||p.region===prodRegion)
    &&(prodBrand==='全部'||p.brand===prodBrand)
    &&(!q||[p.brand,p.vendor,p.product,p.system,p.indication,p.feature,p.tier].join(' ').toLowerCase().includes(q)));
  if(prodSort===1)list.sort((a,b)=>(b.strength||0)-(a.strength||0));
  else if(prodSort===2)list.sort((a,b)=>(b.trans||0)-(a.trans||0));
  else if(prodSort===3)list.sort((a,b)=>(a.strength||9999)-(b.strength||9999));
  return list;
}
function guide(tier,region){prodTier=tier;prodRegion=region||'全部';prodBrand='全部';prodSort=tier==='高强功能'?1:0;renderProducts()}
function toggleCompare(id){
  let i=compareIds.indexOf(id);
  if(i>=0)compareIds.splice(i,1);
  else{if(compareIds.length>=4)compareIds.shift();compareIds.push(id)}
  renderProducts();
}
function clearCompare(){compareIds=[];renderProducts()}
function focusScatter(b){scatterBrand=b;renderProducts()}
function quickCompareBrand(b){
  compareIds=products.filter(p=>p.brand===b).slice(0,4).map(p=>p.id);
  scatterBrand=b;renderProducts();
  toast(`<b>已加入 ${compareIds.length} 款产品对比</b><br>${esc(b)} · 可切换至「选型评分与临床场景」查看加权排行`);
}
function shortLabel(p){return prodShort[p.id]||p.product.split(' ')[0]}
function labelWidth(s){let w=0;for(const ch of s)w+=/[\u4e00-\u9fff°]/.test(ch)?11:6.5;return w+10}
function renderScatter(list){
  const pts=list.filter(p=>p.strength&&p.trans);
  const miss=list.filter(p=>!(p.strength&&p.trans));
  const X=s=>70+(Math.max(500,Math.min(1500,s))-500)/1000*830;
  const Y=t=>300-(Math.max(35,Math.min(62,t))-35)/27*250;
  const brands=[...new Set(list.map(p=>p.brand))];
  brands.sort((a,b)=>(a.includes('翔通')?-1:b.includes('翔通')?1:0));
  $('#scatterMeta').textContent=`已定位 ${pts.length} 款 · ${miss.length} 款未公开完整标称值 · 点击圆点或标签加入对比`;
  $('#scatterFocus').innerHTML=`<span class="sfLabel">品牌聚焦</span>`
    +['全部',...brands].map(b=>`<button class="${scatterBrand===b?'on':''}" onclick="focusScatter('${esc(b)}')">${esc(b==='全部'?'全部品牌':b.includes('翔通')?'翔通光电 XTCERA':b.split(' ')[0])}</button>`).join('')
    +`<button class="sfQuick" onclick="quickCompareBrand('翔通光电 XTCERA')">一键对比翔通 4 款 ↗</button>`;
  let g='';
  for(let s=600;s<=1400;s+=200)g+=`<line x1="${X(s)}" y1="28" x2="${X(s)}" y2="300" stroke="#eceff7"/><text x="${X(s)}" y="322" text-anchor="middle" fill="#8a93a8" font-size="11">${s} MPa</text>`;
  for(let t=40;t<=60;t+=5)g+=`<line x1="70" y1="${Y(t)}" x2="900" y2="${Y(t)}" stroke="#eceff7"/><text x="56" y="${Y(t)+4}" text-anchor="end" fill="#8a93a8" font-size="11">${t}%</text>`;
  const boxArea=(a,b)=>Math.max(0,Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x))*Math.max(0,Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y));
  const priority=p=>(scatterBrand!=='全部'&&p.brand===scatterBrand?0:compareIds.includes(p.id)?1:/XTCERA/.test(p.brand)?2:3);
  const placed=[],labelPos=new Map();
  for(const p of [...pts].sort((a,b)=>priority(a)-priority(b)||b.strength-a.strength)){
    const cx=X(p.strength),cy=Y(p.trans),lab=shortLabel(p),w=labelWidth(lab),h=14;
    const cands=[[cx+11,cy-6,'start'],[cx-11,cy-6,'end'],[cx,cy-13,'middle'],[cx,cy+20,'middle'],[cx+10,cy-19,'start'],[cx-10,cy-19,'end'],[cx+10,cy+17,'start'],[cx-10,cy+17,'end'],[cx,cy-27,'middle'],[cx,cy+33,'middle'],[cx+12,cy-28,'start'],[cx-12,cy-28,'end'],[cx+12,cy+26,'start'],[cx-12,cy+26,'end']];
    let best=null,bestCost=Infinity;
    for(const [lx,ly,anchor] of cands){
      const bx=anchor==='start'?lx:anchor==='end'?lx-w:lx-w/2,by=ly-10,box={x:bx,y:by,w,h};
      if(bx<8||bx+w>952||by<18||by+h>336)continue;
      const cost=placed.reduce((s,o)=>s+boxArea(box,o),0);
      if(cost===0){best={bx,by,anchor,box,leader:false};break}
      if(cost<bestCost){bestCost=cost;best={bx,by,anchor,box,leader:true}}
    }
    if(!best)best={bx:Math.min(940,Math.max(10,cx+11)),by:Math.min(320,Math.max(20,cy-12)),anchor:'start',box:{x:cx+11,y:cy-12,w,h},leader:true};
    placed.push(best.box);labelPos.set(p.id,best);
  }
  const dots=pts.map(p=>{
    const sel=compareIds.includes(p.id),focus=scatterBrand!=='全部'&&p.brand===scatterBrand,dim=scatterBrand!=='全部'&&!focus;
    const cx=X(p.strength).toFixed(1),cy=Y(p.trans).toFixed(1),lp=labelPos.get(p.id);
    const bold=focus||sel||/XTCERA/.test(p.brand);
    const lx=(lp.bx+(lp.anchor==='end'?lp.box.w:lp.anchor==='middle'?lp.box.w/2:0)).toFixed(1);
    return `<g class="pt ${p.region==='中国'?'cn':'os'} ${sel?'sel':''} ${focus?'focus':''} ${dim?'dim':''}" onclick="toggleCompare('${p.id}')"><title>${esc(p.brand+' · '+p.product+'｜'+p.strengthText+'｜'+p.transText)}（点击加入对比）</title>${lp.leader?`<line x1="${cx}" y1="${cy}" x2="${lx}" y2="${(lp.by+8).toFixed(1)}" stroke="#c3c9de" stroke-width=".8"/>`:''}${sel||focus?`<circle cx="${cx}" cy="${cy}" r="${sel?13:11}" fill="none" stroke="currentColor" stroke-width="${focus?2:1.6}" opacity=".4"/>`:''}<circle cx="${cx}" cy="${cy}" r="${sel?8:focus?7.5:6}"/><text x="${lp.bx.toFixed(1)}" y="${(lp.by+11).toFixed(1)}" text-anchor="${lp.anchor}" font-size="10.5" font-weight="${bold?'700':'500'}" fill="${focus||sel?'currentColor':'#546078'}">${esc(shortLabel(p))}</text></g>`;
  }).join('');
  $('#scatter').innerHTML=`<svg viewBox="0 0 960 345" style="width:100%;height:auto" role="img" aria-label="氧化锆产品抗弯强度与透光率分布图"><line x1="70" y1="300" x2="900" y2="300" stroke="#cfd5e6"/><line x1="70" y1="28" x2="70" y2="300" stroke="#cfd5e6"/><line x1="${X(1000)}" y1="28" x2="${X(1000)}" y2="300" stroke="#b9b0f2" stroke-dasharray="4 4"/><line x1="70" y1="${Y(47)}" x2="900" y2="${Y(47)}" stroke="#b9b0f2" stroke-dasharray="4 4"/>${g}<text x="${X(1000)+6}" y="42" fill="#8c7ce0" font-size="11">1000 MPa 高强线</text><text x="878" y="${Y(47)-6}" text-anchor="end" fill="#8c7ce0" font-size="11">47% 高透线</text>${dots}<text x="485" y="340" text-anchor="middle" fill="#788195" font-size="11">抗弯强度（MPa）→</text></svg><div class="scatterLegend"><span><i class="dotCN"></i>国产瓷块</span><span><i class="dotOS"></i>海外瓷块</span><span><i class="dotFocus"></i>聚焦品牌高亮</span><span>虚线为高强 / 高透参考线，圆点越大表示已加入对比</span></div>`;
  $('#scatterMissing').innerHTML=miss.length?`<div class="smRow"><b>未进入定位图（${miss.length} 款 · 厂商未公开完整标称强度或透光率）：</b>${miss.map(p=>`<button class="${compareIds.includes(p.id)?'on':''}" onclick="toggleCompare('${p.id}')">${esc(shortLabel(p))}</button>`).join('')}</div>`:'';
}
function renderCompareTable(){
  const sel=compareIds.map(id=>products.find(p=>p.id===id)).filter(Boolean);
  $('#cmpCount').textContent=sel.length?`已选 ${sel.length} / 4 款`:'最多可对比 4 款';
  $('#cmpClear').style.display=sel.length?'':'none';
  if(!sel.length){$('#cmpTable').innerHTML='<div class="cmpEmpty">从产品卡片、定位图、场景矩阵或加权排行点击「加入对比」，即可生成 16 个维度的横向对照表（含钇含量、认证、系统兼容、烧结时长与加工提示）。</div>';return}
  const maxS=Math.max(...sel.map(p=>p.strength||0)),maxT=Math.max(...sel.map(p=>p.trans||0));
  const dims=[['厂商','vendor'],['地区','region'],['定位','tier'],['晶相体系','system'],['钇掺杂梯度','y2o3'],['抗弯强度','strengthText'],['透光率','transText'],['硬度 / 韧性','hardness'],['烧结工艺','sinter'],['烧结时长','sinterTime'],['系统兼容','open'],['认证 / 合规','cert'],['适应症','indication'],['价格带','price'],['加工提示','tips'],['核心特点 / 来源','feature']];
  $('#cmpTable').innerHTML=`<div class="cmpScroll"><table class="cmpTable"><thead><tr><th>对比维度</th>${sel.map(p=>`<th>${esc(p.product)}<small>${esc(p.brand)}</small></th>`).join('')}</tr></thead><tbody>${dims.map(([label,key])=>`<tr><th>${label}</th>${sel.map(p=>{
    let best=(key==='strengthText'&&maxS>0&&p.strength===maxS)||(key==='transText'&&maxT>0&&p.trans===maxT);
    return `<td class="${best?'best':''}">${esc(p[key]||'—')}${best?' <em>最优</em>':''}${key==='feature'?`<a target="_blank" rel="noopener noreferrer" href="${esc(p.source)}">${esc(p.sourceName)} ↗</a>`:''}</td>`;
  }).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function renderCmpStats(){
  const cn=products.filter(p=>p.region==='中国').length,os=products.length-cn;
  const strong=products.filter(p=>p.strength).sort((a,b)=>b.strength-a.strength)[0];
  const clear=products.filter(p=>p.trans).sort((a,b)=>b.trans-a.trans)[0];
  const fast=products.filter(p=>/40\s*min|45\s*min|4\s*小时|快烧|快速|椅旁/.test((p.sinter||'')+' '+(p.sinterTime||''))).length;
  const stats=[['收录产品',products.length+' 款','覆盖 '+new Set(products.map(p=>p.brand)).size+' 个品牌'],['国产 / 海外',cn+' / '+os,'国产占比 '+Math.round(cn/products.length*100)+'%'],['最高标称强度',strong?.strength+' MPa',strong?.product||''],['最高标称透光',clear?.trans+'%',clear?.product||''],['快烧 / 椅旁方案',fast+' 款','支持 40–90 min 级交付']];
  $('#cmpStats').innerHTML=stats.map(([k,v,s])=>`<div class="statCard"><small>${k}</small><b>${esc(v)}</b><span>${esc(s)}</span></div>`).join('');
}
function renderProducts(){
  if(!products.length)return;
  renderCmpTabs();renderCmpStats();
  $('#prodCount').textContent=`${products.length} 款 · ${new Set(products.map(p=>p.brand)).size} 个品牌`;
  $('#compGuide').innerHTML=[['高强功能','后牙长桥 / 高咬合','优先抗弯强度 ≥1100 MPa 的 3Y 或 4Y 体系，关注长跨度桥与遮盖变色基牙能力'],['美学高透','前牙贴面 / 高美学','优先高透 5Y 与超薄贴面专用瓷块，兼顾微创厚度与对颌牙磨耗'],['全能渐变','全适应证 / 效率','一件瓷块覆盖前后牙，关注强度—透光梯度与快烧曲线匹配'],['快速烧结','椅旁当日 / 快交付','关注 40–90 min 快烧曲线对应的炉型、单位数与厚度限制']].map(([t,title,desc])=>`<button class="guideCard" onclick="guide('${t}')"><small>${title}</small><b>${t} →</b><span>${desc}</span></button>`).join('');
  $('#prodTiers').innerHTML=prodTiers.map(t=>`<button class="${prodTier===t?'on':''}" onclick="prodTier='${t}';renderProducts()">${t}</button>`).join('');
  $('#prodRegions').innerHTML=prodRegions.map(r=>`<button class="${prodRegion===r?'on':''}" onclick="prodRegion='${r}';renderProducts()">${r}</button>`).join('');
  if(!$('#prodSearch').innerHTML){$('#prodSearch').innerHTML=icon('<circle cx="10" cy="10" r="7"/><path d="M15 15L21 21"/>')+'<input type="search" placeholder="搜索品牌、型号、晶相、认证、适应症…">';$('#prodSearch input').oninput=renderProducts}
  const brandNames=[...new Set(products.map(p=>p.brand))];
  $('#prodBrand').innerHTML='<option value="全部">全部品牌</option>'+brandNames.map(b=>`<option value="${esc(b)}" ${prodBrand===b?'selected':''}>${esc(b)}</option>`).join('');
  $('#prodSort').selectedIndex=prodSort;
  let list=prodList();
  renderScatter(list);
  $('#prodGrid').innerHTML=list.map(p=>{
    let sel=compareIds.includes(p.id),sw=p.strength?Math.min(100,p.strength/1500*100):0,tw=p.trans?Math.min(100,p.trans/60*100):0;
    return `<div class="prodCard ${sel?'on':''}"><div class="pTop"><span class="pTag">${esc(p.tier)}</span><span class="pReg ${p.region==='中国'?'cn':''}">${esc(p.region)}</span></div><h3>${esc(p.product)}</h3><div class="pBrand">${esc(p.brand)} · ${esc(p.vendor)}</div><div class="pMetrics"><div class="pMetric"><small>抗弯强度</small><b>${esc(p.strengthText)}</b><i class="bar"><em style="width:${sw}%"></em></i></div><div class="pMetric"><small>透光率</small><b>${esc(p.transText)}</b><i class="bar trans"><em style="width:${tw}%"></em></i></div></div><div class="pInfo"><span>晶相：${esc(p.system)}</span><span>钇梯度：${esc(p.y2o3||'—')}</span><span>烧结：${esc(p.sinter)}</span><span>兼容：${esc(p.open||'—')}</span><span>适应症：${esc(p.indication)}</span></div><p class="pFeat">${esc(p.feature)}</p><div class="pFoot"><a target="_blank" rel="noopener noreferrer" href="${esc(p.source)}">${esc(p.sourceName)} ↗</a><button class="${sel?'on':''}" onclick="toggleCompare('${p.id}')">${sel?'✓ 已加入对比':'+ 加入对比'}</button></div></div>`;
  }).join('')||'<p>没有匹配的产品，换个筛选条件试试。</p>';
  renderCompareTable();renderDecision();renderBrands();renderInsights();
  backTopState();
}

/* ---------- 加权选型评分器 ---------- */
function norm(v,min,max){return v==null?45:Math.max(0,Math.min(100,(v-min)/(max-min)*100))}
function scoreParts(p){
  const st=norm(p.strength,500,1500);
  const tr=p.trans!=null?norm(p.trans,35,60):(p.tier==='美学高透'?72:p.tier==='高强高透'?60:45);
  const s=(p.sinter||'')+' '+(p.sinterTime||'');
  const ef=/40\s*min|15\s*min|4\s*小时|45\s*min/.test(s)?98:/快速|快烧|椅旁|智能烧结/.test(s)?86:/专用/.test(s)?48:58;
  let cov=(p.tier==='全能渐变'?95:p.tier==='高强功能'?80:p.tier==='快速烧结'?70:p.tier==='美学高透'?55:72)+(/全牙弓|长桥|全适应证|多单位/.test(p.indication||'')?5:0);
  let op=(p.open||'').includes('开放')?92:55;if(p.region==='中国')op=Math.min(100,op+5);
  return {st,tr,ef,cov:Math.min(100,cov),op};
}
function totalScore(p){const s=scoreParts(p),w=weights;return (s.st*w.strength+s.tr*w.aesthetic+s.ef*w.efficiency+s.cov*w.coverage+s.op*w.openness)/(w.strength+w.aesthetic+w.efficiency+w.coverage+w.openness||1)}
function setWeight(k,v){weights[k]=+v;renderWeightBox();renderRank()}
function presetWeights(n){
  const map={balance:[4,4,3,4,3],bridge:[5,1,1,5,3],aesthetic:[1,5,2,2,3],speed:[2,2,5,3,5]};
  const a=map[n]||map.balance;['strength','aesthetic','efficiency','coverage','openness'].forEach((k,i)=>weights[k]=a[i]);
  renderWeightBox();renderRank();
}
function renderWeightBox(){
  $('#weightBox').innerHTML=`<div class="line"><h4>权重设置（0–5）</h4><button onclick="presetWeights('balance')">重置默认</button></div>`+weightDefs.map(([k,label,desc])=>`<div class="wRow"><div><b>${label}</b><small>${desc}</small></div><input type="range" min="0" max="5" step="1" value="${weights[k]}" oninput="setWeight('${k}',this.value)"><em>${weights[k]}</em></div>`).join('')+`<div class="wPresets"><span>快速预设：</span><button onclick="presetWeights('bridge')">后牙长桥优先</button><button onclick="presetWeights('aesthetic')">前牙美学优先</button><button onclick="presetWeights('speed')">快烧效率优先</button></div>`;
}
function renderRank(){
  const list=[...products].map(p=>({p,s:totalScore(p),d:scoreParts(p)})).sort((a,b)=>b.s-a.s);
  $('#rankBox').innerHTML=`<div class="line"><h4>综合匹配排行 <small>共 ${list.length} 款 · 按当前权重实时计算</small></h4></div><div class="rankList">`+list.map((o,i)=>`<div class="rankItem"><b>${i+1}</b><div class="rankMain"><div class="rankTop"><strong>${esc(o.p.product)}</strong><span>${esc(o.p.brand)}</span><em>${o.s.toFixed(1)}</em></div><i class="rankBar"><em style="width:${o.s.toFixed(0)}%"></em></i><div class="rankMeta">强度 ${o.d.st.toFixed(0)} · 美学 ${o.d.tr.toFixed(0)} · 效率 ${o.d.ef.toFixed(0)} · 适应症 ${o.d.cov.toFixed(0)} · 兼容 ${o.d.op.toFixed(0)}</div></div><button class="${compareIds.includes(o.p.id)?'on':''}" onclick="toggleCompare('${o.p.id}')">${compareIds.includes(o.p.id)?'✓':'+'}</button></div>`).join('')+'</div>';
}
function renderDecision(){renderWeightBox();renderRank();
  $('#sceneBox').innerHTML=clinicalScenes.map(s=>`<div class="sceneCard"><div class="sceneHead"><span class="sceneTag">${esc(s.id.toUpperCase())}</span><h4>${esc(s.title)}</h4></div><p class="sceneNeed"><b>核心诉求：</b>${esc(s.need)}</p><p><b>选型依据：</b>${esc(s.rationale)}</p><p class="sceneWarn"><b>风险提示：</b>${esc(s.caution)}</p><div class="sceneRecs"><small>推荐系列</small>${s.ids.map(id=>{let p=products.find(x=>x.id===id);return p?`<button class="${compareIds.includes(id)?'on':''}" onclick="toggleCompare('${id}')">${esc(p.product)} <em>${esc(p.brand.split(' ')[0])}</em></button>`:''}).join('')}</div></div>`).join('');
}
function filterBrand(b){prodBrand=b;prodTier='全部';prodRegion='全部';prodSort=0;cmpTabGo('overview');renderProducts();toast(`<b>已筛选品牌</b><br>${esc(b)}`)}
function renderBrands(){
  const cnB=brandProfiles.filter(b=>b.region==='中国').length;
  $('#brandSummary').innerHTML=[['品牌总数',brandProfiles.length+' 个','国产 '+cnB+' · 海外 '+(brandProfiles.length-cnB)],['产品覆盖',products.length+' 款','平均每品牌 '+(products.length/brandProfiles.length).toFixed(1)+' 款'],['国产代表','翔通 / 爱迪特 / 爱尔创','玉汝成 / 德锆美瓷 / 贝施美'],['海外代表','Ivoclar / Dentsply Sirona','Kuraray / VITA / 3M Lava']].map(([k,v,s])=>`<div class="statCard"><small>${k}</small><b>${esc(v)}</b><span>${esc(s)}</span></div>`).join('');
  $('#brandBox').innerHTML=brandProfiles.map(b=>`<div class="brandCard"><div class="brandTop"><span class="pReg ${b.region==='中国'?'cn':''}">${esc(b.region)}</span><h4>${esc(b.brand)}</h4></div><div class="brandPos">${esc(b.position)}</div><dl><dt>渠道模式</dt><dd>${esc(b.channel)}</dd><dt>代表系列</dt><dd>${esc(b.series)}</dd><dt>合规与注册</dt><dd>${esc(b.cert)}</dd><dt>适用场景</dt><dd>${esc(b.fit)}</dd></dl><ul>${b.strengths.map(s=>`<li>${esc(s)}</li>`).join('')}</ul><div class="brandFoot"><a target="_blank" rel="noopener noreferrer" href="${esc(b.site)}">访问厂商官网 ↗</a><button onclick="filterBrand('${esc(b.brand)}')">查看该品牌产品 →</button></div></div>`).join('');
}
function renderInsights(){
  $('#insightBox').innerHTML=insights.map((o,i)=>`<article class="insightCard"><div class="insightHead"><span>${esc(o.tag)}</span><h4>${i+1}. ${esc(o.title)}</h4></div><p class="insightSum">${esc(o.summary)}</p><ul>${o.points.map(t=>`<li>${esc(t)}</li>`).join('')}</ul><div class="insightRefs"><small>延伸阅读：</small>${o.refs.map(r=>`<a target="_blank" rel="noopener noreferrer" href="${esc(r.url)}">${esc(r.name)} ↗</a>`).join('')}</div></article>`).join('');
  $('#glossaryBox').innerHTML=glossary.map(g=>`<div class="glossCard"><b>${esc(g.term)}</b><small>${esc(g.en)}</small><p>${esc(g.desc)}</p></div>`).join('');
}
$('#prodSort').onchange=e=>{prodSort=e.target.selectedIndex;renderProducts()};
$('#prodBrand').onchange=e=>{prodBrand=e.target.value;renderProducts()};

/* ---------------- 更新状态 / 提示 ---------------- */
function clock(){return new Date().toLocaleTimeString('zh-CN',{hour12:false})}
function fmt(ms){let s=Math.ceil(ms/1000);return String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0')}
function toast(html){let t=$('#toast');t.innerHTML=html;t.classList.add('on');clearTimeout(t._t);t._t=setTimeout(()=>t.classList.remove('on'),4200)}
function pushLog(text){logs.unshift({t:clock(),text});logs=logs.slice(0,6);$('#updates>div').innerHTML=logs.map(l=>`<div class="upRec"><span>${l.text}</span><small>${l.t}</small></div>`).join('')}
function setBusy(on){
  busy=on;$('#refreshBtn').disabled=on;
  $('#refreshBtn').innerHTML=on?'↻<span class="bLong">　正在更新…</span><span class="bShort"> 更新中</span>':'↻<span class="bLong">　立即刷新</span><span class="bShort"> 刷新</span>';
  $('.uLive').className='uLive'+(on?' busy':online?'':' off');
  $('#uMode').textContent=on?'正在更新…':(online?'实时接口 · 每 30 分钟':'本地快照');
  $('#uCountdown').textContent=on?'更新中':fmt(Math.max(0,nextAt-Date.now()));
}
function render(d,isOnline){
  lastData=d;online=isOnline;src=d.sources||{};meta=d.meta||window.__SNAPSHOT__?.meta||{};
  rows=Object.values(d.items||{}).map((x,i)=>{let head=zh[x.title]||x.title,text=[head,x.title,x.source,x.code,x.info].join(' ').toLowerCase();return {...x,i,cat:x.cat in names?+x.cat:4,head,text,isNew:isNew(x,d),score:(Date.parse(x.date)||0)/86400000+Object.values(dict).filter(r=>r.test(text)).length*3}});
  buildCover(d);hero(slide);
  $('#rank').innerHTML='<div class="line"><h2><span style="color:#ff6648">'+icon('<path d="M12 2C11 10 3 11 5 17A8 8 0 0 0 20 14L17 8 15 12Q16 6 12 2Z"/>','currentColor')+'</span> 热点排行</h2><span style="display:flex;align-items:center;gap:8px"><button class="rankHeadBtn" onclick="coverRules()">封面规则</button><small>综合热度</small></span></div>'+[...rows].sort((a,b)=>b.heat-a.heat).slice(0,5).map((x,i)=>`<button class="r" onclick="detail(${x.i})"><b>${i+1}</b><span>${esc(x.head)}</span></button>`).join('');
  let bad=Object.values(src).some(x=>x.error)||(isOnline&&Date.now()-Date.parse(d.time)>420000);
  $('#sync').className=bad||!isOnline?'bad':'tick';
  $('#sync').textContent=isOnline
    ?(isMob()?`${bad?'同步异常':'每 30 分钟更新'} · 检查 ${d.time?.slice(11,19)||'—'}`:`${bad?'同步异常':'每 30 分钟自动更新'}　·　上次检查 ${d.time?.slice(11,19)||'—'}`)
    :(isMob()?`本地快照 · ${d.time?.slice(11,16)||'—'}`:`本地快照 · 设置数据源后可实时更新　·　数据时间 ${d.time?.slice(0,16).replace('T',' ')||'—'}`);
  $('#uTotal').textContent=rows.length;
  $('#uTime').textContent=isOnline
    ?(isMob()?'检查 '+(d.time?.slice(11,19)||'—'):'上次检查 '+(d.time?.slice(11,19)||'—'))
    :(isMob()?(d.time?.slice(11,16)||'—'):'快照数据 '+(d.time?.slice(0,16).replace('T',' ')||'—'));
  $('#tags').innerHTML=Object.keys(dict).map(t=>`<button onclick="keyword('${t}')">${t}</button>`).join('');
  const kindCount={};Object.entries(src).forEach(([k,v])=>{let kind=(meta[k]||{}).kind||'其他来源';kindCount[kind]=kindCount[kind]||{src:0,items:0};kindCount[kind].src++;kindCount[kind].items+=v.count||0});
  $('#summary').innerHTML=Object.entries(kindCount).sort((a,b)=>b[1].items-a[1].items).slice(0,8).map(([k,v])=>`<div class="source line">${esc(k)}<small>${v.items} 条 · ${v.src} 源</small></div>`).join('');
  for(const [sel,c] of [['#brief',4],['#company',5],['#policy',6],['#products',1]])$(sel).querySelector('div').innerHTML=rows.filter(x=>x.cat===c).sort(byPub).slice(0,5).map(x=>`<button class="m" onclick="detail(${x.i})">${esc(x.head)}${x.isNew?' <span class="newTag">NEW</span>':''}<small>${esc(x.source)}　·　${dateLabel(x)}</small></button>`).join('')||'<p>暂无内容</p>';
  renderCatCards();renderViews();draw();
}

/* ---------------- 核心：一次完整的信息更新 ---------------- */
let syncFail=false;
function fetchT(url,ms){
  const ctl=new AbortController(),tm=setTimeout(()=>ctl.abort(),ms);
  return fetch(url,{cache:'no-store',signal:ctl.signal}).finally(()=>clearTimeout(tm));
}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function refresh(manual){
  if(busy)return;
  setBusy(true);lastLoad=Date.now();
  const ep=endpoints(),prev=new Set(rows.map(x=>x.url));
  let result=null,d=null,ok=false,err='';
  try{
    if(ep.feed){
      // ① 先请求更新接口：快照新鲜时约 0.5 秒返回；过期时服务端会实时采集后再返回（约 4~20 秒）
      for(let i=0;i<2&&!ok;i++){
        try{
          const u=await fetchT(ep.update+'?r='+Date.now().toString(36)+Math.random().toString(36).slice(2)+(manual?'&manual=1':''),i?(IS_APP?7000:24000):(IS_APP?4500:15000));
          if(u.ok){
            result=await u.json();
            d=result&&result.ok&&result.data&&result.data.items&&Object.keys(result.data.items).length?result.data:null;
            if(d){render(d,true);ok=true;break;}
          }
        }catch(e){err=e&&e.name==='AbortError'?'timeout':(e&&e.message||'network');}
      }
      // ② 更新接口不可用时，回退到只读聚合接口（边缘缓存 15 秒，通常 0.3 秒返回最新快照）
      for(let i=0;i<2&&!ok;i++){
        try{
          const r=await fetchT(ep.feed,IS_APP?5000:10000);
          if(r.ok){d=await r.json();if(d&&d.items&&Object.keys(d.items).length){render(d,true);ok=true;break;}}
        }catch(e){err=e&&e.name==='AbortError'?'timeout':(e&&e.message||'network');}
        if(i===0)await sleep(1200);
      }
      // ③ App 壳兜底：接口不可达（如网络限制）时，依次尝试公开快照镜像，仍保持 30 分钟节奏自动更新
      if(!ok&&IS_APP){
        for(const m of APP_MIRRORS){
          try{
            const r=await fetchT(m+(m.includes('?')?'&':'?')+'t='+Date.now().toString(36),9000);
            if(r.ok){const j=await mirrorJson(r);if(j&&Object.keys(j.items).length){d=j;render(d,true);ok=true;break;}}
          }catch(e){}
        }
      }
    }
  }catch(e){err=e&&e.message||'network'}
  const addedList=ok?rows.filter(x=>!prev.has(x.url)):[];
  const added=addedList.length;
  // 本次各板块新增条数（用于提示与板块卡片角标，确保每个板块的更新都可见）
  const byCat={};addedList.forEach(x=>{byCat[x.cat]=(byCat[x.cat]||0)+1});
  lastByCat=byCat;
  const catText=Object.keys(byCat).sort((a,b)=>a-b).map(c=>`${names[c]||'资讯'} +${byCat[c]}`).join(' · ');
  const backend=result?.added??0;
  lastAdded=added;$('#uAdded').textContent=added;
  if(ok){syncFail=false;nextAt=Date.now()+CYCLE;if(added)renderCatCards()}
  else if(ep.feed){syncFail=true;nextAt=Date.now()+20000}   // 接口异常：保留当前已渲染数据，20 秒后自动重试
  else nextAt=Date.now()+CYCLE;
  setBusy(false);
  if(syncFail){
    const sy=$('#sync');if(sy){sy.className='bad';sy.textContent=isMob()?'接口异常 · 自动重试中':'接口连接暂时失败 · 已保留数据，20 秒后自动重试'}
    $('#uMode').textContent=isMob()?'接口异常 · 重试中':'实时接口 · 连接失败，重试中';
    pushLog('接口暂时无法连接'+(err?'（'+esc(err)+'）':'')+' · 已保留当前数据 · 20 秒后自动重试');
    if(manual)toast('<b>接口连接失败</b><br>已保留当前内容，20 秒后自动重试。若持续失败请检查网络或稍后再试。');
    return;
  }
  if(ok){
    const fail=(result?.failed||[]).length;
    const mode=result?.mode||'';
    pushLog(mode==='inline'
      ? `实时采集 ${result?.checked||Object.keys(src).length} 个来源 · 快照 ${d.time?.slice(11,19)||'—'} · 新增 <b>${added}</b> 条${catText?`（${catText}）`:''}`
      : `快照 ${d.time?.slice(11,19)||'—'} · 刚刚已采集过 · 新增 <b>${added}</b> 条${catText?`（${catText}）`:''}`);
    const failTip=fail?`<br>${fail} 个来源采集失败，已保留上次成功数据`:'' ;
    const catTip=catText?`<br>${catText}`:'';
    if(added>0)toast(`<b>✓ 更新完成</b><br>本次新增 <b>${added}</b> 条资讯${backend>added?`（服务端本轮采集 ${backend} 条）`:''}，共 ${rows.length} 条。${catTip}新增条目已标 <b>NEW</b>。${failTip}`);
    else if(manual)toast(mode==='inline'
      ? `<b>✓ 已是最新</b><br>刚刚实时检查了全部 ${result?.checked||Object.keys(src).length} 个数据源，暂无新增条目。共 ${rows.length} 条，快照时间 ${d.time?.slice(11,19)||'—'}。${failTip}`
      : `<b>✓ 已是最新</b><br>30 分钟内已自动采集，暂无新增条目。共 ${rows.length} 条，快照时间 ${d.time?.slice(11,19)||'—'}。${failTip}`);
  }else{
    pushLog('本地快照已检查（未配置线上接口）');
    if(manual)toast('<b>当前为本地快照</b><br>点「⚙ 数据源设置」填入已部署的 /api/feed 地址，即可每 30 分钟联网更新。');
  }
}
/* 每秒推进倒计时，到点自动触发更新 */
function tick(){
  const left=Math.max(0,nextAt-Date.now());
  if(!busy)$('#uCountdown').textContent=fmt(left);
  if(left<=0&&!busy)refresh(false);
}
/* 页脚：本站已稳定运行时长（从 2026-12-01 14:30 建站起算） */
function uptimeText(){
  let s=Math.max(0,Math.floor((Date.now()-SITE_START)/1000));
  const d=Math.floor(s/86400);s-=d*86400;
  const h=Math.floor(s/3600);s-=h*3600;
  const m=Math.floor(s/60);s-=m*60;
  return '本站已稳定运行 '+d+' 天 '+h+' 小时 '+m+' 分 '+s+' 秒';
}
function tickUptime(){const el=$('#uptime');if(el)el.textContent=uptimeText()}

/* 悬浮返回顶部：滚动超过 420px 出现，外圈进度环显示阅读进度 */
function toTop(){scrollTo({top:0,behavior:'smooth'})}
function backTopState(){
  const btn=$('#backTop'),y=scrollY,h=document.documentElement.scrollHeight-innerHeight;
  if(!btn)return;
  btn.classList.toggle('on',y>420);
  btn.style.setProperty('--prog',(h>0?Math.min(1,Math.max(0,y/h)):0).toFixed(3));
}
addEventListener('scroll',backTopState,{passive:true});
addEventListener('resize',()=>{
  backTopState();
  if(isMob()!==mobLast){          // 跨越 820px 断点：关闭抽屉、切换提示文案并重排状态条
    mobLast=isMob();closeMenu();syncHints();
    if(lastData)render(lastData,online);
  }
});
addEventListener('keydown',e=>{if(e.key==='Escape')closeMenu()});

input.oninput=$('#order').onchange=()=>{limit=12;draw()};
siteInput.oninput=renderSites;
addEventListener('online',()=>{if(Date.now()-lastLoad>15000)refresh(false)});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&Date.now()-lastLoad>60000)refresh(false)});
render(window.__SNAPSHOT__||{items:{},sources:{},time:''},false);
if(location.hash==='#sites')sitesPage();
else if(location.hash==='#compare')comparePage();
else if(location.hash.startsWith('#cmp/'))comparePage(location.hash.slice(5));
else if(location.hash.startsWith('#cmpTab='))comparePage(location.hash.slice(8));
else if(location.hash.startsWith('#cmp=')){
  compareIds=location.hash.slice(5).split(',').filter(id=>products.some(p=>p.id===id)).slice(0,4);
  comparePage();
}
else if(location.hash==='#sources')sources();
else if(/^#cat\d+$/.test(location.hash))choose(+location.hash.slice(4));
setBusy(false);
pushLog('页面已加载 · 内置 '+rows.length+' 条快照');
backTopState();
tickUptime();
refresh(false);                 // 启动即拉取一次实时数据
setInterval(tick,1000);         // 倒计时 + 每 30 分钟自动更新
setInterval(tickUptime,1000);   // 页脚稳定运行时长每秒刷新
setInterval(()=>{if(view==='feed')hero(slide+1)},7000);
