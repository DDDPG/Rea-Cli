# 从 0.1.0 迁移到 0.2.0

[English Migration Guide](migration-0.2.0.md) · [文档入口](README.md) · [中文 README](../README.zh-CN.md) · [API 与 CLI 指南](api.md) · [Harness 接入指南](harness/README.zh-CN.md)

`0.2.0` 对 `0.1.0` 保持 **100% 核心向后兼容**：所有 `0.1.0` 的 Python 模块与函数签名（`rac.rpp`、`rac.luagen`、`rac.runner`、`rac.media`、`rac.verify`）以及所有 `0.1.0` CLI 子命令（`rpp validate|diff|get`、`knowledge rpp|api`、`exec`、`pool exec`、`verify audio`、`resources`、`init`、`doctor`）均可原样运行，无需改动已有业务脚本。

在此基础上，`0.2.0` 精简了超过 50% 的生产代码体积，修复 100 个边界问题并固化为回归门禁，新增覆盖 855 个官方原生 ReaScript API 的静态签名/参数个数预检器，并将 `0.1.0` 中需要 4～6 步的 Agent 操作收敛为单条命令快路径（Fast Path），大幅降低 Agent 操作轮数、Token 消耗与 API 幻觉率。

---

## 1. 升级安装步骤

### 升级源码 Checkout 环境

```bash
cd /path/to/Rea-Cli
git pull
source .venv/bin/activate
python -m pip install --upgrade ./packages/reaper-parser './packages/reacli[audio]'
reacli --version
```

### 升级正式包 / 候选 Wheel 环境

```bash
python -m pip install --upgrade "reacli[audio]==0.2.0" "reaper-parser==0.1.0a1"
reacli --version
```

### 升级已有 Agent Harness 工作区（`Claude Code` / `Codex` / `Qwen Code`）

为防止误删用户工作区资产，`integrations/agents/reaper-agent-cli/scripts/install.py` 默认拒绝覆盖已存在的 `.reacli-toolkit` 与 `<harness>/skills/reaper-agent-cli` 目录。`0.1.0` 用户可任选以下两种方式平滑升级：

**方式 A —— 安装到新工作区（推荐）：**

```bash
python /path/to/Rea-Cli/integrations/agents/reaper-agent-cli/scripts/install.py \
  --source /path/to/Rea-Cli \
  --project ./my-reaper-work-020 \
  --harness all
```

**方式 B —— 在原有 `0.1.0` 工作区原地刷新 Skill 与绑定环境：**

该操作不会触碰工作区中已编写的 `.rpp`、`.lua`、`.jsfx`、`.wav` 工程文件，也不会修改 `.claude/settings.json` 等 Harness 自身配置：

```bash
cd ./my-reaper-work
rm -rf .reacli-toolkit \
       .claude/skills/reaper-agent-cli \
       .agents/skills/reaper-agent-cli \
       .qwen/skills/reaper-agent-cli

python /path/to/Rea-Cli/integrations/agents/reaper-agent-cli/scripts/install.py \
  --source /path/to/Rea-Cli \
  --project . \
  --harness all
```

> 若此前在 `.reacli-toolkit/resource/Effects/` 下放置过自定义 `.jsfx` 插件，请在删除 `.reacli-toolkit` 前先备份 `Effects/` 目录，重装后再拷回 `.reacli-toolkit/resource/Effects/`。

---

## 2. 升级注意事项与行为增强对照

`0.2.0` 保持 `0.1.0` 接口契约不变，同时将原本要等到 REAPER 启动后才会暴露的错误前移到 `<20 ms` 的离线预检阶段：

| 模块 / 命令 | `0.1.0` 行为 | `0.2.0` 行为与迁移提示 |
|---|---|---|
| `rac.luagen.validate(path)` | 仅调用 `luac -p` 检查语法；拼错 `reaper.*` 函数名或传错参数个数要等到 REAPER 宿主运行时才报错。 | 默认同时校验 Lua 语法与 855 个原生 `reaper.*` API 名称及参数个数（`check_reaper_api=True, allow_defer=True`），并在报错中直接给出候选官方函数签名。**仅当脚本故意调用 SWS 等第三方扩展 API（如 `reaper.CF_*`、`reaper.SNM_*`）时**，请显式传入 `validate(path, check_reaper_api=False)`。 |
| `toolkit.py compose` | 目标文件存在时拒绝写入；允许在无头脚本中混入 `reaper.defer()` 导致宿主挂死超时。 | 默认启用 `allow_defer=False` 拦截无头 `defer`/`runloop` 死循环，自动创建缺失的父目录，并新增 `--force`（`overwrite=True`）方便多轮快速改写。 |
| `rac.luagen.generate(intent, out_path)` | 要求 `out_path` 的父目录必须提前存在。 | 自动创建父目录（`mkdir(parents=True, exist_ok=True)`）。 |
| `reacli rpp get` | 仅支持 `tracks`、`markers`、`track:N:KEY`，且含冒号的键名会被截断。 | 保留全部 `0.1.0` 用法，修复含冒号键名解析，并新增 `project:KEY`（如 `project:TEMPO`）与 `track:N:item:M:KEY`（如 `track:0:item:0:MUTE`）。 |
| `reacli verify audio` | 仅支持 `--expect k=v` 形式参数。 | 同时兼容 `0.1.0` 的 `--expect duration=1 not_silent=1` 与精简位置参数 `duration=1.0 tol=0.05 not_silent no_clipping`。 |
| 子命令 `--help` 与 `--json` | `reacli knowledge --help`、`reacli verify help` 会报未知参数/子命令错误。 | 所有子命令统一兼容 `-h`、`--help`、`help` 以及 `--json` 参数。 |
| 100 项底层边界修复 | RPP 转义、Lua 标准库越界、并发锁与 WAV 解析存在极端边界漏洞。 | 全部修复并转化为带明确原因与提示的自动化门禁（例如 `track.set_volume_db <= -150` 自动归零静音、`marker.add` 保留显式 ID、24-bit WAV 符号扩展与 NaN/Inf 校验加固）。 |

