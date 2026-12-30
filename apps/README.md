# 应用目录

本目录保留 Agent Canvas 应用的骨架，当前目录为空，不包含与制造业能力无关的示例应用。

- `catalog.json`：应用清单，当前为空数组。
- `index.js` 和 `index.d.ts`：供 JavaScript 消费者读取 `APPS_CATALOG`。

后续如果需要提供 CNC 报价看板、图纸审阅界面或刀路验证看板，再在这里新增独立应用包并在 `catalog.json` 登记。
