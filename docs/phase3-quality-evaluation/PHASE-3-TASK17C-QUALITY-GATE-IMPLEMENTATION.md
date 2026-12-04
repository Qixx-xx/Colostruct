# Phase 3 · Task 17C：Deterministic Quality Gate 实现

**日期：** 2026-12-04  
**状态：** 实现完成；未发送真实模型请求；未修改 Summary Prompt / 生成架构。  
**新增入口：**

```text
scripts/evaluation/summary_quality_gate.py
```

---

## 1. 新增与修改文件

新增：

```text
scripts/evaluation/summary_quality_gate.py
tests/test_summary_quality_gate.py
docs/phase3-quality-evaluation/PHASE-3-TASK17C-QUALITY-GATE-IMPLEMENTATION.md
```

修改：

```text
scripts/evaluation/run_phase3_evaluation.py
```

历史输出目录新增：

```text
colostruct_phase3_task15b_r2_36800_summary_v2_only/quality_gate.json
colostruct_phase3_task17a_36800_summary_v2_only/quality_gate.json
```

未修改：

- Summary v2 生成、Prompt、Schema、Validator；
- 原始输入、历史 R2/17A 输出；
- 模型参数；
- 前端。

---

## 2. 统一输出结构

`run_summary_quality_gates(response, source, upstream=None)` 返回：

```json
{
  "overall_status": "BLOCKED | WARNING | NOT_EVALUABLE | PASS",
  "gate_results": [],
  "hard_failures": [],
  "warnings": [],
  "not_evaluable": [],
  "checked_items": {
    "total": 19,
    "pass": 8,
    "warning": 4,
    "blocked": 0,
    "not_evaluable": 7
  },
  "input_artifact_refs": {},
  "limitations": [],
  "response_snapshot_unchanged": true
}
```

每条 Gate：

```text
gate_id / category / status / message / evidence / reason
```

优先级：

```text
BLOCKED > WARNING > NOT_EVALUABLE > PASS
```

Gate 只读；测试验证 response/source 不被修改。

---

## 3. Hard Gates

| ID | 检查 | 失败状态 |
|---|---|---|
| H1 | schema 必须 `generated_report/v2` | BLOCKED |
| H2 | Structured Diagnosis 15 fields | BLOCKED |
| H3 | narrative source IDs 在 current source 中 | BLOCKED |
| H4 | ABSENT/FLAGGED 不得升级为 populated | BLOCKED |
| H5 | 引用 FLAGGED evidence 必须有 uncertainty | BLOCKED |
| H6 | narrative 不得出现模型 field_keys | BLOCKED |
| H7 | Macro/Micro/Integrated 必需章节 | BLOCKED |
| H8 | structured evidence quote 必须匹配 current source | BLOCKED |
| H8U | 有 upstream artifact 时，quote 必须匹配 upstream | BLOCKED；无 upstream 时 NOT_EVALUABLE |

关键约束：

- H8 比较的是 **current input**；
- H8U 只有在提供上游 artifact 时才执行；
- 没有 upstream 时不会误判 quote 错误，而是 NOT_EVALUABLE；
- source ID 合法不等于 Evidence 语义正确；
- ABSENT 的结构化边界与 Macro/Micro 来源事实分开；
- 不修改报告。

---

## 4. Warning Gates

| ID | 检查 | 说明 |
|---|---|---|
| W1 | 配置化关键事实缺失 | 6.9、2/16 等；仅 warning；**必须显式提供当前病例的 expected_facts，否则 NOT_EVALUABLE** |
| W2 | 6.0/5.7/6.9 候选值或对象风险 | warning，不自动裁决 |
| W3 | 已知 ASR 术语变体 | warning，不替换术语 |
| W4 | Micro 16/2 未在 Integrated 明确覆盖 | warning，不升级 field |
| W5 | 上游 raw/Pass A 文本差异 | warning；无 upstream 时 NOT_EVALUABLE |

特别：

- 6.9 不被自动判为正确；
- 6.0/5.7/6.9 不被自动选择或修改；
- 6.0 specimen transverse 不被改成 tumour；
- 16/2 不升级 `lymph_node_status`；
- ASR 术语不自动标准化；
- WARNING 不是医学错误率。

---

## 5. NOT_EVALUABLE

