---
name: cnc-drawing-review
description: 审阅机械工程图并抽取带证据的结构化图纸记录。当需要读取二维 PDF、DXF、DWG 图纸，提取标题栏、尺寸、公差、几何公差、螺纹、粗糙度，或把图纸与三维模型做交叉核对时使用本技能。 中文触发词：审图、图纸评审、读取图纸、图纸识别、标公差、核对图纸、图纸和模型对不上。
triggers:
  - 审图
  - 图纸评审
  - 读取图纸
  - 图纸识别
  - 标公差
  - 核对图纸
  - 图纸和模型对不上
license: MIT
---

# CNC 图纸审阅

把图纸读成有页码、边框或 DXF 句柄证据的结构化事实。看不清的标注只能标记为待确认，禁止猜一个数值。

## 工具顺序

1. **先读原生文字。** PDF 有文字层时，用 `pypdf` 或 `pdfminer.six` 抽取文字和坐标。注意 PyMuPDF 是 AGPL-3.0 或商业许可，不满足许可条件时不要集成到闭源产品。
2. **DXF 直接解析。** 用 `ezdxf`（MIT）读取 `TEXT`、`MTEXT`、`ATTRIB`、`DIMENSION`、`MLEADER`、图层和实体句柄。DWG 不能原生解析，需要 ODA File Converter 转换或请客户提供 DXF。
3. **确有必要才上 OCR。** 扫描件或文字转曲的图纸按 300 DPI 做 OCR。PaddleOCR 是 Apache-2.0，Tesseract 是 Apache-2.0。每个 OCR 数值必须带 `confidence` 和像素边框。
4. **模型单独量。** 用 Open CASCADE 工具，例如集成 `cad-mcp-server` 的 `inspect`、`find_entities`、`measure`、`describe_pmi` 读取 STEP。二维图纸不能证明三维几何，三维模型也不能证明公差。

## 操作步骤

1. 计算图纸文件 SHA-256，记录页数和图纸版本号。
2. 抽取标题栏：图号、版本、零件名称、材料、比例、单位、一般公差标准、表面处理、投影角法。
3. 抽取每个尺寸标注：公称值、上下偏差、配合代号（如 H7、g6）、螺纹规格（如 M6x1）、数量前缀（如 4X、2x）、圆角半径、倒角、角度。
4. 抽取几何公差框格：符号、公差值、材料条件修饰符、基准引用。抽取基准符号和基准目标。
5. 抽取表面粗糙度（Ra）、热处理、镀层和一般技术说明。
6. 给每条事实挂证据：文件 SHA-256、页码或 DXF 句柄、边框、解析器名称、置信度、状态（`confirmed`、`needs_review`、`unreadable`）。
7. 图纸与三维模型交叉核对：总体尺寸、孔数和孔径、深度、螺纹、毛坯尺寸。每一处不一致都生成冲突记录，同时写明图纸值和模型值及各自证据。
8. 输出 `drawing-record.json`，并用简短中文列出最紧公差和未解决冲突。只有经过人工确认的图纸要求才能写入 Manufacturing IR。

## 输出结构

```json
{
  "schema": "snail.drawing_record.v1",
  "file": "drawing.pdf",
  "sha256": "...",
  "revision": "B",
  "units": "mm",
  "title_block": {},
  "dimensions": [
    {
      "text": "Ø10 H7",
      "nominal": 10.0,
      "fit": "H7",
      "tolerance": {"type": "fit", "value": "H7"},
      "count": 2,
      "page": 1,
      "bbox": [120, 340, 160, 352],
      "parser": "pdf_native_text",
      "confidence": 1.0,
      "status": "confirmed"
    }
  ],
  "gdt": [],
  "threads": [],
  "roughness": [],
  "notes": [],
  "conflicts": []
}
```

## 硬性规则

- 看不清的文字写成 `unreadable` 或 `needs_review`，不能猜一个合理值。
- 图纸没有明确指向某个几何特征时，不要把公差强行挂到模型上。
- 不能只用 PDF 点坐标反推物理尺寸。
- 保留客户原始标注文本，同时给出解析后的数值。
- 图纸与模型不一致本身就是要交付的问题，不能擅自选一个相信。

## 局限

- 密集或旋转的图纸 OCR 容易出错。eDOCr2、PaddleOCR-VL 这类流水线只是参考方案，不是经过认证的读图工具。
- 上下叠写的偏差和很小的几何公差符号需要人工复核。
- DWG 不直接解析，需要转换或客户补充 DXF。

## 相关能力

- 技能 `cnc-manufacturing-ir`
- 集成 `cad-mcp-server`
- 参考 `references/drawing-extraction.md`
