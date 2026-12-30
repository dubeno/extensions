---
name: skill-creator
description: 为蜗牛能力库编写新的技能或可执行插件。当需要新增领域工作流、确定性脚本或连接器到本仓库时使用本技能。 中文触发词：新建技能、新增插件、编写能力、能力库开发、维护能力库。
triggers:
  - 新建技能
  - 新增插件
  - 编写能力
  - 能力库开发
  - 维护能力库
license: MIT
---

# 能力库技能编写

为蜗牛能力库创建聚焦、可测试的能力。

## 目录结构

```
skills/<skill-name>/
  SKILL.md                    必需，YAML frontmatter 加操作步骤
  README.md                   必需，面向人的说明
  references/                 可选，只在需要时加载
  scripts/                    可选，确定性辅助脚本

plugins/<plugin-name>/
  .plugin/plugin.json         规范清单
  .claude-plugin/plugin.json  兼容发现用的镜像清单
  .codex-plugin/plugin.json   兼容发现用的镜像清单
  SKILL.md                    代理如何调用该插件
  README.md                   面向人的说明
  scripts/                    可执行代码
  data/                       带版本的参考数据
```

## SKILL.md frontmatter

```yaml
---
name: kebab-case-name
description: 说明做什么以及什么时候用，用第三人称，触发场景写具体。
triggers:
  - 中文触发词优先
  - 必要时可附常见英文术语
license: MIT
---
```

规则：

- 一个技能一个目录，目录名固定为 kebab-case。
- description 写清任务和触发条件，不写营销话术。
- 正文默认中文。保留的英文术语只用于工具名、命令、字段名和协议名。
- 不写密钥、客户数据、私有链接和本机绝对路径。
- SKILL.md 只放判断和步骤，长表格和 Schema 放到 `references/`。

## 新增技能或插件

1. 在 `skills/` 或 `plugins/` 下建目录。
2. 添加 `SKILL.md` 和 `README.md`。
3. 插件额外添加 `.plugin/plugin.json`，含 `name`、`version`、`description`、对象形式的 `author` 和 `license`，并镜像到 `.claude-plugin/plugin.json` 和 `.codex-plugin/plugin.json`。
4. 在 `marketplaces/snail-manufacturing.json` 中登记，分类必须是 `scripts/build-skills-catalog.mjs` 允许的值。
5. 运行 `npm run build` 重新生成 `skills/index.js`、`integrations/catalog-index.js` 和 `automations/catalog-index.js`。
6. 运行 `python scripts/sync_extensions.py` 刷新 README 目录。
7. 在 `tests/` 增加测试。可执行脚本默认只用 Python 标准库，额外依赖必须明确标注为可选。

## 质量要求

- 确定性：相同输入和相同版本输出一致。
- 证据绑定：每个实测数值都写明源文件或工具。
- 失败即拦截：缺失输入变成显式未知项，不能编数值。
- 诚实写局限：说明技能或工具不能证明什么。
- 不编造工具输出。必需的 MCP 服务或可执行文件不可用时，直接说明并停在 UNKNOWN。
