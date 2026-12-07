# RPP 编辑规范

[English](README.md) · [规范首页](../README.zh-CN.md)

RPP 是具有上下文语义与不透明状态块的嵌套文本格式。请使用 [rac.rpp / reaper_parser](../../docs/api.md#read-edit-and-compare-rpp-files)，切勿跨 track、item、take 全局文本替换同名键。

## 读取、修改、保留

读取文件时传入 `Path("input.rpp")`（避免不存在的字符串路径被当作 RPP 源码解析），通过 `doc.project` 视图或 `rac.rpp.patch` 修改后用 `doc.save(path, overwrite=True)` 或原始字节写出，完整保留未改动行、未知字段、换行符与不透明块。离线验收优先用 `rac rpp inspect output.rpp` 单次全量盘点，或用 `rac rpp get output.rpp project:TEMPO` / `track:0:item:0:MUTE` 与 `rac rpp diff input.rpp output.rpp`（存在差异时退出码为 `2`）。[annotated_tree.md](../knowledge/rpp/annotated_tree.md) 仅为注释示例，不可直接运行。

## 单位与上下文

| 属性 | RPP 字段与 1 基位置 | 宿主 ReaScript 对应项 |
|---|---|---|
| 轨道增益 | `track:VOLPAN` field 1（`linear = 10**(dB/20)`，`0` 对应 `-inf dB`） | `D_VOL`（线性幅度） |
| 轨道声像 | `track:VOLPAN` field 2（`-1..1`） | `D_PAN`（`-1..1`） |
| 轨道静音 / 独奏 | `track:MUTESOLO` field 1 / 2 | `B_MUTE`（`0/1`）、`I_SOLO`（`0/1/2`） |
| Item 时间与静音 | `item:POSITION`、`item:LENGTH`（秒）、`item:MUTE` | `D_POSITION`、`D_LENGTH`、`B_MUTE` |
| Take 偏移与速率 | 对应 take 的 `SOFFS`、`PLAYRATE` | `D_STARTOFFS`、`D_PLAYRATE` |

Schema 的 `fields()` / `set_field()` 为 **1 基**索引；Python 轨道/媒体项下标及 `raw()` / `set_raw()` / `patch.set_value()` 为 **0 基**索引。多 take 需区分各自片段，Marker ID 是显式工程编号而非列表位置。音量包络在 ReaScript 中需配合 `GetEnvelopeScalingMode` 与 `ScaleToEnvelopeMode` 换算，切勿将推子域值直接写入 RPP `PT` 行（见 [semantics_formulas.md](../knowledge/rpp/semantics_formulas.md)）；MIDI PPQ 分辨率由 source 决定，不可假定恒为 960。

## 不透明数据与对象身份

原样保留 `<VST>`、`<AU>`、`<CLAP>`、`<JS>`、`<RENDER_CFG>`、`<RECORD_CFG>`、节拍器编码、SysEx 与未知 source。仅改 `PRESETNAME` 不会生效预设，随意替换 `FXID`/GUID 会破坏包络绑定；插件参数、复杂路由与未知块统一交由宿主 API 处理。详见 [blob_denylist.md](../knowledge/rpp/blob_denylist.md)、[gap_registry.md](../knowledge/rpp/gap_registry.md)、[rpp_schema.json](../../packages/reacli/src/rac/data/knowledge/rpp_schema.json) 与 [extract_report.json](../knowledge/rpp/extract_report.json)。
