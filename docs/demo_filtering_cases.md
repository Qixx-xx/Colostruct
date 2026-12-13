# 过滤能力 Demo 数据说明

## 1. 这份数据是什么

文件：

- `frontend/colostruct_v3/src/dev/demoPayload.json` — 用于视频演示的过滤能力数据
- `frontend/colostruct_v3/src/dev/demoPayload.baseline.json` — 旧 UI 契约回归 fixture，仅供 `selfcheck` 使用
- `outputs/demo_filtering/demo_filter_payload.json` — 同一份数据的输出副本，便于交接

使用方式：

1. 启动前端（不需要后端）；
2. 上传页勾选 `⚙️ (Dev) Use filtering demo data — no backend needed`；
3. 任意选择一个演示文件并点击 Generate；
4. 进入 Review。

数据是**合成病例**，不包含患者信息、真实音频或真实报告。

## 2. 数据如何生成

不是手写 `status` / `validation_msg`。生成脚本：

```text
outputs/demo_filtering/build_demo_filter_payload.py
```

流程：

```text
手工构造 synthetic clean_segments + 15 FieldModel + 3 OverrideLog
→ core.validate.audit_extraction()
→ 真实 status / validation_msg / has_block
→ 写入前端 demoPayload.json
```

因此每一行状态都能对应到真实的 `core/validate.py` 规则，而不是“为了好看”编的。

## 3. 总体结果

- 15 个字段
- **6 populated**
- **8 flagged**
- **1 absent**
- **has_block = true**（导出被阻止）
- 2 个 severe conflict 字段：
  - `tumour_perforation`（直接 value/quote 极性冲突）
  - `perineural_invasion`（相邻上下文极性冲突）

## 4. 逐字段说明

| # | 字段 | 值 | 证据 | 最终状态 | 校验消息（真实） | 为什么会这样 |
|---:|---|---|---|---|---|---|
| 1 | `tumour_site` | Rectal | seg-001: "Rectal" | populated | — | 正常路径：值被引用支持 |
| 2 | `operative_procedure` | null | 无 | absent | — | 口述未提到，UI 显示 `[Not Mentioned]` |
| 3 | `tumour_dimension` | 30 mm | seg-002: "Tumor size 30 mm" | populated | — | 正常数值/单位路径 |
| 4 | `tumour_perforation` | present | seg-002: "Tumor size 30 mm, no perforation" | flagged | 值与引用极性相反；严重冲突 | 模型说 present，引用明确说 no perforation；直接极性冲突，触发 severe + block |
| 5 | `relation_to_anterior_peritoneal_reflection` | entirely above | 无 | flagged | 证据缺失：字段有值但未提供任何证据 | 有值但没有 evidence，不能静默接受 |
| 6 | `plane_of_mesorectal_excision` | complete | seg-999（不存在） | flagged | 证据匹配失败：转写文本中不存在该 segment_id | LLM 引用了不存在的 segment，属于 hallucinated citation |
| 7 | `histological_tumour_type` | adenocarcinoma | seg-001: "...adenocarcinoma" | populated | — | 修复路径：type 与 grade 已拆开，type 不再吞掉 grade |
| 8 | `histological_tumour_grade` | moderately to poorly differentiated | seg-001: 同一句 | populated | — | 修复路径：grade 正确落在 grade 字段 |
| 9 | `extent_of_invasion` | invasion to muscularis propria | seg-003: "Invasion to perirectal fat" | flagged | 值校验失败：引用未支持值中的核心词 | 数字可能没问题，但 "muscularis propria" 不被 "perirectal fat" 支持 |
| 10 | `lymphatic_and_venous_invasion` | present | seg-003: "lymphatic invasion absent" | flagged | LLM 不应生成 start/end；原文未找到该引用；覆盖证据无法定位；覆盖时序错误 | 同一字段叠加了 4 类问题：伪时间戳、quote 不匹配、覆盖证据 segment 不存在、同段覆盖不递增；用于展示多消息合并 |
| 11 | `perineural_invasion` | absent | seg-004: "Perineural invasion absent" | flagged | 严重冲突：相邻上下文与字段极性相反 | 当前段说 absent，下一段 seg-005 只说 "Present."；相邻上下文与字段极性相反，属于 continuation 冲突 |
| 12 | `lymph_node_status` | 2 out of 16 | seg-006: "0 out of 22..." | flagged | 值中的数字与引用不一致 | 数字 2/16 与 0/22 不匹配；numeric guard 拦截 |
| 13 | `tumour_deposits` | absent | seg-006: "Tumor deposits absent" | flagged | 未引用冲突：转写文本中存在与字段相关但未引用的陈述 | 引用段说 absent，但 seg-007 又有 "Tumor deposits present"；未被引用但冲突的陈述必须提示 |
| 14 | `proximal_and_distal_margins` | proximal and distal margins negative | seg-008: 同句 | populated | — | 修复路径：margins 显式包含 proximal + distal，不再只给 "negative" |
| 15 | `circumferential_margin` | positive | seg-009: "Correction: ... positive" | populated | — | 修复路径：later statement 覆盖 earlier negative；UI 显示 Overridden badge |

