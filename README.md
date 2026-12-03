# AI 技术支持工单台

在网页创建和跟踪开发者工单。DeepSeek 根据故障描述和已尝试的操作生成分类、摘要与待补信息。支持人员可以在网页修订草稿，确认后将分析结果、模型和提示词版本存入 SQLite。

**Python 3.11 · 原生 JavaScript · SQLite · DeepSeek API**。本地服务使用 Python 标准库。首次启动会创建数据库，也可读取已有的工单库。

![本地工单台的示例工单和状态更新界面](images/desk.png)

## 离线演示

```sh
python -X utf8 -m helpdesk.server
```

打开 [本地工单台](http://127.0.0.1:8765/)。在 VS Code 中打开仓库根目录，也可以按 **Ctrl+Shift+B** 启动。

1. 点 **填入示例 → 创建工单**。示例取自一位开发者报告的 ConPTY 启动故障。[原始 issue](https://github.com/microsoft/vscode/issues/316884)
2. 展开 **AI 辅助分析**，点 **生成分析草稿**。默认模式在本机生成明确标为「离线演示」的结果。修改任意字段，再点 **确认并保存**。
3. 重新启动服务，刷新并展开同一张工单的分析。页面会读回你的修改。**查看排障建议** 也可核对已试过的 Shell 和下一项检查。[VS Code 排障文档](https://code.visualstudio.com/docs/supporting/troubleshoot-terminal-launch)

## 使用 DeepSeek

在运行服务的进程中设置环境变量 `DEEPSEEK_API_KEY`，再启动 DeepSeek 模式。

```sh
python -X utf8 -m helpdesk.server --ai deepseek
```

Windows 上也可在「编辑账户的环境变量」中设置后重开 VS Code，运行 **启动技术支持工单台（DeepSeek）** 任务。点击生成时，工单标题、故障描述和已尝试的操作会发送给 DeepSeek。使用示例工单即可验证本地端到端流程。[DeepSeek JSON 输出文档](https://api-docs.deepseek.com/guides/json_mode/)

## 实现

- 浏览器通过 JSON API 创建工单、读取队列、更新状态。服务端校验字段和状态值，并使用参数化 SQL 写入 SQLite。
- 分析器校验 JSON 结构和分类。草稿和已确认结果分别保存，确认时会校验草稿版本。模型超时后仍可查看已确认结果和规则排障建议。
- 规则区分已完成和计划中的检查，适用于 VS Code 集成终端启动失败。服务监听本机回环地址，记录请求状态及分析耗时。

| 接口 | 用途 |
| --- | --- |
| `POST /api/tickets`、`GET /api/tickets` | 提交工单、读取队列 |
| `PATCH /api/tickets/{id}` | 在待处理、处理中和已解决之间更新状态 |
| `GET /api/tickets/{id}/recommendation` | 获取已经尝试的检查和下一步建议 |
| `POST /api/tickets/{id}/analyze` | 生成分析草稿 |
| `GET /api/tickets/{id}/analysis` | 读取草稿和已确认结果 |
| `PUT /api/tickets/{id}/analysis` | 核对草稿版本并保存修订结果 |
| `GET /healthz`、`GET /readyz` | 检查进程、检查数据库是否可读 |

## 测试

```sh
python -m unittest discover -s helpdesk -v
```

测试使用临时数据库和模拟模型响应，覆盖结构化返回、模型超时、原有数据库升级、草稿确认和重启后读取。真实 `deepseek-flash` 也通过一条模拟 VS Code 工单验证过生成、确认和重启读回。要启动一份独立的演示库，可运行 `python -m helpdesk.server --port 8766 --database demo.sqlite3`。
