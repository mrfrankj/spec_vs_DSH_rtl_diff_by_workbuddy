# Spec(PDF) 与 DSH RTL 差异检查 Agent

工作空间：`D:\rigoron\Agent_projects\spec_vs_DSH_rtl_diff_by_workbuddy`（运行路径不固定，脚本自动适配自身所在目录）
目标环境：**CentOS 8.5，已安装 python3（Python 3.6+），无其它依赖工具**——不 pip install、不装 pdftotext/pypdf/python-docx，全部用标准库。

按需求文档实现：**必须有 LLM 的 API-KEY 才能运行**的 ReAct 智能体。以 IC 验证专家视角，深入理解 spec(PDF) 与工程师据此开发的 RTL 代码逻辑，对 RTL 做全面、深入、细致的检查，找出 **RTL 代码中所有与 spec 描述不符的地方（RTL 的全部 bug）**，输出 **spec(PDF) 与 RTL 的全部差异**（html / md），并**逐文件详细列出各 RTL 代码逻辑与 Spec 描述的对应**。

> 默认模型 `qwen3.8-max`（OpenAI 兼容 Chat Completions 端点 + tool_calls）。**切换 LLM 只改 `config/agent_config.json`，代码零改动。**
> 核心原则：**spec 是权威基准，RTL 是检查对象；只标注带逐字出处的差异，不改写 spec、不修改 RTL、不替规格做实现选择。**
> **RTL 潜在 bug** 仅从“规格要求”类差异确定性派生——spec 明确要求却与 RTL 不一致（VALUE_DIFF）或缺失（MISSING_IN_RTL）才算 bug；已声明的“实现选择”与“尚未确认的推断”不计入。

---

## 1. 本项目实际使用的输入（Input）与实际输出（Output）

### 1.1 输入文件（实际读取，全部只读）

输入路径均为**相对本工程根目录**（与需求 md 同级）的相对路径，运行时按工程实际位置自动解析，Windows / CentOS 一致；全部可用 `--spec` / `--rtl` / `--companion-dir` 覆盖。

| 输入 | 本项目实际使用的文件 | 用途 | 必需 | 默认路径（相对工程根） |
|---|---|---|---|---|
| spec 文档 | `spec/riscv-interrupts.pdf`（RISC-V AIA v1.0 完整规范，104 页） | 权威基准，标准库抽取文本（带页码） | 是 | `spec/riscv-interrupts.pdf` |
| RTL 代码 | `rtl/` 下 **13 份 SystemVerilog**（递归收集）：根目录 `aia_csr_pkg.sv`、`aia_csr.sv`、`aia_imsic_file.sv`，以及 `aplic/` 子目录 10 份（`aplic_pkg.sv`、`aplic_regctl.sv`、`aplic_intp.sv`、`aplic_sel.sv`、`aplic_domain.sv`、`aplic_top.sv`、`apb_to_sram.sv`、`msi_arbiter.sv`、`msi_fifo.sv`、`msi_axi.sv`） | 检查对象，抽取 CSR 编号/位宽/寄存器与状态机逻辑事实（带文件:行号） | 是 | `rtl` |
| 配套文档目录 | `rtl/`（内含 `rtl.f` 编译清单、`aplic/ASSUMPTIONS.txt` 实现选择假设） | 可选：标注“实现选择”（`KEY = value`） | 否 | `rtl` |

- spec 支持 **PDF / DOCX / HTML / Markdown / txt**，由 `agent/readers/`（标准库 `zlib`+`re`、`zipfile`+`ElementTree`、`html.parser`、纯文本）抽取，**无需任何外部工具**。
- 扫描版 PDF（无文本层）需 OCR，本 Agent 不支持，自检会报 `FAIL`。
- spec 与 RTL 均只读；`manifest.json` 的 `inputs.sha256` 记录每个输入文件的 SHA-256。
- RTL 从 `rtl/` **递归收集全部 13 份 `.sv`**（含 `aplic/` 子目录）并按路径排序、确定性拼接，标记 `=== FILE ... ===` 供精确定位。
- RTL 事实抽取会先按长度保留地空白化 `//` 与 `/* */` 注释：**被注释掉的常量/语句不算实现**，但仍保留原文用于逐字证据与 `FILE:行号`，且偏移与行号不变。当前 DSH 输入为干净基线（第2章常量均有效），故 44 项概念全部匹配。

### 1.2 输出文件（实际写出，均在 `output/`）

