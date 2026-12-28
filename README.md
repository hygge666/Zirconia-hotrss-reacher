# 瓷研社 · 口腔产业链与牙科陶瓷资讯站

由原「开发新软件项目」基础网站完善而来：**Vercel 可部署 + 双击 HTML 即可查看 + 每 5 分钟数据更新 + 7 类资讯分类 + 191 个口腔产业链站点导航 + 30 款主流氧化锆竞品深度分析 + 热度动态封面 + 悬浮返回顶部**。

## 一句话架构

前端是纯静态文件（无构建步骤），数据既可以来自内置的 `data.js` 快照（`file://` 直接打开），也可以来自 Vercel Python Functions 提供的 `/api/feed`（联网部署时自动切换）；采集器 `collector.py` 聚合 28 个数据源，通过 `/api/cron` 定时或惰性触发，结果写入 Upstash Redis 实现跨实例持久化。

## 三种使用方式

### 1. 双击 `index.html`（零部署）

直接用浏览器打开 `public/index.html`：内置 **627 条**真实采集快照（材料产品 / 学术论文 / 专利技术 / 行业资讯 / 企业动态 / 政策监管 / 展会数据）、中文编译标题、36 张主题配图、**191 个产业链站点**与 **30 款主流氧化锆竞品数据**，全部可浏览、搜索、收藏与筛选。此模式下为「本地快照」状态条，联网接口不可达时自动保持离线可用。

支持 URL 锚点直达：`#sites`（产业链站点）、`#compare`（竞品分析）、`#cmp/decision` / `#cmp/brands` / `#cmp/insights`（竞品分页）、`#cmp=xtcera-3dml,aidite-3dpro,ivoclar-prime`（直达指定产品横向对比）、`#sources`（数据来源弹窗）、`#cat5`（企业动态，1~7 对应各分类）。

### 2. 部署到 Vercel

```bash
# 方式 A：CLI
npm i -g vercel && vercel --prod
# 方式 B：把本目录推送到 Git 仓库，在 Vercel 控制台 Import Project（Framework 选 Other）
```

> **Vercel 新版 Python 运行时**（2025 起）按 WSGI/ASGI 单个入口识别 Python 项目，旧式 `api/xxx.py` + `class handler(BaseHTTPRequestHandler)` 会被拒绝并报 `PYTHON_ENTRYPOINT_NOT_FOUND`。因此本项目采用官方推荐结构：后端为单个 Flask 应用 **`app.py`（导出 `app`）**，前端静态文件全部位于 **`public/`**，由 Vercel 的 Flask 框架预设自动托管。

`public/` 下静态文件自动作为站点发布（`/index.html`、`/assets/*`、`/data.js`）；`app.py` 中的路由成为同一个 Serverless Function：`/api/feed`（聚合 JSON，超过 285 秒惰性刷新）、`/api/update`（立即刷新，返回新增条数）、`/api/cron`（定时采集，CRON_SECRET 鉴权）、`/api/health`（健康检查）。依赖由 `requirements.txt` 安装（requests、beautifulsoup4、flask），无需任何构建命令。

**建议配置的环境变量**（Vercel → Project Settings → Environment Variables）：

| 变量 | 说明 |
| --- | --- |
| `UPSTASH_REDIS_REST_URL` | Upstash Redis REST 地址（免费额度足够），用于跨实例持久化采集结果；也兼容 `KV_REST_API_URL` |
| `UPSTASH_REDIS_REST_TOKEN` | 对应令牌；兼容 `KV_REST_API_TOKEN` |
| `CRON_SECRET` | 16 位以上随机字符串，Vercel 会以 `Authorization: Bearer <值>` 调用定时任务 |

未配置 Redis 时站点仍可运行：以 `data/snapshot.json` 为基线，每次请求 `/api/feed` 若发现数据超过 285 秒则即时采集，但结果只在当前函数实例内存中生效。

**若要求部署后严格按 5 分钟稳定更新，需满足两项前提**：
1. **配置 Upstash Redis**（免费额度足够）：Vercel Serverless 是按需拉起、多实例隔离的，没有共享存储时每次采集结果可能随实例销毁而丢失，导致下次访问看到的仍是旧基线；配置 Redis 后 5 分钟采集结果跨实例持久化。
2. **选择定时触发方式**：Hobby 计划的原生 Cron 仅支持每天一次（Pro 才支持 `*/5 * * * *`，对应 `vercel.pro.json`）；Hobby 请使用 `.github/workflows/refresh.yml` 每 5 分钟调用 `/api/cron`，或依靠打开页面时前端每 5 分钟的主动采集。两者配合即可实现无人访问时也按 5 分钟更新。

