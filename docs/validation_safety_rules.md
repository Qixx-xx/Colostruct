# Validate 安全措施、字段医学含义与防错规则设计

- 项目：ColoStruct
- 日期：2026-12-14
- 范围：`core/validate.py`、`core/pathology_schema.py`、`data/field_rules.yaml`、Review 放行逻辑
- 性质：答辩/设计说明；区分“当前已实现”与“建议新增”

---

## 0. 一句话结论

当前 validate 不是“医学诊断器”，而是**证据约束器 + 极性/数值一致性检查器**：

> 有值必须有证据；证据必须能在对应 segment 找到；数字、极性、核心词必须被引用支持；严重冲突阻止导出；普通 flagged 需要医生逐项复核。

医学字段关系主要用于**设计更强的适用性/一致性检查**，但不应把“可能相关”写成“必然矛盾”，更不应自动改写临床值。

---

## 1. 当前会限制/拦截什么

### 1.1 三种状态

| 状态 | 含义 | UI |
|---|---|---|
| `populated` | 有值，且至少一条 evidence 完全通过 | 正常可编辑 |
| `flagged` | 有值但证据/数值/极性/覆盖/上下文有问题 | ⚠ Verify，需要人工核对 |
| `absent` | 没有值，也没有失败证据 | Not Mentioned |

### 1.2 证据链限制

| 检查 | 触发条件 | 结果 |
|---|---|---|
| 证据缺失 | 有值，但 `evidence=[]` | flagged |
| segment 不存在 | `segment_id` 不在 transcript | flagged |
| quote 找不到 | quote 不在该 segment 文本中（允许标点/模糊匹配） | flagged |
| LLM 伪时间戳 | LLM 自带 `start/end`，与 segment 不一致 | flagged |
| 片段时间戳无效/顺序异常 | segment start/end 不合法或 end < start | flagged |
| 空值但有失败证据 | value 为空，但 evidence 验证失败 | flagged |

### 1.3 值与引用一致性限制

| 检查 | 例子 | 结果 |
|---|---|---|
| 数字不一致 | value `2 out of 16`，quote `0 out of 22` | flagged |
| 核心词不支持 | value `muscularis propria`，quote `perirectal fat` | flagged |
| 直接极性冲突 | value `present`，quote `no perforation` | flagged + severe + has_block |
| 相邻上下文冲突 | 当前段 `absent`，下一段只有 `Present.` | flagged + severe + has_block |
| 未引用冲突 | 引用段说 absent，另一段说 present | flagged |
| 覆盖证据无法定位 | override 的 old/new segment 找不到 | flagged |
| 覆盖时序错误 | new segment 不在 old 之后 | flagged |

### 1.4 什么会真正 block 导出

当前 `has_block=true` 的条件：

1. **所有有值字段都没有一条完全 verified evidence**（severe hallucination）；
2. 存在**直接极性冲突**；
3. 存在**相邻上下文极性冲突**。

注意：

- 单个字段的 missing evidence / quote mismatch / numeric / core word / unreferenced / override anomaly **默认只是 flagged**，如果其他字段有 verified evidence，不一定 block；
- 模块 service failure（diagnosis/macro/micro 任一 failed）由 API/UI 另外阻断，不能用“复核放行”绕过；
- 严重冲突现在可以在 Review 页“逐项勾选 + 复核备注 + Acknowledge”后放行到 Export；后端原始 `has_block` 不被删除，保留审计语义。

### 1.5 当前 `field_rules.yaml` 的限制

目前 15 个字段全部：

```yaml
required: false
type: string
default: null
```

也就是说：

- 当前规则**不强制**任何字段必填；
- 没有枚举值/单位/数值范围；
- 没有字段间硬约束；
- 主要防错来自 evidence + numeric + polarity + override + unreferenced 检查。

这是 MVP 的保守选择：宁可 absent/flagged，不自动推断。

---

## 2. 15 个字段的医学含义

