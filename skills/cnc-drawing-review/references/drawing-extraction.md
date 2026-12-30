# 图纸抽取参考

## 标题栏字段

- 图号和版本号
- 零件名称和描述
- 材料及热处理状态
- 单位（mm 或 inch）
- 比例
- 一般公差标准，例如 ISO 2768-mK
- 投影法（第一角法或第三角法）
- 默认表面粗糙度
- 页号和总页数

## 需要解析的标注模式

- 直径：`Ø10`、`%%c10`、`DIA 10`、`Φ10`
- 数量前缀：`2X Ø8`、`4x M6`、`6-Ø5`
- 螺纹：`M6x1`、`M8x1.25`、`1/4-20 UNC`，以及底孔提示
- 配合：`Ø10 H7`、`Ø25 g6`、`Ø40 H7/k6`
- 公差：`10 ±0.02`、`20 +0.02/0`、`35 -0.01/-0.03`
- 圆角与倒角：`R5`、`C2`、`2x45°`
- 角度：`30°`、`90°`
- 粗糙度：`Ra 1.6`、`Ra 3.2`
- 几何公差：平面度、直线度、圆度、圆柱度、线轮廓度、面轮廓度、平行度、垂直度、倾斜度、位置度、同轴度、对称度、圆跳动、全跳动

## 证据字段

每条抽取结果应带：

- `file` 和 `sha256`
- PDF 的 `page`，或 DXF 的 `handle`、`layer`
- `bbox`，根据解析器不同使用页面像素或图纸单位
- `parser`：`pdf_native_text`、`dxf_ezdxf`、`ocr_paddle`、`ocr_tesseract` 或 `manual`
- `confidence`：0 到 1
- `status`：`confirmed`、`needs_review` 或 `unreadable`

## 图纸与模型交叉核对

至少核对：

- 总体包围盒与图纸总长宽高
- 孔数量、孔径与模型圆柱面
- 螺纹标注与模型底孔或螺纹特征
- 腔内深度、槽宽与 B-rep 深度
- 毛坯尺寸与零件外包尺寸
- 图纸标题栏材料、表面处理与工艺单是否一致

每处不一致输出：

```json
{
  "id": "C-001",
  "field": "hole.diameter",
  "drawing": {"value": 6.0, "evidence": "第 1 页 M6 标注"},
  "model": {"value": 10.0, "evidence": "圆柱面 F17 直径 10.0"},
  "severity": "blocking",
  "resolution": "ask_customer"
}
```

## 可参考的开源组件

- `ezdxf`（MIT）：DXF 实体抽取。
- `pypdf`、`pdfminer.six`：PDF 原生文字和坐标。
- PaddleOCR（Apache-2.0）配合 PaddleOCR-VL 版面流程处理纯图片图纸。
- eDOCr2（MIT）：几何公差和尺寸识别参考实现，实测召回率达不到生产级，必须保留人工复核。
- MechVQA 和 LED-BENCH：公开的机械图纸理解评测集，只能用来评估能力，不代表能读懂客户图纸。
