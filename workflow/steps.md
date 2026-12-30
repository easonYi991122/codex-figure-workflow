# 一张图的 11 步

目录都在 `figures/<图号>/`。命令都在仓库根目录运行。标 ★ 的是作者确认，不能跳过。新图先用 `fig.py new` 建好；之后每进一步先运行 `python tools/fig.py gate <图号> <步号>`。

| 步 | 做什么 | 谁做 | 产物 |
|---|---|---|---|
| 0 | 一次性准备：期刊规定、风格 | 主控，`refs` | `library/local/project.md`、`library/local/style.md` |
| 1 | 核验科学内容，备齐参照 | `science`、`refs` | `science/verdict.json`、`refs/` |
| 2 | 内容卡和构图草稿 | 主控写卡，`layout` 出草稿 | `content_card.md`、`r1/draft/` |
| 3 ★ | 作者看内容和构图 | 作者 | `confirm … content` |
| 4 | 画组件，独立对照评级 | `component` 或 `image`、`figure-check` | `r<n>/components/<id>/` |
| 5 | 组件放回整图，交付 | `fig.py place`、`layout`，`fig.py deliver` | 审阅页“整图”和“组件”同一轮 |
| 6 ★ | 作者看组件 | 作者 | `confirm … components` |
| 7 | 装配，脚本测量 | `layout`，`fig.py check` | `r<n>/layout/` |
| 8 | 查错、科学复核，两个新子代理 | `figure-check`、`science-check` | `r<n>/check/` |
| 9 ★ | 作者看整图 | 作者 | `confirm … final` |
| 10 | 冻结，转 PPT，记经验 | 主控，`fig.py freeze`，`learn` | `final_<日期>/` |

## 0 一次性准备
整个项目做一次。从 `workflow/templates/project.md` 复制一份到 `library/local/project.md` 填写：目标期刊、单栏和双栏宽、最大高度、最小字号、文件格式、AI 制图规定（附网址和日期）、语言。风格按 `workflow/learning.md` 从参考里挑，写进 `library/local/style.md`。作者急着开画可以先用默认，看过第一件组件再定。

## 1 核验
1. `python tools/fig.py new <图号> --title … --width … --height … --min-pt <期刊最小字号> --min-mm 0.8`（测量按这两个数把关；`--height` 填上限，之后作者改尺寸用 `fig.py size`），把正文相关段落、图注、旧图复制进 `input/`。
2. 派 `science`：读 `input/`，列出图必须画对的结构、关系、方向和禁忌，写 `science/verdict.json`。
3. 先看参考库（`ref list`），按图类备参照，优先作者认可的范例。结构找同类实物或专业图，曲线找条件可比的原数据或实测图，整图找信息关系相近的版式。可共用。库里没有的派 `refs` 找。亲自打开看关键处，缺依据的部分先不画。

NO_GO 时把问题逐个问作者，改好后重新核验。

## 2 内容卡和构图
1. 按 `workflow/templates/content_card.md` 写内容卡。先定一句话结论和第一眼的重点。每格写一个读图问题，指出读者应凭哪处可见差异或关系作答。移出图的内容列给作者看，并记下要不要进图注。
2. 派 `layout` 出构图草稿，真实尺寸、真实文字、占位形状，写到 `r1/draft/A/`。没有明确的参考版式时出 2 案，`A` 和 `B` 的主次关系要真的不同，由两个子代理各画一案。
3. 缩半看视线顺序，原大核对每格问题、共同比例和对齐线。占位阶段就看不出关系的先退回。

## 3 ★ 内容和构图
先 `fig.py deliver` 交付草稿，再请作者看“整图”和“内容卡”。作者同意后：
`python tools/fig.py confirm <图号> content --words "<原话>" --files figures/<图号>/content_card.md figures/<图号>/r1/draft/<选中的>/layout.svg`

## 4 组件
1. 先 `fig.py round <图号>` 开新一轮。按选中草稿的占位给每件填 `workflow/templates/task_component.md`，写到 `r<n>/tasks/`。把读图问题、必要约束和参照传全，删掉无依据的造型、公式和特效要求。
2. 每件一个新子代理，最多同时 3 个。坐标图同样派。重复对象先做最关键的一件，独立评为精修后再供其他件复用，必要时先请作者看风格。
3. 每件派新的 `figure-check`，用 `task_check.md` 只给看图路径和核对材料。主控看图，核对文件哈希和回报，记在本轮对应复核任务单末尾。未达精修按意见退回，新轮保留其他件，改后另派独立复核。两轮仍未过，列差距给作者决定。
4. 用 `fig.py sheet` 比光色和风格（传各件已渲染的 `render.png`，不用再渲一遍）。
5. **组件要在整图里看。** 用 `fig.py place` 装进本轮的整图，它按草稿里的 `data-box` 换掉占位；提示缺 `data-box` 就派 `layout` 补上。原位核对相对大小、线重和可读性，全数达标后 `fig.py deliver`，才请作者审阅。

