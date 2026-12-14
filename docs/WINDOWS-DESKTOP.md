# ReviewDesk Windows 桌面版

[下载 v0.1.2 安装包](https://github.com/orDrink/reviewdesk/releases/download/v0.1.2/ReviewDesk-Setup.exe) · [SHA-256 校验文件](https://github.com/orDrink/reviewdesk/releases/download/v0.1.2/ReviewDesk-Setup.sha256) · [发行说明](https://github.com/orDrink/reviewdesk/releases/tag/v0.1.2)

## 安装和打开

1. 在 Windows 10 或 11 的 x64 系统上运行 `ReviewDesk-Setup.exe`。安装范围为当前 Windows 帐户。安装包暂未签名，Windows 可能提示「未知发布者」。
2. 从开始菜单启动 **ReviewDesk**。软件在独立桌面窗口中显示稿件库、PDF、译文、审稿意见及设置。
3. 首次启动可选择原稿件库的 `data` 文件夹。它包含 `library.sqlite3`、`workflow.sqlite3` 和 `originals`。新用户也可使用 `%LOCALAPPDATA%\ReviewDesk\Workspace` 下的默认稿件库。

已有网页方式正在使用同一个稿件库时，先关闭它的 ReviewDesk 启动窗口。可从开始菜单的 **ReviewDesk - 选择稿件库** 打开已有工作区。v0.1.1 起可从设置直接复制、恢复或切换工作区。

安装包包含 Python 和审稿功能所需依赖。桌面窗口使用 Windows 的 WebView2 Runtime，系统缺少该组件时可从微软下载。期刊入口和外部文档可在系统浏览器打开。 [微软 WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/#download-section)

## 校验下载

在安装包所在文件夹打开 PowerShell，运行以下命令。结果应与发行页的校验文件一致。 [SHA-256 校验文件](https://github.com/orDrink/reviewdesk/releases/download/v0.1.2/ReviewDesk-Setup.sha256)

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\ReviewDesk-Setup.exe
```

## 更新、卸载与备份

桌面版采用手动升级。先从底部状态栏确认版本，再查看 GitHub 上的最新发布。下载新版安装程序，关闭 ReviewDesk 后运行。程序文件与稿件库分开存放。卸载移除软件及快捷方式，稿件库和桌面设置留在本机。 [最新发布](https://github.com/orDrink/reviewdesk/releases/latest)

打开 **模型与设置 → 稿件库与备份**，查看当前保存位置和库内记录数。

- 点 **下载备份** 生成 ZIP，包含两个 SQLite 数据库、已入库附件和校验清单。稿件的通知、截止日期、批注、译文和最终审稿意见均随库保存。等正在运行的审稿任务或邮箱同步完成后再导出。
- 在 **从备份恢复** 中选择 ZIP 和新的目标目录，也可选择一个现有的空目录。程序核对备份完整性后才登记切换。关闭并重新打开 ReviewDesk 后，系统使用恢复后的工作区。
- 在 **更改稿件库位置** 中可复制当前库、打开已有库或在空目录新建库。复制的是操作当时的内容，建议复制后立即重启再继续编辑。原库留在原路径，可随时重新选择。启用 `--data-dir` 或 `REVIEWDESK_DATA_DIR` 时，目录由启动参数或环境变量决定。

在 **使用偏好** 中可保存启动页、默认 PDF 缩放、主题颜色、显示模式和状态栏显示。桌面个性化随 Windows 用户设置保存，在同一台电脑上切换稿件库后仍会保留。

对于 v0.1.0 或需要离线维护的场景，也可先关闭桌面版，再用 PowerShell 执行备份命令。路径以安装设置为准。

```powershell
$app = "$env:LOCALAPPDATA\Programs\ReviewDesk\ReviewDesk.exe"
Start-Process -FilePath $app -ArgumentList '--backup', '"D:\备份\reviewdesk.zip"' -Wait
Start-Process -FilePath $app -ArgumentList '--verify-backup', '"D:\备份\reviewdesk.zip"' -Wait
Start-Process -FilePath $app -ArgumentList '--restore', '"D:\备份\reviewdesk.zip"', '--data-dir', '"D:\恢复的审稿库"' -Wait
```

卸载方式和安装位置可在 Windows「设置 → 应用 → 已安装的应用」中查看。备份含稿件材料，须保存在可用于审稿的本机位置。

## 许可与对应源码

ReviewDesk 软件以 GNU Affero 通用公共许可证第 3 版发布。发行材料提供 v0.1.2 项目源码和构建脚本，以及 PyMuPDF 1.28.2 和 MuPDF 1.28.2 的对应源码链接。 [许可证全文](../LICENSE) · [源码下载](../README.md#许可与对应源码)