Vercel 函数时长上限：Hobby 默认 300 秒，`vercel.json` 配置的 `maxDuration: 60` 完全覆盖单次约 14 秒的采集耗时。

### 3. 本地起服务

```bash
cd public && python -m http.server 8765   # 浏览 http://127.0.0.1:8765（前端静态目录在 public/）
python scripts/refresh_snapshot.py        # 可选：抓取最新数据并重建 public/data.js / data/snapshot.json
```

## 每 5 分钟更新 + 信息更新功能

| 功能 | 位置 | 行为 |
| --- | --- | --- |
| **5 分钟倒计时** | 顶部更新条「距下次自动刷新 `04:59`」 | 每秒递减；归零自动执行一次完整更新并重置为 05:00 |
| **↻ 立即刷新** | 顶部更新条 / 更新记录侧栏 / 数据来源弹窗 | 立即调用 `/api/update` 触发服务端采集，再拉 `/api/feed` 重渲染 |
| **本次新增 / 资讯总量** | 顶部更新条 | 刷新后与上一轮 URL 集合做差，显示真实新增条数与总条数 |
| **NEW 角标** | 列表、速览栏、详情弹窗 | 首次收录时间落在最近一轮（5 分钟内）的条目打上红色 NEW |
| **更新记录** | 右栏 | 记录最近 6 次检查：检查了几个来源、新增几条、是否有源异常，带时间戳 |
| **toast 更新提示** | 右下角 | 「更新完成，本次新增 N 条」/「已是最新」/「接口失败已回退快照」 |
| **⚙ 数据源设置** | 顶部更新条 | 双击 HTML 时填入已部署的 `/api/feed` 地址，本地也能每 5 分钟联网更新；存 localStorage |
| **状态灯** | 更新条左侧 | 绿色=实时接口、橙色=本地快照、闪烁=正在更新 |

页面切回前台时若距上次检查超过 5 分钟，会自动补一次刷新。

> **重要区分：每秒只递减倒计时显示，绝不每 5 秒采集数据。** `app.js` 中 `CYCLE=300000`（300 秒 = 5 分钟）控制采集周期，`setInterval(tick,1000)` 只负责每秒更新倒计时文本；服务端 `collector.update()` 默认 `max_age=285` 秒防抖，保证 5 分钟内不会重复采集，到点才真正执行 27 个活跃源的增量采集（本地实测约 14 秒完成）。其中 3 个静态目录源（爱迪特产品目录、Ivoclar 产品页、Europe PMC 历史专利）按日检查，1 个手工专利源不参与实时采集，其余 23 个资讯/论文源严格按 5 分钟采集。

### 四重触发机制

| 机制 | 适用 | 说明 |
| --- | --- | --- |
| **前端倒计时主动刷新** | 所有部署 | `app.js` 的 `tick()` 每秒推进，到点调用 `refresh()` → `/api/update`（真采集）→ `/api/feed`（真渲染） |
| `/api/feed` 惰性刷新 | 所有部署 | 接口发现数据超过 285 秒即触发一次增量采集（`ensure_fresh`） |
| Vercel 原生 Cron | Pro / Enterprise | 把 `vercel.pro.json` 复制覆盖 `vercel.json`，即每 5 分钟调用 `/api/cron` |
| GitHub Actions | Hobby（推荐） | `.github/workflows/refresh.yml` 每 5 分钟调用 `/api/cron`，配置仓库 Secrets：`SITE_URL`、`CRON_SECRET` |

`/api/update` 是公开端点（不需要 `CRON_SECRET`），带 60 秒防抖，返回 `added` / `failed` / `checked` / `time` / `total`；`/api/cron` 保留密钥鉴权，供服务端定时调用。

> 注意：Vercel Hobby 计划的 Cron Jobs 只允许每天一次，因此默认 `vercel.json` 不含 `crons`；Hobby 请用 GitHub Actions 方案。参考：https://vercel.com/docs/schedules/cron-jobs/usage-and-pricing

采集内部有防重入设计：285 秒内重复调用自动跳过，分布式 Redis 锁（100 秒租约）避免多实例并发重复采集；单个来源失败保留上次成功数据并在「数据来源」弹窗标注。

