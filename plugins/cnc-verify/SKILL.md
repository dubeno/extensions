---
name: cnc-verify
description: 对 G 代码做静态安全检查和 STL 仿真件几何比对。当需要在开机前检查超行程、圆弧极值越界、缺进给、主轴状态异常、换刀状态、快移进毛坯，或比对仿真件与目标件过切欠切时使用本插件。 中文触发词：G 代码检查、程序静态检查、超行程检查、仿真件比对、过切欠切。
triggers:
  - G 代码检查
  - 程序静态检查
  - 超行程检查
  - 仿真件比对
  - 过切欠切
license: MIT
---

# cnc-verify 插件

零依赖 Python 脚本，提供两层本地证据。它是整个验证流程的一部分，不能单独证明机床安全。

## 命令一：G 代码静态检查

```bash
python plugins/cnc-verify/scripts/verify_gcode.py part.nc \
  --profile plugins/cnc-verify/data/machine_profile.example.json \
  --format json
```

检查项：

- G17 XY 圆弧极值是否超出 X、Y 行程，终点在范围内但弧顶越界也能抓到
- 切削移动缺少进给率或进给超上限
- 切削移动时主轴未开启
- 主轴转速超上限
- 主轴旋转时换刀
- 快移进入毛坯区域或低于安全高度
- 不支持的 G 代码
- 宏变量、赋值和表达式（`#`、`=`、`[]`、`*`、`/`）一律拦截
- 不支持的地址字、非整数 G/M 代码、未闭合或嵌套括号注释一律拦截
- 同一行的括号注释从任意位置剥离，注释前后代码都参与计算，不会吞掉指令

退出码：0 表示静态检查通过，1 表示发现错误，2 表示输入或配置错误。报告字段 `strict_lexical_guard` 恒为 `true`。

局限：只支持 Fanuc 风格常用子集，假定工件坐标系偏移为零，不检测刀柄碰撞、夹具碰撞和加减速，快移只检查终点不检查中间路径，`G43` 不修正 Z。宏变量、参数化程序和带刀长补偿的常见程序在这里会被拦截，应改用 `cnc-gate` 交叉检查或人工复核。

## 命令二：STL 几何比对

```bash
python plugins/cnc-verify/scripts/compare_geometry.py \
  --target target.stl \
  --simulated sim.stl \
  --tolerance-mm 0.05
```

- 有 `trimesh` 和 `manifold3d` 时执行布尔求差，计算过切体积和欠切体积，体积在容差内判 `PASS`，否则 `FAIL`。
- 没有布尔引擎时只输出采样距离统计，判定恒为 `UNKNOWN`。采样距离不能代替布尔结果，报告中的 `volume_delta_mm3` 与 `sampled_misleading` 会标出采样距离与体积差矛盾的情况。
- STL 支持 ASCII 和二进制格式。

退出码：0 通过，1 失败，2 输入错误，3 不确定性。

## 参考数据

`data/machine_profile.example.json` 是示例机床配置。实际使用必须换成经过核对的机床参数。

## 硬性规则

- 不连接机床，不调用机床接口。
- 静态检查通过不代表程序可开机。
- 缺少工具或配置项时输出 `UNKNOWN`，不能输出通过。