- 6.9 是否为最终音频值；
- 6.0/5.7/6.9 的真实自我纠正关系；
- ASR 术语标准写法；
- Evidence 医学语义支持；
- 医学准确性/临床可用性；
- 没有 upstream 时的上游一致性。

这些不会显示为 PASS，也不会按 0 分处理。

---

## 6. 历史回归：Task 15B-R2

```text
overall: WARNING
blocked: 0
warnings: 4
not_evaluable: 7
pass: 8
```

Warnings：

```text
W1: 6.9 specimen_transverse 缺失；Integrated 2/16 缺失
W2: 6.9/5.7 候选缺失
W3: apopulia/subcerosa/subcellulose/recession/refraction/mesanteric
W4: Micro 16/2 未在 Integrated 明确覆盖
```

Hard：

```text
H1-H8 PASS
H8U NOT_EVALUABLE（无 upstream）
```

结论：**结构/安全硬校验通过；质量风险 warning；不自动修正。**

---

## 7. 历史回归：Task 17A

```text
overall: WARNING
blocked: 0
warnings: 4
not_evaluable: 7
pass: 8
```

Warnings：

```text
W1: 6.9 specimen_transverse 缺失；Integrated 2/16 缺失
W2: 6.0 candidate appears in Macro；6.9/5.7 missing
W3: apopulia/subcerosa/subcellulose/refraction/mesanteric
W4: Micro 16/2 未在 Integrated 明确覆盖
```

特别验证：

- 17A 的 6.0 触发 **W2 warning**；
- Gate 没有把 6.0 改成 6.9；
- Gate 没有把 6.9 判为正确；
- 16/2 warning 不改变 `lymph_node_status`；
- R2/17A 是同一病例不同运行，不当作两个独立医学病例。

---

## 8. Phase 3 Evaluation 集成

`run_phase3_evaluation.py` 新增：

```text
quality_gate 模块
```

结果包含：

```text
runs: 2
blocked_runs: 0/2
warning_runs: 2/2
hard_failures_total: 0
warnings_total: 8
not_evaluable_total: 14
```

Markdown 输出显示每个 run 的：

- overall status；
- blocked count；
- warning gate IDs；
- not_evaluable count。

JSON 保留完整 `gate_results`、hard/warnings/not_evaluable、分母与 sample_n。

---

## 9. 测试

新增 `tests/test_summary_quality_gate.py`：

```text
16 tests passed
```

覆盖：

- H1-H8 每类 hard gate；
- H8U upstream mismatch；
- flag/absent 安全性；
- 6.9/6.0 warning；
- 16/2 warning 不改变 status；
- ASR term warning；
- no upstream NOT_EVALUABLE；
- overall 优先级；
- Gate 不修改输入；
- R2/17A historical regression。

完整：

```text
259 tests passed / 2 skipped
```

---

## 10. 对现有生成流程的影响

- **无运行时生成影响**；
- Gate 不接入 Summary 生成主流程；
- 不改变 Prompt、Schema、模型调用；
- 只在离线 evaluation 中运行；
- 不自动修复 6.0/5.7/6.9、16/2 或术语；
- 不改变前端。

---

## 11. 误报/漏报风险

### 可能误报

- 固定 `EXPECTED` 是 36800 专用配置，换病例会误判；
- 启发式 measurement object 分类可能误判；
- ASR marker 词表是有限集合；
- W4 只检查 16/2 形式，不能覆盖所有节点表达；
- H8 只能检查字符串 quote，不证明语义支持。

### 可能漏报

- 6.9 真实值无法由 Gate 裁决；
- Integrated 其他关键信息遗漏；
- 术语语义错误；
- 无来源新增事实；
- FLAGGED 真实场景未覆盖。

### 边界

- Gate PASS/WARNING 不是医学准确率；
- WARNING 数不等于医学错误率；
- NOT_EVALUABLE 不是 PASS 或 0 分。

---

## 12. 结论

- Hard Gate：实现并通过 R2/17A 回归；
- Warning Gate：成功检测 6.9、6.0、16/2、ASR 术语风险；
- NOT_EVALUABLE：明确保留；
- Gate 不修改报告；
- 6.0/5.7/6.9 与术语没有被自动裁定；
- 16/2 未升级 structured field；
- 已接入 Phase 3 Evaluation JSON/Markdown；
- 未发送真实模型请求，未修改生成逻辑。

本轮完成并停止。