## v4 规划与内容升级

### 1. 新增 7 类资讯分类与导航栏

顶部导航扩展为：`首页 · 材料产品 · 学术论文 · 专利技术 · 行业资讯 · 企业动态 · 政策监管 · 展会数据 · 产业链站点 · 竞品分析`，并保留「我的收藏」；首页新增 7 张分类速览卡（实时显示条数），右侧新增「企业动态与投融资」「政策与监管」速递栏，热门关键词扩充至 17 个。首页封面由热度算法动态生成，随每 5 分钟采集自动更新（详见下文 v5 升级）。

`collector.py` 中的 `classify()` 按标题规则自动归类：展会/会议/榜单 → 展会数据，药监局/集采/指导原则/标准 → 政策监管，融资/并购/上市/合作 → 企业动态，新品/瓷块/材料 → 材料产品。

### 2. 依据两份 PDF 新增的资讯来源

| 来源 | 类型 | 内容 |
| --- | --- | --- |
| **好的牙**（dentalgoodnews.cn） | 中文深度新媒体 | 产业政策、行政处罚案例、投融资、并购、企业动态、产业数据（首页结构化抓取，单次 73 条） |
| **口腔文化网**（zgkqwh.com） | 中文综合门户 | RSS：口腔内参、器械获批、行业关注、专家视点 |
| **中华口腔医学会**（cndent.com） | 权威学术组织 | RSS：学会通知、学术会议、行业标准与政策规划 |
| **山东沪鸽**（hugedental.cn） | 厂商资讯 | RSS：齿科材料、粘接与冠桥修复资讯 |
| **Dental Asia** | 亚洲行业媒体 | RSS：亚洲牙科企业动态、市场与展会报道 |
| **AO 骨整合学会**（osseo.org） | 国际学术组织 | RSS：种植共识、JOMI 论文与行业播客 |
| **Dental Tribune · 新闻** | 国际媒体 | RSS：全球牙科新闻与临床技术动态 |
| **Google News 三组新增主题** | 主题聚合 | 中文口腔产业（获批/融资/集采/义齿加工）、国际企业动态（并购/合作/FDA）、政策与展会（IDS/市场报告） |

原有 Europe PMC 论文/历史专利、Dental Tribune 站内检索、爱迪特产品目录、Ivoclar 产品页、中国专利手工精选及 5 组 Google News 主题、Dental Products Report、Dental News、Dentistry UK、Dentistry Today 均保留并纳入统一调度。采集结果附带 `meta` 来源元数据，来源弹窗按「学术检索 / 行业媒体 / 深度新媒体 / 厂商官网 / 学术组织 / 主题聚合」等分组展示，并附官网入口与地区标签。

### 3. 产业链站点目录（21 → 191 个）

依据《义齿口腔企业最新动态》中的 115 家产业链企业、《口腔行业平台的最新资讯》中的 24+ 资讯/学术/展会平台，补充主流氧化锆材料及上游粉体厂商，与原 21 个站点合并去重，重构为 6 大分类：

- **上游材料（82）**：翔通光电 XTCERA、江西德锆美瓷、爱迪特、爱尔创、国瓷材料、玉汝成、贝施美、美亚光电、铖联激光、时代天使、东曹 Tosoh、第一稀元素 DKKK、京瓷、Sagemax、Dental Direkt、Metoxit、BEGO、Ivoclar、登士柏西诺德、士卓曼、KATANA、VITA、GC、松风、现代牙科集团旗下各区域品牌等
- **中游渠道（18）**：福科斯、国药器械、上药控股、九州通、康怡、华聚，以及 Henry Schein、Patterson、Benco、Burkhart 等国际分销商
- **下游诊所（25）**：通策医疗、拜博、瑞尔、美维、可恩、赛德阳光，以及 Aspen Dental、Heartland Dental、Dentalcorp、Bupa Dental Care 等
- **行业媒体（25）**：Dental Tribune 中国、好的牙、口腔文化网、开立特、KQ88、中华牙科网、动脉网、Dental Economics、Dentaltown、Dental Asia 等
- **学术期刊（33）**：中华口腔医学会、JADA、BDJ、JDR、AO、Europe PMC、PubMed、Google Patents，**MDPI**（含 Dentistry Journal / JCM / Materials）、**ScienceDirect**（含 Dental Materials / Journal of Dentistry / JPD）、Springer Nature、BMC Oral Health、Wiley Online Library、COIR、PubMed Central、Cochrane、Frontiers、Nature、The Lancet、NEJM、JAMA、Web of Science、Scopus、J-STAGE DMJ、Quintessence、中国知网 CNKI、万方、维普、中华医学会杂志社
- **监管展会（8）**：NMPA、ISO、ADA、FDI、IDS、CDS、医疗器械创新网、中国医疗器械行业协会

