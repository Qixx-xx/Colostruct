# Phase 3 · Task 18：LLM Evaluation Metrics Frontend

**日期：** 2026-12-04  
**分支：** `feat/report-generation-integration`  
**基线提交：** `997d901`  
**真实模型请求：** 无  
**Git commit / push / merge：** 无

---

## 1. 页面原始结构与数据流

Evaluation 页来自队友 `feat/ui-evaluation-page`：

```text
App.vue
  → store.js page='evaluation'
  → EvaluationPanel.vue
      fetch('/evaluation/b2536800.json')
      ASR / 15-field / report comparison
      Export JSON / CSV
```

本地已整合：

```text
frontend/colostruct_v3/src/App.vue
frontend/colostruct_v3/src/store.js
frontend/colostruct_v3/src/components/EvaluationPanel.vue
frontend/colostruct_v3/src/components/ExportPanel.vue
```

本地没有 `public/evaluation/b2536800.json` 和 sample 图片；legacy demo 区在本机数据不可用，但新增 LLM 区域不依赖该 fetch。

---

## 2. 新增 LLM Evaluation 结构

新增：

```text
src/components/LLMEvaluationPanel.vue
src/dev/llmEvaluationFixture.json
```

`EvaluationPanel` 顶部改为：

```text
LLMEvaluationPanel
  → Pass A · Medical text cleaning
  → Pass B · 15-field extraction
  → Summary v2 · Structured report generation
      → SummaryQualityPanel (Task 17C reusable component)
```

Summary Quality Gate **只复用一次**，不再单独重复实现 Gate 计数。

---

## 3. Pass A 指标

数据：

```text
36800 raw diagnosis ASR vs Pass A clean segments
sample_n = 1
independent_case_count = 1
gold_available = false
data_status = PARTIAL
```

展示：

| 指标 | 值 | 状态 | 限制 |
|---|---|---|---|
| Segments | 8 raw → 13 clean | PASS | 结构计数，不是纠错准确率 |
| Text length | 420 → 375 chars | PASS | 描述性变化 |
| Negation-token retention | 100% (3/3) | PASS | 词法保留，不是事实级正确 |
| Numeric-token retention | — | NOT_EVALUABLE | raw 无数字 token |
| Medical term correction | — | NOT_EVALUABLE | 无独立 corrected reference |
| Raw-to-clean text diff | — | DATA_NOT_AVAILABLE | 安全策略不在 UI 展示原文 |

未展示完整 ASR/Pass A 文本。

---

## 4. Pass B 指标

数据：

```text
Pass B baseline extraction/input pairs
rows/samples = 10
independent_case_count = not claimed
gold_available = false
data_status = PARTIAL
```

展示：

| 指标 | 值 | 状态 | 限制 |
|---|---|---|---|
| 15-field completeness | 100% (10/10) | PASS | Schema 完整性 |
| Valid status fields | 100% (150/150) | PASS | Schema/status 合法性 |
| Populated with Evidence | 100% (12/12) | PASS | 仅 12 个 populated |
| Source-ID validity | 100% (12/12) | PASS | 可追溯，不证明语义 |
| Exact quote match | 100% (12/12) | PASS | 字符串匹配 |
| Field value accuracy | — | NOT_EVALUABLE | reference answers 非独立 Gold |
| Evidence semantic support | — | NOT_EVALUABLE | 需专业/语义审核 |

Audit 附加：

```text
10 cases
44 FLAGGED fields
44 validation messages
```

明确标注不是医学错误率。

---

## 5. Summary 指标

数据：

```text
Task 15B-R2 + Task 17A historical v2 runs
sample_n = 2 runs
independent_case_count = 1（同一 36800）
gold_available = false
data_status = PARTIAL
```

展示：

| 指标 | 值 | 状态 |
|---|---|---|
| Engineering structure | 8/8 | PASS |
| Key-fact coverage | 5/6 | WARNING |
| Measurement-object coverage | 3/4 | WARNING |
| Integrated node coverage | 0/1 | WARNING |
| Source traceability | 100% (22/22) | PASS |
| Known ASR markers | 5 | WARNING |
| Macro semantic coverage | — | NOT_EVALUABLE |
| Micro semantic coverage | — | NOT_EVALUABLE |
| Integrated semantics | — | NOT_EVALUABLE |

明确：

