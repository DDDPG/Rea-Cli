# 调用与交付规范

[English](README.md) · [规范首页](../README.zh-CN.md)

`reacli` 与 `rac` 是同一 CLI 的别名，Python 导入名为 `rac`。外部 Python 调度一次性隔离的 REAPER 进程，不维护常驻的宿主内会话。

## 选择执行路径

| 任务 | `0.2.0` 推荐路径 | 验收证据 |
|---|---|---|
| 查询或无损修改静态 RPP 字段 | `reacli rpp inspect` / 离线 `rac.rpp` | 单次重解析/inspect 或语义 diff |
| 注册表已封装的标准操作 | `reacli run --ops '[...]'` 或 `luagen.generate` → `runner.run` | Proof 无 `*_error` + 保存后工程断言 |
| 任意原生 ReaScript（Folder、多 Take、Master FX） | `reacli check --headless` + `reacli run [--include] --code '...'` | 855 API 静态预检 + 宿主读回 / 保存工程 |
| 工程离线渲染为音频 | `reacli render in.rpp out.wav` 或 `rac.media.render` | 新生成 WAV + `verify audio` 数值校验 |
| 自定义音频/MIDI 效果器 | `$RAC_REAPER_RESOURCE/Effects/` 下编写 JSFX + 宿主渲染 | `TrackFX_AddByName >= 0` + 渲染音频 DSP 验收 |

无需宿主运算时优先使用离线 `rac.rpp`；涉及插件状态、PPQ MIDI 或实际声音输出时走无头宿主。

## 准备环境

Python 3.10+、Lua 5.3/5.4 `luac`、REAPER 7.x、Linux Xvfb/dummy-audio 及 macOS CoreAudio/`-ApplePersistence NO` 配置详见[环境指南](../../docs/environment.md)。runner 默认关闭启动重扫（`vst_scan=2`），严禁用 `killall` 或复制 App 替代隔离调度。

## 执行和检查

1. **先静态预检：**`reacli run` 与 `rac.luagen.validate()` 默认同时执行 `luac -p` 语法校验和 855 个原生 `reaper.*` API 名称/参数个数校验（无头模式阻断 `reaper.defer`）；直接调用底层 `runner.run()` / `reacli exec` 前应先调用 `validate()`。
2. **保护原工程：**runner 打开原工程以解析相对素材路径，持久化修改一律通过 `save_as` 写入独立新路径。
3. **核查内部错误：**除 `proof.ok` 与 `proof_check(proof)` 外，须确认 `proof.result` 中无 `*_error` 键，再校验保存的 `.rpp` 或 `.wav`。

## 失败、重试与并发

`timeout`、`reaper_crash`、`proof_missing` 标记为可重试，但单次 `run()` 不自动重试；重试前先查运行日志排除弹窗或脚本故障。`Pool` 为各 worker 分配独立资源目录、拦截输出冲突，并在崩溃或缺 proof 时自动重建重试一次。

## 按任务提供交付证据

按交付物做单次匹配验收（静态 RPP 用 `rpp inspect`，独立 Lua 用 `reacli check`，16/24-bit 单/双声道 PCM WAV 用 `verify audio`）。`state_hash` 仅覆盖最多 50 轨/50 标记摘要，语义 diff 不等同于声音一致。退出码（`0`/`2`/`3`/`4`）与覆盖边界见 [docs/api.md](../../docs/api.md) 与 [docs/validation.md](../../docs/validation.md)。