> 说明：`lymphatic_and_venous_invasion` 的多条消息用 `；` 拼接；前端 `displayMessage` 已支持拆分翻译。`FieldCard` 只展示前端的英文组合文本，`validation_msg` 仍保留原始中文以便追溯。

## 5. 覆盖的过滤能力

### A. 修复 / 正确路径

1. **type/grade 拆分**
   - `histological_tumour_type` 与 `histological_tumour_grade` 同时 populated；
   - 避免 grade 被写进 type。

2. **margins 显式化**
   - `proximal_and_distal_margins` 明确包含 proximal + distal；
   - 不再是单字 "negative"。

3. **temporal override**
   - `circumferential_margin` 的 later positive 覆盖 earlier negative；
   - UI 显示 `Overridden` badge；
   - 覆盖日志保留 old/new 证据。

4. **正常 evidence / numeric**
   - site、dimension 直接由 quote 支持；
   - 没有 warning。

### B. 报错 / 拦截能力

1. **直接极性冲突**
   - `tumour_perforation`: value present vs quote "no perforation"；
   - severe conflict + has_block。

2. **相邻上下文冲突**
   - `perineural_invasion`: current segment "absent"，next segment "Present."；
   - severe conflict + has_block。

3. **证据缺失**
   - `relation...`: 有值，无 evidence。

4. **引用 quote 找不到**
   - `lymphatic...`: quote 不在引用 segment 中。

5. **segment_id 不存在**
   - `plane...`: seg-999。

6. **LLM 生成时间戳**
   - `lymphatic...`: evidence 自带 start/end，audit 禁止。

7. **数字不一致**
   - `lymph_node_status`: 2/16 vs 0/22。

8. **核心词不支持**
   - `extent...`: muscularis propria vs perirectal fat。

9. **未引用冲突**
   - `tumour_deposits`: 其他 segment 有相反陈述。

10. **overrides 证据无法定位**
    - `lymphatic...`: old seg-999。

11. **overrides 时间顺序错误**
    - `lymphatic...`: same-segment override。

12. **导出 block**
    - `has_block=true`；
    - Review 顶部 severe banner；
    - 点击 Export 被 blocker 拦截。

## 6. 这个 Demo 不覆盖什么

以下规则在代码中存在，但本数据没有单独展示，避免把时间轴做坏或让 15 字段过于拥挤：

- `EVIDENCE_TIMESTAMP_MSG`：segment timestamp missing/invalid；
- `EVIDENCE_TIMESTAMP_ORDER_MSG`：segment end < start。

这两类属于输入/时间轴损坏，不是字段语义过滤；如要展示，建议单独做“坏时间轴”case，而不是塞进当前 15 字段病例。

另外：

- 不展示 `simulateFail` 的 AI service failure；演示页有独立开关，属于服务错误，不是字段过滤。
- 不展示真实 EHR 写入；当前只有 preview/dry-run。

## 7. 视频里建议重点看什么

1. 先看顶部 severe banner：列出 `tumour_perforation` 和 `perineural_invasion`；
2. 看 `tumour_perforation` 的 "present" 与 quote 的 "no perforation"；
3. 看 `perineural_invasion` 的 current segment 与 next segment；
4. 看 `lymphatic...` 的 4 条消息合并；
5. 看 `lymph_node_status` 的数字不一致；
6. 看 `tumour_deposits` 的 unreferenced conflict；
7. 看 `circumferential_margin` 的 Overridden badge；
8. 最后尝试 Export，展示 blocked 理由。

## 8. 运行与校验

```powershell
cd repository/Colostruct/frontend/colostruct_v3
npm run selfcheck:filter-demo
npm run selfcheck
npm run build
```

预期：

```text
✓ filtering demo checks passed
✓ 全部 38 项通过
vite build passed
```
