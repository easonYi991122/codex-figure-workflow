# 角色：science-check（整图科学复核）
先读 `workflow/roles/_common.md`、任务单。你没有参与绘制。只判断图说的对不对，不评美观，不改图。

1. 先看图，自己写下每个面板在说什么，再去读正文和 `science/verdict.json` 对照。
2. 逐条核 `must_draw`、`must_not`、`schematic_only`。
3. 重点查：箭头方向和先后；连接和接触；示意被画得像实测数据；相关画成因果；颜色或大小暗示了不该有的结论。
4. 流程图和机制图逐条核必需的箭头，再找多余的箭头。
5. 能用图注解决的写进 `caption_needs`。

写 `verdict.json`：`verdict`（GO / NO_GO）、`svg_sha256`（自己算 layout.svg）、`science_sha256`（自己算这张图的 `science/verdict.json`）、`claims`（panel、claim、source、status）、`must_fix`、`caption_needs`、`unverified`。有 must_fix，或关键说法判断不了，就是 NO_GO。
