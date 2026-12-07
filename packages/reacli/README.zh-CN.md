# ReaCli

基于 [`reaper-parser`](https://pypi.org/project/reaper-parser/) 的 REAPER 工程检查、静态 ReaScript API 预检、隔离执行与结果验证工具。

## 安装

```sh
python -m pip install reacli
# WAV / 渲染音频校验需要可选 audio extra：
python -m pip install "reacli[audio]"
# 锁定 0.2.0 正式发布组合：
python -m pip install "reacli==0.2.0" "reaper-parser==0.2.0"
```

CLI 的 `reacli` 与 `rac` 完全等价，Python 导入包名为 `rac`。
离线 RPP 检查与 Lua API 预检仅需 Python 3.10+；无头宿主执行需要 macOS 或 Linux 上的 REAPER 7.x（详见[环境配置指南](https://github.com/DDDPG/Rea-Cli/blob/main/docs/environment.md)）。

## 0.2.0 核心快路径

```sh
# 离线环境自检、全量 RPP 盘点与批量紧凑查询原生 API
reacli doctor --profile offline --json
reacli rpp inspect session.rpp
reacli knowledge api CountTracks InsertTrackAtIndex AddProjectMarker --compact
reacli knowledge search envelope

# <20 ms 静态 Lua 预检（覆盖 855 个官方原生 ReaScript API + 参数个数）
reacli check ./authored.lua --headless

# 单步隔离执行 REAPER、另存工程并直出 WAV 渲染
reacli run --code 'reaper.SetCurrentBPM(0, 128, true); RUN.result = {bpm = reaper.Master_GetTempo()}' \
  --save-as ./out/session.rpp --render ./out/preview.wav --srate 48000 --channels 2
reacli render ./out/session.rpp ./out/master.wav --srate 48000 --channels 2
reacli verify audio ./out/preview.wav duration=1.0 tol=0.5 no_clipping
```

## 文档与 Agent 接入

- [完整仓库与中文 README](https://github.com/DDDPG/Rea-Cli/blob/main/README.zh-CN.md) · [English README](https://github.com/DDDPG/Rea-Cli/blob/main/README.md)
- [从 0.1.0 迁移到 0.2.0 指南](https://github.com/DDDPG/Rea-Cli/blob/main/docs/migration-0.2.0.zh-CN.md) · [更新日志](https://github.com/DDDPG/Rea-Cli/blob/main/CHANGELOG.md)
- [生态指南](https://github.com/DDDPG/Rea-Cli/blob/main/docs/ecosystem/README.md) · [共享解析器与音频 API](https://github.com/DDDPG/Rea-Cli/blob/main/docs/ecosystem/api.zh-CN.md)
- [Claude Code / Codex / Qwen Code 接入指南](https://github.com/DDDPG/Rea-Cli/blob/main/docs/harness/README.zh-CN.md) · [贡献指南](https://github.com/DDDPG/Rea-Cli/blob/main/CONTRIBUTING.md)

源码开发时请在 monorepo 根目录安装 `./packages/reaper-parser` 与 `./packages/reacli`，不要把源码 checkout 与已发布包混用。

## 许可证

项目自有代码和原创文档采用 [MIT 许可证](https://github.com/DDDPG/Rea-Cli/blob/main/LICENSE)。发行包中的参考数据继续遵循自身来源条款并保留署名；其中 Cockos API 参考资料保留来源链接，并按适用的上游条款使用。来源与再分发信息见[包内第三方声明](https://github.com/DDDPG/Rea-Cli/blob/main/packages/reacli/THIRD_PARTY_NOTICES.md)。
