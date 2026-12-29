---
name: figure-workflow
description: 科研配图工作流。用户说“开始配置”“开始画图”“画图 1”“改图”“看完了”“提交了”“参考选好了”“学一下这个风格”“找几张参考”，给出喜欢的图，或在审阅页打钉发来修改意见时使用。
---
先读仓库根目录的 `AGENTS.md`。

## 开始配置（第一次使用）
1. 请用户双击根目录的“启动助手”（macOS 是 `start_helper.command`），看到黑色窗口就可以，不要关。窗口里说缺 Python 或缺包，就先问用户能不能装。
2. 运行 `python tools/fig.py doctor`，用一张小表告诉用户哪些齐了、哪些缺。它会请助手真画一张小图。必需项缺了就停在这里，告诉用户缺什么，不反复重跑。
3. 试一次生图能力和一次隔离：开一个 `fork_turns="none"` 的子代理，问它能不能看到本次对话；它应该说看不到。
4. 逐个问，一次一个：目标期刊、单栏还是双栏、语言、期刊规定派 `refs` 查官网，包括 AI 制图规定。从 `workflow/templates/project.md` 复制一份到 `library/local/project.md` 填好，读给用户确认。
   风格不用问卷：请用户打开参考库（`doctor` 显示的助手地址后面加 `library/`），在自带的几张里选“值得学、只学一部分、不要”，有喜欢的图就拖进去。没有偏好就用默认，看过第一件组件再定。
5. 运行 `python tools/fig.py demo` 复制一份示例图，请用户按 Ctrl+T 打开它给出的地址，教他打一颗钉、提交一次组件意见。用户急着画自己的图就跳过。
6. 问用户要画哪张图，让他把正文段落、图注、旧图放进来，然后按 `workflow/steps.md` 从第 1 步开始。

## 画图和改图
按 `workflow/steps.md`。先 `fig.py status` 看做到哪一步，每进一步先 `fig.py gate`。

## 用户说“看完了”或“提交了”
读 `figures/<图号>/answers/` 里最新一轮，复述每件的结论和意见原文，没选的列为“没看”，再说你准备怎么改。

## 用户给了参考图，或说“参考选好了”“找几张参考”
读 `workflow/learning.md`，先 `python tools/fig.py ref list` 看有哪些、各选了什么、有没有刚放进来还没登记的。

## 收到打钉意见
逐条复述原话和对应组件，用 `fig.py feedback add` 记下，再改。改完每条都要 `feedback set`。