| 输出 | 说明 |
|---|---|
| `SPEC_RTL_DIFF_REPORT.html` | **主交付之一**：spec 与 RTL 的全部差异报告（HTML 投影，含逐文件代码逻辑↔Spec 对应、RTL 潜在 bug 与逐字出处），UTF-8+BOM、可读无乱码 |
| `SPEC_RTL_DIFF_REPORT.md` | **主交付之一**：同一份差异报告的 Markdown 版（UTF-8+BOM） |
| `DIFFERENCES.md` | 差异清单 + RTL 潜在 bug 清单 + 逐字原文证据 + 逐文件代码逻辑对应 |
| `DIFF_RESULTS.md` | 概念逐项对照表（spec 值 / RTL 值 / 结论 / 双出处） |
| `spec_rtl_diff_model.json` | **唯一差异模型**（所有格式的单一来源）：逐概念事实、页码/文件出处、差异与三分法、逐文件代码逻辑对应、潜在 bug 清单 |
| `spec_rtl_diff_schema.json` | 由确定性生成器从模型派生的 JSON Schema（draft-07） |
| `validation.json` / `VALIDATION_REPORT.md` | 硬性校验结果与报告 |
| `AGENT_TRACE.md` | 七步 ReAct 轨迹（Reasoning/Thought/Action/Observation） |
| `LLM_INTERACTION_LOG.md` | 与 stdout 逐字一致的完整交互日记（原生思考、原始请求/响应、token），无 BOM |
| `manifest.json` | 产物清单、输入哈希、LLM 元信息（thinking/usage/reasoning_captured）、`potential_bugs`、逐文件逻辑对应统计 |
| `TEST_REPORT.md` / `test_results.json` | `tests/run_tests.py` 生成的自检报告 |

所有报告由**同一份 `spec_rtl_diff_model.json` 经确定性生成器产出**，禁止各文件分别由 AI 编写；相同输入字节级幂等。

---

## 2. 运行：改配置 → 自检 → 运行

### 2.1 交付与部署（整目录拷贝）

代码与配置必须**同版本一并拷贝**：`config/agent_config.json` 属于交付物，不得遗漏或沿用旧版本（LLM 切换、思考开关、日志粒度、打开哪些结果文件都由它决定）。

| 目录/文件 | 是否必需 | 说明 |
|---|---|---|
| `agent/` | 必需 | 运行时全部 Python 模块（含标准库 PDF/DOCX/MD 阅读器与结果 opener） |
| `config/` | 必需 | `agent_config.json`（LLM/路径/规则/打开清单）、`concepts.json`（CSR 编号/位宽比对）、`checks.json`（类别词表）、`logic_rules.json`（逐文件 RTL 代码逻辑↔spec 描述对应，见 §4.1） |
| `spec/` | 必需 | 输入：spec PDF（见 §1.1） |
| `rtl/` | 必需 | 输入：待检查的 SystemVerilog 代码（见 §1.1） |
| `check_env.py` | 推荐 | 不联网自检；跑 LLM 前先执行 |
| `README.md` | 必需 | 本文件 |
| `spec_vs_DSH_rtl_diff_by_workbuddy.md` | 溯源 | 需求书，运行时不读取 |
| `tests/` | 可选 | 自检套件 + mock LLM + 官方产物生成脚本，不参与主流程 |
| `samples/` | 可选 | mini 输入样例（spec 抽取文本 + 3 份 SV），便于本地试跑 |
| `output/` | 自动生成 | 产物目录，可先删除，运行后自动写出 |

### 2.2 改配置（切换 LLM 只改配置，代码零改动）

`config/agent_config.json` 的 `llm` 段：默认 `model=qwen3.8-max`、`base_url=OpenAI 兼容端点`、`api_key_env=DASHSCOPE_API_KEY`。切换其它兼容服务：只改 `model`/`base_url`/`api_key_env`（或设 `QWEN_MODEL`/`LLM_BASE_URL`、用 `--model`/`--base-url`/`--api-key-env`），代码无需改动，代码中不含任何具体 LLM 名称。

思考字段同样配置化：`llm.thinking_param` 是字段名（默认 `thinking`，按需求发送 `thinking:{"type":"enabled"}`），`thinking_enabled_value`/`thinking_disabled_value` 是开关取值——若目标 LLM 需 `enable_thinking:true`，把字段名改为 `enable_thinking`、取值改为 `true`/`false` 即可；`thinking_param` 设为 `""` 可省略思考字段；`llm.log_full_interaction=false` 让日志只记精简交互（自检含 stdout/文件逐字一致 + 精简断言）。

结果文件打开清单在 `runtime.open_output_files`（默认 `SPEC_RTL_DIFF_REPORT.html`、`SPEC_RTL_DIFF_REPORT.md`）；改清单只改配置，`runtime.open_outputs=false` 或 `--no-open` 关闭自动打开。检测规则集中在 `config/concepts.json`（CSR 编号/位宽/stateen 位）、`config/checks.json`（差异类别词表）与 `config/logic_rules.json`（逐 RTL 文件的代码逻辑↔spec 描述对应，可用 `--logic-rules` 覆盖）。三类规则均为数据文件，增删只改配置、代码零改动。

