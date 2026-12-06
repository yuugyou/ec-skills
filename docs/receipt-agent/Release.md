# 发布指南与备用安装包

在仓库根目录运行下面的命令。打包只用 Python 3.10+ 标准库。生成两页 A4 中文指南需要在构建环境中安装 `weasyprint>=69,<70` 和 `pymupdf`，并提供 Noto Sans CJK SC 或苹方字体。试用者无需安装这些文档依赖。PDF 从 Quick-Start.md 读取安装指令，其余图文在 tools/receipt_guide.py 中排版。修改流程时请同步更新两处。

```sh
python3 tools/test_receipt_package.py
python3 tools/package_receipt.py ../receipt-release
python3 tools/receipt_guide.py ../receipt-release
```

公开仓库可直接分享首页的安装指令。将生成的 Quick-Start.pdf 复制到 docs/receipt-agent/，核对两页排版后随源文档提交。无法访问仓库时，可单独提供 ZIP 和教程。发布前检查压缩包清单、核对脚本和规则中没有真实票据内容，并记录命令输出的 SHA-256。发布新版本时同步更新 VERSION、CHANGELOG.md、首页和教程。请勿把私有数据放在本仓库，提交历史也会随仓库公开。

安装程序使用当前 Mac 用户的 `~/.agents/skills/receipt-agent`，依赖安装在 `~/.local/share/receipt-agent/venv`。安装和数据绑定分开进行。若 Mac 缺少 Python 3.10+、本地 Codex 无法访问下载目录、或网络无法下载依赖，先解决对应的环境问题，再重新安装。

升级前确认用户希望替换当前版本。由本地 Codex 在新包中运行 `python3 scripts/bootstrap.py --replace`。旧代码备份在 `~/.agents/receipt-agent-backups/`，依赖环境由各版本共用。用户台账与凭证保留在用户选择的目录。只在可信来源的包上执行安装程序。
