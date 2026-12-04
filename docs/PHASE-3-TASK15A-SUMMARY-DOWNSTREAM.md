# Phase 3 · Task 15A：Summary v2 下游兼容性实现

**日期：** 2026-12-03  
**工作区：** `C:\Users\ASUS\Documents\Colostruct-main`  
**前端：** `frontend/colostruct_v3`  
**真实模型请求：** **无**

---

## 1. 修改文件清单

新增：

```text
frontend/colostruct_v3/src/summary.js
```

修改：

```text
frontend/colostruct_v3/src/components/SummaryReport.vue
frontend/colostruct_v3/src/export.js
frontend/colostruct_v3/src/labels.js
frontend/colostruct_v3/scripts/selfcheck.mjs
frontend/colostruct_v3/introduction/API_CONTRACT.md
api.py
tests/test_report_api_integration.py
```

未修改：

- Summary v2 生成逻辑；
- Prompt / 模型参数；
- Structured Diagnosis / provenance 生成规则；
- Pass A/B/Audit；
- 原始病例数据。

### api.py 的变更边界

只在成功 API response 上增加展示元数据：

```python
data["section_provenance"] = {
    item.heading: item.source
    for item in report_trace.section_provenance
}
```

这是 API 展示适配层，不改变生成、校验、评分或安全逻辑。

---

## 2. 前端 v2 展示实现

文件：

```text
SummaryReport.vue
src/summary.js
```

### 版本识别

通过 `schema_version` 明确分支：

```text
generated_report/v2 → v2 路径
其他/缺失           → v1 legacy 路径
```

不通过字段内容猜版本。

### Structured Diagnosis

v2 展示：

- 全部 15 个 canonical fields；
- 字段标签（`FIELD_LABELS`）；
- 字段值；
- status：
  - `populated`
  - `absent` → 显示 `[Not Mentioned]`，不显示为阳性；
  - `flagged` → 显示 uncertain 标签；
- Evidence：
  - segment_id；
  - quote（若存在）；
- audit `validation_msg`；
- deterministic provenance 说明。

### Narrative Findings

展示：

- Macroscopic Findings；
- Microscopic Findings；
- Integrated Diagnosis / Conclusion；
- Case Summary（仅存在时）。

Case Summary 为 null 时不产生空章节。

### Provenance

每个 narrative section 显示：

```text
Model-generated
Deterministically assembled from audited fields
Source-text fallback (not a model summary)
Deterministic audited extraction
```

`source_text_fallback` 使用醒目 warning 样式，明确不是模型总结。

### Missing / Conflicts

- `missing_information` 有内容才展示；
- `conflicts` 有内容才展示；
- 不制造空问题。

### v1 legacy

- 显示 legacy 标记；
- 继续按 `sections` 渲染；
- 不套用 structured diagnosis；
- 不因缺少 v2 字段报错。

---

## 3. 导出适配

文件：

```text
src/export.js
```

v2 Markdown / HTML 导出包含：

1. Structured Diagnosis：
   - 15 字段；
   - status；
   - value；
   - Evidence；
   - audit note；
2. Macroscopic Findings；
3. Microscopic Findings；
4. Integrated Diagnosis；
5. 可选 Case Summary；
6. Missing Information；
7. Conflicts；
8. provenance / fallback 标记。

v1 路径保持原有 `sections` 导出逻辑，旧 golden selfcheck 仍通过。

---

## 4. v1 兼容

- `schema_version=generated_report/v1` → legacy `sections`；
- v2 → structured + narrative；
- selfcheck 覆盖 v1/v2 隔离；
- 不删除历史 v1 渲染能力；
- 旧 v1 数据缺少 `structured_diagnosis` 时不会崩溃。

---

## 5. 测试

### 前端 selfcheck

```text
✓ 全部 38 项通过
```

新增 v2 覆盖：

- 15 fields adapter；
- populated/absent/flagged；
- optional Case Summary；
- fallback 标记；
- missing/conflicts；
- v1/v2 隔离；
- v2 HTML 转义；
- v2 Markdown 全字段。

### SummaryReport v2 SSR 渲染检查

```text
✓ SummaryReport v2 SSR checks passed
```

覆盖：

- Structured Diagnosis 实际渲染；
- 15 字段；
- absent / flagged；
- fallback 文案；
- case 省略/存在；
- v1 legacy 路径。

### Python

```text
Ran 234 tests in 6.868s
OK (skipped=2)
```

包括 API v2 data 和 `section_provenance` 适配测试。

### 前端构建

```text
vite v8.3.8 building client environment for production...
✓ 35 modules transformed.
✓ built in 230ms
```

构建通过。

---

## 6. 尚存问题

1. **没有真实 v2 Summary 产物**  
   Task 14 已确认当前只有 v1 历史输出；v2 只经过 mock/offline 测试。
2. **没有浏览器端 E2E 截图测试**  
   本轮验证是 build + selfcheck + API tests，不是完整浏览器交互。
3. **API `section_provenance` 是展示适配字段**  
   若上游不提供，前端会退回“unknown provenance”；不会误标 model。
4. **v1 无 structured diagnosis**  
   前端只能用 legacy sections，这是预期行为。
5. **导出格式未新增复杂表格样式**  
   使用字段列表/段落承载 Evidence 与 provenance。
6. **真实 v2 报告的 fallback/空组件组合尚未实机验证**。

---

## 7. 是否具备进入真实 v2 Summary-only 验证的条件

**代码与下游展示条件基本具备：**

- v2 结构有独立展示路径；
- 15 fields 可展示；
- fallback 可区分；
- Case Summary 可省略；
- v1 不破坏；
- 前端 build 与 selfcheck 通过；
- API 已附 provenance 适配。

**但仍建议下一步：**

1. 经用户授权执行一次真实 v2 Summary-only；
2. 用该真实 response 在浏览器中检查 Structured Diagnosis、fallback、optional case；
3. 再决定是否补浏览器 E2E 截图测试；
4. 更新/固化 API_CONTRACT 示例与前端说明。

本轮未发送任何真实模型请求，未执行 Summary-only `--execute`，未修改生成逻辑。

```text
分支：feat/report-generation-integration
HEAD：1733468
工作区：有未提交修改
```
