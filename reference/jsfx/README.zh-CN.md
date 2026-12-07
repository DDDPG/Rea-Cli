# JSFX 编写与集成规范

[English](README.md) · [规范首页](../README.zh-CN.md)

JSFX 使用 Cockos **EEL2** 语言（[官方文档](https://www.reaper.fm/sdk/js/)），既非 Lua 也非 Python；`luac -p` 无法校验 JSFX，RPP 解析通过也不代表 DSP 正确。

## 区分源码与实例

自定义 `.jsfx` 源码应保存在 `$RAC_REAPER_RESOURCE/Effects/` 下，通过 `TrackFX_AddByName(tr, "JS: effect_name.jsfx", false, -1)` 加载并断言返回值 `>= 0`。RPP 中的 `<JS>` 块属于宿主序列化的实例状态，按 [RPP 边界](../rpp/README.zh-CN.md)原样保留，切勿凭 slider 声明臆造。

## 开发检查

- **EEL2 函数位置红线：**自定义 `function f(x) (...)` **只能定义在 `@init` 段内**；若写在 `@sample` 或 `@slider` 内会导致编译失败并输出全静音。条件与循环使用 `cond ? a : b` 和 `while (cond) (...)`。
- **生命周期与宿主音频验收：**严格分离 `@init` 初始化、`@slider` 系数更新、`@block` 与 `@sample`（`spl0`、`spl1`、`srate`），覆盖采样率变化、声道范围、参数极值与反馈尾音；通过 `reacli render` 或 `rac.media.render` 实机渲染并验证增益、主频、静音/旁通、削波与重开状态。

## 已有学习资料

- [历史手册](../knowledge/reascript/jsfx/README.md) 与 [jsfx_reference.json](../knowledge/reascript/jsfx/jsfx_reference.json)：REAPER 7.78 时期 EEL2 参考快照。
- 教学示例（署名见 [SOURCES.md](../SOURCES.md)）：[gain_simple.jsfx](../knowledge/reascript/jsfx/examples/gain_simple.jsfx)（双声道无平滑增益）、[delay_basic.jsfx](../knowledge/reascript/jsfx/examples/delay_basic.jsfx)（需注意零延迟槽位与反馈尾音边界）与 [midi_monitor.jsfx](../knowledge/reascript/jsfx/examples/midi_monitor.jsfx)。
