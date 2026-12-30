---
name: cnc-cam-programming
description: 根据已批准的工艺方案为三轴 CNC 铣削生成 CAM 刀路并后处理 G 代码。当需要给零件编程、创建刀路工序或输出铣削加工代码时使用本技能。 中文触发词：CAM 编程、刀路生成、后处理、生成 G 代码、数控编程。
triggers:
  - CAM 编程
  - 刀路生成
  - 后处理
  - 生成 G 代码
  - 数控编程
license: MIT
---

# CNC CAM 编程

把已批准的工艺方案变成后处理 G 代码和刀路报告。任何程序在通过 `cnc-nc-verification` 之前都视为未验证。

## 进入条件

- Manufacturing IR 校验通过且就绪。
- 工艺方案存在，包含装夹、工序和切削参数。
- 机床配置 JSON 存在，包含行程、主轴上限、进给上限和后处理方言。
- 缺少任何一项就停下，输出缺口清单，不许猜测。

## 工具选择

- **FreeCAD Path**：通过 `freecad-mcp` 或 `FreeCADCmd` 无界面运行。用于 Job 设置、毛坯、刀具控制器、Profile、Pocket、Drilling 和修饰。注意 FreeCAD 1.1 与 weekly 开发版的 CAM API 有差异，必须记录具体版本。
- **build123d-mcp、agentcad**：建立夹具、毛坯和验证用几何，导出 STEP 或 STL。
- **OpenCAMLib**（LGPL-2.1）：可选库，提供 DropCutter、Waterline、三维精加工刀路。闭源产品集成前先核对许可义务。
- **FabRouter**（Apache-2.0）：可选，用于快速 DFM 反馈或图纸输出，不能替代机床验证。

## 操作步骤

1. 按路径加载原始 STEP，校验 SHA-256 与 IR 一致。
2. 建立 CAM Job，毛坯、坐标系和夹具假设与工艺方案一致。
3. 按工艺方案添加刀具，记录刀号、直径、刃数、悬伸和刀柄。
4. 按计划顺序创建工序，设置安全高度、退刀高度、下刀量、行距、进给、下刀进给和主轴转速。
5. 重新计算并检查刀路，确认没有空工序、漏选面或异常快移。
6. 用与机床配置匹配的方言和后处理器输出。记录后处理器名称和版本。
7. 保存 G 代码和刀路报告，包含工序列表、切削长度、快移长度、预计时间和警告。
8. **交接给 `cnc-nc-verification`。** 在验证通过并有人类批准前，不能声称程序安全、可用或可投产。

## 刀路报告结构

```json
{
  "schema": "snail.cam_report.v1",
  "case_id": "case_001",
  "source_sha256": "...",
  "cad_tool": "FreeCAD 1.1.4 Path",
  "machine_profile": "example-3axis-vmc",
  "post_processor": "fanuc_mm",
  "operations": [
    {
      "id": "OP10",
      "type": "facing",
      "tool_number": 1,
      "cut_length_mm": 820.0,
      "rapid_length_mm": 120.0,
      "estimated_minutes": 1.4,
      "warnings": []
    }
  ],
  "gcode_file": "part.nc",
  "gcode_sha256": "...",
  "verification_required": true
}
```

## 硬性规则

- 禁止连接、写入或控制机床、PLC 和机器人。禁止调用任何机床控制接口。
- 不能使用没有记录的后处理器或机床配置。
- 不能编造刀具库中不存在的刀具。
- 原始输入保持只读，输出写到新的案例目录。
- 某种操作因 CAM 能力缺失无法生成时，记录为阻塞。其余操作只可用于分析，不能当作完整程序。
- 任何人工改动 feeds 插件输出参数的地方，都要记录改动原因。

## 相关能力

- 技能 `cnc-process-planning`
- 技能 `cnc-nc-verification`
- 集成 `freecad-mcp`
- 集成 `build123d-mcp`
- 集成 `agentcad`