## 5–6 ★ 组件
作者在“组件”页逐件选“通过、要改、重画”并提交。读 `answers/r<n>.json`：
- 要改和重画的写新任务单，附作者原话和上一稿，进下一轮（`fig.py round`，全部组件和整图会一起带过去），只改这几件；改完放回整图，再交付。
- 没选的不算通过，问一句。
- 作者通过的组件记 `components` 确认，`--files` 列出每件选中的 `component.svg` 或 `image.png`，不写整个目录；和作者在审阅页提交的不一致时命令会拒绝。没改动的不用重新确认；之后改过的组件要再给作者看。

## 7 装配和测量
派 `layout` 从选中的草稿装配到同一轮的 `r<n>/layout/`，再运行一次 `fig.py place`。它交稿前要通过：
`python tools/fig.py check figures/<图号>/r<n>/layout/layout.svg figures/<图号>/r<n>/layout/qa`
主控自己再运行一次，并看渲染图。装配时要动组件的样子，先改组件文件再放回来，两边保持一致。

## 8 复核
同时派 `figure-check` 和 `science-check`，两个都是新子代理。把整图首读、等级和对照证据记在本轮复核任务单末尾。必须改的交给 `layout` 或 `component` 改，组件变更回第 4–6 步，重测后重新独立复核。最多 2 轮，仍未过就把分歧列给作者。

## 9 ★ 整图
先交付，再请作者看整图。每条意见先用 `fig.py feedback add` 逐字记下，用 `fig.py round` 开新一轮再改；改完先交付，再用 `feedback set … --status done --reply "怎么改的"`（没交付或不写回复会被拒绝）。不改的写 `wont` 和理由，由作者决定。改出新一轮后回到第 7 步，涉及组件修改先按第 4–6 步复核并请作者确认改件。
作者明确说定稿，才记 `final` 确认。之后内容卡、科学要求或整图再变，确认自动作废。

## 10 冻结
`python tools/fig.py gate <图号> 10`，然后 `python tools/fig.py freeze <图号>`。告诉作者文件在哪、哪些没检查（例如 PPT 没在 PowerPoint 里比对）。再按 `workflow/learning.md` 列出最多 3 条经验请作者定。

## 请作者看图
0. 先照 `AGENTS.md` 的“每次改动都要交付”做完，把 `deliver` 给的图和说明贴进会话。审阅页顶上如果提示两边不是同一版，说明没交付好，先补齐。告诉作者怎么放大：整图点“放大看”，组件点图；滚轮缩放，按住拖动，Esc 退出。
1. 助手要开着。没开就请作者双击根目录的“启动助手”。
2. 给出地址 `http://localhost:8792/<图号>/`（端口以 `doctor` 显示的为准），请作者在 App 的内置浏览器里打开（按 Ctrl+T 新开一页，粘贴地址）。
3. 告诉作者怎么提意见：
   - **整图：** 点浏览器工具栏的“提出修改要求”，再点图上的位置写意见。可以攒几条一起发。
   - **组件：** 在“组件”页逐件选，最后点“提交这一轮”，回来说一声。
4. 打钉的意见会带着组件 id（例如 `g#cloud`）、页面地址和截图。用 `feedback add --comp cloud` 记下，并看截图补上钉子在组件里的位置：`--fx` 是从蓝框左边算起占框宽的比例，`--fy` 是从上边算起占框高的比例（0 到 1）。地址末尾是哪一版，例如 `#fig/r1A` 是第 1 轮方案 A。没有组件 id 的，看截图判断位置，用 `--mm` 记；判断不了就问。

## 意见怎么处理
- 作者要重选构图：`fig.py round <图号> --draft` 开新一轮，只带组件，`layout` 在里面出 2–3 案，组件先占位。选定并记确认后，先 `fig.py round` 再装组件，不动刚确认的草稿。
- 作者说“没看到改动”，先查 `fig.py deliver` 有没有通过，不解释，补齐再贴一次。
- 只改作者点名的地方，别处保持原样；连带改动要说明。
- 后面的话取代前面的话；两条冲突时问。
- 换不换做法看问题的性质，不看改了几轮：一直在修细节就继续修；整体方向不对，或反复改仍说不清意思，就找参考、画 2–3 案给作者选。
- 改完和上一轮并排看，整体更差就退回上一轮再改。
- 一轮意见改完，按 `workflow/learning.md` 看有没有值得留的经验。
- 纯审美的分歧由作者定。
