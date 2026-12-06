# EC Skills

每个助手位于独立的 `skills/<name>/` 目录。使用者的数据和配置保存在自己的记账目录。

| Skill | 版本 | 用途 | 使用说明 |
|---|---|---|---|
| [Receipt Agent](skills/receipt-agent/SKILL.md) | 1.0.0 | 识别日文收据，核对重复交易，将差旅和接待费用追加到本地 Excel | [两页中文教程（PDF）](docs/receipt-agent/Quick-Start.pdf) · [在线阅读](docs/receipt-agent/Quick-Start.md) |

## 在 Mac 上安装 Receipt Agent

打开能访问本机文件的 Codex 对话，复制下面整段发送。公开仓库可直接下载，无需 GitHub 账号或 SSH。Mac 运行时需要 Python 3.10 或以上版本，可以等 Codex 检查后再补装。

```text
请从 https://github.com/yuugyou/ec-skills 下载 main 分支到临时目录。
只安装 skills/receipt-agent。请检查本机是否有 Python 3.10 或更高版本，缺少时指导我安装。
检查脚本后，在该子目录用 Python 运行 scripts/bootstrap.py，验证安装并告诉我版本。
请引导我选择 Google Drive 中的台账副本。先不要写入 Excel，不要向 GitHub 上传数据。
```

首次试用时，在 Google Drive 桌面同步目录中放入自己的 Excel 副本，等同步完成并关闭 Excel。在本地 Codex 打开这个目录，输入 `$receipt-agent 初始化`。放入一张收据，先说「只预览」，核对后再说「记账」。

如果无法直接下载仓库，可请维护者提供 ZIP。解压后告诉 Codex 文件夹位置，让它检查并运行其中的 `scripts/bootstrap.py`。

## 维护者

- [打包与分发](docs/receipt-agent/Release.md)
- [数据协议](skills/receipt-agent/references/protocol.md)
- [台账兼容性](skills/receipt-agent/references/ledger.md)
- [测试及恢复机制](docs/receipt-agent/Development.md)

安装包不含工作簿。首次运行请选择自己的测试副本。请勿将真实台账、票据、个人配置或运行日志提交到仓库。