---

## 3. 工作流对照：从 `0.1.0` 多步串联升级到 `0.2.0` 单步快路径

旧命令依然可用，但将脚本或 Agent 提示词迁移至 `0.2.0` 快路径通常可减少 50%～65% 的交互轮次与 Token 消耗：

| 常见场景 | `0.1.0` 多步做法 | `0.2.0` 单命令快路径 |
|---|---|---|
| **离线全量盘点 `.rpp` 工程** | `reacli rpp validate` + 多次 `rpp get` + 手写 Python `parse()` 脚本 | `reacli rpp inspect session.rpp` |
| **读取工程级 / Item 级字段** | 手写 Python 遍历 AST 节点 | `reacli rpp get session.rpp project:TEMPO` / `track:0:item:0:MUTE` |
| **查询 API 签名与 RPP 字段** | 逐个调用 `reacli knowledge api Fn`；RPP 必须加前缀 `track:VOLPAN` | 批量紧凑查询：`reacli knowledge api CountTracks InsertTrackAtIndex AddProjectMarker --compact` · 跨节查询：`reacli knowledge rpp MUTESOLO` · 模糊检索：`reacli knowledge search envelope` |
| **预检手写 ReaScript Lua** | `luac -p script.lua`（不查假 API，不拦 `reaper.defer`） | `reacli check script.lua --headless`（或 Python `rac.luagen.check_api(code, allow_defer=False)`） |
| **宿主执行 + 另存 + 渲染音频** | `reacli resources` -> 改 `entry.lua` / `compose` -> `reacli exec` -> 手写 Python `rac.media.render()` | `reacli run [--project in.rpp] [--include helper.lua] --code '...' --save-as out.rpp --render out.wav` |
| **直接将 `.rpp` 渲染为 `.wav`** | 手写临时 Python 脚本调用 `rac.media.render(...)` | `reacli render session.rpp out.wav --srate 48000 --channels 2` |

---

## 4. 代码迁移对照示例

### 示例 A —— 用一条 `reacli run` 替代 `resources` + `compose` + `exec` + `render`

**`0.1.0` 写法（4 个步骤 + 多份中间文件）：**

```bash
reacli resources --output ./work
python .qwen/skills/reaper-agent-cli/scripts/toolkit.py compose body.lua ./work/edit.lua
reacli exec --project ./work/minimal.rpp --script ./work/edit.lua --save-as ./out/session.rpp
python -c 'from rac.media import render; render("./out/session.rpp", work_dir="./out/render_work")'
```

**`0.2.0` 写法（1 条命令；省略 `--project` 时自动以内置 `minimal.rpp` 为起点）：**

```bash
reacli run \
  --code 'reaper.InsertTrackAtIndex(0, true); local tr = reaper.GetTrack(0, 0); reaper.GetSetMediaTrackInfo_String(tr, "P_NAME", "Lead", true); RUN.result = {tracks = reaper.CountTracks(0)}' \
  --save-as ./out/session.rpp \
  --render ./out/preview.wav --srate 48000 --channels 2
```

如果编写了独立的 Lua 函数库或待测脚本（如 `answer.lua`），只需传入 `--include answer.lua --code '...'`，`reacli run` 会先对所有脚本做静态 API 预检，再在隔离宿主中一次性完成加载、验证、保存与渲染。

### 示例 B —— 在 Python 中使用静态 ReaScript API 预检器

```python
from rac.luagen import check_api

issues = check_api(
    'local tr = reaper.GetTrack(0, 0)\n'
    'reaper.SetTrackVolume(tr, 0.5)\n',
    allow_defer=False,
)
for issue in issues:
    print(issue["code"], issue["fn"], [s["lua_signature"] for s in issue["suggestions"]])
```

`check_api` 会自动剥离 Lua 注释与字符串字面量，精确核对全部 855 个原生 `reaper.*` 函数的名称与必选/可选参数个数（兼容字符串输出缓冲区省略写法），在 `allow_defer=False` 时阻断无头 `reaper.defer` 死循环，并在启动 REAPER 之前直接推荐 `reaper.SetMediaTrackInfo_Value(...)` 等正确签名。

完整可运行的 `0.2.0` 快路径脚本见 [examples/fastpath_020.py](../examples/fastpath_020.py)，配套精简版 Agent Skill 规范见 [SKILL.md](../integrations/agents/reaper-agent-cli/SKILL.md)。
