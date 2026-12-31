# Codex Figure Workflow

用 ChatGPT 桌面 App（Codex）画科研示意图的一套流程。你说清楚要画什么、看图提意见；ChatGPT 负责核对科学内容、找参考、画组件、装配、量间距、找错，并记住你的喜好。

*A workflow for drawing scientific schematics inside the ChatGPT desktop app (Codex). You review; the agent checks the science, finds references, draws, measures and learns your taste. Instructions are in Chinese.*

## 一句话开始
在 ChatGPT 桌面 App 里新建对话，选 GPT-6.3 Astra，发这一句：

```text
帮我部署 https://github.com/easonYi991122/codex-figure-workflow ，并指导我使用
```

它会下载、装好需要的包，再带你把一张水循环示例图从提意见做到定稿。你只要在它说明用途后点允许联网下载，并按提示双击一次“启动助手”。想自己动手装，看 [START_HERE.md](START_HERE.md)。

<details>
<summary><b>给 AI 助手：怎么部署</b>（用户不用看）</summary>

用户把这个网址发给你，就是同意你下载这个仓库、装 `requirements.txt` 里的四个包。照顺序做：

1. **下载。** 当前文件夹里已经有本仓库就直接用，不重复下载。否则下载到当前工作文件夹下的 `codex-figure-workflow/`；当前文件夹属于别的 git 项目，就先问用户放哪。同名文件夹已存在时不覆盖，先看里面是什么。
   - 有 git：`git clone --depth 1 https://github.com/easonYi991122/codex-figure-workflow.git`
   - 没有 git：下载并解压 `https://github.com/easonYi991122/codex-figure-workflow/archive/refs/heads/main.zip`
   - 命令行在沙箱里默认不能联网。能用 GitHub 连接器取全部文件也可以，取完核对文件数。否则先用一句话告诉用户“要联网下载，会弹一次授权框”，再为这条下载命令申请授权。不借别的工具（如 `node_repl`）绕过去：它的授权框不写要做什么，用户没法判断。被拒绝就停下说明。
2. **装包。** 要 Python 3.10 以上，在仓库根目录运行 `python -m pip install -r requirements.txt`，已经装好就跳过。没有 Python 时先问用户，同意后再装，装完请用户重启 App。
3. **接着做。** 把工作目录设成仓库根目录，完整读 `AGENTS.md` 和 `.agents/skills/figure-workflow/SKILL.md`，从“开始配置”第 2 步做起，在这个对话里一直带到用户会用。不要停在“已经部署好了”。

不要自己启动助手或浏览器：在沙箱里开会弹错误框、留下关不掉的进程。

</details>

![自带范例：同一套几何，三种风格](docs/styles.png)

*自带范例，内容虚构。同一套几何，左起柔和立体、哑光、平面线稿。风格由你挑，不写死。*

## 怎么运作
1. 核验科学内容，备好参考，写内容卡，出构图草稿。**你确认内容和构图。**
2. 逐件画组件，由没参与绘制的新线程对照参考评级，没到“精修”就退回。**你逐件审。**
3. 装配，脚本测量字号和间距，再由两个新线程分别查错和复核科学内容。**你确认整图。**
4. 冻结，导出 SVG、PNG 和 PPT。PPT 里每个图形和每处文字都能单独改，组件是同名的组合。

没有你的确认记录，检查脚本不会放行下一步。每次改动，组件页和整图必须同一轮一起更新，并在会话里给出大图链接；只更新了一边，`deliver` 命令会退回；没交付的改动不会出现在审阅页上。组件有几种画法可选时，每种都能装进整图里看。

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
| `examples/` | 教学用的水循环示例图，内容虚构；教法在 `workflow/tutorial.md` |
| `figures/` | 你的图，默认不进 git |

## 测过什么，没测过什么
**在 Windows 11 的 ChatGPT App 里实际用过：** 启动引导、构图草稿、逐件审阅、打钉意见的接收，以及一张真实的图的组件绘制和独立评级。那次绘制时，参考文件夹里放了作者认可的成品图；没有好参考时能画到什么程度，没有测过。

**一句话部署：** 在作者电脑的一个全新对话里发上面那句话，从下载、开助手、打钉、选组件、改图、两个独立复核，到水循环示例定稿并导出三个文件，约 14 分钟走完（这是较早的一版，之后加的检查没有重新计时）。那台电脑已装好 Python 和四个包，文件是经 GitHub 连接器下载的；全新电脑、没有连接器时的联网授权下载，还没有测过。

**在 Windows 11 上用脚本反复试过：** 画图时强制结束助手或正常退出，Edge 都会跟着全部关掉；同时最多开 2 个画图用的 Edge。在 ChatGPT App 里也走过一次：主控和 3 个并行的子代理都检查成功，没有弹窗和残留；助手没开时，命令马上停下并说明怎么办。

**还没有测过：**
- 从零开始画完一张自己的图并定稿（只走完过水循环示例的后半程）。
- 参考库、归纳风格、记经验这几项，只测过脚本和网页，没有在 App 里让 ChatGPT 完整走过。
- 在整图里切换画法、没交付的改动不显示：只在脚本和普通浏览器里试过。
- ChatGPT 的会话里看不到图：Windows 版 App 试过几种办法，都显示不出本机的图片（可能是 [openai/codex#69456](https://github.com/openai/codex/issues/69456)）。每次交付会给“打开整图”的链接，点开看大图，或者看审阅页；链接在会话里能显示，点开后的样子没有逐项核对。
- 专查“谁在前、谁在后”的工序（`layers-check`、`fig.py zoom`）：在 App 里由 ChatGPT 走过几次，流程走得通，但还没有实际拦下过画错的图。
- “每次改动两边同时更新”的检查和审阅页的“放大看”：脚本和普通浏览器里试过，还没在 App 里让 ChatGPT 完整走过；放大时打钉也没有在 App 里试过。
- macOS。
- 导出的 PPT：在 Windows 版 PowerPoint 16 里拿几张图和原图比对过，几乎一样。没有在 Mac 版 PowerPoint、WPS、Keynote 里看过。蒙版、图案填充、复杂裁剪这些 PowerPoint 没有的画法会放成小图片，导出时会列出来；椭圆形的放射渐变按正圆画，深浅略有不同。

**要留意：**
- App 的沙箱常常不让 ChatGPT 下载图片。它找到的参考可能只有网址，需要你打开后把图拖进参考库。
- 画图和复核用的是同一家的模型，可能有相同的盲点。科学内容请自己认真看。
- 这是画示意图的工具，不处理原始实验图像，也不生成实验数据。投稿前请查期刊对 AI 制图的规定。

## 版权
还没有选定开源许可证，所以默认保留所有权利。想改编或再发布，请先开 issue 问一声。`library/exemplars/ppg_review_fig3.png` 是仓库作者的综述图，只作参考，请不要转用。
