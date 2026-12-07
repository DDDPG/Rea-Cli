# REAPER 自动化开发规范

[English](README.md) · [项目首页](../README.zh-CN.md) · [API 签名](../docs/api.md) · [Agent skill](../integrations/agents/reaper-agent-cli/SKILL.md)

本手册定义基于 `reacli`（`0.2.0`）的路径选择、单位语义、对象身份与结果验收边界；精确签名以 [docs/api.md](../docs/api.md) 与包内索引为准。

## 主题导航

| 规范 | 核心检查点 | English |
|---|---|---|
| [调用与交付](workflow/README.zh-CN.md) | 路径选择、`0.2.0` 单步快路径、proof、重试、并发 | [Invocation](workflow/README.md) |
| [RPP](rpp/README.zh-CN.md) | 上下文、单位、无损修改、不透明块、语义 diff | [RPP](rpp/README.md) |
| [ReaScript](reascript/README.zh-CN.md) | Track/folder/item/take/envelope/MIDI、FX 单位、渲染 | [ReaScript](reascript/README.md) |
| [Lua](lua/README.zh-CN.md) | 生成器注册表、855 API 静态预检、自定义 body、stdlib | [Lua](lua/README.md) |
| [JSFX](jsfx/README.zh-CN.md) | EEL2 `@init` 红线、实例状态、DSP 验证与示例 | [JSFX](jsfx/README.md) |
| [历史证据资料](knowledge/README.zh-CN.md) | 导入笔记/索引、版本与知识缺口 | [Evidence archive](knowledge/README.md) |

可运行示例见 [examples/README.md](../examples/README.md)，精简版 Agent 契约见 [SKILL.md](../integrations/agents/reaper-agent-cli/SKILL.md)。

## 信息优先级

- **当前约定：**[环境](../docs/environment.md)、[API 指南](../docs/api.md)、`packages/reacli/src/rac/` 实现及本目录双语规范。
- **测试证据：**[验证记录](../docs/validation.md)。文档更新不等同于新增实机测试。
- **历史证据：**`knowledge/` 保留导入实验记录、日期与署名，不代表当前本机宿主认证。

## 唯一正本与分发范围

`rac knowledge api ...` 读取 [api_index.json](../packages/reacli/src/rac/data/knowledge/api_index.json)；`rac knowledge rpp ...` 读取 [rpp_schema.json](../packages/reacli/src/rac/data/knowledge/rpp_schema.json)；`rac resources` 导出 [entry.lua](../packages/reacli/src/rac/data/lua/entry.lua)、`minimal.rpp` 与 11 个 [stdlib](../packages/reacli/src/rac/data/lua/stdlib/) 片段。`reference/` 与 `integrations/agents/` 仅随 Git 交付、不进入 wheel/sdist；候选包中的 `reaper-agent-cli.zip` 可配合正式 wheel 独立安装。

## 维护方式

保持 [source-manifest.json](source-manifest.json) 中原始 `source_sha256` 不变，修改跟踪文件后同步更新目标哈希。来源署名与再分发边界遵循 [SOURCES.md](SOURCES.md) 与 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)。
