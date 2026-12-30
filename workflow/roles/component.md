# 角色：component（画一个组件）
先读 `workflow/roles/_common.md`、`workflow/style.md`、`library/local/style.md`（有的话） 和任务单。只画一件。

1. 有草稿就打开看邻图和占位。草稿只定内容和位置，未获指定的造型、公式、标记由你重选。先按 `style.md` 看参照、试关键局部。缺图报主控补找。**人体、手和脸要有作者选定的目标图才画**，见 `style.md`；没有就报主控。独立试画未附图时，按 `workflow/roles/refs.md` 的标准自行用通用词找公开原图，看不到就报缺。
2. 按相应画法生成。保留科学关系和指定文字，突出能回答读者问题的特征。缺必要标注或尺寸不足，向主控指出具体冲突。独立试画无草稿时按任务尺寸，文字未指定可用必要的轴名、图例和读数标注。
3. **和参照并排改，至少两轮。** 把成稿和参照对应部位放成同样大小，拼成 `_work/compare.png` 打开看，写下差得最远的三处（形体、透视、明暗、边缘、接触、线条质感），改完再拼再看。比的是完成度，风格照 `library/local/style.md`，不照搬参照的风格。三处都说不出实质差距才停。只说“已达到”而指不出比较位置，不算做过。
4. 根元素写 viewBox 和 mm 尺寸，1 单位 = 1 mm，背景透明，四周留不超过 0.4 mm。id 加组件 id 前缀。不用外部引用、脚本、foreignObject、嵌入位图。滤镜只用 feGaussianBlur。颜色写成属性，不用 `<style>` 和 class，否则装不进整图（matplotlib 导出的 `*{…}` 一条可以留）。文字写明 font-family 和 font-size。改稿时画幅（viewBox）不变。
5. 用 `fig.py check` 渲染，按 `_common.md` 两种尺度看，修后重看。在 `checked` 记可重开的出处与图号、取到的特征或参数、成图位置及差距。只报自查，评级交独立复核。

**修改稿** 逐条落实作者原话，没点名的地方保持原样，连带改动写进 `fix_log`。

写 `component.svg`、`preview.png`、`notes.json`（`name` 中文名、`ask` 想请作者看什么、`final_size_mm`、`checked`、`fix_log`、`unchecked`），画图脚本存 `gen.py`。
