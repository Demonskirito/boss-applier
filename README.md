# Boss 直聘自动投递助手

一个**个人自用**的 Boss 直聘投递工具：按你的求职画像搜索岗位、自动筛选、模拟真人节奏发起沟通，带去重、限额、风控暂停和桌面界面。

只做 Boss 单平台，砍掉了多平台、Web 后台、AI 打分等不需要的部分，保留最关键的防封策略和去重逻辑。

---

## ⚠️ 免责声明（务必先读）

- 本项目是**浏览器自动化模拟点击**，不是 Boss 官方接口。平台条款通常不允许此类操作，存在**封号/降权风险**。请仅用于你自己的账号，控制频率，不要滥用。
- 作者不对使用本项目造成的账号处罚、数据损失或任何其他后果负责。
- Boss 页面结构和内部接口会随时变更，本项目可能随时失效，需要使用者自行维护。
- 登录 Cookie、简历信息均存储在本地，**不要提交到 Git，不要分享给他人**。

---

## 功能特性

- **搜索与筛选**：多关键词搜索，按薪资下限、HR 活跃度、排除词、公司黑名单预筛选。
- **高效抓取**：直接调用 Boss 站内 `joblist.json` 接口批量取数（薪资明文，不受字体加密影响），接口不可用时自动回退到页面解析。
- **真人节奏**：随机投递间隔 + 阶段性休息，实测可显著降低验证码触发概率。
- **安全止损**：出现验证码立刻停止本轮；已投岗位用「公司+岗位名」去重，不会重复打扰同一 HR。
- **双端使用**：命令行 + PyQt5 桌面程序；桌面端可视化查看登录态、调整参数、实时日志、一键停止。
- **本地存储**：SQLite 记录投递历史，Chrome 持久化配置保存登录态，扫码一次长期复用。

---

## 一、安装

需要 Python 3.9+。在项目目录执行：

```bash
# 安装依赖（--only-binary 强制使用预编译包，避免卡在源码编译）
python -m pip install -r requirements.txt --only-binary=:all:

# 安装浏览器内核（国内网络慢可用下方镜像）
python -m patchright install chromium
```

国内镜像加速：

```bash
# Windows CMD
set PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/playwright
python -m patchright install chromium

# PowerShell / Git Bash
PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/playwright python -m patchright install chromium
```

**为什么用 `patchright` 而不是官方 `playwright`？**
Boss 的风控脚本能检测浏览器是否被自动化工具控制，识别后会调用 `window.close()` 关闭页面，表现为扫码窗口白屏。`patchright` 是移除了这些痕迹的分支，API 完全兼容。实测对比：

| 方案 | 结果 |
|---|---|
| 官方 playwright + 自带 Chromium | 白屏，标签页被关闭 |
| 官方 playwright + 伪装 UA / 隐藏 webdriver | 白屏，标签页被关闭 |
| 本机 Chrome + CDP 接管 | 白屏，标签页被关闭 |
| **patchright + 本机 Chrome + 持久化配置** | ✅ 正常显示登录页 |

项目默认使用你本机已安装的 Chrome（指纹最自然），找不到才回退到自带内核。

**常见安装报错**：`Building wheel for greenlet ... math.h not found`
原因：Python 3.9 + Windows 下 greenlet 3.2.x 无预编译包，会尝试 C++ 源码编译。本项目已在 `requirements.txt` 锁定 `greenlet==3.1.1`，配合 `--only-binary=:all:` 即可绕过。

---

## 二、配置

`profile.yaml` 和 `selectors.yaml` 会在首次运行时自动从 `*.example` 复制生成；`.env` 是可选的，不创建也能用（程序内置默认值），需要覆盖默认参数时再手动复制。你需要关注两个文件：

### 1. `profile.yaml` —— 求职画像

```yaml
name: "张三"
years_experience: 5
summary: "后端开发，熟悉 Java / Go..."
skills: [Java, Spring Boot, Go, ...]
search_queries: ["Java 后端", "Go 后端"]   # 搜索关键词，可多个
city_code: "100010000"                     # 城市码
filters:
  salary_min: 7                            # 最低薪资(K)，0=不限
  skip_headhunter: true                    # 跳过猎头岗位
  skip_inactive_hr_days: 7                 # HR 超过 N 天未活跃则跳过，0=不检查
  exclude_keywords: [外包, 驻场, 实习]      # 命中即跳过
  blacklist_companies: [某某科技]           # 永不投递
greeting_template: "我是$myname，$summary，跟这个岗位挺对口，方便发份简历给您看看吗？"
use_llm: false                             # 用 AI 写招呼语则改 true
```

常用城市码：`100010000` 全国、`101010000` 北京、`101020000` 上海、`101280600` 深圳、`101280100` 广州、`101210100` 杭州。

`greeting_template` 可用变量：`$myname` 你的名字、`$name` HR 名字、`$company` 公司名、`$title` 岗位名、`$years` 年限、`$skills` 技能、`$summary` 简介。留空字符串表示不发送第二条消息。

**重要**：点击「立即沟通」时，Boss 会自动发出你账号预设的默认招呼语。因此模板里不要重复写"很感兴趣"，写成补充信息更自然。

### 2. `.env` —— 运行参数

关键参数（完整说明见 `.env.example`）：

