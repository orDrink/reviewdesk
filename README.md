# ReviewDesk 审稿台

<img src="reviewdesk/web/reviewdesk-icon.svg" alt="ReviewDesk 图标" width="84" height="84">

**ReviewDesk 是一个本地运行的个人论文审稿工作区。** 适合需要同时跟进多份期刊邀请、频繁核对 PDF 原文、并整理可提交意见的审稿人。它把通知、原稿、截止日期、译文、批注和审稿意见放在同一条稿件记录里。

[下载 Windows x64 桌面版 v0.22.0](https://github.com/orDrink/reviewdesk/releases/download/v0.22.0/ReviewDesk-Setup.exe) · [对应源码](https://github.com/orDrink/reviewdesk/releases/download/v0.22.0/ReviewDesk-v0.22.0-source.zip) · [发行说明](https://github.com/orDrink/reviewdesk/releases/tag/v0.22.0) · [图文使用教程](docs/USER-GUIDE.md) · [AGPLv3 许可证](LICENSE)

## v0.22.0 · 将外部 AI 审稿报告带回原稿

已有审稿报告时，打开 **稿件详情 → 审稿意见 → 导入外部审稿**。粘贴文字、Markdown 或 JSON，选择对应 PDF。还没开始审稿时，可先复制系统提供的[结构化提示词](docs/USER-GUIDE.md#外部审稿报告与原文定位)，按稿件类型生成中文、英文或双语报告。

![外部报告中的整体评价、分项评审和候选意见，使用合成示例](docs/images/40-external-review.png)

- **先核对再保存**。默认在本机解析。复杂报告可以单独授权已配置的模型整理。可逐条编辑引句、问题等级、意见与修改建议，给编辑的内容单独核对。
- **从意见跳回原文**。优先核对指定页，必要时跨页查找。只在能确认位置时高亮。重复引句、仅有页码或扫描图像需要人工核查。可导出带本版意见的高亮 PDF。
- **保留每轮判断**。导入会创建独立版本，保留之前的草稿、批注和定稿。可以先导入意见，等拿到 PDF 后重新定位并另存。初稿包含全部导入意见，提交前请按核对结果重新起草或编辑。

**保密提示**　复制提示词不包含稿件。使用外部工具或远程识别前，请确认期刊允许并移除不应发送的内容。引句匹配只说明在文件中找到了这段文字，意见是否成立由审稿人判断。

[图解导入与定位](docs/USER-GUIDE.md#外部审稿报告与原文定位) · [安装校验与升级](docs/WINDOWS-DESKTOP.md) · [本版 SHA-256](https://github.com/orDrink/reviewdesk/releases/download/v0.22.0/ReviewDesk-Setup.sha256)

## 本次一并发布的工作台、原文查找与提交前检查

[工作流程评审与改进记录](docs/REVIEW-021.md) · [从待办到提交前检查](docs/USER-GUIDE.md#从待办到提交前检查)

![工作台按最近期限排列待办，右侧为当月日历。全部为合成示例](docs/images/32-workspace.png)

| 使用场景 | 操作 |
| --- | --- |
| 收到改过文件名的主稿 | 导入时核对匹配原因，选择仅打开旧稿、追加材料或独立建档。 |
| 同时跟进多篇稿件 | 区分邀请回复和审稿截止，筛选逾期、7 天内到期、待补 PDF。按稿号、期刊等多词组合搜索。 |
| 复核文中实验条件 | 阅读器内按 `Ctrl+F`，按命中页前后跳转。当前 PDF 的阅读页码在本机记录。 |
| 修改意见后意外关闭 | 在工作台查看本机暂存，比较已保存正文，恢复为新版本。正式保存仍用 `Ctrl+S`。 |
| 进入期刊投稿平台前 | 打开 **提交前检查**，核对给作者和仅给编辑的内容并分开复制。未标明的保密内容仍需手工识别。 |

## 全文对话与综述审稿

打开稿件，点击 **论文对话**。阅读论文、核对多条候选意见或改写草稿选段时，都可以追问依据。点击匹配到的引文可跳回 PDF 原页。[查看分步图解](docs/USER-GUIDE.md#综述与前沿性)

| 你的目标 | 在哪里选择 | 结果 |
| --- | --- | --- |
| 了解一篇长稿的整体贡献 | 论文对话 → 全文通读（默认） | 读取当前文件全部可提取文字。长稿按同一问题逐段阅读，再综合证据和反例。回答下方显示覆盖页数和分段情况。 |
| 核对某一页的表述 | 论文对话 → 快速检索 | 仅发送相关片段，适合查找局部细节。 |
| 评审综述的前沿性 | 运行 AI 审稿 → 稿件类型 | 自动识别或指定原创研究、叙述性综述、系统综述 / Meta。综述重点比较既有工作、文献覆盖、证据分歧与适用范围。 |

全文通读每轮可能调用模型多次，涉及远程服务时应先确认期刊允许发送相应内容。扫描页、图片和公式仍需核对原件。对话本身不联网查新。升级不会重跑旧任务或覆盖已保存的意见。

[Windows 安装与校验](docs/WINDOWS-DESKTOP.md) · [备份与自动更新](docs/USER-GUIDE.md#7-备份迁移和升级) · [下载 SHA-256 校验文件](https://github.com/orDrink/reviewdesk/releases/download/v0.22.0/ReviewDesk-Setup.sha256)

## Codex CLI 翻译和审稿中断排查

旧版可能在收到 Codex 进度列表或非致命提示后丢弃有效结果。新版会等待任务正常完成，只采用最终答复。遇到命令执行、文件修改、联网检索等事件时仍会停止并提示原因。若任务失败，请先看提示中的处理环节，再决定是否重试。[Codex CLI 使用与排查](docs/USER-GUIDE.md#codex-cli-翻译与审稿排查)

## 科学问题保留与物理复算

默认使用 DeepSeek 单模型。标准和深度审稿先判断科学依据与潜在影响，再按模板整理意见。你可以沿着检验条件逐条回看哪些质疑进入定稿、哪些被暂缓，以及具体原因。[图文操作](docs/USER-GUIDE.md#科学问题去向)

- **科学问题去向**。对原文有依据、影响实质结论且保留了具体检验条件的问题优先安排篇幅。汇总时漏选的项目在最终反证核查前补回。支持查看其余候选，在 PDF 和编辑器中筛选“重要问题待选”。
- **本地物理计算**。支持扩散时间、热激活因子、面容量、欧姆压降与恒流时长的条件估算。核对原始数值与单位后，可代入公式修改参数。另有 N/P 比和交换电流密度等模板。[查看示例](docs/USER-GUIDE.md#原文检索与独立复算)
- **核对原文事实**。对涉及缺少对照、实验组别和数值分母的质疑，在原稿内检索相关原句。可从候选跳回原页核实。
- **独立数值复算**。本地程序识别部分比能量、容量保持率和配方质量分数，列出原值、算式、单位和前提。条件未明确时需人工核对。
- **重新排列核心意见**。对照前提核查和反方意见，优先呈现证据较充分的实质问题，降低相似意见同时靠前的概率。记录调整前后的顺位，保留手动采纳结果。
- **实验条件与反方审稿**。查看实验目的、样品、对照和因果推断。反方指出单次事实冲突时，新草稿默认不勾选。两次核查一致且双方原句可定位时移回候选。[操作说明](docs/USER-GUIDE.md#实验条件与反方审稿)
- **科研假设与证据**。围绕最多六项核心疑点，列出作者主张、实际样本和对照、检验条件、观察结果及证据界限。条件保留原文单位，可跳回 PDF 和对应意见。只在原文中找到的条件才展示。模型对证据的判断仍需人工确认。[图文操作](docs/USER-GUIDE.md#科研假设与证据)
- **图表视觉复核**。默认使用 DeepSeek 单模型。经本次单独授权，官方 Flash 可在初读后再次查看至多四个相关图页，对照分组、坐标和图例。不开启看图时用文本核查。标准和深度单模型审稿在有合格候选时新增一次结构化核对。
- **从定稿反查检验条件**。逐条比较哪些条件要改变、哪些要固定以及要测量什么。适用稿件复用原有的对照核验请求，将有引文支持的互补检验并入相应意见，每篇最多两处。可在定稿反查中回看原候选与对应意见。[图文教程](docs/USER-GUIDE.md#定稿反查)
- **保留需要人工判断的条件**。在 PDF 或候选区选择“检验条件待核对”。反查没有完成、原句无法验证或合并过长时，保留原有候选供复核。检验条件的自动保留仅作用于生成建议，已有个人定稿不变。
- **公开评测**。匿名比对分别记录科研依据、问题重要性和外审重合度。分歧复核需要逐字证据，保留原始严格口径。该评测独立于日常审稿，不使用个人意见。
- **围绕研究问题审稿**。初读提出可由本文证据检验的问题，带着这些问题读方法、结果和对照。汇总前检查哪些问题仍没有代表意见，起草时按实时勾选提示仍可核对的候选。
- **按科学问题筛选**。在 PDF 和编辑区按研究问题编号，或按实验设计、机理、测量、计算、外推、创新性、报告与复现筛选。查看[研究问题和遗漏提示](docs/USER-GUIDE.md#研究问题和遗漏提示)。
- **本地公式核查**。独立计算工具支持量纲检查、单位换算、原文值对比和单变量灵敏度。内置电芯比能量、恒流时长、焦耳热和相对变化示例。可直接输入算式，无需模型密钥。[操作与适用范围](docs/USER-GUIDE.md#本地公式核查)
- **复查后再排序**。官方 DeepSeek 或 Codex CLI 单模型的标准、深度审稿会对最多 12 条合格核心意见多读一轮，分开判断原文依据与问题影响。结论冲突的意见保留待核，末轮补回的意见一起排序。支持在 PDF 和编辑区按复查结果筛选。
- **条件估算**。每篇最多展示 3 项可回查的计算。核对两个输入、单位和适用条件，点击页码查看原文。另有同句电池能量、平均电压和恒流时长的本地估算。[查看操作与边界](docs/USER-GUIDE.md#优先级复查与条件估算)
- **实验设计与关键对照**。在单模型标准或深度审稿中，对适用稿件单独检查哪些条件一起变化、替代机理能否解释同一观测，以及现有对照能区分什么。每项保留两段可回查引文。已有对照能回答的问题只作记录，初读疑点继续接受反证核查和筛选。
- **回到原文判断**。在审稿意见中展开对照记录，分别打开操作和结果所在页。审稿编辑区与 PDF 侧边栏均支持按“实验设计与对照”筛选。参见[图文教程](docs/USER-GUIDE.md#实验设计与关键对照)。
- **单模型直接使用**。新配置预选官方 DeepSeek 的 `deepseek-flash`。可用环境变量 `DEEPSEEK_API_KEY`、已配置的本机 Harness 或会话密钥。保留已有模型设置。使用 DeepSeek 无需安装 Codex。
- **检查合并时遗漏的问题**。标准与深度审稿在存在合格落选候选时，检查一条意见能否真正回答另一条问题。合并复核最多补回或替换两条，之后按独立研究问题另核对最多两条补位，核心意见仍不超过 7 条。可查看具体理由和被替换的意见。
- **开放正文核对（单独勾选）**。从 [PMC 开放档案](https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/) 读取最多两篇符合条件的文献，提取方法和结果片段。区分摘要与正文来源，可直接核对同篇文献的支持证据与适用限制。
- **公开文献对照（可选）**。在标准或深度审稿里勾选检索，按研究方向和日期从 [Europe PMC](https://europepmc.org/RestfulWebService) 选取最多 4 篇公开论文。并排查看稿件原句与文献摘要，判断增量贡献、实验能否区分其他解释，以及证据支持的适用范围。可从对照直接跳转 PDF 或打开 DOI。
- **检索范围由你控制**。默认关闭。自动模式只向文献库发送预设主题词和日期，也可手填英文主题词。主题可能透露研究方向，请核对期刊要求。文献检索失败时保留正文审稿。
- 在 **方法与结论对照** 中逐项核对论文主张、研究实际测量的内容和结论的适用范围。点击页码回到支持这些判断的原句。
- 从候选意见或 PDF 侧栏可以打开关联原文、跨页续文、图题、表题和公式编号。蓝色高亮指向可唯一定位的文字或编号。无法获取坐标时打开对应页，图内数值和公式含义需人工确认。
- **独立评估整篇研究**。在 **审稿意见 → 运行 AI 审稿 → 标准**，同一模型以独立请求评估论文贡献、关键比较、最强支持证据和其他可能解释。技术审读同时核对方法、数据与计算。长文会提示独立初读是否节选。
- **复现检查**。标准和深度模式使用官方 DeepSeek 或 Codex CLI 单模型时，另一次独立阅读从样品、操作、比较条件、测量与模型验证追问实际可复现性。它只参考当前材料和研究计划，不读取历史审稿库。长论文有节选提示。
- **追踪未推荐的意见**。在 **意见筛选过程** 查看引文定位、反证复核、排序、汇总和最终检查。选择 **复现检查** 或 **汇总未选** 回看候选与理由。定稿按编号选择核查后的双语意见。人工编辑和采纳保留原始记录。
- **按证据筛选**。核查反证后，隐藏意见来源、打乱顺序并重新编号，结合原文比较各条对结论的影响。可在审稿区和 PDF 侧栏按影响、初读来源或复核状态筛选，展开查看理由。候选意见与人工选择分别保存。
- **双模型可选**。已配置官方 DeepSeek 并登录 Codex CLI 时可选双方独立初审、交叉复核，最后由 Codex CLI 汇总。两端接收必要文本和对方候选，使用前请核对授权。快速双审保留交叉复核。

独立科研初读和匿名排序适用于官方 DeepSeek 与 Codex CLI 的标准和深度审稿。匿名指隐藏意见提出者身份，稿件本身仍可能含作者信息。不启用检索时，随附的 66 条公开题录仅在本地按题名匹配。片段对照不能证明文献优先权，提交前请核读全文。 [配置和使用说明](docs/USER-GUIDE.md#结构化审稿)

![复现问题和候选意见筛选过程，合成数据](docs/images/15-screening.webp)

## 审稿与导出

- **先看整体，再核对细节。** 四栏中英文评审概括贡献、设计与证据、结论边界和修改优先级。可勾选写入新草稿。
- **在原文旁筛选。** 从 PDF 侧栏切换到全部候选，按等级和采纳状态筛选。点定位时列表保持原位。采纳、否决或撤销会同步到该版本的起草选择，保留原草稿和定稿。
- **核对数字与结论。** 结合表格复算、争议图表的本地 OCR 补读和决策冲突提示，回看证据页并自主决定是否采用。[审稿与导出](docs/USER-GUIDE.md#5-整理并导出审稿意见)

![虚构传感器研究的四栏整体评审，含中英文建议和对应 PDF 页码](docs/images/11-review-overview.webp)

## 能做什么

日常审稿可直接选「标准」。先展开研究问题、假设与核心结论，核对模型是否读懂论文，再查看候选意见的依据和对应原页。公式密集的论文可选「深度」，由独立的模型请求复核双语表述与推荐决策。

[三档模式与证据核查](docs/USER-GUIDE.md#结构化审稿) · [识别扫描页与公式](docs/USER-GUIDE.md#公式扫描件和原页复核) · [从旧版升级](docs/USER-GUIDE.md#7-备份迁移和升级)

![结构化审稿示例，展开研究问题、方法、结论、假设以及各阶段的请求和用量](docs/images/08-review-evidence.webp)

*界面使用虚构稿件和示例用量。每篇论文的处理时间和费用取决于页数、附件、模型与审稿深度。*

| 环节 | 功能 |
| --- | --- |
| 收件与进度 | 从自选文件夹取 PDF 或多选文件，勾选要导入的主稿、补充材料和普通附件。也可粘贴通知或订阅 IMAP 审稿邮件，管理邀请回复期限和审稿截止，导出 ICS 日历。 |
| 读稿与证据 | 连续上下滚动阅读高清 PDF，支持扩展阅读、划词翻译、框选批注和等级筛选。审稿时从原始 PDF 取文，在本机复用近期解析结果，对能识别的双栏正文按栏排序，并提示缺少文字层或提取不全的页面。 |
| 翻译 | 生成题目、关键词和摘要的对照译文，也可运行逐页全文翻译。 |
| 审稿 | 从 AI 候选和手工批注中勾选核心意见，生成中英双语草稿。可用专注编辑、拖动调整编辑区高度或按 `Ctrl+S` 保存。完成后留存采用版本，并分别导出作者版与编辑版。 |
| 返修评估 | 识别 `R1`、`R2` 等文件名后缀，按稿号或基础文件名查找旧稿，由审稿人确认关联。审稿时可对照前一版，按需选用回复信或补充材料。 |
| 工作区与外观 | 桌面版可备份、恢复和切换稿件库。界面支持四种主题，可设置浅色、深色或跟随系统，也可调整启动页和默认 PDF 缩放。 |

稿件原件、批注和生成版本由本机文件与 SQLite 管理。整理、阅读、手工批注和模板编辑可离线使用。启用远程模型时，界面会说明对应任务发送的数据范围。

## 安装 Windows 桌面版

1. 在 Windows 10 或 11 的 x64 系统上下载并运行安装程序。安装范围为当前 Windows 帐户。从 v0.1.2 或更早版本升级时，请先关闭 ReviewDesk，再手动运行 v0.22.0 安装程序。 [ReviewDesk-Setup.exe](https://github.com/orDrink/reviewdesk/releases/download/v0.22.0/ReviewDesk-Setup.exe) · [SHA-256 校验文件](https://github.com/orDrink/reviewdesk/releases/download/v0.22.0/ReviewDesk-Setup.sha256)
2. 从开始菜单打开 **ReviewDesk**。首次启动可选择已有稿件库的 `data` 文件夹，或使用桌面版的默认稿件库。
3. Windows 安装版 v0.1.3 起，默认在启动时从 GitHub 检查新版本并自动下载更新包。可在「模型与设置 → 软件更新」调整这两项设置。下载完成后点「退出并安装」并确认，再按 Windows 安装向导操作。升级后可继续使用原有稿件库。 [最新发布](https://github.com/orDrink/reviewdesk/releases/latest) · [安装、校验与备份说明](docs/WINDOWS-DESKTOP.md)

安装包已包含 Python 运行环境。使用本地阅读、批注和手工审稿无需配置模型。系统缺少 WebView2 Runtime 时可安装微软提供的运行组件。安装包暂未签名，Windows 可能提示「未知发布者」。 [微软 WebView2 下载](https://developer.microsoft.com/microsoft-edge/webview2/#download-section)

<details>
<summary>从源码启动浏览器版</summary>

在 Windows 安装 Python 3.11，解压源码 ZIP 后双击 `start.cmd`。首次启动会安装依赖，完成后浏览器打开 `http://127.0.0.1:8765/`。保持启动窗口打开，关闭时可按 `Ctrl+C`。 [v0.22.0 源码 ZIP](https://github.com/orDrink/reviewdesk/releases/download/v0.22.0/ReviewDesk-v0.22.0-source.zip)

如需更换端口或存放位置，可以在 PowerShell 中执行以下命令。

```powershell
.\start.cmd --port 8766 --data-dir 'D:\审稿资料\ReviewDesk'
```

启动后保持浏览器 URL 使用 `127.0.0.1` 或 `localhost`。可在设置中导出工作区，也可关闭审稿台后使用 `start.cmd --backup`。 [备份与恢复](docs/USER-GUIDE.md#7-备份迁移和升级)

</details>

## 许可与对应源码

ReviewDesk 软件以 GNU Affero 通用公共许可证第 3 版发布。稿件、审稿记录和凭据由使用者在本机管理。 [许可证全文](LICENSE)

v0.22.0 Windows 安装包使用 PyMuPDF 1.28.2 和 MuPDF 1.28.2。项目源码及构建脚本见本版源码包，两项 PDF 组件使用原先发布的同版本源码归档。

- [ReviewDesk v0.22.0 源码及构建脚本](https://github.com/orDrink/reviewdesk/releases/download/v0.22.0/ReviewDesk-v0.22.0-source.zip)
- [PyMuPDF 1.28.2 源码](https://github.com/orDrink/reviewdesk/releases/download/v0.1.0/pymupdf-1.28.2.tar.gz)
- [MuPDF 1.28.2 源码](https://github.com/orDrink/reviewdesk/releases/download/v0.1.0/mupdf-1.28.2-source.tar.gz)

## 审稿流程

常用的导入方式是在「模型与设置」中保存 PDF 收件文件夹。当前收件夹路径会显示在导入窗口，也可改为自己的本机下载路径。点「导入材料」，从收件夹选择 PDF，并在同一窗口粘贴期刊通知。应用列出文件夹第一层的 PDF，在稿件库中保存导入文件的副本。

1. **导入材料。** 每次导入对应一篇稿件。可多选 PDF、DOCX、保存的期刊网页 HTML、EML 邀请邮件、ZIP 审稿包和 RIS/BibTeX 书目，再勾选要保存的文件。也可将期刊通知的邮件主题和正文复制到「粘贴审稿通知」栏。系统保存通知文本，区分审稿截止和邀请回复期限，并在同一稿件内按文件内容去重。导入修回稿时可在预览中确认稿件和前一版。
2. **核对信息。** 粘贴邮件后可直接点「AI 识别并导入」，提取期刊、稿号、标题和截止日期。远程分析只使用去掉链接和邮箱地址的通知文本。作者、作者单位、关键词和摘要优先从本机 PDF 的封面和正文前几页读取，已有稿件也可从「材料与文献信息」预览并补充这些字段。待答复邀请的期限和审稿截止日可导出到 ICS 日历。RIS/BibTeX 可带到 Zotero。
3. **读原稿和批注。** PDF 连续上下滚动阅读，页码随阅读位置更新。放大时重新请求更清晰的页面预览。可框选批注、添加页级批注，或按问题等级筛选。开启「划词翻译」并确认所选模型后，在原稿上单击词语或拖选短语即可显示译文。点击批注可定位原页，也可导出带原生批注的 PDF 副本。
4. **运行自动化。** 选定主稿后可分别翻译、审稿或同时处理。翻译默认生成中文题目、关键词和摘要，也可选择「翻译全文」并按原稿页码阅读。对修回稿可勾选「对照前一版」，配合选中的回复信或补充材料生成返修评估。任务使用本机队列，切换页面后仍在处理。
5. **勾选和核读。** 模型会推荐最多 7 条核心意见，语言和格式问题单列。其余已核对原文的意见与手工批注可在候选列表里选择。审稿工作区可查看中英对照，也可切换单语。历史版本可对选中意见和摘要使用「精简并生成双语」。审稿结论和短摘要可以修改，逐条修改建议默认关闭。
6. **编辑、导出和留档。** 生成选中意见草稿时会保存为独立版本。有候选时点「编辑当前意见」，无候选时可直接编辑。用 `Ctrl+S` 保存并打开「提交前检查」。审稿意见和译文可导出 Markdown、Word 或 PDF，内部版还可包含编辑保密意见和推荐决策。在期刊系统提交后，回到稿件点 **完成审稿**，选择或粘贴实际采用的正文，记录完成时间和最终版本。

导入会保留附件原件。PDF 支持预览和批注，DOCX、TXT 和正文型 HTML 用于文本审读，其他附件可下载。需要登录期刊平台时，可打开取稿入口下载后再导入。

**本地 OCR（v0.1.6 起）**　在 Windows x64 桌面版打开 **模型与设置 → 本地 OCR → 一键安装 OCR**，或在翻译、审稿窗口直接安装。首次下载约 286 MB，无需预装 Python。安装完成后，RapidOCR 与 RapidLaTeXOCR 会按需补读扫描页和独立图片公式，支持离线识别。授权远程任务后，所需转写文本会随正文发送。官方 `deepseek-flash` 可在每次单独授权后附主稿页图复核。请对照原稿核查关键公式、图表与数据。 [安装 OCR 和复核原页](docs/USER-GUIDE.md#公式扫描件和原页复核)

**审稿复核（v0.1.7 起）**　针对期刊合并 PDF，识别重复标记稿、清稿、内嵌补充材料及审稿回复，清理页边行号。官方 DeepSeek 可检索相关原文段落，复核“未报告”等判断。展开阅读详情可查看实际审读范围、跳过的附页和需人工复核的图表。

**数据使用**　返修评估对照新旧稿文本，不会自动把你的历史定稿或手工批注作为模型输入。稿件文件和选中的回复信本身可能包含评审内容，授权远程处理前请确认发送范围。个人批注仍可手动选入草稿。

## 邮箱订阅

在 **模型与设置 → 邮箱订阅** 填写邮箱的 IMAP 服务器、账号、邮箱文件夹、发件人和主题规则。保存后可先测试连接和同步，再启用定时检查。ReviewDesk 运行时通过 IMAP over TLS 只读检查邮件，在本地识别稿号、标题和日期，按邮件与稿件标识去重。

自动获取主稿默认开启，可识别 Editorial Manager 邮件里的 **View Submission** 等明确取稿链接，也兼容部分邮箱安全网关改写的链接。邮箱订阅和粘贴通知都可以把识别到的原稿、投稿或评审入口保存在本机稿件记录中。需要登录或自动取稿失败时，从 **稿件库 → 待补 PDF** 打开稿件，在浏览器中进入期刊系统下载，再回到同一条记录补传。邮箱授权码可由 `REVIEWDESK_IMAP_PASSWORD` 环境变量提供，或在本次运行中临时填写。 [邮箱订阅配置与排障](docs/USER-GUIDE.md#邮箱订阅与补传-pdf)

## 模型设置

| 服务 | Base URL | 模型和密钥 |
| --- | --- | --- |
| Codex CLI | 本机已登录的 Codex 命令行工具 | 在模型连接选择 Codex CLI，或在运行审稿时单独选用。无需 DeepSeek 密钥。CLI 会连接远程模型服务。 |
| Ollama | `http://127.0.0.1:11434/v1` | 填已下载的模型名，例如 `qwen3:8b`。本机默认可留空密钥。 [Ollama 接口](https://docs.ollama.com/api/openai-compatibility) |
| LM Studio | `http://127.0.0.1:1234/v1` | 加载已下载模型并开启本地服务，填服务显示的模型 ID，启用鉴权时填写对应密钥。 [LM Studio 接口](https://lmstudio.ai/docs/developer/openai-compat) |
| OpenAI | `https://api.openai.com/v1` | 选账号可调用且支持 Chat Completions 的模型，配置 `OPENAI_API_KEY`。 [模型目录](https://developers.openai.com/api/docs/models) |
| DeepSeek | `https://api.deepseek.com` | 默认 `deepseek-flash`，支持 `deepseek-v4-pro`。默认读取 `DEEPSEEK_API_KEY`，也可使用 Harness 本机保存的 DeepSeek API 密钥。 [DeepSeek 接口](https://api-docs.deepseek.com/) |
| 其他兼容服务 | 服务给出的 OpenAI-compatible Base URL | 填准确模型 ID 及所需密钥。应用会拼接 `/chat/completions`，外部地址须使用 HTTPS。 |

用 Ollama 时，从 [官方下载页](https://ollama.com/download/windows) 安装后在 PowerShell 下载所选权重，例如 `ollama pull qwen3:8b`，再到设置中填写同名模型。可在 Ollama 服务进程配置 `OLLAMA_NO_CLOUD=1` 关闭云功能，长文任务可按本机资源调整 `OLLAMA_CONTEXT_LENGTH`，例如 `8192` 或更高。环境变量修改后重启 Ollama，再使用测试连接。 [Ollama 本地设置](https://docs.ollama.com/faq) · [Qwen3 8B 模型](https://ollama.com/library/qwen3:8b)

在界面直接填的 API 密钥只保留在本次应用进程内。也可将密钥设在系统环境变量中，在界面仅填变量名，重启应用后读取。连接测试使用固定测试文本。模型运行需要确认期刊允许本次用法，外部服务还需要逐任务明确允许发送正文。Elsevier、Wiley 和 Springer Nature 均发布了稿件保密和 AI 使用规则，使用前应核对所审期刊具体条款。 [Elsevier](https://www.elsevier.com/about/policies-and-standards/generative-ai-policies-for-journals) · [Wiley](https://authorservices-ppd.wiley.com/Reviewers/journal-reviewers/tools-and-resources/review-confidentiality-policy.html) · [Springer Nature](https://group.springernature.com/gp/group/ai/ai-guidance-for-researchers-editors-reviewers)

使用 DeepSeek 官方端点时，可留空手工密钥。环境中无 `DEEPSEEK_API_KEY` 时，应用会读取本机 DeepSeek Harness 凭据存储中的同名 API 密钥。设置页只显示密钥来源和检测状态。审稿任务由 ReviewDesk 直接调用官方 API。 [DeepSeek Harness 凭据存储](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/credentials/credentials-local/README.md)

## 常用工具与扩展路径

- **Zotero** 用于书目整理。目前通过 RIS/BibTeX 导入导出交换元数据。对保密稿件，按期刊要求选择本地文件和同步范围。 [Zotero 导入说明](https://www.zotero.org/support/adding_items_to_zotero/)
- **Docling** 或 **GROBID** 可独立部署，负责复杂 PDF OCR、表格或论文结构抽取，适合做本地预处理或后续接入。 [Docling](https://docling-project.github.io/docling/) · [GROBID](https://grobid.readthedocs.io/en/latest/)
- **LangGraph** 可在工作流需要多模型复核、跨任务持久化检查点或人工审批节点时作为编排层。当前应用已提供本地串行任务队列和审稿记录。 [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview)
- **n8n 自托管** 适合对接已有本地规则，例如将获得授权的邮件附件整理到待导入文件夹。应用提供本机 HTTP 接口，调用者须遵守稿件保密要求。 [n8n 自托管](https://docs.n8n.io/deploy/host-n8n.md)

## 界面与插图

页面的纸面配色、标题层级和蓝晒表达参考 [Atkins](https://ui.oiloil.org/works/atkins/)。首页插图由内置 ImageGen 生成，网站资源为 `reviewdesk/web/cyanotype-study.webp`。

<details><summary>插图生成提示词</summary>

> Original website hero art for an academic manuscript review workspace. Wide rectangular 3:2 contact cyanotype photogram on real cotton paper, 19th-century scientific field notebook feeling. Rich single-ink Prussian blue and ivory, mottled hand-coated edges, crisp real fine specimen detail. A delicate pressed branch of ginkgo leaves with radiating veins crosses the composition diagonally, with one small handmade circular slide mount showing a diatom in the lower right. Strong dark-blue field and cream/blue impressions, no modern lighting, no synthetic gradients. An original scientific archive plate, visually balanced and readable at 540px wide. No manuscript, no writing, no letters, no typography, no labels, no UI, no branding and no watermark. Fill the frame with the blue print, allow a narrow irregular unprinted paper edge only.

</details>