- R2/17A 是同一病例不同运行；
- 不展示为两个独立病例；
- 不展示 Summary accuracy；
- WARNING 不是医学错误率。

---

## 6. Summary Quality Gate 复用

`SummaryQualityPanel.vue` 被嵌入 Summary 阶段，直接复用 Task 17C 的 Gate 汇总：

- overall PASS / WARNING / BLOCKED；
- Total checks / PASS / WARNING / BLOCKED / NOT_EVALUABLE；
- Gate details；
- Hard failures / Warnings / NOT_EVALUABLE；
- SANITIZED HISTORICAL FIXTURE 标记；
- 数据来源与局限。

没有复制 Gate 规则或 Python 逻辑。

---

## 7. 可展示 / NOT_EVALUABLE / DATA_NOT_AVAILABLE

### 可真实展示（工程指标）

- Pass A segment/char/negation retention；
- Pass B schema/status/evidence/source/quote 字符串；
- Pass B Audit FLAGGED 计数；
- Summary v2 structure/source traceability；
- Summary key facts/measurement/integrated warnings；
- Task 17C Gate 状态与计数（fixture）。

### NOT_EVALUABLE

- Pass A 术语纠错/关键事实语义；
- Pass B 字段值准确率/Evidence 语义；
- Summary Macro/Micro/Integrated 语义；
- 医学准确率/临床验证；
- FLAGGED 真实行为（无 FLAGGED 输入）。

### DATA_NOT_AVAILABLE

- UI Raw-to-clean text diff（安全策略不展示原文）；
- 实时 Summary Gate 数据（当前用 fixture）；
- 队友本地 `b2536800` legacy demo 数据。

---

## 8. 新增/修改文件

新增：

```text
frontend/colostruct_v3/src/components/LLMEvaluationPanel.vue
frontend/colostruct_v3/src/dev/llmEvaluationFixture.json
frontend/colostruct_v3/scripts/llm-evaluation-render-check.mjs
docs/PHASE-3-TASK18-LLM-EVALUATION-UI.md
```

修改：

```text
frontend/colostruct_v3/src/components/EvaluationPanel.vue
frontend/colostruct_v3/package.json
```

---

## 9. 数据脱敏

fixture 不包含：

- 患者个人信息；
- 原始病例报告；
- 完整模型输出；
- Evidence quote；
- 音频/OCR；
- trace；
- secret/token。

只含脱敏汇总数字、状态、短消息、数据来源标识。

---

## 10. 测试与构建

```text
npm run selfcheck
  ✓ 38/38

LLMEvaluationPanel SSR
  ✓ passed

SummaryQualityPanel SSR
  ✓ passed

vite build
  ✓ 43 modules transformed
  ✓ built in 314ms
```

已覆盖：

- LLM 三阶段渲染；
- Gold: no 标识；
- NOT_EVALUABLE / DATA_NOT_AVAILABLE；
- Summary Gate 复用；
- 不泄露 ASR marker 原文/测量值。

未做真实浏览器 E2E（本机缺 legacy demo 数据），只完成 build + SSR + selfcheck。

---

## 11. 对现有功能影响

- Evaluation 页面原有 ASR / 15-field / report comparison 代码保留；
- Export JSON/CSV 逻辑保留；
- ExportPanel → Evaluation CTA 保留；
- Summary Quality Gate 只从顶层移入 LLM Summary 阶段，仍只出现一次；
- App/store 路由不变；
- 未改 ASR/EHR/API/Pipeline。

---

## 12. 未解决问题与联调

1. `public/evaluation/b2536800.json` 和 sample 图片本机缺失，legacy demo 区会显示不可用；
2. `scripts/build_ui_eval.py` 本地不存在，需队友确认；
3. LLM fixture 为静态历史汇总，不是 live API；
4. 真实浏览器 E2E 未执行；
5. Summary Gate 不是实时生成结果；
6. 医学准确性仍 not evaluable。

队友需要在有真实 demo 数据的环境验证：

- legacy ASR / field / report 区域；
- Evaluation 路由；
- 汇总数据替换/适配；
- 浏览器实际布局。

---

## 13. Git 状态

```text
branch: feat/report-generation-integration
known commit: 997d901
本轮新修改：未 commit
push/merge/rebase/PR：均未执行
```

当前修改保留在工作区，等待后续统一上传/联调。