```bash
DAILY_LIMIT=150           # 每日投递上限，Boss 约 150/天
DELAY_MIN=25              # 投递间隔下限（秒）
DELAY_MAX=55              # 投递间隔上限（秒）
REST_EVERY=4              # 每投几个休息一次
REST_MIN=120              # 休息下限（秒）
REST_MAX=300              # 休息上限（秒）
SCRAPE_LIMIT=240          # 每个关键词抓多少个候选
SCRAPE_PAGES=8            # 每个关键词翻几页
HEADLESS=false            # 保持 false，无头模式易被风控识别
```

**节奏参数最影响封号风险**：实测 10~25 秒一个、每 6 个歇 2 分钟，连续投到第 16 个就会撞验证码；改为 25~55 秒、每 4 个歇 2~5 分钟后，一天投 100+ 无验证码。慢反而更稳。

**遇到验证码会立刻停止本轮**，剩余额度留到下次。风控已盯上时继续投只会升级为账号受限，隔几小时再跑即可。

---

## 三、使用

```bash
# 1. 扫码登录（一次即可，登录态保存在 data/chrome-profile）
python main.py login

# 2. 检查登录态
python main.py check

# 3. 只抓取看看，不投递（建议先跑这步确认岗位质量）
python main.py scrape --limit 10

# 4. 正式投递
python main.py run
python main.py run --query "Java 后端" --query "Go 后端"

# 第一次建议先投 1 个看效果
python main.py run --limit 1 --query "Java 后端"

# 5. 查看统计
python main.py stats
```

推荐流程：`login` → `scrape` 确认抓得对 → `run --limit 1` 盯一个完整流程 → 没问题再放开。

---

## 四、桌面版（推荐）

不想记命令就用 PyQt5 桌面程序。

```bash
# 源码方式直接运行
python gui.py

# 打包成 exe
pyinstaller BossApplier.spec --noconfirm
```

打包后产物在 `dist/Boss投递助手/`。**首次打包需把配置复制到 exe 同级目录**（程序运行时从 exe 旁边读配置和登录态）：

```bash
copy profile.yaml selectors.yaml "dist\Boss投递助手\"
copy .env "dist\Boss投递助手\"
```

以后改配置，改的是 `dist/Boss投递助手/` 里的那几份。

### 界面功能

| 区域 | 说明 |
|---|---|
| 登录状态 | 绿色「已登录」/ 红色「未登录」，可刷新检测、扫码登录、退出登录 |
| 抓取岗位 | 只抓取不投递，结果显示在日志区 |
| 开始投递 | 按配置抓取并投递，进度实时显示 |
| 停止投递 | 当前岗位处理完后停下，已投记录不丢失 |
| 手动回话 | 只打开 Boss 聊天页供你亲自回复，程序不读不发 |
| 统计 / 配置 | 查看投递记录；可视化编辑所有参数，每项带中文说明 |

注意事项：

- 桌面程序运行时由程序自己启动浏览器，**不要同时手动打开同一配置目录的 Chrome**，会冲突。
- 登录检测和扫码会弹出浏览器窗口，这是必要的，不是 bug。
- 任务执行期间按钮禁用，防止误触；耗时任务在后台线程运行，界面不卡顿。
- 点「停止投递」后，会在当前岗位处理完或当前休息结束时停下（最长等一次休息时长）。

---

## 五、抓取原理

Boss 搜索页的数据来自站内接口：

```
GET /wapi/zpgeek/search/joblist.json?scene=1&query=...&city=...&page=N&pageSize=30
```

- 一次固定返回 30 条，`salaryDesc` 字段是**明文薪资**，不受前端字体加密影响。
- 必须在已登录的浏览器上下文里调用（携带 `__zp_stoken__` 等风控 cookie），因此项目使用真实 Chrome + 持久化配置。
- 实测 `page=1..8` 稳定，`page>=10` 会触发 `code=37` 安全校验，程序会在重试一次后停止翻页。
- 接口不可用时自动回退到 DOM 页面解析，页面选择器集中在 `selectors.yaml`。

平台改版导致抓不到岗位时：先跑 `python main.py scrape` 确认，再用浏览器 F12 检查元素 class，把新选择器加进 `selectors.yaml` 对应字段的候选列表（逗号分隔，程序依次尝试）。

---

## 六、文件结构

```
boss-applier/
├── main.py              # 命令行入口：login / check / scrape / run / stats
├── config.py            # 配置加载
├── models.py            # 数据结构
├── browser.py           # 浏览器上下文（patchright + 本机 Chrome + 持久化配置）
├── auth.py              # 扫码登录 + 登录态判断
├── scraper.py           # 岗位抓取（接口优先 + DOM 兜底）+ 预筛选
├── greeter.py           # 招呼语生成（模板 / LLM）
├── applier.py           # 投递主循环 + 防封限速
├── store.py             # SQLite 去重 + 每日统计
├── notifier.py          # 可选：企业微信通知
├── gui.py               # 桌面界面（PyQt5）
├── settings_panel.py    # 桌面配置面板
├── BossApplier.spec     # PyInstaller 打包配置
├── profile.example.yaml # 求职画像模板 → 复制为 profile.yaml
├── selectors.example.yaml # 页面选择器模板 → 复制为 selectors.yaml
├── .env.example         # 运行参数模板 → 复制为 .env
├── requirements.txt
└── data/                # 运行时生成，已加入 .gitignore
    ├── chrome-profile/  # 浏览器配置，含登录 cookie
    └── applied.db       # 投递记录
```

---

## License

[MIT](LICENSE) · 仅供个人学习研究，请遵守平台规则，理性投递。
