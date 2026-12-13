# LLM Module Delivery 评审报告

- 分支：`origin/feat/llm-module-delivery`
- HEAD：`2a0055a`（基于本地 `release/local-2026-12-04` / `8ca721f`）
- 评审日期：2026-12-04
- 结论：**工程集成可行；但不能确认“LLM 提升有效”**。当前更像“Summary v2 + 质量门 + Evaluation UI”的交付，不是对 15 字段抽取准确率的提升。
- 状态：**未接入系统，等待确认**

---

## 1. 工作内容

### 1.1 Summary v2 / 报告生成

- `core/llm/report_generation.py`
- `core/llm/report_generation_v2.py`
- `core/llm/report_prompts.py`
- `core/llm/report_prompts_v2.py`
- 新增 structured diagnosis、narrative sections、provenance、fallback、冲突/缺失信息。
- v2 输出 `schema_version=generated_report/v2`。

### 1.2 可观测性/安全

- `core/tracing.py`：pipeline stage trace，只记录 hash/时长/模型/错误类别，不记录患者原文。
- `core/llm/client.py`：错误分类、超时/HTTP 状态、timing。
- `core/llm/parsing.py` / `preprocessing.py` / `service.py`：
  - Pass A/B 结构错误分类；
  - diagnostics 增加 model/prompt hash/fallback/timing；
  - **没有修改 Pass A/B prompt，也没有改 15 字段抽取规则**。

### 1.3 API

- `POST /api/process` 新增可选表单 `generate_summary=true`。
- 响应新增 `summary_report`，不影响原 `diagnosis/macro/micro`。
- summary 失败不会丢弃 diagnosis。
- trace 写入 `storage/traces`。

### 1.4 Frontend / Evaluation

- `LLMEvaluationPanel.vue`
- `SummaryQualityPanel.vue`
- `SummaryReport.vue`
- `summary.js` / `export.js` / `labels.js`
- 新增 Pass A / Pass B / Summary 指标区域。
- 新增 Quality Gate：PASS/WARNING/BLOCKED/NOT_EVALUABLE。
- 明确标注 SANITIZED HISTORICAL FIXTURE，避免当作实时临床验证。

### 1.5 Tests / Docs

新增大量 LLM/Quality Gate/API/tracing 测试和 Phase 3 文档；前端 selfcheck 扩展到 38 项。

---

## 2. 验证结果

### 2.1 Python 测试

命令：

```powershell
pytest --ignore=tests/test_summary_only_entry.py -q
```

结果：

```text
260 passed, 3 skipped
```

`tests/test_summary_only_entry.py` 单独运行：

```text
100 passed, 1 skipped, 9 failed
```

9 个失败原因不是模型逻辑，而是 `scripts/summary_only_from_artifact.py` 写死了：

```text
C:\Users\ASUS\OneDrive\Desktop\DSH工作区\colostruct_phase2b_36800\api_response_final.json
```

**可移植性缺陷，必须修。**

另外，`httpx2` 未写入 requirements，导致 `fastapi.testclient` 测试初次无法收集；本次为验证临时安装。

### 2.2 前端

```text
scripts/selfcheck.mjs: 38/38 passed
vite build: passed
```

### 2.3 真实 LLM 对照

输入：同一份 53.8s 合成病理音频的 ASR clean segments + 已审计 15 字段 extraction。
模型：`qwen3:8b`。

| 项目 | v1 | v2 |
|---|---|---|
| 生成耗时 | 11.8s | **6.8s** |
| 章节 | 4 个叙事章节 | 1 个 Integrated 章节（无 macro/micro 输入） |
| structured diagnosis | 无 | **15/15 字段** |
| provenance | 无 | **有** |
| 质量门 | 不适用（schema v1） | **WARNING：11 PASS / 1 WARNING / 7 NOT_EVALUABLE / 0 BLOCKED** |

完整 API：

```text
POST /api/process?generate_summary=true
status=success
diagnosis=success
summary=success
elapsed=29.4s
summary schema=generated_report/v2
structured fields=15
```

### 2.4 关键发现：质量门 W1 写死了 36800 病例

`scripts/evaluation/summary_quality.py` 的 `EXPECTED` 固定为：

```text
18.0 specimen_length
6.9 specimen_transverse
4.0 tumour_dimension
6 margin_distance
16 lymph_node_total
2 lymph_node_metastatic
```

因此对任何其他病例，W1 都会报 “Configured key facts are missing”，包括本次合成病例。**这不是通用质量门，不能直接接入生产 Evaluation 页面。**

---

## 3. 效果判断

### 有效的部分

- Summary v2 确实是新增能力：结构化 15 字段、provenance、fallback、硬失败保护。
- 完整 API 兼容原三模块，summary 可选，不会覆盖 diagnosis。
- 前端 build/selfcheck 通过。
- trace 只记录 metadata/hash，未发现患者原文入库。

### 不能确认的部分

1. **没有 15 字段抽取准确率提升证据**：Pass A/B prompt 未改，主要是可观测性和报告层。
2. **没有临床/金标准对照**：作者 closeout 明确写“未发送真实模型请求、未运行完整 Pipeline”。
3. **质量门不是通用的**：W1 写死 36800 事实，换病例会误报。
4. **v2 输出章节偏少**：无 macro/micro 时只有 Integrated；需要真实 macro/micro 输入再评估。
5. **9 个测试在本机不可运行**：硬编码绝对路径。
6. **7 项 NOT_EVALUABLE**：没有独立金标，不能把 WARNING/PASS 当医学结论。

**结论：不能声称“LLM 提升有效”。** 可以表述为“新增结构化报告/质量门能力，工程链路可运行；医学与非结构化抽取提升未验证”。

---

## 4. 接入前必须修

P0：

1. 移除 `summary_only_from_artifact.py` 的 `C:\Users\ASUS\...` 默认路径，改为参数/环境变量/仓库相对 fixture。
2. 质量门 W1 的 `EXPECTED` 参数化，不能写死 36800；非目标病例应 `NOT_EVALUABLE` 或不启用 W1。
3. 把 `httpx2` 加入测试依赖或改为兼容当前 Starlette 的测试客户端。
4. 增加可复现的 synthetic fixture，保证 9 个 summary-only 测试可在干净 checkout 跑通。
5. 用 12 条金标/至少 3 条真实病例做 **同输入 A/B**：
   - 原系统 vs LLM 分支；
   - 15 字段 exact/partial/wrong/missing；
   - Evidence 一致率；
   - Summary 结构/来源覆盖；
   - 质量门 BLOCKED 数。
6. 明确 “LLM 提升” 的验收指标：是 15 字段 F1、报告完整性、还是人工评分。

P1：

- `generate_summary=true` 的默认值、超时（600s）和前端开关需要产品确认。
- Summary 失败时 `status=partial` 的 UI 行为。
- trace 保留周期/清理策略。
- Summary 输出与 EHR 导出的 `preliminary` 关系。

---

## 5. 建议

**不建议现在直接合并进生产链路。**

建议路径：

1. 先修复硬编码路径 + W1 病例绑定；
2. 以 feature flag 方式接入 `generate_summary`，默认关闭；
3. 用 12 条金标做 LLM A/B，出具指标；
4. 由临床/产品确认报告结构与质量门语义；
5. 再合并。

当前 release 服务未改动：API 8000、前端 5173 仍运行原版本。
分支验证 API 已停止（8001 已关闭）。
