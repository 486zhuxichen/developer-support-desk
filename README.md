# 开发者技术支持工单台

一个可以在本机运行的工单系统。用户在网页记录故障现象和已尝试的操作，支持人员在同一处更新处理进度。遇到 VS Code 集成终端启动失败时，系统会从工单里找出已做过的检查，并给出下一步及对应的官方文档。

**Python 3.11 · SQLite · HTML / CSS / JavaScript**。前后端无需安装第三方包，首次启动会自动创建本地数据库。

![本地工单台的示例工单和状态更新界面](images/desk.png)

## 运行与体验

```sh
python -X utf8 -m helpdesk.server
```

打开 [本地工单台](http://127.0.0.1:8765/)。在 VS Code 中打开仓库根目录，也可以按 **Ctrl+Shift+B** 启动。

1. 点 **填入示例 → 创建工单**。示例取自一位开发者报告的 ConPTY 启动故障。[原始 issue](https://github.com/microsoft/vscode/issues/316884)
2. 展开工单的 **查看排障建议**。示例中用户已经切换过 Shell，规则会建议收集 Terminal 和 Pty Host 日志。[VS Code 排障文档](https://code.visualstudio.com/docs/supporting/troubleshoot-terminal-launch)
3. 把状态改为 **处理中**，刷新页面。停止并重启服务后，工单及状态仍可从 SQLite 读回。

## 实现

- 浏览器通过 JSON API 创建工单、读取队列、更新状态。服务端校验字段和状态值，并使用参数化 SQL 写入 SQLite。
- 推荐规则区分“切换过 CMD”和“还没切换 CMD”，支持中英文描述。遇到规则覆盖范围外的故障时，页面会提示补充环境与报错信息。
- 服务只监听本机回环地址。日志记录方法、路由和响应码。进程存活和数据库可读取分别由两个接口检查。

| 接口 | 用途 |
| --- | --- |
| `POST /api/tickets`、`GET /api/tickets` | 提交工单、读取队列 |
| `PATCH /api/tickets/{id}` | 在待处理、处理中和已解决之间更新状态 |
| `GET /api/tickets/{id}/recommendation` | 获取已经尝试的检查和下一步建议 |
| `GET /healthz`、`GET /readyz` | 检查进程、检查数据库是否可读 |

## 测试

```sh
python -m unittest discover -s helpdesk -v
```

四个规则测试覆盖示例推荐、否定和计划表达、跳过已完成的步骤，以及规则覆盖范围外的工单。另有一个 HTTP 集成测试，会启动临时服务，验证创建、推荐、更新状态和重启后读取。要使用独立的演示数据库，可运行 `python -m helpdesk.server --port 8766 --database demo.sqlite3`。
