# Codex Figure Workflow

用 ChatGPT 桌面 App（Codex）画科研示意图的一套流程。你说清楚要画什么、看图提意见；ChatGPT 负责核对科学内容、找参考、画组件、装配、量间距、找错，并记住你的喜好。

*A workflow for drawing scientific schematics inside the ChatGPT desktop app (Codex). You review; the agent checks the science, finds references, draws, measures and learns your taste. Instructions are in Chinese.*

**从这里开始：[START_HERE.md](START_HERE.md)**

![自带范例：同一套几何，三种风格](docs/styles.png)

*自带范例，内容虚构。同一套几何，左起柔和立体、哑光、平面线稿。风格由你挑，不写死。*

## 怎么运作
1. 核验科学内容，备好参考，写内容卡，出构图草稿。**你确认内容和构图。**
2. 逐件画组件，由没参与绘制的新线程对照参考评级，没到“精修”就退回。**你逐件审。**
3. 装配，脚本测量字号和间距，再由两个新线程分别查错和复核科学内容。**你确认整图。**
4. 冻结，导出 SVG、PNG 和 PPT。

没有你的确认记录，检查脚本不会放行下一步。

## 越用越合心意
- **你给参考：** 把喜欢的图拖进参考库页面，或直接发在对话里。
- **它找参考：** 说“找几张参考”，它去找几张差别明显的公开图，附出处和许可，由你选“值得学、只学一部分、不要”。
- **它归纳：** 从你选的图里找共同点，画一件小样给你看。你同意的才写进本项目的风格。
- **它记经验：** 每轮意见改完，挑出换一张图也会犯的问题，问你要不要留。你同意的，之后每次开画前都会先读。

参考、取舍、经验、本项目的风格和期刊设定都存在 `library/local/`，不进 git。细则见 [workflow/learning.md](workflow/learning.md)。

## 需要什么
- ChatGPT 桌面 App，能选 GPT-6.3 Astra 和生图的付费套餐
- Python 3.10 以上，以及 `requirements.txt` 里的四个包
- 本机的 Edge 或 Chrome
- 不需要另装命令行版 Codex

## 目录
| 位置 | 内容 |
|---|---|
| `AGENTS.md` | ChatGPT 遵守的规则 |
| `workflow/` | 步骤、学习办法、角色说明、任务单模板、通用画法、设定模板 |
| `library/` | 自带范例和画图脚本；你的参考库 |
| `tools/`、`tests/` | 检查、审阅页、导出，及其测试 |
| `examples/` | 一张走完各步的虚构示例图 |
| `figures/` | 你的图，默认不进 git |

## 测过什么，没测过什么
**在 Windows 11 的 ChatGPT App 里实际用过：** 启动引导、构图草稿、逐件审阅、打钉意见的接收，以及一张真实的图的组件绘制和独立评级。那次绘制时，参考文件夹里放了作者认可的成品图；没有好参考时能画到什么程度，没有测过。

**在 Windows 11 上用脚本反复试过：** 画图时强制结束助手或正常退出，Edge 都会跟着全部关掉；同时最多开 2 个画图用的 Edge。

**还没有测过：**
- 上面这套新的开浏览器方式，还没有在 ChatGPT App 里完整走过。
- 从头到尾画完一张图并定稿。
- 参考库、归纳风格、记经验这几项，只测过脚本和网页，没有在 App 里让 ChatGPT 完整走过。
- macOS。
- 导出的 PPT 里是一张 SVG，在 PowerPoint 里“转换为形状”后的效果没有逐项核对。

**要留意：**
- App 的沙箱常常不让 ChatGPT 下载图片。它找到的参考可能只有网址，需要你打开后把图拖进参考库。
- 画图和复核用的是同一家的模型，可能有相同的盲点。科学内容请自己认真看。
- 这是画示意图的工具，不处理原始实验图像，也不生成实验数据。投稿前请查期刊对 AI 制图的规定。

## 版权
还没有选定开源许可证，所以默认保留所有权利。想改编或再发布，请先开 issue 问一声。`library/exemplars/ppg_review_fig3.png` 是仓库作者的综述图，只作参考，请不要转用。
