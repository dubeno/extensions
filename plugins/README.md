# 插件目录

插件是带可执行代码的能力扩展，通常包含确定性脚本和版本化参考数据。

## 目录结构

```
plugins/<plugin-name>/
  .plugin/plugin.json         规范清单
  .claude-plugin/plugin.json  兼容镜像
  .codex-plugin/plugin.json   兼容镜像
  SKILL.md                    代理调用说明
  README.md                   面向人的说明
  scripts/                    可执行脚本
  data/                       参考数据
```

## 当前插件

| 插件 | 用途 |
|------|------|
| `cnc-ir` | 输入文件指纹、Manufacturing IR 生成与就绪校验 |
| `cnc-feeds` | 铣削、钻孔、倒角切削参数计算与限制截断 |
| `cnc-verify` | G 代码静态检查与 STL 几何比对 |
| `cnc-quote` | 本地 DFM 规则与透明成本区间模型 |

可执行脚本默认只依赖 Python 标准库。外部仿真器和物理验证器作为可选工具通过 MCP 集成调用。
