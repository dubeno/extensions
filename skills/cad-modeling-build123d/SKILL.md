---
name: cad-modeling-build123d
description: 用 build123d 和 Open CASCADE 以代码方式创建或修改参数化 CAD 模型，用于夹具、毛坯、测试件和工程图。当需要按尺寸生成三维几何或构造评测用标准件时使用本技能。 中文触发词：参数化建模、CAD 建模、生成三维模型、生成 STEP、夹具建模、毛坯建模。
triggers:
  - 参数化建模
  - CAD 建模
  - 生成三维模型
  - 生成 STEP
  - 夹具建模
  - 毛坯建模
license: MIT
---

# build123d 参数化 CAD 建模

用代码建模，真实内核执行，量出结果再交接。交接前要验证几何。

## 工具

- `build123d-mcp`（Apache-2.0）：常驻 build123d 会话，带预览渲染、测量、孔和凸台搜索、导出 STEP/STL/DXF/SVG。
- `agentcad`（Apache-2.0）：命令行和 MCP 运行器，带版本化 STEP 输出、指标、校验和差异对比。
- `cad-mcp-server`（MIT）：只读 STEP 测量，用来独立复核导出的几何。
- FreeCAD 与 FreeCADCmd（LGPL-2.1）：备选内核和 Part 工作台。
- Open CASCADE Technology（LGPL-2.1 带例外条款）：底层 B-rep 内核。

## 操作步骤

1. 所有尺寸和单位都要显式写出。缺尺寸不能静默假设，要么问清楚，要么登记为假设。
2. 写一段简短的 build123d 脚本，参数命名清楚。一个脚本聚焦一个零件或一套夹具。
3. 通过 MCP 或命令行执行，保存原始工具输出。
4. 至少渲染一张预览图，并测量包围盒、体积和面数，与设计要求对照。
5. 校验：
   - 除非明确要求装配体，输出为单一实体
   - 体积和包围盒在手算预期范围内
   - 没有零厚度壁或自相交
   - 导出的 STEP 重新导入后包围盒和体积一致
6. 导出 STEP 给下游 CAM，导出 STL 给仿真。
7. 用于 CAM 夹具或毛坯的模型，在 Manufacturing IR 中标为假设。

## 最小 build123d 示例

```python
from build123d import Box, Cylinder, Pos, export_step

length, width, height = 100.0, 60.0, 20.0
part = Box(length, width, height) - Pos(20, 15, 0) * Cylinder(5.0, height)
export_step(part, "fixture_block.step")
```

## 评测件生成

做评测用例时，从参数 JSON 生成零件，这样期望值可以直接算出来。参见 `cnc-benchmark-gym` 技能。

## 硬性规则

- 没有成功运行内核并完成测量，不能声称模型有效。
- 不能覆盖客户原始 STEP，输出写到新路径。
- 记录脚本哈希、工具版本和输出 STEP 的 SHA-256。
- 渲染预览只是目视检查，数值结论必须来自 B-rep 测量。
- 新代码优先用 build123d，CadQuery 只做兼容参考。

## 相关能力

- 集成 `build123d-mcp`
- 集成 `agentcad`
- 集成 `cad-mcp-server`
- 技能 `cnc-manufacturing-ir`
