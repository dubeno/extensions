---
name: cnc-nc-verification
description: 在人工批准前验证后处理 G 代码，使用静态检查、材料去除仿真、几何比对和独立规则。当需要检查任何 .nc 程序是否存在超行程、碰撞、过切、缺少进给、主轴状态异常或仿真结果不符时使用本技能。 中文触发词：G 代码验证、程序校验、加工仿真、过切检查、碰撞检查、上机前检查。
triggers:
  - G 代码验证
  - 程序校验
  - 加工仿真
  - 过切检查
  - 碰撞检查
  - 上机前检查
license: MIT
---

# CNC NC 程序验证

失败即拦截。单个工具报告干净只是证据，不是机床安全证书。

## 判定状态

- `PASS`：所有必需证据层都运行完成，且没有错误或未关闭的检查项。
- `FAIL`：至少存在一条可复现的规则违规，或几何偏差超过容差。
- `UNKNOWN`：必需证据缺失、工具不可用或置信度不足。

不能把 `UNKNOWN` 改成 `PASS`。不能让写 G 代码的同一个代理充当唯一验证者。

## 必需证据层

1. **锁定指纹。** 记录 G 代码 SHA-256、机床配置 SHA-256、后处理器和目标模型 SHA-256。
2. **静态检查。** 运行 `cnc-verify` 插件的 `verify_gcode.py`，有需要时再通过 MCP 运行 `cnc-gate`。检查项包括含圆弧极值的行程边界、进给缺失、主轴状态、快移安全高度、快移进入毛坯、换刀状态和未知 G 代码。`verify_gcode.py` 带严格词法守卫：出现宏变量 `#`、表达式或方括号运算、不支持的地址字、未闭合或嵌套的括号注释、非整数 G/M 代码（例如 G90.1）时一律判 `FAIL`，不静默忽略该行。同一行的括号注释会被剥离，注释前后的代码都保留并参与计算。
3. **材料去除仿真。** 环境可用时运行 CAMotics `camsim program.nc sim.stl --resolution medium --binary`。G 代码没有进给值时不会切除材料。CAMotics 是三轴材料去除查看器，不能证明五轴、刀柄碰撞、夹具碰撞或毛坯内快移安全。
4. **切削物理与碰撞复核。** 环境可用时运行 Millwright `cncsim verify --file part.nc --stock xmin,ymin,zmin,xmax,ymax,zmax --material 6061-T6`，检查切削力、功率、挠度、快移进毛坯和刀柄碰撞结果。
5. **几何比对。** 用 `python plugins/cnc-verify/scripts/compare_geometry.py --target target.stl --simulated sim.stl --tolerance-mm 0.05` 比对仿真件与目标件。布尔求差得到的过切和欠切体积才是 `PASS` 证据，只有采样距离统计时只能判 `UNKNOWN`。
6. **独立复核。** 第二遍检查把目标几何与工艺方案、图纸要求对照，不能复用生成程序的中间假设。

## 单工具盲区与交叉验证

没有任何一个验证工具是完备的，`PASS` 只能按层采信：

- `verify_gcode.py` 圆弧极值、行程、进给、主轴与换刀检查精确；快移只看终点不检查中间路径，`G43` 刀长补偿不改变 Z，宏变量与复杂注释在加固前会静默漏检，现在一律 fail-closed。
- `cnc-gate` 能解析宏变量与行内注释并拦截，但遇到 `G43` 刀长补偿会直接报错拒绝，不能完整跑完带刀长补偿的程序，也不模拟斜向快移切料。
- `cncsim` 能抓到斜向快移切穿毛坯和撞虎钳，但必须提供正确的毛坯、刀具和夹具场景（例如 `--sample bracket`），只给 `--file` 时 `ok: true` 不能作为安全结论；材料库只有 6 种，力与挠度是工程估算量级，网格默认 1 mm，不能用来论证微米级公差。
- `compare_geometry.py` 只有在 `trimesh` 与 `manifold3d` 布尔求差可用时才有 `PASS` 语义；没有布尔引擎时判定恒为 `UNKNOWN`，采样距离为 0 也可能漏掉局部过切，报告里的 `sampled_misleading` 为真时更不可信。

验证结论必须写明每个工具的状态与缺口。`verify_gcode.py` 的 `PASS` 不等于程序可上机，更不等于零件公差可保证。

## 故障注入基线

在把验证流程用于客户零件前，先用已知危险样本证明它确实会失败：快移进入毛坯、圆弧峰值超行程、缺少进给、主轴未开就切削、主轴旋转时换刀、刀柄撞刀、欠切留底，以及宏变量、表达式、行内注释后接指令、未闭合括号和非整数 G 代码这些词法陷阱。这些样本已固化在 `extensions/tests/test_cnc_plugins.py` 中作为回归测试。

拦不住危险的验证门不是验证门。

## 报告结构

```json
{
  "schema": "snail.nc_verification.v1",
  "gcode_sha256": "...",
  "target_sha256": "...",
  "machine_profile_sha256": "...",
  "verdict": "PASS | FAIL | UNKNOWN",
  "layers": {
    "static_lint": {"status": "PASS", "errors": 0, "warnings": 1},
    "stock_simulation": {"status": "PASS", "tool": "camsim", "removed_volume_mm3": 12345.0},
    "physics": {"status": "UNKNOWN", "reason": "未安装 millwright 可执行文件"},
    "geometry_compare": {"status": "PASS", "overcut_mm3": 0.0, "undercut_mm3": 0.12}
  },
  "errors": [],
  "warnings": [],
  "human_approval_required": true,
  "not_a_certification": true
}
```

## 硬性规则

- 验证器不连接机床控制器，不调用任何机床接口。
- 缺少工具时写 `UNKNOWN` 并给出缺失的二进制或依赖，不能写成通过。
- 每条静态问题都要给出 G 代码行号。
- 不能为了让检查通过而改 G 代码，除非重新计算哈希并完整重跑所有验证层。
- 机床配置里被关闭的规则必须在报告中列出。
- 最终结果仍然需要合格人员在开机前签字确认。

## 相关能力

- 插件 `cnc-verify`
- 集成 `cnc-gate`
- 集成 `millwright`
- 参考 `references/verification-protocol.md`
