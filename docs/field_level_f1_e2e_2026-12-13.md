# End-to-end 15-field F1（9 条真实音频）

- 日期：2026-12-13
- 输入：9 条真实诊断音频，走当前 API（faster-whisper → Pass A/B → audit）
- Reference：同一份 9 条 OCR-derived reference（135 fields）
- 排除：41451 / b2541451；3 条无报告不纳入
- 对比：gold reviewed transcript → LLM（上一步）

---

## 1. 总体对比

| 口径 | Gold transcript | End-to-end | 损失 |
|---|---:|---:|---:|
| strict macro F1 | **0.8485** | **0.6897** | **−0.1588** |
| strict micro F1 | 0.8716 | 0.7213 | −0.1503 |
| containment macro F1 | 0.8998 | 0.7763 | −0.1235 |
| precision | 0.9032 | 0.7928 | −0.1104 |
| recall | 0.8421 | 0.6617 | −0.1804 |
| status accuracy | 0.8963 | 0.8000 | −0.0963 |
| numeric accuracy | **1.0000** | **0.7222** | **−0.2778** |
| unit accuracy | 1.0000 | 1.0000 | 0 |
| polarity accuracy | 0.9434 | 0.9767 | +0.0333 |
| polarity conflicts | 3 | 1 | −2 |

**结论：真实 ASR 链路使 strict field F1 下降约 15.9pp。当前 end-to-end 68.97%，远低于 85%，不能验收。**

---

## 2. 类别计数

| category | Gold transcript | End-to-end |
|---|---:|---:|
| exact | 80 | 71 |
| normalized | 32 | 17 |
| partial | 6 | 11 |
| wrong | 5 | 11 |
| missing | 10 | **23** |
| extra | 1 | 1 |

主要变化：

- missing：10 → **23**
- wrong：5 → **11**
- normalized：32 → 17
- exact：80 → 71

---

## 3. Per-field strict F1

| field | gold | e2e | Δ |
|---|---:|---:|---:|
| tumour_site | 1.000 | 0.667 | −0.333 |
| operative_procedure | 0.667 | 0.625 | −0.042 |
| tumour_dimension | 1.000 | 1.000 | 0 |
| tumour_perforation | 0.933 | 0.714 | −0.219 |
| relation_to_anterior_peritoneal_reflection | 0.000 | 0.000 | 0 |
| plane_of_mesorectal_excision | 0.462 | 0.154 | −0.308 |
| histological_tumour_type | 1.000 | 1.000 | 0 |
| histological_tumour_grade | 1.000 | 0.889 | −0.111 |
| extent_of_invasion | 1.000 | 0.444 | −0.556 |
| lymphatic_and_venous_invasion | 0.889 | 0.778 | −0.111 |
| perineural_invasion | 0.889 | 0.333 | −0.556 |
| lymph_node_status | 1.000 | 0.800 | −0.200 |
| tumour_deposits | 1.000 | 0.941 | −0.059 |
| proximal_and_distal_margins | 1.000 | 1.000 | 0 |
| circumferential_margin | 0.889 | 1.000 | +0.111 |

最大损失：

1. `extent_of_invasion`：1.000 → 0.444
2. `perineural_invasion`：0.889 → 0.333
3. `tumour_site`：1.000 → 0.667
4. `plane_of_mesorectal_excision`：0.462 → 0.154
5. `tumour_perforation`：0.933 → 0.714
6. `lymph_node_status`：1.000 → 0.800

---

## 4. 主要错误归因

### 4.1 ASR 术语/读音错误

运行态 transcript 出现：

- `sigmoid colostomy`（应 sigmoid colon）
- `left hand recorrectomy`（应 left hemicolectomy）
- `pericordic fat`（应 pericolic fat）
- `lymphatic end, venous invasion pleasant`
- `well-differentiated` 与 `well differentiated` 的规范化差异
- `2` 被放进 extent_of_invasion
- `lymph node` 数字/分数丢失

这些不是 LLM 字段边界问题，而是 ASR/转写层信息损失。

### 4.2 字段缺失

End-to-end missing 23，主要：

- perineural_invasion：6
- relation_to_anterior_peritoneal_reflection：5
- plane_of_mesorectal_excision：5
- lymph_node_status：3
- operative_procedure：2

其中 relation/plane 的 missing 与 gold transcript 一致，主要因为报告写 `not applicable`，但口述没有明确说；不能靠 ASR 修复。

perineural/node/operative 的缺失有一部分是 ASR 文本未保留关键短语。

### 4.3 数字/单位

- numeric accuracy：1.000 → **0.722**
- unit accuracy：1.000 → 1.000

数字错误主要不是单位，而是：

- 淋巴结分数缺失；
- extent 出现无关数字 `2`；
- 口述数字在 ASR 中丢失/错位。

### 4.4 极性 guard

End-to-end 9 条中：

- `has_block=true`：4 条
- 1 个 polarity conflict

guard 会阻止这些病例导出，但也会让部分 ASR 变异触发 review；这是有意的 fail-closed 行为。

---

## 5. 结论

- **gold transcript 上的 84.85% 不代表生产可用准确率**；
- 真实端到端 strict field F1 为 **68.97%**；
- 最大瓶颈是 **ASR 术语/数字/关键短语损失**，其次是 relation/plane 的 not-applicable 语义；
- 字段边界修复（type/grade、margins）在端到端仍有效：
  - type 1.000
  - grade 0.889
  - margins 1.000
  - circumferential 1.000
- 当前 **不能宣称 15 字段验收通过**。

---

## 6. 下一步优先级

1. **ASR 定向修复**：
   - 淋巴结分数；
   - perineural / perineal；
   - operative procedure 名称；
   - pericolic / subserosa / serosa；
   - 数字与字段的绑定。
2. **字段级 fallback**：
   - 对 perineural/node/operative 单独抽取；
   - 只从证据 quote 提取，不推断。
3. **relation/plane 语义决策**：
   - 允许临床推断 not applicable，或标 not_evaluable。
4. **新盲测集**：
   - 当前 9 条已用于 prompt 修复，不能再作为唯一验收；
   - 新增 9-12 条独立病例。
5. 扩到 50 条完整 reference。

---

## 7. 产物

- E2E responses：`outputs/e2e_field_eval/*.json`
- strict metrics：`outputs/e2e_field_eval/strict/`
- containment metrics：`outputs/e2e_field_eval/containment/`
- reference：`D:\Colostruct-Models\_setup\sample_report_ocr\reference\field_reference_9_ocr_v2.csv`
- 评测器：`scripts/eval_fields.py`
