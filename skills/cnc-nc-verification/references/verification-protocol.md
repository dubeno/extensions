# 验证协议参考

## 工具命令

### 内置静态检查（零依赖）

```bash
python plugins/cnc-verify/scripts/verify_gcode.py part.nc --profile plugins/cnc-verify/data/machine_profile.example.json --format json
```

检查项：含 G17 圆弧极值计算的行程边界、进给缺失或超上限、切削时主轴状态、主轴超上限、主轴旋转时换刀、快移进入毛坯、快移低于安全高度、不支持的 G 代码。

词法守卫：`#` 宏变量、`=` 赋值、`[]` 表达式、`*` 与 `/` 运算、不支持的地址字（例如 Q、U、V、W、A、B、C）、不支持的 M 代码、未闭合或嵌套的括号注释、非整数 G/M 代码（例如 G90.1）都会判 `FAIL`，错误规则分别是 `MACRO_OR_EXPRESSION_UNSUPPORTED`、`UNSUPPORTED_ADDRESS`、`UNBALANCED_COMMENT`、`INVALID_CODE_FORMAT`。同一行的 `(...)` 注释会从任意位置剥离，注释前后的代码都会解析，不会再出现注释后指令被吞掉的情况。

局限：只支持 Fanuc 风格子集，假定工件坐标系偏移为零，不建模夹具和刀柄碰撞，不建模加减速，快移只检查终点不检查中间路径，`G43` 刀长补偿不修正 Z。

### CNC-Gate（MIT，可选）

```bash
git clone https://github.com/jokerjokerx/cnc-gate
cd cnc-gate
python -m pip install ".[mcp]"
python -m cncgate.cli check part.nc --config .cncgate.toml --format json
```

MCP 入口：`cncgate-mcp`。工具：`validate`、`simulate_trace`、`suggest_fix`。

与内置检查一样只做静态分析，可用时作为独立第二意见。

### CAMotics camsim（GPL-2.0-or-later，可选外部仿真器）

```bash
camsim part.nc sim.stl --resolution medium --binary --threads 4
```

G 代码必须包含进给率，否则不会切削。它把加工后的毛坯导出为 STL 供几何比对。它不检测刀柄碰撞、夹具碰撞、毛坯内快移和五轴运动。

### Millwright（MIT，可选）

```bash
git clone https://github.com/snadrus/millwright
cd millwright
make build
./cncsim verify --file part.nc --stock 0,0,-20,120,80,0 --material 6061-T6
./cncsim mcp
```

原型级验证器：Z 方向 dexel 材料去除、Altintas 与 Kienzle 切削力、功率、挠度、快移进毛坯、刀柄与夹具检查、机床行程。材料系数为名义值，不能作为认证依据。

### 几何比对

```bash
python plugins/cnc-verify/scripts/compare_geometry.py --target target.stl --simulated sim.stl --tolerance-mm 0.05
```

退出码：0 通过，1 失败，2 输入错误，3 不确定。要判通过必须有布尔求差结果。没有布尔引擎时只能输出 `UNKNOWN`，并附采样距离统计作为证据。报告同时输出 `volume_delta_mm3` 与 `sampled_misleading`：当体积差超过 `max_volume_mm3` 而采样最大距离看起来干净时，`sampled_misleading` 为 `true`，采样结果不能采信。

## 指标

- 过切体积：仿真毛坯位于目标零件之外部分的体积，单位立方毫米。
- 欠切体积：目标零件在仿真毛坯中缺失部分的体积，单位立方毫米。
- 峰值偏差：采样表面最大距离，单位毫米。
- 挠度：悬臂刀具变形量，单位微米。
- 去除覆盖率：材料去除达到的目标体积比例。

## 故障注入用例

每条验证流水线都必须拦住以下故意做坏的样本：

1. 在毛坯顶面以下快移进入毛坯。
2. XY 圆弧终点在行程内，但圆弧峰值超出 X 或 Y 行程。
3. 切削移动没有进给率。
4. 主轴未开就切削。
5. 主轴旋转时执行换刀。
6. 进给率超过机床上限。
7. 主轴转速超过机床上限。
8. 漏工序导致腔体没有加工出来。
9. 过切穿透目标底面。
10. 未知 G 代码可能改变模态状态。
11. 宏变量赋值或参数引用，例如 `#1=50`、`G0 X#1 Y20`。
12. 同一行括号注释后跟指令，例如 `(move) G0 X40 Y40`。
13. 未闭合括号注释或非整数 G 代码，例如 `G90.1`。
14. 不支持的地址字出现在运动行中，例如 `G1 X10 Q5`。

以上样本已固化在 `tests/test_cnc_plugins.py` 中，修改验证器后必须全部通过。
