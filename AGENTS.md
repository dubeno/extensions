# 蜗牛 Agent 能力库开发约定

本仓库是蜗牛 Agent 制造业能力库，位于 GitHub `dubeno/extensions`。

## 基本原则

- 技能和插件内容默认中文，触发词优先中文。
- 目录名、技能名、插件名、JSON 字段、命令行参数保持英文 kebab-case 或 snake_case。
- 保留骨架：`skills/`、`plugins/`、`integrations/`、`marketplaces/`、`automations/`、`apps/`。
- 不加入与 CNC 制造能力无关的通用办公自动化和 SaaS 连接器。

## 提交前检查

1. `npm run build` 重新生成技能、集成和自动化目录索引。
2. `python scripts/sync_extensions.py` 刷新 README 目录并检查覆盖和镜像清单。
3. 运行插件脚本冒烟测试，确认确定性和失败即拦截语义。
4. 新增技能或插件必须在 `marketplaces/snail-manufacturing.json` 登记，分类在允许列表内。
5. 插件清单修改后同步 `.claude-plugin/plugin.json` 和 `.codex-plugin/plugin.json`。

## 质量底线

- 每个测量数值都带源文件 SHA-256 和工具信息。
- 缺少输入时输出显式未知项或 `UNKNOWN`，不能编造。
- 不连接机床控制器，不声称 AI 输出可直接开机。
- 不在文档里写客户数据、密钥和本机绝对路径。
- 外部工具必须写明许可证、阶段和局限。
