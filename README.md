# 蜗牛 Agent 制造业能力库

这是蜗牛 Agent（Snail Agent Cloud）的公开能力库，面向制造业 CNC 工作台，提供可复用的技能、确定性插件、MCP 集成目录和自动发现清单。

## 仓库边界

本仓库只放可复用的能力资产：

- `skills/`：Markdown 形式的领域工作流，渐进披露，长资料放 `references/`
- `plugins/`：带确定性脚本和参考数据的可执行能力
- `integrations/catalog/`：经过 Schema 校验的 MCP 服务定义
- `marketplaces/`：市场发现清单
- `automations/` 与 `apps/`：保留骨架，不承载无关的通用办公自动化

能力链路的定位是辅助工程师和估价员，不连接机床控制器，不替代人工签字确认。

## 目录结构

### 技能

技能是 Markdown 指南，结构为 `skills/<skill-name>/SKILL.md`，可选附带 `README.md`、`references/`、`scripts/`。触发词优先使用中文，正文默认中文。

### 插件

插件是可执行能力，结构为 `plugins/<plugin-name>/`，包含：

- `.plugin/plugin.json`：规范清单
- `.claude-plugin/plugin.json`、`.codex-plugin/plugin.json`：兼容发现的镜像清单
- `SKILL.md`、`README.md`：调用说明
- `scripts/`：默认只用 Python 标准库的确定性脚本
- `data/`：带版本的参数和参考数据

### 集成

`integrations/catalog/<id>.json` 是 MCP 服务的唯一手写来源，由 JSON Schema Draft 2020-12 校验，编译为 `integrations/catalog-index.js` 供 JavaScript 使用，Python 包直接读取单个 JSON 文件。

当前收录的 MCP 集成：

- `cad-mcp-server`：基于 Open CASCADE 的只读 STEP B-rep 测量与 PMI 读取
- `build123d-mcp`：build123d 参数化建模与导出
- `agentcad`：带版本和指标校验的 CAD 命令行与 MCP
- `freecad-mcp`：连接运行中的 FreeCAD，做建模和 CAM 任务设置
- `fabrouter`：STEP DFM 检查、工艺选择和参考成本区间
- `cnc-gate`：零依赖 G 代码静态检查
- `millwright`：G 代码材料去除仿真与切削物理、碰撞检查

## 使用方式

```js
import { INTEGRATION_CATALOG, SKILLS_CATALOG } from "@snail/extensions";
```

```python
from snail_extensions import list_integration_catalog_models

entries = list_integration_catalog_models(mcp=True)
```

技能和插件通过 `npm run build` 编译清单，README 目录通过 `python scripts/sync_extensions.py` 刷新。

## 接入 OpenCode 工作台

能力库本身只是仓库，要让 OpenCode 或 OpenChamber 的代理真正看到技能和 MCP 工具，需要安装到 OpenCode 配置目录：

```bash
# 安装到个人全局配置，并把项目副本放进工作区
python scripts/install_capabilities.py \
  --config-dir ~/.config/opencode \
  --workspace /path/to/workspace
```

脚本会做三件事：

1. 把 12 个技能和 4 个插件复制到 `<config-dir>/skills/<name>/SKILL.md`，OpenCode 按目录自动发现。每个技能的 description 末尾包含中文触发词，OpenCode 的技能列表会直接暴露这些触发词。
2. 合并 7 个本地 MCP 服务配置到 `<config-dir>/opencode.json` 的 `mcp` 字段，已存在的其他配置会保留。目录条目带 `protocol` 时会一并写入，`fabrouter` 与 `build123d-mcp` 使用 `2026-07-28` 协议握手。
3. 带上 `--workspace` 时，把 `plugins/` 复制到工作区根目录，把技能复制到 `<workspace>/.opencode/skills/`，让技能文档里的 `python plugins/...` 命令可以直接运行。

Millwright 的 `cncsim mcp` 使用 LSP 风格的 Content-Length 帧格式，而 OpenCode 使用换行分隔 JSON-RPC。`scripts/cncsim_mcp_bridge.py` 负责双向转换，远端安装时把 `/usr/local/bin/cncsim-mcp` 指向该桥接脚本，目录中的 millwright 命令已改为 `cncsim-mcp`。

注意：MCP 服务本身需要先安装对应命令。`cad-mcp-server` 需要 Node.js 26+，`build123d-mcp` 和 `fabrouter` 需要 `uv`，`freecad-mcp` 需要 FreeCAD，`millwright` 需要 Go 构建，`cnc-gate` 需要单独克隆安装。多租户沙箱运行时，uv 工具与 Node 26 必须放在全局可读执行路径，例如 `/opt/snail/uvshare` 与 `/usr/local/bin`，不能留在 `/root` 下，否则沙箱高 UID 进程会报权限拒绝。脚本会打印每个服务检测到的命令，未检测到的会标注。

## 运行状态

