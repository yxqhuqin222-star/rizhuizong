# 使用与运维

## 日常操作

| 操作 | 步骤 | 注意事项 |
| --- | --- | --- |
| 更新现状 | 替换根目录 `tongji_demo.xlsx`，点击「上传今日 demo」 | 读取固定路径，会重算并尝试同步线上 |
| 更新目标 | 替换根目录 `tongji_target.xlsx`，点击「更新 target」 | 与现状更新共用重算链路 |
| 查渠道 | 点击学部「看渠道」，继续使用六项筛选 | 切到该学部最新期次累计渠道聚合，清除之前的明细筛选 |
| 查每日进量 | 点击「展示日数据」或选择下单日期 | 使用独立日数据，不展示日粒度完成率和目标 |
| 切换期次 | 点击明细区「切换到全部期次」 | 学部概览仍显示各学部最新期次 |
| 导出 | 明细区导出当前视图，顶部导出 Excel，或展开「导出」 | 本地与线上只读模式下载地址有区别，由前端处理 |

上传、重算中会禁用对应按钮，状态栏显示完成或错误。完成率与平均进度来自最新期次数据，当前日期、下单日期和目标日期的区别见 [业务规则](./business-rules.md)。

## 服务与健康检查

`python3 app.py` 启动服务。当前机器的已安装服务用 `zsh scripts/restart_dashboard.sh` 重启，该脚本通过 `/api/health` 检查新 PID 和服务能力。

```sh
curl --fail http://127.0.0.1:8766/api/health
```

服务绑定 `0.0.0.0:8766`，本地接口没有应用层登录。请限制可信网络访问，避免将写入接口直接暴露到公网。

## 线上同步

同步入口在 `app.py` 的 `sync_online_state`。本地重算成功后上传六张 PNG、工作簿和 state。配置通过 `.env.local` 或环境变量加载。

| 变量 | 用途 |
| --- | --- |
| `DASHBOARD_SYNC_TOKEN` | state、工作簿同步凭据，默认复用图片上传 token |
| `REPORT_UPLOAD_TOKEN` | 图片上传凭据 |
| `REPORT_IMAGE_UPLOAD_URL` | 图片上传服务地址 |
| `DASHBOARD_STATE_UPLOAD_URL` | state 上传地址 |
| `DASHBOARD_WORKBOOK_UPLOAD_URL` | 工作簿上传地址 |

缺少同步 token 时跳过同步。本地计算成功与线上同步成功分别报告，不能仅凭本地成功判断线上已更新。

失败队列在被忽略的 `state/sync_queue.json`。检查健康接口中的 `sync.pending`、`status` 和 `lastError`。启动服务或调用 `POST /api/retry-sync` 可以重试。重试会对外上传已有业务产物，执行前核对目标环境和授权。

## 代码推送与数据发布

代码提交可以单独选择代码、测试与对应文档。不要用 `git add .` 混入真实 Excel、CSV、JSON、截图、凭据和日志。

数据发布脚本 `scripts/publish_netlify.py` 会生成并校验 Summary、工作簿、播报图，创建分支及 PR、等待检查并合并，随后核对线上 state。执行正式数据发布必须有对应授权。源码推送成功后，仍需分别确认托管平台部署结果与数据是否同步。

Netlify 静态构建读取现有产物，不重新执行 Summary 计算。静态后备 state 目前缺少 `dailySummary` 和 `latestDailySummary`，线上日数据依赖实时同步的完整 state。这是已知限制。

## 已退役接口

| 方法 | 路径 | 当前结果 |
| --- | --- | --- |
| POST | `/api/query` | 404 |
| GET | `/download/query` | 404 |
| POST | `/api/broadcast-report` | 404 |

不再需要钉钉配置。历史渠道别名和查询 CSV 保留为资料，当前服务不读取它们。
