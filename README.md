# 国际时事日报（DailyPulse 手机阅读版）

每天自动聚合 BBC、路透社、AP、半岛电视台、南华早报、NHK、韩联社、卫报、金融时报等 20+ 外媒的公开 RSS，把英文标题和摘要翻译成简体中文，生成一个可以“添加到主屏幕”的手机日报网页。

- 线上地址：<https://wuyulin666.github.io/dailypulse/>
- 自动更新：每天北京时间约 06:40（GitHub Actions，UTC 22:41）；也可以在 Actions 页面手动点 **Run workflow** 立即生成
- 历史归档：保留最近 30 天，可在页面顶部「📂 历史」里翻看
- 零成本：不需要服务器，不需要 API Key（内置免费 Google 翻译回退）

## 相比原版做的改动

| 项目 | 说明 |
| --- | --- |
| 手机/PWA 化 | 新增 `manifest.webmanifest`、Service Worker（断网可看最近一次缓存）、App 图标、「添加到主屏幕」后全屏打开像 App |
| 老人友好排版 | 正文字号 18px，标题 1.34rem，摘要 1.12rem，行高 1.9，对比度加深 |
| 去掉干扰 | 隐藏「分享」按钮；翻译成功时不再显示英文原标题；板块标题去掉英文括注 |
| 国内网络友好 | 去掉 Google Fonts；Bootstrap 在构建时下载并与页面同域托管（`/assets/`），页面运行时不再依赖 jsDelivr 等外网 CDN |
| 修复归档问题 | 原版归档页历史菜单路径错误已修复；历史归档从自己的 Pages 恢复，不再依赖原作者站点 |
| 时区修正 | 工作流设置 `TZ=Asia/Shanghai`，日报日期与北京时间一致 |
| 翻译回退 | 未配置 LLM Key 时自动走免费 Google 翻译批量接口；配置 `LLM_API_KEY` 后升级为 AI 翻译 + 板块速览 |

## 可选：升级成 AI 翻译

在仓库 `Settings → Secrets and variables → Actions` 中添加：

- Secret：`LLM_API_KEY`（任意 OpenAI 兼容服务的 Key）
- Variables：`LLM_BASE_URL`（OpenAI 兼容地址，如 `https://api.deepseek.com/v1`）、`LLM_MODEL`（如 `deepseek-chat`）

不配置也完全可用。

## 本地手动生成

```bash
pip install -r requirements.txt Pillow
python scripts/make_icons.py
LLM_TRANSLATE=true python run_mission.py --db-path .state/dailypulse.db
TZ=Asia/Shanghai python scripts/generate_pages.py "$(date +%F)"
```

生成的页面在 `index.html` 和 `archive/`。

## 目录

```
.github/workflows/daily-report.yml  # 定时抓取 → 生成 → 部署 GitHub Pages
run_mission.py / cli.py             # 抓取、事件聚类、生成 Markdown 日报
src/sensors/                        # 六大板块的 RSS 源配置
src/utils/gemini_translator.py      # LLM 翻译 + 免费 Google 翻译回退
scripts/generate_pages.py           # Markdown → 手机版 HTML 模板
scripts/make_icons.py               # 生成 PWA 图标（Pillow 绘制）
web/                                # manifest.webmanifest、sw.js
assets/                             # 构建时自动下载的 Bootstrap 5.3.3（不提交进仓库）
```

## 致谢

基于 GitHub 开源项目 [Routhleck/dailypulse](https://github.com/Routhleck/dailypulse) 修改，遵循原仓库协议。
