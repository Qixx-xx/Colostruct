# 15 字段 F1：字段修复后回归

- 日期：2026-12-13
- 参考：9 条 OCR-derived reference（135 fields）
- 排除：41451 / b2541451；3 条 no-report 不纳入
- 输入：gold reviewed transcript 上的 LLM extraction
- 测试性质：**9 条 frozen regression，不是独立盲测**
  - 本轮修复基于同一批 9 条的错误结构；
  - 不能把本轮提升当作泛化提升。

---

## 1. 两种口径

| 口径 | 定义 | macro F1 | micro F1 |
|---|---|---:|---:|
| strict | normalized 等价；不含 containment | **0.8485** | 0.8716 |
| containment | 临床包含（如 adenocarcinoma ⊂ moderately differentiated adenocarcinoma） | **0.8998** | 0.9105 |

**严格验收：0.8485 < 0.85，仍不通过。**
containment 结果只作辅助，不能替代 strict。

---

## 2. 修复前后

| 版本 | strict macro F1 | 说明 |
|---|---:|---|
| baseline | 0.6006 | 无字段约束 |
| prompt boundary fix | 0.7568 | type/grade、margins、relation/plane 规则 |
| prompt + type normalization | 0.8485 | 显式拆分 grade，修 margins |

提升主要来自：

- `histological_tumour_grade`：0.200 → **1.000**
- `histological_tumour_type`：0.111 → **1.000**
- `proximal_and_distal_margins`：0.000 → **1.000**
- `extent_of_invasion`：0.556 → **1.000**
- `tumour_site`：0.889 → **1.000**
- `lymph_node_status`：保持 1.000
- `tumour_dimension`：保持 1.000
- `tumour_deposits`：保持 1.000

仍低于 85 的原因：

- `relation_to_anterior_peritoneal_reflection`：0.000
- `plane_of_mesorectal_excision`：0.462
- `operative_procedure`：0.667
- `perineural_invasion` / `lymphatic_and_venous_invasion`：各 0.889
- 3 个极性冲突

---

## 3. Strict per-field

| field | support | P | R | F1 |
|---|---:|---:|---:|---:|
| tumour_site | 9 | 1.000 | 1.000 | 1.000 |
| operative_procedure | 9 | 0.667 | 0.667 | 0.667 |
| tumour_dimension | 9 | 1.000 | 1.000 | 1.000 |
| tumour_perforation | 7 | 0.875 | 1.000 | 0.933 |
| relation_to_anterior_peritoneal_reflection | 9 | 0.000 | 0.000 | 0.000 |
| plane_of_mesorectal_excision | 9 | 0.750 | 0.333 | 0.462 |
| histological_tumour_type | 9 | 1.000 | 1.000 | 1.000 |
| histological_tumour_grade | 9 | 1.000 | 1.000 | 1.000 |
| extent_of_invasion | 9 | 1.000 | 1.000 | 1.000 |
| lymphatic_and_venous_invasion | 9 | 0.889 | 0.889 | 0.889 |
| perineural_invasion | 9 | 0.889 | 0.889 | 0.889 |
| lymph_node_status | 9 | 1.000 | 1.000 | 1.000 |
| tumour_deposits | 9 | 1.000 | 1.000 | 1.000 |
| proximal_and_distal_margins | 9 | 1.000 | 1.000 | 1.000 |
| circumferential_margin | 9 | 0.889 | 0.889 | 0.889 |

---

## 4. 类别计数（strict）

| category | count |
|---|---:|
| exact | 80 |
| normalized | 32 |
| partial | 6 |
| wrong | 5 |
| missing | 10 |
| extra | 1 |
| status accuracy | 89.6% |
| numeric accuracy | 100% |
| unit accuracy | 100% |
| polarity accuracy | 94.3% |
| polarity conflicts | 3 |

---

## 5. 剩余问题

### 5.1 relation/plane 的 5 个 missing

`relation_to_anterior_peritoneal_reflection` 和 `plane_of_mesorectal_excision` 在多个病例中 reference 是 `not applicable`，但 gold transcript 没有明确说出该值；模型按“不得推断”原则留空。

这不是单纯的模型错误，而是 **reference 与 transcript 可提取信息不一致**：

- 报告写 `not applicable`；
- 口述没有说；
- 模型不能凭“右半结肠所以不适用”推断。

因此这两个字段的 strict 0.000/0.462 不应全部归因于模型。

### 5.2 3 个极性冲突

- `b2539088 / circumferential_margin`：positive → negative
- `b2539246 / lymphatic_and_venous_invasion`：absent → present
- `b2543090 / perineural_invasion`：absent → present

这是高风险错误，不能因为 macro F1 接近 85 就忽略。

### 5.3 2 个 operative_procedure wrong

- `anterior resection` → `complete mesorectal excision`
- `anterior resection` → `complete visceral rectal excision`

字段边界/术式命名仍需约束。

---

## 6. 结论

- strict macro F1：**84.85%**，未达到 85%；
- containment macro F1：89.98%，但不能作为 strict 验收；
- 字段边界修复有效：grade/type/margins 明显改善；
- relation/plane 的 not-applicable 缺失部分来自 transcript 不包含该信息；
- **3 个极性冲突仍是高风险 blocker**。

**当前不能宣称 15 字段 F1 通过验收。**

---

## 7. 产物

- strict：`D:\Colostruct-Models\_setup\sample_report_ocr\eval_promptfix3_strict\`
- containment：`D:\Colostruct-Models\_setup\sample_report_ocr\eval_promptfix3\`
- reference：`D:\Colostruct-Models\_setup\sample_report_ocr\reference\field_reference_9_ocr_v2.csv`
- evaluator：`scripts/eval_fields.py`
- prompt：`core/llm/prompts.py`
- type/grade normalization：`core/llm/extraction.py`
- repeat penalty：`core/llm/client.py`