### 2.3 自检（不联网、不写产物）

```bash
export DASHSCOPE_API_KEY='你的 key'          # 或 --api-key-env 换变量名
python3 check_env.py                          # 默认使用工程内 spec/ 与 rtl/ 输入（路径自动解析）
python3 check_env.py --spec X --rtl Y --companion-dir Z   # 显式指定输入
```

以 `OK` / `FAIL` 与退出码区分：`0` = 配置与输入就绪；`1` = 存在阻塞项（缺 API-KEY / spec 或 RTL 不存在 / 文本抽取失败）。自检会实际调用标准库阅读器验证 spec 可抽取文本，并打印 LLM 解析结果、思考开关、日志粒度与打开清单。

### 2.4 运行

```bash
cd /path/to/spec_vs_DSH_rtl_diff_by_workbuddy   # cd 到工程实际所在目录（路径不固定）
python3 agent/main.py --verbose
# 或显式指定输入：
python3 agent/main.py --spec spec/riscv-interrupts.pdf --rtl rtl \
  --companion-dir rtl --verbose
# 自动化/CI 不弹查看器：加 --no-open
```

退出码：`0` 正常完成（差异作为结果报告，不视为失败）；`1` 流程/硬性校验失败；`2` spec 或 RTL 输入缺失；`3` 缺 API-KEY；`4` LLM 网络/HTTP/响应错误。
脚本末尾会自动打开 `output/` 下 spec 与 RTL 差异报告（html/md）：打开前校验并修复为 **UTF-8 + BOM**、把不可见控制字符转成可见转义，确保中文可读、无乱码；无图形查看器不影响退出码。

---

## 3. ReAct 与硬门禁

七个工具（每次只调用一个）：`load_inputs → build_model → check_constraints → validate → generate → render_report → write_reports`。顺序由模型 tool calls 决定；程序强制门禁：未加载不能建模、未建模不能检查、未检查不能校验、**校验未 PASS 禁止生成**、未生成禁止渲染、未渲染禁止写清单。任一工具 FAIL 立即停止。**模型负责决策，程序负责正确性**——取值比对由确定性检查器逐项完成。

### 3.1 原生思考与逐字双写日志

| 层次 | 来源 | 日志字段 | 配置 |
|---|---|---|---|
| ReAct 思考 / 推理 | 模型回复 `content` | `Thought` | SYSTEM_PROMPT 约束 |
| 原生深度思考 | 回复 `reasoning_content` | `Reasoning` / `reasoning_content` | `llm.thinking=true`，请求带 `thinking:{"type":"enabled"}` |

多轮工具调用时把上一轮 `reasoning_content` 回传模型；原生思考完整写入 stdout、`LLM_INTERACTION_LOG.md`、`AGENT_TRACE.md`，`manifest.json` 的 `llm.thinking`/`llm.reasoning_captured` 记录是否真正启用并捕获。
**stdout 与 `output/LLM_INTERACTION_LOG.md` 由同一渲染函数逐行双写**（BEGIN/END 标注区间，文件末尾允许一个换行差异），正文逐字一致：逐轮 Reasoning/Thought/Action/Observation/Tokens、完整请求消息（system/user/assistant 及工具参数）、原始响应（含 `reasoning_content`、`tool_calls`）、工具回传与追问全部记录，结束打印 token 汇总。自检断言逐字一致与精简。

---

## 4. 差异检测与三分法（找出所有不符之处）

概念驱动比对：每个 concept 用 `spec_pattern` 在 spec 文本抽取事实（带 `PAGE`），用 `rtl_pattern` 在 RTL 抽取事实（带 `FILE:行号`），逐项落入：

| 状态 | 含义 | 默认级别 |
|---|---|---|
| `MATCH` | spec 与 RTL 事实一致 | info |
| `VALUE_DIFF` | 同一概念取值不一致（CSR 编号按 `normalize=hex` 归一，支持 `0x350` 与 `12'h350`） | error |
| `MISSING_IN_RTL` | spec 声明的 CSR 在 RTL 未找到 | error |
| `EXTRA_IN_RTL` | RTL 有但 spec 未声明 | warning |

三分法：规格要求 / 实现选择 / 尚未确认的推断。**RTL 潜在 bug** 由 `agent/checker.py::derive_potential_bugs` 从“规格要求”类差异确定性派生，每条带 `potential_bug` 标记，模型/报告/manifest 均列清单与计数。检出差异是正常检查结果（退出仍为 `0`）。

### 4.1 逐 RTL 文件代码逻辑 ↔ Spec 描述对应（逐文件详细列出）