站点页新增「上游材料 → 中游渠道 → 下游诊所」产业链流程图、三类支持平台入口、分类计数、中国/海外地区筛选与全文检索。

### 4. 竞品分析导航（v6：翔通全系 + 定位图升级）

顶部导航为「**竞品分析**」（`#compare`），数据独立维护在 `products.js`，收录 **14 个品牌 / 30 款主流氧化锆瓷块**（国产 17、海外 13）。其中翔通光电 XTCERA 按官方 2026 产品目录补齐为 **6 款**：

- **XTCERA 3D Multilayer**：600–1250 MPa、43%–55%、≥1200–1350 HV，CE 0197 / FDA 510(k)
- **XTCERA 3D-ML Fast**：27 分钟超快烧结，750–950 MPa、46%–55%，面向椅旁即刻修复
- **XTCERA Smile 15°**：650–900 MPa、49%–55%、≥1250 HV，日本粉体 15° 美学渐变
- **XTCERA SHT Multilayer**：1050 MPa、47%、≥1300 HV
- **XTCERA HT Pre-shaded**：最高 1250 MPa、43%，长桥 / 全牙弓 / 种植桥高强预着色
- **TT Air 贴面氧化锆**：60% 高透、最高 650 MPa，最薄 0.1 mm 超薄贴面

其余产品：爱迪特绚彩 3D Pro zir / 3D Pro zir MAX、爱尔创魅影全能型 / 功能型 / 瓷倍健 ST-ML / 玉瓷 TT-MT-ML、玉汝成东玉 / 3D 极速快烧、德锆美瓷 3D Pro / SHTML、贝施美 TT 特透铂晶瓷，以及 Ivoclar ZirCAD Prime / MT Multi、Cercon yo ML / ht ML / xt ML、KATANA YML / UTML、VITA YZ XT、NexxZr T、Ceramill Zolid Gen-X、Prettau 4、Lava Frame / Plus 等。

页面分为 4 个分析分页：

1. **产品库与横向对比**：5 张统计卡、4 类选型速查卡、**升级版「强度 × 透光率」SVG 定位图**、多维筛选排序、产品卡片（含钇掺杂梯度与系统兼容字段），以及最多 4 款产品的 **16 维横向对比台**（厂商/地区/定位/晶相/钇梯度/强度/透光/硬度/烧结/烧结时长/系统兼容/认证/适应症/价格带/加工提示/核心特点，自动标出最优值）。支持 `#cmp=产品ID1,产品ID2` 直达指定组合。
   - **定位图 v6**：20 款有公开标称值的产品全部显示标签并做碰撞避让（引线连接），翔通 6 款中文标签加粗显示；图表上方新增「品牌聚焦」芯片条（翔通光电 XTCERA 置顶）与「一键对比翔通 4 款」按钮，聚焦品牌高亮、其余淡出；图下方列出 10 款未公开完整标称值的产品，可直接点击加入对比。
2. **选型评分与临床场景**：5 维度可调权重评分器（强度/美学/效率/适应症/开放兼容，含 4 组快速预设与实时综合排行），以及 **8 类临床场景选型矩阵**（前牙超薄贴面、前牙单冠、后牙单冠、3–4 单位桥、长桥/全牙弓、种植上部、变色基牙、椅旁当日修复），每类给出推荐系列、选型依据与风险提示（已补入翔通 3D-ML Fast / Smile 15° / HT / TT Air）。
3. **品牌与市场格局**：14 个品牌档案，涵盖市场定位、渠道模式、代表系列、合规注册、核心优势、适用场景与官网入口，可一键筛选该品牌产品（翔通档案已更新为 6 款 650–1250 MPa / 43%–60% 全系）。
4. **技术趋势与洞察**：7 篇专题（3Y/4Y/5Y 强度—透光权衡、多层渐变三条工艺路线、低温老化 LTD、快烧边界、粘接调𬌗操作、集采与合规、采购 8 项核查），附 MDPI / ScienceDirect / PMC / Cochrane / ISO / NMPA 等权威延伸阅读，以及 9 条术语速查。

