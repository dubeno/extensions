---
name: cnc-quote
description: 基于 Manufacturing IR 执行本地 DFM 规则检查并计算透明的 CNC 参考成本区间。当需要快速检查零件可制造性、给出数量阶梯参考价或解释成本驱动项时使用本插件。 中文触发词：本地 DFM、快速估价、成本区间、阶梯报价、加工费用估算。
triggers:
  - 本地 DFM
  - 快速估价
  - 成本区间
  - 阶梯报价
  - 加工费用估算
license: MIT
---

# cnc-quote 插件

零依赖 Python 脚本。把几何事实与价格假设分开，费率来自可编辑的 JSON，所有计算可手工复核。

## 命令

```bash
python plugins/cnc-quote/scripts/quote.py \
  --ir cases/case_001/ir.json \
  --material al6061-t6 \
  --quantity 10 \
  --qty-breaks 1,5,10,50,100,500 \
  --json
```

## 判定语义

- `blocked`：缺少材料、单位或几何包围盒，不能估价。
- `preliminary_range`：有阻塞项以外的未知项或采用假设，只给参考区间。
- `needs_review`：出现严重 DFM 风险或紧公差，必须人工复核。

始终输出 `not_a_quote: true`。`shop_rates.json` 中 `calibration` 不是 `calibrated` 时，`calibrated` 为假，表示费率尚未按真实车间校准。

## DFM 规则

- 壁厚小于 1.2 mm 警告，小于 0.8 mm 风险
- 内角半径小于 2 mm 警告，小于 1 mm 风险
- 孔深径比大于 5 警告，大于 10 风险
- 孔到边缘距离小于 1 倍孔径警告
- 倒扣特征警告
- 公差紧于正负 0.05 mm 警告
- 缺少模型或图纸对应信息时登记提醒，不编造结论

## 成本模型

- 材料成本：毛坯体积、密度、材料单价和损耗系数
- 加工时间：去除体积除以材料去除率，加表面精加工时间
- 装夹和编程成本：按订单计算后按数量摊销
- 搬运与包装：按件计
- 利润与区间浮动：按费率文件中的比例计算

## 硬性规则

- 不能把区间写成正式报价。
- 不能因为结果低就删 DFM 警告。
- 客户使用前必须替换 `data/shop_rates.json` 中的示例费率和材料单价。
- 未经授权不要调用外部托管估价服务。