2026-12-30 已在蜗牛 Agent 远端沙箱环境完成端到端接入：共享 OpenChamber 与每个 Agent 沙箱均能发现 16 个中文技能与插件，6 个本地 MCP 服务全部连接，共 126 个工具，沙箱内确定性插件可由普通沙箱 UID 执行。真实模型对话还需要为 OpenCode 配置模型 API Key。

## 设计原则

- 确定性：几何、切削参数、G 代码检查都交给工具计算，模型只负责调度和解释。
- 证据绑定：每个数值都能追到文件 SHA-256、工具版本和页面或面 ID。
- 失败即拦截：缺单位、缺材料、缺验证层时输出阻塞或 `UNKNOWN`，不输出猜测值。
- 安全边界：不连接机床，不直接下发程序，所有结果需要人工确认。
- 许可清晰：不把 AGPL 或非商业许可工具嵌入闭源产品，商业工具不进入能力库。

## 已知局限

- V1 聚焦三轴立式铣削和棱柱类零件，五轴联动、车削、电火花和钣金不在范围内。
- 示例机床配置和费率为占位数据，使用前必须替换为真实数据。
- Millwright 为原型级验证器，CAMotics 不覆盖刀柄和夹具碰撞。
- 集成条目中的开源项目版本和能力会变化，接入前请核对对应仓库和许可证。

## 扩展目录

<!-- BEGIN AUTO-GENERATED CATALOG -->
本仓库包含 **1 个市场**，共 **16 个扩展**（12 个技能，4 个插件）。

### snail-manufacturing

蜗牛 Agent 制造业能力库：面向 CNC 询盘、审图、工艺、CAM、G 代码验证与 DFM 报价的技能、插件和 MCP 集成。

**16 个扩展**（12 个技能，4 个插件）

| 名称 | 类型 | 说明 | 命令 |
|------|------|------|------|
| cad-modeling-build123d | 技能 | 用 build123d 以代码方式做参数化建模，生成夹具、毛坯、测试件和工程图并测量验证。 | — |
| cnc-benchmark-gym | 技能 | CNC 能力链路评测用例、指标和回归门禁，覆盖图纸、特征、DFM、验证和报价。 | — |
| cnc-cam-programming | 技能 | 根据批准的工艺方案生成 CAM 刀路和后处理 G 代码，并输出可审核的刀路报告。 | — |
| cnc-dfm-quote | 技能 | CNC 可制造性检查与带成本驱动项的参考价格区间，区分几何事实与价格假设。 | — |
| cnc-drawing-review | 技能 | 工程图审阅：提取标题栏、尺寸、公差、几何公差、螺纹和粗糙度，并与 STEP 模型交叉核对。 | — |
| cnc-feature-recognition | 技能 | 从 B-rep 几何确定性识别孔、腔、槽、台阶、圆角、倒角，带面 ID 证据和交叉验证。 | — |
| cnc-feeds | 插件 | 插件：铣削、钻孔、倒角切削参数计算，带主轴、进给、功率和挠度限制截断。 | — |
| cnc-ir | 插件 | 插件：输入文件指纹、Manufacturing IR 骨架生成与就绪校验。 | — |
| cnc-manufacturing-ir | 技能 | Manufacturing IR 加工中间表示：统一输入、证据规则和就绪门禁，供下游特征、工艺、CAM 和报价共用。 | — |
| cnc-nc-verification | 技能 | G 代码多层验证：静态检查、去除仿真、切削物理与碰撞复核、几何比对和判定语义。 | — |
| cnc-process-planning | 技能 | 三轴 CNC 铣削工艺规划：毛坯、基准、装夹、工序顺序、刀具选择和切削参数计算。 | — |
| cnc-quote | 插件 | 插件：本地 DFM 规则与透明 CNC 参考成本区间模型。 | — |
| cnc-rfq-intake | 技能 | CNC 客户询盘受理与初审：文件指纹、角色分类、关键字段抽取、阻塞项识别和客户问题清单。 | — |
| cnc-safety-guardrails | 技能 | 所有 CNC 工作流必须遵守的安全、溯源、许可和数据保密边界。 | — |
| cnc-verify | 插件 | 插件：G 代码静态安全检查与 STL 几何比对。 | — |
| skill-creator | 技能 | 蜗牛能力库技能与插件编写规范，包含目录结构、frontmatter、登记和构建流程。 | — |
<!-- END AUTO-GENERATED CATALOG -->

## 参与贡献

1. 在 `skills/` 或 `plugins/` 下创建目录，写中文 `SKILL.md` 和 `README.md`，触发词优先中文。
2. 在 `marketplaces/snail-manufacturing.json` 登记条目。
3. 运行 `npm run build` 和 `python scripts/sync_extensions.py`。
4. 运行 `pytest` 或 `python -m unittest` 完成校验。

## 许可

MIT，见 `LICENSE`。
