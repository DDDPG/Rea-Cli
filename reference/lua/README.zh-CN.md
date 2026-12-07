# Lua 组合与执行规范

[English](README.md) · [规范首页](../README.zh-CN.md)

包内 [entry.lua](../../packages/reacli/src/rac/data/lua/entry.lua) 与 11 个 [stdlib](../../packages/reacli/src/rac/data/lua/stdlib/) 片段是唯一正本（通过 `rac resources --output ./templates` 或 `rac.resources.read_text` 获取），不在 skill 中重复维护副本。

## 生成操作

`rac.luagen.generate(intent, out_path=None)` 会自动创建缺失的父目录，按 [OP_REGISTRY](../../packages/reacli/src/rac/luagen/generator.py) 校验操作名与参数类型，按需内联 `std_*` 片段，并同时执行 `luac -p` 语法检查与原生 ReaScript API 静态校验。由于被拒绝的 stdlib 操作会写入 `op_N_error` 而不一定中断整个脚本，执行后必须检查 `proof.result`。

## 自定义 body

超出 `OP_REGISTRY` 的操作可直接通过 `reacli run [--include helper.lua] --code '...'` 单步执行，或在 `entry.lua` 中替换 `body()`（保留 `pcall`、`RUN.result`、`save_as`、proof 与退出协议）。手写或组合脚本执行前应使用 `reacli check script.lua --headless` 或 `rac.luagen.validate(path, allow_defer=False)` 预检：

- `validate()` 默认同时校验 Lua 5.3/5.4 语法与 855 个原生 `reaper.*` 函数签名及参数个数（仅在调用第三方扩展时显式传 `check_reaper_api=False`）。
- `stdlib/*.lua`（`track`、`item`、`take`、`fx`、`env`、`midi`、`marker`、`routing`、`project`、`render`、`snapshot`）通过文本拼接定义 `std_*` 表而非 `require()` 模块，统一返回 `{ok=true, value=...}` 或 `{ok=false, reason=...}`。

## 可运行 inspector 与完整示例

在仓库根目录构建只读工程检查脚本（构建阶段无需启动 REAPER）：

```bash
python reference/lua/examples/build_inspector.py ./inspect-project.lua
```

[build_inspector.py](examples/build_inspector.py) 将 [inspect_project.body.lua](examples/inspect_project.body.lua) 注入 `entry.lua` 并完成语法校验与排他写入。完整宿主流程参见 [examples/fastpath_020.py](../../examples/fastpath_020.py)、[examples/create_project.py](../../examples/create_project.py) 与 [examples/README.md](../../examples/README.md)。同步模板执行完 `body()` 后立即退出宿主，无头自动化中严禁调用 `reaper.defer()`。