| 字段 | 医学含义 | 常见取值/注意点 |
|---|---|---|
| `tumour_site` | 肿瘤部位 | rectum、sigmoid、right colon 等 |
| `operative_procedure` | 术式 | anterior resection、right hemicolectomy、sigmoid colectomy 等 |
| `tumour_dimension` | 肿瘤最大径 | mm/cm；数字必须与 quote 一致 |
| `tumour_perforation` | 肿瘤穿孔 | present/absent；是否 through tumour |
| `relation_to_anterior_peritoneal_reflection` | 肿瘤与腹膜反折关系 | above / astride / below；主要用于直肠 |
| `plane_of_mesorectal_excision` | 直肠系膜切除平面 | complete / intrameorectal / muscularis propria 等；主要用于直肠 |
| `histological_tumour_type` | 组织学类型 | adenocarcinoma、mucinous、neuroendocrine 等 |
| `histological_tumour_grade` | 分化/分级 | well/moderately/poorly differentiated；并非所有类型都适用 |
| `extent_of_invasion` | 浸润深度 | submucosa / muscularis propria / subserosa / pericolic fat 等 |
| `lymphatic_and_venous_invasion` | 淋巴管/静脉侵犯 | present/absent；LVI |
| `perineural_invasion` | 神经侵犯 | present/absent；PNI |
| `lymph_node_status` | 淋巴结转移 | no metastasis / positive count / total count |
| `tumour_deposits` | 肿瘤沉积 | present/absent；位于引流区脂肪，独立于淋巴结 |
| `proximal_and_distal_margins` | 近端/远端切缘 | negative/positive；距离 |
| `circumferential_margin` | 环周切缘 | negative/positive；距离；主要用于直肠 |

---

## 3. 字段之间的内在联系

这些联系是**医学上的相关性/适用性**，不是所有都能写成硬规则。

### 3.1 部位 ↔ 术式 ↔ 适用字段

- 直肠癌/低位前切除：`relation_to_anterior_peritoneal_reflection`、`plane_of_mesorectal_excision`、`circumferential_margin` 通常适用；
- 结肠癌/右半结肠切除：这些“直肠特异”字段可能为 not applicable/absent；
- 术式与部位应大体一致：例如 `right hemicolectomy` 与 `rectal` 同时出现，需要复核。

**用途：** 做“适用性检查”，提示“这个字段是否应该存在”，但**不能自动填 not applicable**。

### 3.2 组织学类型 ↔ 分级

- 分级通常用于腺癌（adenocarcinoma）；
- 神经内分泌肿瘤、淋巴瘤等不一定使用同一套 grade；
- type 与 grade 不能被模型合并成一个字段。

**用途：** 如果 type 是非腺癌而 grade 被填了，应 flag “grade applicability”，而不是自动清空。

### 3.3 浸润深度 ↔ 穿孔 ↔ 切缘

- 浸润越深，穿孔/切缘阳性风险通常越高；
- 但“深浸润”不等于“一定穿孔”；
- “穿孔 present”与“no perforation”是直接矛盾；
- 切缘阳性与浸润深度相关，但不是必然。

**用途：**

- 直接极性冲突 → block；
- “深浸润 + 切缘阴性”不能判定为错，只能作为风险提示；
- “穿孔 present + no perforation”用现有极性规则直接拦截。

### 3.4 淋巴结 ↔ 肿瘤沉积

- 肿瘤沉积是独立预后因素，可发生在淋巴结阴性病例；
- **node negative + deposits present 是可能的**，不能当矛盾；
- 但 node 分数 `positive > total` 是数值错误。

**用途：**

- 数值约束：分子 ≤ 分母；
- 不要把 deposits 当作“淋巴结转移”；
- 不要把“无淋巴结转移”自动推断成“无 deposits”。

### 3.5 LVI / PNI ↔ 浸润深度

- LVI/PNI 可出现在不同浸润深度；
- 不能因为“浸润浅”就推断 LVI/PNI 阴性；
- 也不能因为 LVI/PNI 阳性就反推深度。

**用途：** 只做证据支持检查，不做互推。

### 3.6 切缘 ↔ 术式/部位

- `proximal/distal margins` 适用于肠管切除；
- `circumferential margin` 主要用于直肠/直肠系膜切除；
- CRM 阳性与 TME 平面不完整相关，但“complete TME + CRM positive”仍可能发生。

**用途：** 部位/术式决定“是否适用”，不决定“结果应该是什么”。

### 3.7 口述时序

- 后面的纠正应覆盖前面的陈述；
- 例如先说“margin negative”，后说“correction, positive”；
- 覆盖必须晚于旧证据；同段覆盖不允许（当前用 segment 顺序判断）。

**用途：** 保留 old/new evidence，flag 时序异常；不静默采用旧值。

---

## 4. 当前规则与医学关系的映射

| 医学关系 | 当前是否实现 | 当前做法 |
|---|---|---|
| 直接否定/肯定冲突 | 是 | `VALUE_POLARITY` + severe + block |
| 相邻上下文相反 | 是 | `VALUE_CONTEXT_POLARITY` + block |
| 数字必须匹配 | 是 | `VALUE_NUMBER` |
| 核心词必须被引用支持 | 是 | `VALUE_SUPPORT` |
| 其他段有相反陈述 | 是 | `UNREFERENCED_CONFLICT` |
| 覆盖必须更晚 | 是 | `OVERRIDE_ORDER` |
| 覆盖证据必须可定位 | 是 | `OVERRIDE_EVIDENCE` |
| 部位/术式适用性 | 否 | 当前只要求证据，不做字段适用性 |
| 非腺癌的 grade 适用性 | 否 | 未实现 |
| 淋巴结分子≤分母 | 部分 | 数字一致性，不专门检查分子/分母 |
| node negative + deposits | 不应硬冲突 | 当前未硬编码 |
| CRM 仅直肠适用 | 否 | 未实现 |
| 深浸润 vs 切缘阴性 | 不应硬冲突 | 当前不做推断 |

