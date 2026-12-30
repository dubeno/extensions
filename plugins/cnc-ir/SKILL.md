---
name: cnc-ir
description: 对 CNC 输入文件计算指纹、生成带显式未知项的 Manufacturing IR 骨架，并执行就绪门禁校验。当需要在任何 CNC 推理之前整理输入或检查加工信息是否齐全时通过 scripts/mfg_ir.py 调用本插件。 中文触发词：加工信息整理、文件指纹、输入校验、IR 校验。
triggers:
  - 加工信息整理
  - 文件指纹
  - 输入校验
  - IR 校验
license: MIT
---

# cnc-ir 插件

零依赖 Python 脚本，用于每个 CNC 案例的第一步和最后一步门禁。

## 命令

```bash
# 对单个文件计算指纹并识别格式
python plugins/cnc-ir/scripts/mfg_ir.py inspect part.step --json

# 从案例目录生成确定性 Manufacturing IR 骨架
python plugins/cnc-ir/scripts/mfg_ir.py plan cases/case_001 --out cases/case_001/ir.json

# 带客户明确声明的事实
python plugins/cnc-ir/scripts/mfg_ir.py plan cases/case_001 --units mm --material Al6061-T6 --stock 100x80x20 --out ir.json

# 校验结构、溯源和就绪状态
python plugins/cnc-ir/scripts/mfg_ir.py validate ir.json
```

`validate` 退出码：0 表示结构有效且就绪，2 表示结构有效但未就绪，1 表示输入无效。

## 保证什么

- 每个输入文件都有 SHA-256。
- 不编造几何、材料、单位或毛坯。缺失事实变成未知项。
- 每个源文件哈希都必须出现在 `provenance.source_sha256`。
- 已确认的几何特征必须列出 B-rep 面 ID。
- 就绪要求单位、材料、毛坯、已解析几何齐全，且没有阻塞未知项和未关闭冲突。

## 不做什么

- 不解析 STEP 几何。几何用 `cad-mcp-server`、`build123d-mcp` 或 `agentcad` 读取后写入 IR。
- 不做特征识别，使用 `cnc-feature-recognition` 技能。
- 不判断零件能不能安全加工。
