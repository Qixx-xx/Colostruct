# 15 字段 Field-level F1 报告（9 条报告可用病例）

- 日期：2026-12-13
- Reference：10 份人工复核 OCR 报告中的 **9 条可用病例**
- 排除：`41451 / b2541451`（A3 excluded）
- 未纳入：`b2538902`、`b2539661`、`b2542454`（无标准报告）
- 评测输入：gold reviewed transcript 上的当前 LLM 抽取（不跑 ASR）
- 字段数：15
- 样本：9 cases × 15 = **135 行**
- 主口径：严格 normalized F1；`partial` 不计入 F1

---

## 1. 总体结果

| 指标 | 值 |
|---|---:|
| macro F1 | **0.6006** |
| micro F1 | **0.6316** |
| precision | 0.6842 |
| recall | 0.5865 |
| exact | 49 |
| normalized | 29 |
| partial | 26 |
| wrong | 9 |
| missing | 20 |
| extra | 1 |
| status accuracy | 0.8222 |
| numeric accuracy | **1.0000** |
| unit accuracy | **1.0000** |
| polarity accuracy | 0.9600 |
| polarity conflicts | 2 |

**验收结论：field-level F1 60.1%，低于 PRD 的 85% 目标。不能判定通过。**

这个数字是严格口径：`partial` 不算正确。若把 `partial` 也算作可用，结果会更高，但会掩盖字段缺失/措辞不完整，因此不作为主结论。

---

## 2. Per-field 结果

| field | support | P | R | F1 | exact | normalized | partial | wrong | missing | extra |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| tumour_site | 9 | 0.889 | 0.889 | 0.889 | 8 | 0 | 1 | 0 | 0 | 0 |
| operative_procedure | 9 | 0.667 | 0.667 | 0.667 | 6 | 0 | 1 | 2 | 0 | 0 |
| tumour_dimension | 9 | 1.000 | 1.000 | **1.000** | 3 | 6 | 0 | 0 | 0 | 0 |
| tumour_perforation | 7 | 0.875 | 1.000 | 0.933 | 0 | 7 | 0 | 0 | 0 | 1 |
| relation_to_anterior_peritoneal_reflection | 9 | 0.000 | 0.000 | **0.000** | 0 | 0 | 4 | 0 | 5 | 0 |
| plane_of_mesorectal_excision | 9 | 0.000 | 0.000 | **0.000** | 0 | 0 | 2 | 2 | 5 | 0 |
| histological_tumour_type | 9 | 0.111 | 0.111 | **0.111** | 1 | 0 | 8 | 0 | 0 | 0 |
| histological_tumour_grade | 9 | 1.000 | 0.111 | **0.200** | 1 | 0 | 0 | 0 | 8 | 0 |
| extent_of_invasion | 9 | 0.556 | 0.556 | 0.556 | 5 | 0 | 4 | 0 | 0 | 0 |
| lymphatic_and_venous_invasion | 9 | 0.889 | 0.889 | 0.889 | 6 | 2 | 0 | 1 | 0 | 0 |
| perineural_invasion | 9 | 1.000 | 0.778 | 0.875 | 6 | 1 | 0 | 0 | 2 | 0 |
| lymph_node_status | 9 | 1.000 | 1.000 | **1.000** | 0 | 9 | 0 | 0 | 0 | 0 |
| tumour_deposits | 9 | 1.000 | 1.000 | **1.000** | 6 | 3 | 0 | 0 | 0 | 0 |
| proximal_and_distal_margins | 9 | 0.000 | 0.000 | **0.000** | 0 | 0 | 6 | 3 | 0 | 0 |
| circumferential_margin | 9 | 0.889 | 0.889 | 0.889 | 7 | 1 | 0 | 1 | 0 | 0 |

---

## 3. 错误结构

### 3.1 缺失 20 个

主要集中在：

- `relation_to_anterior_peritoneal_reflection`: 5 missing
- `plane_of_mesorectal_excision`: 5 missing
- `histological_tumour_grade`: 8 missing
- `perineural_invasion`: 2 missing

`histological_tumour_grade` 的 8 个 missing 是结构性问题：模型把 grade 写进了 `histological_tumour_type`，例如 “moderately differentiated adenocarcinoma”，导致 type 是 partial、grade 为空。

