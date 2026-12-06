# EC Skills

每个助手位于独立的 `skills/<name>/` 目录。使用者的数据和配置保存在自己的记账目录。

| Skill | 版本 | 用途 | 使用说明 |
|---|---|---|---|
| [Receipt Agent](skills/receipt-agent/SKILL.md) | 1.0.0 | 识别日文收据，核对重复交易，将差旅和接待费用追加到本地 Excel | [Mac 首次安装](docs/receipt-agent/Quick-Start.md) |

## 维护者

- [打包与分发](docs/receipt-agent/Release.md)
- [数据协议](skills/receipt-agent/references/protocol.md)
- [台账兼容性](skills/receipt-agent/references/ledger.md)
- [测试及恢复机制](docs/receipt-agent/Development.md)

安装包不含工作簿。首次运行请选择自己的测试副本。请勿将真实台账、票据、个人配置或运行日志提交到仓库。
