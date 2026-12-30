# 集成目录

本目录维护蜗牛 Agent 可连接的 MCP 服务定义，当前全部聚焦 CAD、CAM、CNC 验证和可制造性估价。

- `catalog/<id>.json` 是手写唯一来源，新增条目只改一个文件。
- `catalog-index.js` 由 `npm run build:integrations` 生成，供 JavaScript 包静态导入。
- Python 包 `snail_extensions` 读取同一批 `catalog/*.json` 文件。
- `catalog.schema.json` 是 JSON Schema Draft 2020-12 合同，新增条目必须通过校验。
- `index.js` 在读取时根据连接选项派生 `supportsMcp` 和 `supportsOauth`。

## 字段要求

- 每个条目必须有 `docsUrl`。
- 输入字段明确写出 `type` 和是否 `required`，不依赖客户端默认值。
- 本地 stdio 服务默认 `auth.strategy` 为 `none`，需要凭据的服务必须写清认证方式。
- 传输选项需要指定 MCP 协议版本时写入 `transport.protocol`，例如 `2026-07-28`；安装器会把该字段写入 `opencode.json` 的 `protocol`。
- 说明 `notes` 必须写明许可证、阶段和局限，尤其是“不是报价”“不是机器安全认证”这类边界。

## 当前条目

- `cad-mcp-server`：只读 STEP B-rep 测量、壁厚、拔模角、PMI、版本差异
- `build123d-mcp`：参数化建模、预览、测量、多格式导出
- `agentcad`：CAD 脚本执行、STEP 导出、指标和版本差异校验
- `freecad-mcp`：连接运行中的 FreeCAD 会话，建模和 CAM 任务设置
- `fabrouter`：DFM 检查、工艺选择和参考成本区间
- `cnc-gate`：G 代码静态检查
- `millwright`：材料去除仿真、切削物理与碰撞检查

## 使用示例

```js
import {
  getIntegrationCatalogEntry,
  listIntegrationCatalog,
} from "@snail/extensions/integrations";

const catalog = listIntegrationCatalog();
const entry = getIntegrationCatalogEntry(catalog[0].id);
```

```python
from snail_extensions import list_integration_catalog_models

for item in list_integration_catalog_models(mcp=True):
    print(item.id)
```
