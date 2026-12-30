---
name: cnc-manufacturing-ir
description: 从 STEP、图纸、工艺单和机床资料构建、校验并门禁 Manufacturing IR 加工中间表示。当需要在特征识别、工艺规划、CAM、DFM 或报价之前统一加工信息，或检查加工信息是否齐全可继续时使用本技能。 中文触发词：加工信息、加工中间表示、结构化加工信息、信息门禁、加工数据校验。
triggers:
  - 加工信息
  - 加工中间表示
  - 结构化加工信息
  - 信息门禁
  - 加工数据校验
license: MIT
---

# CNC Manufacturing IR 加工中间表示

文件解析和后续每一步推理之间只保留一份带版本的 JSON 记录。大模型负责调度工具和读取 IR，不负责凭空写几何数值。

## 操作步骤

1. **给输入文件打指纹。** 对每个客户输入运行 `python plugins/cnc-ir/scripts/mfg_ir.py inspect <file>`。
2. **生成 IR 骨架。** 运行 `python plugins/cnc-ir/scripts/mfg_ir.py plan <case_dir> --out ir.json`。只有客户明确声明时，才加 `--units mm`、`--material Al6061-T6`、`--stock 100x80x20`。
3. **用确定性工具填几何。** 推荐 `cad-mcp-server` 的 `inspect`、`find_entities`、`measure`、`describe_pmi`，或用 `build123d-mcp`、`agentcad` 读取 OCCT B-rep。把工具名、版本和文件 SHA-256 写进 `provenance`。
4. **填图纸要求。** 使用 `cnc-drawing-review` 的记录。每条要求保留页码、边框或 DXF 句柄和置信度。
5. **填特征。** 使用 `cnc-feature-recognition`。已确认的几何特征必须列出 B-rep 面 ID。
6. **记录未知项和冲突。** 缺失的材料、单位、毛坯、模糊公差都写成未知项，是否阻塞要如实填写。
7. **校验并门禁。** 运行 `python plugins/cnc-ir/scripts/mfg_ir.py validate ir.json`。只有 `ready: true` 才能进入工艺规划、CAM 和报价。

## 就绪门禁

`ready` 为真必须同时满足：

- `units.length` 是 `mm` 或 `inch`，且有来源记录
- `material.spec` 非空且不是 `unknown`
- 毛坯三维尺寸都是正数
- `geometry.bbox` 存在，且来自确定性解析器
- 没有 `blocking: true` 的未知项
- 没有状态为 `open` 的冲突

## 证据规则

- 每个实测数值都要能追到源文件 SHA-256 和产生它的工具。
- 特征参数保留单位。英寸模型不能直接混进毫米字段。
- 尽量保留原始工具输出的哈希或引用。同一文件重新运行同一工具，数值必须可复现。
- `candidate` 表示已检测但未验证，`confirmed` 表示已用 B-rep 面 ID 或客户书面确认，`refused` 表示识别器明确拒绝给出结论。

## Schema

JSON Schema 位于 `references/manufacturing-ir.schema.json`。插件在 Schema 之上补充跨字段就绪检查。

## 相关能力

- 插件 `cnc-ir`
- 技能 `cnc-drawing-review`
- 技能 `cnc-feature-recognition`
- 集成 `cad-mcp-server`
- 集成 `build123d-mcp`
- 集成 `agentcad`
