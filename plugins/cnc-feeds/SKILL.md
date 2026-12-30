---
name: cnc-feeds
description: 为常见金属确定性地计算 CNC 切削参数。当需要铣削、钻孔、倒角的转速、进给、切深、切宽、切削功率、主轴负载、材料去除率以及刀具挠度限制时使用本插件。 中文触发词：切削参数、转速进给、进给速度、切削力计算、刀具挠度。
triggers:
  - 切削参数
  - 转速进给
  - 进给速度
  - 切削力计算
  - 刀具挠度
license: MIT
---

# cnc-feeds 插件

确定性脚本，内置 Al6061-T6、Al7075-T6、AISI 1018 钢和 304 不锈钢的手册起始值。

## 命令

```bash
python plugins/cnc-feeds/scripts/feeds.py \
  --material al6061-t6 \
  --diameter 10 \
  --flutes 3 \
  --tool-type flat_endmill \
  --ae 5 \
  --ap 2 \
  --stickout 25 \
  --rpm-max 12000 \
  --feed-max 5000 \
  --power-max 7.5 \
  --json
```

列出支持的材料：

```bash
python plugins/cnc-feeds/scripts/feeds.py --list-materials
```

## 计算内容

- 由线速度（SFM 换算为米每分钟）计算主轴转速。
- 每齿进给，切宽小于半径时启用径向减薄修正。
- 用 Kienzle 单位切削力估算材料去除率和切削功率。
- 计入主轴效率和功率安全系数。
- 按悬臂梁加悬伸长度估算切削力导致的刀具挠度。
- 自动检查主轴转速、进给率、主轴功率和挠度上限，所有被触发的限制都写入 `limits_applied`。

## 不做什么

- 不能替代刀具供应商样本或机床专门校验。
- 不建模刀柄碰撞、夹具间隙、颤振和刀具磨损。
- 不规划刀路。
- 输出只是起始值，必须由合格加工人员审核。

数据常量及来源见 `data/cutting_data.json`。
