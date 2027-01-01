# 复核任务单 · <图号> 第 <n> 轮 · <figure-check 组件 / figure-check 整图 / science-check>

- 先只打开待审图，记下首读。<组件 id 及文件或整图 layout/layout.svg，成品尺寸、原大预览、放大图 qa/render.png>

## 首读后再看
- 读图问题与核对依据（组件单或内容卡）：
- 可打开的参照及对应部位：
- 实测（适用时给 measure.json、gaps.json）：
- 仍有效的作者原话（逐字）、上一版（如有）：
- 科学要求：`science/verdict.json`，正文摘录：`input/`
- 只写入：整图 `figures/<图号>/r<n>/check/<figure 或 science>/`。主体件只回报、不写文件；简单件（写明哪几件）另写前后关系到 `figures/<图号>/r<n>/check/layers/<名字>/`。

不附绘制方自评或上次评级。

**science-check** 另外写明：原图和正文的路径（有原图必给，附放大图）、作者说明过的项目事实（逐字）、同一套里有相同仪器或步骤的图。作者对画法的意见单列一段，标上“不算科学依据”。不写“已按意见改好”，也不写你觉得哪里对。

**layers-check** 不用上面的格式，只写：各组件 id 和文件（画完就派，一张任务单最多 5 件）、每件画的是什么、是不是剖面图，只写入 `figures/<图号>/r<n>/check/layers/<名字>/`，一张任务单一个目录。不写你怀疑哪里有错。
