# 工艺方案模板

```json
{
  "schema": "snail.process_plan.v1",
  "case_id": "case_001",
  "ir_reference": {"ir_version": "0.1.0", "sources": []},
  "material": "Al6061-T6",
  "stock": {
    "x": 102.0,
    "y": 82.0,
    "z": 22.0,
    "source": "assumed_from_bbox_plus_allowance",
    "allowance_mm": 1.0
  },
  "machine_requirement": {
    "axes": "3-axis",
    "travel_min_mm": [102.0, 82.0, 22.0],
    "max_spindle_rpm": 12000,
    "max_feed_mm_min": 5000
  },
  "setups": [
    {
      "id": "S1",
      "datum": "底面加两个侧面",
      "work_holding": "平口钳夹持，垫 80 mm 等高垫块",
      "tool_access": "+Z",
      "notes": "底面留 1 mm 余量，必要时 S2 翻面精铣"
    }
  ],
  "operations": [
    {
      "id": "OP10",
      "setup": "S1",
      "type": "facing",
      "feature_ids": [],
      "tool": {"type": "flat_endmill", "diameter_mm": 20.0, "flutes": 3, "stickout_mm": 40.0},
      "strategy": "往复铣面",
      "parameters": {
        "rpm": 6366,
        "feed_mm_min": 1200,
        "ap_mm": 1.0,
        "ae_mm": 14.0,
        "limits_applied": []
      },
      "rationale": "建立顶面基准"
    }
  ],
  "risks": [],
  "blocking_issues": [],
  "inspection": [
    {"feature": "10 H7 孔", "method": "塞规", "stage": "OP40 之后"}
  ]
}
```

## 交接前检查

- 每个已确认的 IR 特征都被某道工序覆盖，或明确注明暂缓原因。
- 每道工序都写了装夹编号，且该装夹存在。
- 没有刀具小于最小内角半径，除非另有精加工工序说明。
- 切削参数写明用于计算的刀具和材料输入。
- 风险列表包含 feeds 插件触发的限制项和规划器标注的假设。
