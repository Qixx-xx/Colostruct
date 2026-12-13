# 15 字段 Reference 标注指南

版本：`fields-v1`  
适用范围：12 条 test set；扩到 50 条时保持同一规范。

## 1. 文件

模板由以下命令生成：

```powershell
python scripts/build_field_eval_template.py `
  --gold-dir <gold_asr_cases> `
  --pred-dir <model_predictions> `
  --out-dir storage/field_eval `
  --version fields-v1
```

输出：

- `storage/field_eval/field_reference_draft_12.csv`
- `storage/field_eval/field_reference_draft_12.jsonl`

**这些文件含临床内容，只放本地 `storage/`（gitignored），不要提交。**

## 2. 人工要填的列

| 列 | 填法 |
|---|---|
| `status` | `present` / `absent` / `not_mentioned` / `not_evaluable` |
| `reference_value` | 原始临床值 |
| `normalized_value` | 归一化值；`present` 必填，`absent` 可保留明确阴性原文，`not_mentioned` 必须为空 |
| `numeric_value` | 纯数字；数字字段必填 |
| `unit` | `cm` / `mm` / `count` / `ratio` / `other` |
| `polarity` | `positive` / `negative` / `present` / `absent` / `not_applicable` |
| `evidence_segment_id` | 可选，格式 `seg-001` |
| `evidence_quote` | 可选，和 segment_id 同时填 |
| `notes` | 歧义、`not_evaluable` 原因 |
| `annotator` | 标注人 ID |
| `adjudicated` | 最终确认填 `true` |
| `reference_version` | 保持 `fields-v1` |

`model_*` 列只是预填参考，不能直接当作 reference。

## 3. 状态定义

- `present`：有明确临床值；
- `absent`：明确阴性，例如 no perforation、absent；
- `not_mentioned`：音频/报告未提及；
- `not_evaluable`：音频不清或无法可靠判断，必须写 notes。

不要把“未提及”写成“阴性”。

## 4. 数字/单位

- `5.5 cm` → normalized `5.5 cm`，numeric `5.5`，unit `cm`
- `30 mm` 与 `3 cm` 归一后等价
- `0 out of 22` → normalized `0 out of 22`，numeric `0`，unit `count`
- 数字字段：`tumour_dimension`、`lymph_node_status`
- 数字 tolerance：`±0.1 cm`（单位换算后比较）

## 5. 否定/极性

以下字段在 `present`/`absent` 时必须填 polarity：

- `tumour_perforation`
- `lymphatic_and_venous_invasion`
- `perineural_invasion`
- `lymph_node_status`
- `tumour_deposits`
- `proximal_and_distal_margins`
- `circumferential_margin`

例如：

- `no perforation` → status `absent`，polarity `negative`
- `perforation present` → status `present`，polarity `positive`
- `0 out of 22` → status `present`，polarity `negative`

## 6. 标注顺序

1. 先听该 case 音频，不只看 transcript；
2. 对每个字段先判 `status`；
3. `present` 再填 normalized / numeric / unit / polarity；
4. 有疑义填 notes；
5. 至少 3-5 条双标，由临床负责人仲裁；
6. 全部填 `adjudicated=true` 后再跑校验。

## 7. 校验

```powershell
python scripts/validate_field_reference.py `
  storage/field_eval/field_reference_draft_12.csv `
  --expected-cases 12 `
  --summary-out storage/field_eval/validation.json
```

要求：

```text
ok=true
cases=12
rows=180
```

校验只检查结构，不判断临床正确性。

## 8. 冻结

校验通过后：

- 计算 CSV/JSONL SHA-256；
- 记录 `reference_version=fields-v1`；
- 冻结 test set；
- 不再根据模型结果修改 reference。

## 9. 与模型的关系

- 模型值只用于预填和差异提示；
- 人工必须独立判断；
- 不能用模型的答案反向填 reference；
- 不能用 test set 调 prompt/hotwords/few-shot。