---

## 5. 如何用这些关系设计更好的防错规则

### 原则 1：先证据，后医学

医学关系只能决定“是否需要复核”，不能替代 evidence。

```text
value + quote + segment 必须成立
→ 再看字段间关系
→ 最后决定 flag/block
```

### 原则 2：区分“不可能”与“可能性低”

**可以硬 block：**

- value 与 quote 极性相反；
- 数字与 quote 不一致；
- 所有值都没有 verified evidence；
- segment 不存在/quote 找不到；
- override 逆序。

**只能 flag：**

- 部位与术式不太匹配；
- type 非腺癌但 grade 有值；
- 深浸润但切缘阴性；
- node negative + deposits present；
- CRM 阳性但 TME complete。

这些是“请复核”，不是“自动判错”。

### 原则 3：适用性规则（建议新增）

```text
R-APP-01
if site in {colon, right colon, sigmoid}
and procedure in {right hemicolectomy, sigmoid colectomy}
and relation/plane/CRM 被填为直肠特异值
→ flag: field may not be applicable
```

```text
R-APP-02
if type is not adenocarcinoma
and grade is populated
→ flag: grade applicability
```

```text
R-APP-03
if procedure is anterior resection / rectal
and CRM is absent
→ flag: completeness (not block)
```

### 原则 4：数值/计数规则（建议新增）

```text
R-NODE-01
if node positive count > total count
→ flag: invalid fraction
```

```text
R-MARGIN-01
if margin distance is present but value/quote numbers differ
→ flag (already covered by VALUE_NUMBER)
```

### 原则 5：部位/术式一致性（建议新增）

```text
R-SITE-01
if procedure = right hemicolectomy and site = rectum
→ flag: site/procedure mismatch
```

### 原则 6：不要编码为硬矛盾的“医学可能性”

以下不能单独作为 block：

- node negative + deposits present；
- complete TME + CRM positive；
- deep invasion + negative margin；
- LVI/PNI positive + early T stage。

它们只能触发布局化 review，不能自动改值。

### 原则 7：严重度分层

| 级别 | 例子 | 动作 |
|---|---|---|
| hard block | 直接极性、相邻上下文、无任何 verified evidence | 禁止导出，需逐项复核后放行 |
| review flag | 缺证据、quote 不匹配、数字、核心词、未引用冲突、override | 显示 warning，允许医生修正 |
| applicability flag | 部位/术式/type-grade/CRM 适用性 | 建议新增；提示复核，不自动改 |
| absent | 未提及 | 不推断，不 block |

---

## 6. 建议新增的字段规则清单

按优先级：

1. `R-APP-01`：直肠特异字段与结肠术式的适用性；
2. `R-APP-02`：非腺癌 type 与 grade 的适用性；
3. `R-NODE-01`：淋巴结分子/分母；
4. `R-SITE-01`：部位与术式一致性；
5. `R-MARGIN-01`：近端/远端/CRM 是否与术式匹配；
6. `R-TYPE-GRADE`：type/grade 字段边界（当前 prompt 已做，validate 可再加软 checks）；
7. `R-OVERRIDE`：旧/新证据的字段一致性（当前只查时序/可定位）。

建议这些规则全部先以 **flagged** 形式上线，收集误报后再决定是否升级为 block。

---

## 7. 答辩时的简洁说法

> 当前 validate 主要限制四类数据：没有证据的值、引用找不到的值、数字/核心词/极性不支持的值、覆盖/上下文冲突的值。严重极性冲突和无任何 verified evidence 会 block，其余是 flagged，需要医生复核。  
> 15 个字段之间有明确的医学关系：部位/术式决定直肠特异字段是否适用；type 决定 grade 是否适用；extent/perforation/margins 相关但非必然；node 与 deposits 独立；LVI/PNI 不能由深度反推。  
> 这些关系最适合做“适用性/一致性提示”，而不是自动改写。我们只把逻辑上确定矛盾的情况做成 block，把可能的临床组合留给人审。

---

## 8. 证据

- `core/validate.py`
- `core/pathology_schema.py`
- `data/field_rules.yaml`
- `docs/polarity_guard_2026-12-13.md`
- `frontend/colostruct_v3/src/transcript.js`
- `frontend/colostruct_v3/src/components/ReviewPanel.vue`
