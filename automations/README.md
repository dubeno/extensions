# 自动化目录

本目录保留自动化能力骨架，当前不包含与制造业 CNC 无关的通用办公自动化条目。

- `catalog/<id>/manifest.json` 每条自动化一个目录，由 `catalog.schema.json`（JSON Schema Draft 2020-12）校验。
- `catalog-index.js` 和 `bundle-index.js` 由 `npm run build:automations` 自动生成。
- `interface.json` 定义自动化接口元数据。

后续可在这里增加 CNC 相关自动化，例如询盘受理巡检、报价单生成后的复核提醒和 G 代码验证回归。具体条目为空时构建脚本仍可正常运行。