> 参数取自厂商公开规格与文献，可视化排序用标称代表值，不同测试标准与厚度下数值不可直接等同；认证、兼容与加工提示为公开资料定性整理，临床选型请以最新说明书与注册证为准。

### 4.1 悬浮返回顶部按钮（v6 新增）

右下角新增固定返回顶部按钮：延续品牌紫渐变（`#6953e7 → #9c8bff`）圆形按钮 + 白色上箭头图标，外圈为阅读进度环（随滚动位置实时填充），悬停时上浮并显示「返回顶部」气泡提示，键盘聚焦有可见描边；滚动超过 420px 自动淡入上滑，移动端自动收窄并隐藏气泡，遵循 `prefers-reduced-motion`。

### 4.2 手机端体验优化（v7 新增，桌面端不受影响）

针对「手机打开导航遮挡过多」的问题，在 `≤820px` 断点内重排顶栏与首屏控件，桌面端样式一行未改：

- **顶栏精简为 56px 单行**：LOGO + 搜索框（自适应宽度，占位文案缩短为「搜索资讯」）+ 收藏图标 + 菜单按钮；原来那一行 11 项的横向滚动导航不再挤在页面上。
- **抽屉导航**：点右上角按钮从右侧滑出（`min(86vw, 340px)`），内含 8 个资讯分类（带实时条数）、我的收藏、产业链站点、竞品分析，底部常驻「数据来源 / 数据源设置」；支持遮罩点击、Esc、选中即关闭，打开时锁定页面滚动，选中项高亮。
- **更新状态卡压成两行**：第一行「模式 + 时间 + 下次采集倒计时」，第二行「本次新增 / 资讯总量 + 刷新 / 设置（短文案）」；「距下次 5 分钟采集」在手机上显示为「下次采集」并保留 `title` 说明，倒计时仍是 5 分钟周期。
- **7 张分类速览卡改为横向滑动条**（132px 宽卡片，右侧露出半张提示可滑），取代原来的 4 行网格。
- **其他**：状态行缩为 40px 并改用短文案；标题行允许换行避免计数挤压；`html,body` 禁止横向溢出；跨越 820px 断点（如旋转屏幕）时自动关闭抽屉并重排文案。

效果：390px 宽首屏控件占用从约 579px 降到约 300px，首屏即可看到动态封面与热点排行。

### 5. 首页热度动态封面（v5 新增）

首页封面不再是固定 4 条标题匹配，而是随 **每 5 分钟采集**自动重算并轮播（最多 6 张）：

- **第 1 张「本次采集主推」**：从本次新增条目中按热度选出最高者（无新增时取当前热度最高），每次采集后自动刷新并显示「封面随 5 分钟采集同步（HH:MM:SS）」。
- **第 2 张「今日热度主推」**：按日期从前 10 位候选中确定性选取并缓存于 `localStorage`，当天保持稳定，实现「每日热度最高推广」。
- **其余「热点推荐」**：按综合热度补足，7 秒自动轮播，支持圆点/箭头手动切换与「封面规则」弹窗查看评分构成与当前封面列表。

热度评分组成：发布时效（最高 38）＋ 本次采集新增（+30）＋ 收录时效（最高 10）＋ 主题关键词匹配（最高 30，含氧化锆/渐变/烧结/透光/获批/集采/融资/新品/展会等）＋ 分类权重（材料产品与企业动态 14 分、行业资讯与政策 12 分）＋ 权威产业来源加权（+4）。热点排行同步改用同一热度口径。

### 5.1 全站来源日期统一到具体某一天（v8 新增）

针对「材料产品等栏目大量显示日期未标注」的问题，从采集端到前端统一了口径，全站不再出现「日期未标注」：