### 3.2 wrong 9 个

- `operative_procedure`: 2 个
  - `anterior resection` → `complete mesorectal excision`
  - `anterior resection` → `complete visceral rectal excision`
- `plane_of_mesorectal_excision`: 2 个
- `proximal_and_distal_margins`: 3 个
- `circumferential_margin`: 1 个
- `lymphatic_and_venous_invasion`: 1 个

### 3.3 极性冲突 2 个

- `b2539088 / circumferential_margin`: reference **positive** → prediction **negative**
- `b2539246 / lymphatic_and_venous_invasion`: reference **absent** → prediction **present**

这两项是高风险错误；数值/单位正确不能抵消极性错误。

### 3.4 数字/单位

- numeric accuracy **100%**
- unit accuracy **100%**

说明本批 9 条中，数字和单位本身不是主要瓶颈；主要瓶颈是数字所对应的**字段归属/极性/完整表达**。

---

## 4. 归因

### 有效

- `tumour_dimension`、`lymph_node_status`、`tumour_deposits`：F1 1.0；
- 数字、单位：100%；
- `tumour_perforation`、`perineural`、`circumferential`、`lymphatic`、`tumour_site`：0.875-0.933；
- 说明 LLM 对数值型/二元型字段已有较好基础。

### 主要问题

1. **字段边界不清**：grade 被写进 type，导致 grade 大量 missing；
2. **relation/plane 没有稳定输出**：模型经常为空或把其他字段内容写进来；
3. **combined margins 丢失左右侧细节**：reference 是 proximal/distal 两段，模型常只给 “negative” 或 “possible”；
4. **字段措辞包含额外信息**：type/site/plane 的 partial 很多，严格 F1 判为不正确；
5. **极性错误**：2 个案例的 positive/negative 或 present/absent 反转，属于必须人工阻断的高风险错误。

### 参考口径的影响

- 本次 reference 来自人工复核 OCR，未做第二人独立复核；
- `partial` 不计入 F1，因此 “adenocarcinoma” vs “moderately differentiated adenocarcinoma” 被判 partial；
- 如果临床验收允许“包含正确核心值”，需要另设 lenient 指标；不能直接用 lenient 结果宣称 85%。

---

## 5. 验收判定

| 项 | 结果 |
|---|---|
| 15 字段 field-level F1 ≥85% | **未通过：60.1%** |
| numeric accuracy | 通过（100%） |
| unit accuracy | 通过（100%） |
| polarity accuracy | 96%，但仍有 2 个冲突 |
| status accuracy | 82.2% |
| 9 条完整可评 | 是 |
| 12 条完整可评 | 否；3 条无报告 |

---

## 6. 建议

### 立即修

1. **强制 grade/type 分离**：prompt/schema 要求 grade 单独输出，不得只写进 type；
2. **relation/plane 必填 `not applicable` 或明确值**，不能为空；
3. **margins 拆成 proximal/distal 两个字段**或要求 combined 值显式包含两侧；
4. **极性校验**：positive/negative、present/absent 与 quote 一致性；
5. 对 `not applicable` 建立字段级映射。

### 评测

- 保留 9 条为 frozen test；
- 后续补 3 条 no-report 的人工 reference；
- 若要 12 条完整评测，需要补 3 条音频/转写的人工标注；
- 扩到 50 条时保持同一口径，不在 test 上调参。

### 不建议

- 用 partial 计入 F1 来“达到”85%；
- 用本次 9 条反向调 prompt 后仍在同一 test 上报提升；
- 把 numeric 100% 当作整体 field F1。

---

## 7. 产物

- reference：`D:\Colostruct-Models\_setup\sample_report_ocr\reference\field_reference_9_ocr_v2.csv`
- per-field JSON：`D:\Colostruct-Models\_setup\sample_report_ocr\eval_current_v4\field_metrics.json`
- per-case/field CSV：`D:\Colostruct-Models\_setup\sample_report_ocr\eval_current_v4\field_predictions.csv`
- 评测器：`scripts/eval_fields.py`
- 测试：`tests/test_eval_fields.py`
