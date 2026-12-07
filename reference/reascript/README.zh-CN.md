# ReaScript 对象与 FX 规范

[English](README.md) · [规范首页](../README.zh-CN.md)

外部 `import rac` 负责隔离进程调度；宿主内 Lua 脚本调用原生 `reaper.FunctionName(...)`（[官方文档](https://www.reaper.fm/sdk/reascript/reascripthelp.html)）。编写前用 `rac knowledge api Fn1 Fn2 --compact` 批量核对签名，并用 `reacli check script.lua --headless` 静态预检。

## 先定位对象再修改

轨道与媒体项均为 0 基索引且随增删偏移，结构修改后需重新获取指针并判空：
- **轨道与 Folder：**总线通过 `GetMasterTrack(0)` 获取（切勿用 `GetTrack(0, -1)`）；Folder 层级由跨轨 `I_FOLDERDEPTH`（`1` 开启、`0` 普通、`-N` 闭合）决定，需核验闭合平衡。
- **Item、Take 与 MIDI：**多数接口仅作用于 `GetActiveTake(item)`，多 take 需用 `CountTakes`/`GetTake` 显式遍历；MIDI 时间必须经 `MIDI_GetPPQPosFromProjTime` 换算并在编辑后调用 `MIDI_Sort(take)`。
- **包络与标记：**`GetTrackEnvelopeByName` 需判空，配合 `ScaleToEnvelopeMode` 换算后调用 `Envelope_SortPoints`；`EnumProjectMarkers(i)` 遍历下标 `0..n-1` 与显式 Marker ID 不同。

超出 [OP_REGISTRY](../../packages/reacli/src/rac/luagen/generator.py) 的完整范例见 [examples/show_session.lua](../../examples/show_session.lua) 与 [examples/show_session.py](../../examples/show_session.py)。

## FX：识别、设置、读回

1. 断言 `TrackFX_AddByName(...) >= 0` 并核对 `TrackFX_GetFXName`，添加失败时立即中止。
2. 先通过 `TrackFX_GetParamName` 确认参数身份，不硬编码未经核验的参数序号。
3. `TrackFX_SetParamNormalized` 仅接受 `0..1` 归一化值而非物理单位（Hz/dB）；ReaEQ 可优先使用 EQ 专用 API，其余单调连续参数应结合 `TrackFX_GetFormattedParamValue` 校准并在保存重开后读回确认。

## Action 与持久化

优先调用直接 API 而非数字 Action ID（`NamedCommandLookup` 仅解析命名命令；[actions_index.json](../knowledge/reascript/actions_index.json) 仅为历史版本参考）。通过显式 `save_as` 持久化工程，无头同步执行中严禁调用 `reaper.defer()`。

## 渲染

渲染输出到全新路径并显式指定采样率、声道数与混响/延迟尾音（推荐 `reacli render` 或 `rac.media.render`）。API `RENDER_FORMAT` 与 RPP `<RENDER_CFG>` 编码结构不同，切勿手拼编码字节；执行后必须校验实际音频产物。参考[调用规范](../workflow/README.zh-CN.md)、[render_internals.md](../knowledge/reascript/render_internals.md) 与 [api_pitfalls.json](../knowledge/reascript/api_pitfalls.json)。
