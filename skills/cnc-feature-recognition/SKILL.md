---
name: cnc-feature-recognition
description: 从 CAD 几何中确定性地识别制造特征，并带上面 ID 和实测参数。当需要从 STEP 或 B-rep 文件中提取孔、腔、槽、台阶、凸台、圆角、倒角用于工艺规划或 DFM 时使用本技能。 中文触发词：特征识别、孔识别、腔体识别、槽识别、几何特征提取、B-rep 识别。
triggers:
  - 特征识别
  - 孔识别
  - 腔体识别
  - 槽识别
  - 几何特征提取
  - B-rep 识别
license: MIT
---

# CNC 特征识别

特征必须从几何量出来，并带面 ID 证据。不能凭截图声称存在某个特征。

## 推荐工具

- `pzfreo/quiddity`（Apache-2.0）：纯 Rust 引擎加 Python 绑定，结果确定，不依赖商业 CAD 许可。直接读 STEP，识别孔、腔、槽、凸台、台阶、圆角、倒角、阵列，并给出未证明或拒绝的记录。公开 MFInstSeg 召回：孔 96%、圆角 87%、腔 85%、O 形圈 85%、台阶 71%、槽 63%、倒角 54%，整体 77%，误报约 14%。这些数字是能力边界参考，不能当成保证。
- `spkane/freecad-addon-robust-mcp-server` 的 `cam_analyze_model`：列出模型面和可钻孔，供 CAM 选择基准面。
- `cad-mcp-server` 的 `find_entities`：按曲面类型、半径、轴线、面积独立查询面，用来复核识别器结果。
- `connorkapoor/Palmetto`：属性邻接图特征识别和 DFM 检查的参考实现。

## 操作步骤

1. 从 Manufacturing IR 锁定 STEP 文件 SHA-256。文件变了就拒绝分析。
2. 运行确定性识别器，把原始输出和 IR 一起保存。
3. 查看 `face_accounting` 或等价的未解释面报告。程序不报错不代表所有特征都找到了。
4. 至少用两个独立来源交叉验证：识别器结果对照直接 B-rep 查询的圆柱、深度和包围盒。
5. 把每个特征转成 IR 记录：
   - `id`：稳定编号，例如 `F-001`
   - `type`：`through_hole`、`blind_hole`、`counterbore`、`countersink`、`threaded_hole`、`pocket`、`slot`、`step`、`boss`、`fillet`、`chamfer` 或 `other`
   - `parameters`：按 IR 单位系统填数值
   - `faces`：B-rep 面 ID
   - `status`：`confirmed`、`candidate` 或 `refused`
   - `source`：`geometry`
6. 明确记录拒绝结果，不能悄悄丢掉。
7. 低置信度或未支持的曲面类型标为 `candidate`，不要标成 `confirmed`。
8. 图纸有标注但几何没有对应特征，或几何有孔但图纸没有标注尺寸时，加入冲突或未知项。

## 校验检查

- 每个 `confirmed` 的几何特征至少列出一个面 ID。
- 已识别特征的面数之和不能与总面数矛盾而又没有解释。
- 直径、深度、位置都是正数，且位于零件包围盒内。
- 英寸模型按 IR 单位系统换算，并记录换算来源。
- 同一文件哈希重复识别，特征和面 ID 必须一致。

## 局限

- 倒角和槽的召回率较低，需要用图像、射线或剖切查询复核。
- 自由曲面、铸件和薄板特征需要专门分析。
- 特征识别不负责标注公差，公差来自图纸。
- 有未证明的面不等于零件报废，它只是需要人工或第二个工具确认的问题。

## 相关能力

- 技能 `cnc-manufacturing-ir`
- 集成 `cad-mcp-server`
- 集成 `freecad-mcp`
- 技能 `cnc-dfm-quote`
