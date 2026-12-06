# Receipt Agent 1.0 开发说明

## 目录与边界

运行代码、指令、参考规则和合成测试都在 skills/receipt-agent。构建工具生成可独立安装的包。安装后无需访问本仓库。维护时请一起更新 VERSION、能力清单和更新记录。用户的 Excel 必须由本人在首次配置时提供。

Codex 负责实际看图、逐笔抽取和询问。media.py 在本机渲染每页，不能单独完成文字识别。receipt.py 协调状态。processing.py 负责候选去重和事务。ledger.py 用 openpyxl 只读核对工作簿，以 OOXML 定点修改被写入的工作表，并校验其他压缩包部件的内容保持一致。state.py 负责路径约束、备份、归档和恢复。

## 测试

在仓库根目录使用 Python 3.10+ 和独立虚拟环境。安装运行依赖后执行下列命令。Linux 读取 HEIC 还需 heif-convert 或 pillow-heif，Mac 默认用 sips。测试只在临时目录生成模拟文件。

```sh
python -m pip install -r skills/receipt-agent/requirements.txt
PYTHONPATH=skills/receipt-agent/scripts python -m unittest discover -s skills/receipt-agent/tests -v
python tools/test_receipt_package.py
```

发布前另做人工试用。在新账户用发行包安装并选择自己的台账副本。先预览一份扫描件，确认表格未变。提交后检查两张表、原件去向、备份及 Drive 同步。重开对话继续待确认项，重传同一文件检查去重。不要把原始测试材料提交到版本库。

## 存储和恢复

- 本地 active.json 只指向选中的工作目录。目录内 agent_data 保存 config.json、merchant_rules.json、pending.json 和 receipt_log.jsonl。每个日志行表示一份文件的一次处理快照。以 added 统计本次新增，行号只供定位。
- 预览仅在内存中模拟行分配。提交逐份执行，先生成并重新读取工作簿副本，备份旧文件，核对输入哈希，记录恢复计划，再原子替换，验证并归档。写入失败后检查状态。若留下 transaction.json，使用 recover。台账和计划不匹配时需人工核对，避免覆盖外部修改。
- 本机锁、Excel 临时锁文件和哈希检查只能降低并发冲突。请关闭 Excel，等待 Drive 同步，每次只用一台设备写入。云端同步状态须另行确认。
- 同一笔交易的日期和金额相同会触发复核。已核对的同一文件或商家、票号、时间和已记日期金额同时命中时可跳过。拍摄角度变化、票面缺失、手工改表等情况需要人判断。跨月、外币、月份标题冲突请参阅填写规则。
- 仅支持列定义兼容的 .xlsx。已满月份会在末尾添加同月续段，避免移动原行。未自动扩展用户自行设计的统计公式、命名区域、透视表或图表范围。拒绝不兼容模板后请先人工评估。
