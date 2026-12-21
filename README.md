# 日追踪看板

从每日现状 Excel 和目标 Excel 生成招生进度看板、工作簿与播报图，支持本地操作和线上只读同步。

## 每天怎么用

1. 替换项目根目录的 `tongji_demo.xlsx`，在页面点击「上传今日 demo」。按钮读取本地固定文件，当前没有文件选择器。
2. 对照小学、初中、高中、自拼的目标、现状、完成率和平均进度，判断完成情况。
3. 点击学部的「看渠道」，进入该学部最新期次的累计渠道聚合。
4. 按学部、期次、渠道二级分类、价体、下单日期和年级继续筛选，需要时导出当前视图或 Excel。

目标变化时，替换 `tongji_target.xlsx` 后点击「更新 target」。重算会生成 Summary、工作簿和六类播报图，并在配置同步凭据时尝试同步线上。

## 当前功能

| 功能 | 当前行为 |
| --- | --- |
| 学部概览 | 四学部目标、现状、完成率、平均进度及「看渠道」入口，已移除落后项计数列 |
| 多选筛选 | 学部、期次、渠道二级分类、价体、下单日期、年级 |
| 明细视图 | 最新期次与全部期次切换，渠道聚合、年级聚合、日数据可以组合 |
| 每日进量 | 使用独立每日 Summary，选择下单日期会自动切换日数据 |
| 初中周报 | 常规、外部、LLM 三类渠道及总计，支持 PNG 导出 |
| 导出下载 | 当前视图 CSV、最新期次及完整 Summary CSV、Excel 和六类播报图 |
| 线上只读 | 同步 state、工作簿和播报图，失败写入本地补偿队列 |

自然语言查询、查询导出和钉钉发送已下线，对应旧接口返回 404。图片生成、下载和线上图片同步继续保留。

## 本地运行

需要 Python、pandas、openpyxl、Node.js 及生成脚本使用的依赖。仓库没有完整的跨机器安装清单，部分脚本仍引用当前电脑的 Codex 运行时路径。

已有环境中可以运行以下命令。

```sh
npm install
python3 app.py
```

打开 [本地看板](http://127.0.0.1:8766)。服务监听 `0.0.0.0:8766`，启动前需确保输入表和运行依赖齐全。首次缺少产物时会尝试生成数据。

当前电脑已经配置 launchd 时，可以执行 `zsh scripts/restart_dashboard.sh` 重启并自动检查健康接口。该脚本依赖本机服务配置，不能直接用于其他电脑。

## 配置与发布

- 凭据只放在被 Git 忽略的 `.env.local` 或环境变量中，不提交仓库。
- 线上同步使用 `DASHBOARD_SYNC_TOKEN`，未单独配置时复用 `REPORT_UPLOAD_TOKEN`。
- `git push` 发布源代码。线上只读服务的构建配置位于 `netlify.toml`，部署状态需要单独验证。
- `python3 scripts/publish_netlify.py` 是数据发布流程，会生成及校验产物、创建发布分支和 PR、等待检查、合并并核对线上结果。它会发布业务数据，不应当作普通代码提交命令使用。
- `python3 scripts/publish_netlify.py --validate-only` 只校验现有产物，不执行发布。

仓库当前公开。真实源表、生成明细和报表应逐次核对发布范围，本次代码精简不更新这些数据。

线上地址见 [只读看板](https://kityhello.dpdns.org/web/index.html)。本 README 描述仓库功能，不能作为该地址已部署最新提交的证明。

## 开发与验证

```sh
node --check web/app.js
python3 -m unittest discover -s tests -p 'test_server_runtime.py'
python3 -m unittest discover -s tests -p 'test_natural_query.py'
python3 -m unittest discover -s tests -p 'test_frontend_date_filter.py'
```

前端测试需要 Playwright 和本机 Google Chrome，浏览器测试使用模拟 state。`test_natural_query.py` 当前验证旧查询与钉钉接口已返回 404。完整报表、数据与发布任务的验收要求见 [项目规则](./AGENTS.md)。

## 项目导航

| 路径 | 内容 |
| --- | --- |
| `app.py` | 本地服务、重算调度、下载和同步 |
| `web/` | HTML、CSS 和原生 JavaScript 前端 |
| `outputs/tongji_summary/` | Summary 计算、工作簿生成及产物 |
| `reports/` | 播报图生成脚本及产物 |
| `netlify/`、`scripts/` | 只读构建、云端接口、本地重启及发布 |
| `tests/` | 服务、前端、指标、报表和发布回归测试 |
| `source/`、`decisions/` | 原始需求证据与架构决策 |

## 文档

- [当前产品需求与验收](./docs/PRD-progress-dashboard.md)
- [业务规则与指标](./docs/business-rules.md)
- [架构与数据流](./docs/architecture.md)
- [使用与运维](./docs/operations.md)
- [变更记录](./docs/CHANGELOG.md)

原有 `docs/dashboard-implementation.png` 和技术路线图片保留为历史资料，包含旧界面或已下线功能，暂不作为当前首页截图。
