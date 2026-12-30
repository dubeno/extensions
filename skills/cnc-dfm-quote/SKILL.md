---
name: cnc-dfm-quote
description: 检查 CNC 零件的可制造性并给出带成本驱动项的参考价格区间。当用户要求 DFM 评审、成本估算、价格区间或判断设计是否加工成本过高时使用本技能。 中文触发词：可制造性检查、DFM 评审、CNC 报价、成本估算、估价、价格区间。
triggers:
  - 可制造性检查
  - DFM 评审
  - CNC 报价
  - 成本估算
  - 估价
  - 价格区间
license: MIT
---

# CNC DFM 与参考报价

把可制造性事实和价格估算分开。报价结果只能是参考区间，不能当成正式报价单。

## 进入条件

- Manufacturing IR 存在，几何、单位、材料必须满足 `ready: true`。
- 材料或单位未知时返回 `blocked` 并列出缺失字段，禁止按猜测估价。

## 操作步骤

1. **运行本地 DFM 与成本模型。**
   ```bash
   python plugins/cnc-quote/scripts/quote.py --ir ir.json --material al6061-t6 --quantity 10 --json
   ```
   模型使用 `plugins/cnc-quote/data/shop_rates.json` 中可编辑的车间费率。这些是示例值，客户使用前必须按真实车间费率校准。
2. **有需要时运行独立 STEP 检查。** 使用 `fabrouter` 集成的 `check_part`、`estimate_cost`、`compare_processes` 获取带坐标定位的 DFM 问题和工艺替代方案。FabRouter 的成本区间是透明模型，不是报价。
3. **审查 DFM 问题。** 检查薄壁、尖角内腔、深孔、靠近边缘的孔、倒扣、装夹次数、封闭腔体、超出一般公差的紧公差、螺纹和配合。
4. **解释成本驱动项。** 把估价拆成材料、加工、装夹摊销、编程或夹具、表面处理、搬运，并给出 1 到 500 件的阶梯数量价格。
5. **区分事实和假设。** DFM 违规来自几何。成本是方向性数字。写明哪些输入属于假设，例如按包围盒加余量推算的毛坯。
6. **输出报告。** `verdict` 取 `blocked`、`preliminary_range` 或 `needs_review`。始终带上 `not_a_quote: true`，费率未经验证前带上 `calibrated: false`。

## 报告结构

```json
{
  "schema": "snail.dfm_quote.v1",
  "case_id": "case_001",
  "verdict": "preliminary_range",
  "not_a_quote": true,
  "currency": "CNY",
  "quantity": 10,
  "dfm_issues": [
    {
      "id": "DFM-001",
      "severity": "warning",
      "rule": "DEEP_HOLE",
      "message": "孔 F-003 深径比 7.2，建议啄钻或使用更短悬伸的钻头。",
      "location": {"feature_id": "F-003", "position": [30.0, 40.0]}
    }
  ],
  "cost": {
    "unit_low": 182.0,
    "unit_high": 305.0,
    "drivers": [],
    "price_breaks": []
  },
  "assumptions": [],
  "blocking_unknowns": [],
  "calibration_required": true
}
```

## 硬性规则

- 没有车间能力记录时，不承诺公差、交期或表面质量。
- 不能因为报价低就删掉 DFM 警告。
- 成本模型是可核对的算术，每个驱动项都要给出数量、费率和算式。
- 未经明确授权，不能把客户保密几何送到外部托管服务，优先本地运行。
- 任何面向客户的数字都必须有人类估价员复核。

## 相关能力

- 插件 `cnc-quote`
- 技能 `cnc-manufacturing-ir`
- 技能 `cnc-process-planning`
- 集成 `fabrouter`
- 参考 `references/cost-model.md`