- **统一的日期归一化**：新增 `norm_date()` / `pub_date()`，把 `2026-12-28`、`2026/12/28`、`2026年12月28日`、好的牙列表里的 `02/062026`、RSS 的 RFC 822 时间与「昨天 / 3 天前」等写法统一转成北京时间 `YYYY-MM-DD`；学术论文同时兼容 `firstPublicationDate` 与 `electronicPublicationDate`，RSS 兼容 `pubDate` / `dc:date` / `atom:published`。
- **好的牙改为进详情页取真实发布日**：其首页绝大多数卡片本身不渲染时间（站点模板如此）。采集器对缺日期的卡片并发访问详情页，解析「发表时间：YYYY-MM-DD」（并发 4、失败重试并退避，避免触发站点限流）；抓到的真实日期写入快照后，下一轮采集直接复用，不再重复请求详情页。
- **厂商产品目录的兜底**：爱迪特、Ivoclar 等产品详情页本身不标发布日，采集端用「首次收录日期」补足到具体某一天并写入 `dateEst` 标记；之后任意一轮抓到真实发布日会自动覆盖并取消标记。
- **合并保护**：`merge()` 中已有的真实日期不会被新一轮的空日期覆盖；每轮结束前对所有条目做兜底校验，保证 `date` 永远是合法的 `YYYY-MM-DD`。
- **前端统一展示**：新增 `dateISO / dateLabel / dateDetail`，列表、动态封面、封面规则、侧栏速递、详情弹窗全部走同一套格式；真实发布日期直接显示（如 `2026-12-28`），收录日显示为 `2026-12-27` + 「收录」小标签并在悬停提示说明，详情弹窗标注「来源页未标注发布日，按首次收录日期展示」；排序新增收录时间兜底，避免空日期造成顺序错乱。
- **本地回填脚本**：`scripts/backfill_dates.py` 可在不重跑全量采集的情况下补抓好的牙缺失日期（`--all` 则等同 `refresh_snapshot.py`）。

### 6. 数据更新结果

最近一次采集时间 **2026-12-28 17:03:19（北京时间）**：快照 **627 条**，28 个采集源（27 个活跃源）。`data/snapshot.json` 与 `data.js` 已同步重建。

日期覆盖：**627 / 627 条全部为具体某一天（YYYY-MM-DD）**，无「日期未标注」。其中 567 条为来源页真实发布日；60 条为收录日占位（52 条好的牙条目因站点短时限流暂未取到详情页日期、8 条厂商产品目录页本身不标发布日），前端均带「收录」小标签区分，下一轮采集或执行 `python scripts/backfill_dates.py` 会继续自动补抓并升级为真实发布日。

> 说明：Google News RSS 在本机代理环境下超时（部署到 Vercel 后通常可用），Dental News 触发站点验证码、Dentistry Today 返回 403；以上失败源均保留上次成功数据并在「数据来源」中标注，不影响其余正常源的实时更新。

## 目录结构

```
public/index.html   # 双击即可查看的首页（分类速览 / 动态封面 / 产业链站点 / 竞品分析视图）
public/app.css / public/app.js  # 样式与逻辑（8 类资讯 + 2 个功能导航、热度动态封面、产业链图谱、竞品深度分析、5 分钟倒计时、来源分组）
public/data.js      # 内置快照（window.__SNAPSHOT__，含 sources / meta / cats）
public/zh.js / public/sites.js  # 中文编译标题 / 191 个产业链站点库（含 33 个学术期刊与数据库）
public/products.js  # 14 个品牌 / 30 款氧化锆竞品参数、短标签、品牌档案、8 类临床场景、7 篇技术洞察、术语表
public/assets/      # 36 张主题配图（webp）
data/snapshot.json  # Python 侧基线快照（随函数打包）
collector.py        # 采集核心：28 源聚合、7 类自动分类、Redis 持久化
app.py              # Vercel Flask 单入口：/api/feed、/api/update、/api/cron、/api/health
vercel.json         # 部署配置（app.py 入口、maxDuration 60、excludeFiles）
vercel.pro.json     # Pro 计划：追加每 5 分钟 Cron
requirements.txt    # Python 依赖（requests / beautifulsoup4 / flask）
.github/workflows/refresh.yml  # Hobby 的 5 分钟替代方案
scripts/refresh_snapshot.py   # 本地重建静态快照
scripts/backfill_dates.py     # 回填来源日期（补抓住日期的详情页发布日期）
```

## 说明

- 快照中的条目均来自真实采集结果，产业链站点库为官网导航信息，不虚构新闻与产品发布。
- PDF 资料中部分链接标注“无”或已失效，已剔除或替换为对应官网；个别历史资料链接在站点简介中注明待核验。
- 热点排序按发布日期与主题匹配度计算，不代表真实阅读量；主题配图来自 Dental Tribune 与 Ivoclar，仅作示意。