仅比对 CSR 编号不足以发现代码逻辑 bug。因此按 `config/logic_rules.json` 对**每一份 RTL**深入代码逻辑：每条规则用 `spec_pattern` 在 spec 抽取权威描述句（带 `PAGE`），用 `rtl_pattern` 在 RTL 抽取实现该逻辑的代码行（带 `FILE:文件内行号`），逐字对应；`expect=violates` 的规则表示 RTL 实现与 spec 明确要求冲突，按“规格要求”计为 RTL 潜在 bug。`on_missing_rtl=difference` 表示 spec 要求必须存在对应实现，找不到有效实现（含被注释掉）时直接记为 `MISSING_IN_RTL` 差异；`linked` 表示同一缺失已由其它概念报告，只同步该规则的结论、不重复计数。主报告（`SPEC_RTL_DIFF_REPORT.md/.html`）与 `DIFF_RESULTS.md`/`DIFFERENCES.md` 均含完整“逐份 RTL 代码逻辑与 Spec 描述对应明细”表。

当前真实输入（RISC-V AIA v1.0 完整 104 页 spec + DSH 生成的 13 份 SV）实测：**44 项 CSR 编号/stateen 位概念（全部匹配）+ 35 条代码逻辑对应，覆盖全部 13 份 RTL；检出 1 处规格要求类差异，为 RTL 潜在 bug**：

1. `LOGIC_APLC_INCLRIP_RECTIFIED`：spec 4.5.7（PAGE 53）要求读 `in_clrip[k]` 返回 **rectified input**（第 4.5.2 节定义的源模式极性修正值，非实现源位为 0）；DSH RTL 在 `rtl/aplic/aplic_regctl.sv:430` 直接返回 `raw_input_i[reg_idx]`（未经极性修正的原始输入线 `aplic_intp_src_i`），判为 `VALUE_DIFF`，属规格要求类 RTL 潜在 bug。

其余 43 项概念及其余 34 条逻辑对应全部一致；spec 的 `0x350` 与 RTL 的 `12'h350` 正确对齐。第 2 章 3 份 AIA RTL 与第 4 章 10 份 APLIC RTL 均有逐字对应的 spec 权威句与实现行，每条结论可由 spec 页码与 RTL 文件行号逐字复算。把规则中的 `expect` 改为 `violates`、或向 RTL 注入与 spec 冲突的实现，仍可确定性检出新的“规格要求”类 RTL bug 并投影到报告。

---

## 5. 自检

```bash
python3 tests/run_tests.py
```

**51 个用例全部 PASS**（报告见 `output/TEST_REPORT.md`）：完整链路、七步门禁、三类差异检测的负向注入（CSR 编号写错→VALUE_DIFF、删定义→MISSING_IN_RTL、spec 缺项→EXTRA_IN_RTL）、RTL 潜在 bug 派生、出处齐全、幂等、配置驱动、输入只读、输入缺失、LLM 错误、门禁跳过、陈旧产物清理、Python 3.6 语法与标准库限制、token 统计、交互日记逐字一致、原生思考捕获、thinking 开关/字段名可配置、`log_full_interaction=false` 精简、结果文件自动打开（html/md）、BOM/控制字符修复、路径自动适配、角色措辞合规、**产物与源码均不含需求 md 未提及的机制词汇**，**逐文件代码逻辑对应覆盖全部 13 份 RTL 并投影到报告、规则集中可配置**，以及**真实输入中 in_clrip 返回 raw 而非 rectified 的 spec 违规被确定性检出、干净基线下 44 项 CSR 概念零误报、注释空白化保持偏移与行号不变**。

如需用真实数据重生成 `output/`（mock LLM，无需 API-KEY）：

```bash
python3 tests/make_official.py
```

---

## 6. 须拷贝的目录与文件（整目录同版本拷贝）

| 目录/文件 | 是否必需 | 说明 |
|---|---|---|
| `agent/` | 必需 | 全部 Python 模块（含 stdlib PDF/DOCX/MD 阅读器、opener） |
| `config/` | 必需 | `agent_config.json`（LLM/路径/规则/打开清单）、`concepts.json`、`checks.json`、`logic_rules.json`（逐文件代码逻辑对应） |
| `spec/` | 必需 | 输入：spec PDF（见 §1.1） |
| `rtl/` | 必需 | 输入：待检查的 SystemVerilog（见 §1.1） |
| `check_env.py` | 推荐 | 不联网自检；跑 LLM 前先执行 |
| `README.md` | 必需 | 本文件 |
| `spec_vs_DSH_rtl_diff_by_workbuddy.md` | 溯源 | 需求书，运行时不读取 |
| `tests/` | 可选 | 自检套件 + mock LLM，不参与主流程 |
| `samples/` | 可选 | mini 输入样例，便于本地试跑 |
| `output/` | 自动生成 | 产物目录，可先删除，运行后自动写出 |

> 改配置 → 自检 → 运行：`config/agent_config.json` 属于交付物，须与代码同版本拷贝，不得遗漏或沿用旧版本。
