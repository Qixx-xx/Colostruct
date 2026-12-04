# Phase 3 · Task 19：Evaluation UI Pre-release Polish

**日期：** 2026-12-04  
**分支：** `feat/report-generation-integration`  
**基线提交：** `997d901`  
**本轮 Git：** 未 commit、未 push、未 merge/rebase、未 PR

---

## 1. 发现的主要展示问题

1. **Pass A 的描述性计数被标成 PASS**
   - Segments 8→13、Characters 420→375 只是 observed 变化；
   - 显示为 PASS 容易被误认为“质量检查通过”。

2. **样本量 / Gold 状态不够前置**
   - 这些信息原本在阶段头部有，但视觉不够突出；
   - 用户要先看表格，容易忽略“无 Gold / PARTIAL”。

3. **PASS 数量可能过度乐观**
   - 多个工程检查为 PASS，缺少统一的 status legend；
   - 容易被理解为“医学验证通过”。

4. **Summary Gate 与 Summary 指标层级不够清楚**
   - Gate 组件是复用的，但需要明确它是“content metrics 之后的工程 gate”。

5. **窄屏表格可读性不足**
   - 5 列表格在 700px 下横向拥挤；
   - 需要改为 stacked rows 或减少列。

6. **R2 / 17A 同病例风险**
   - 原来虽有说明，但放在 source/limitations 里，不够醒目。

---

## 2. 实际优化

### 2.1 总览层

新增三阶段总览：

```text
01 Pass A · Medical Text Cleaning
02 Pass B · 15-field Extraction
03 Summary v2 · Structured Report Generation
```

每个阶段展示：

- 阶段检查目标（一个问题句）；
- 样本/Gold 范围摘要；
- 独立病例数。

### 2.2 状态 legend

新增统一说明：

```text
PASS               通过当前工程检查，不是医学准确
WARNING            需要关注，不一定是医学错误
BLOCKED            触发当前硬安全/结构规则
NOT_EVALUABLE      有目标但证据/Gold 不足
DATA_NOT_AVAILABLE 没有可用数据
INFO               描述性观测，不是通过/失败检查
```

### 2.3 描述性指标改为 INFO

Pass A：

```text
Segments 8→13              → INFO
Characters 420→375        → INFO
Negation-token 3/3       → PASS（词法检查）
```

未改变任何数值，只修正状态语义。

### 2.4 样本/Gold/独立病例前置

每个阶段头部显示：

```text
PARTIAL · Gold: no · rows/samples: N · independent cases: N/not claimed
```

并在表前显示具体范围：

- Pass A：1 paired sample · 1 independent case · no Gold；
- Pass B：10 rows · independent cases not confirmed · no Gold；
- Summary：2 runs · 1 independent case (same 36800) · no Gold。

### 2.5 Summary 同病例提示

Summary 阶段增加醒目提示：

```text
Task 15B-R2 and Task 17A are two runs of the same 36800 case;
not two independent cases.
```

### 2.6 Gate 层级

Summary Quality Gate 仍复用 `SummaryQualityPanel.vue`，放在 Summary 内容指标之后，并增加 bridge 文案：

```text
Below: Task 17C engineering gates.
Separate from Summary content metrics above; not a clinical validation.
```

不重复实现 Gate，不重复计数。

### 2.7 窄屏

在 `max-width: 760px`：

- 指标表头隐藏；
- 每行改为 stacked field/value/status/sample/note；
- 总览改为单列；
- Gate 表格仍保留横向可读布局。

---

## 3. 指标解释强化

### Pass A

- Segments/characters 明确是 observed change；
- negation retention 明确只有 1 个样本、词法层；
- numeric/medical term 仍未 NOT_EVALUABLE；
- raw-to-clean diff 仍 DATA_NOT_AVAILABLE（不展示原文）。

### Pass B

- 15-field completeness = 结构完整性，不是字段值准确率；
- status valid = status 合法性；
- evidence source = 有 Evidence 的项目中具备来源 ID；
- exact quote = 字符串匹配，不是语义支持；
- FLAGGED 44 = 工程信号，不是 44 个医学错误；
- field accuracy 仍 NOT_EVALUABLE。

### Summary

- engineering structure = 结构检查；
- key-fact 5/6 = 当前规则定义的事实覆盖；
- measurement object 3/4 = 对象覆盖，不是测量值准确率；
- integrated node 0/1 = 当前规则下的节点覆盖，不是整个 Integrated 空白；
- source traceability 22/22 = 来源追踪，不是语义支持；
- semantic coverage 仍 NOT_EVALUABLE。

---

## 4. 样本与可信度展示

| 阶段 | 样本 | 独立病例 | Gold | 状态 |
|---|---:|---|---|---|
| Pass A | 1 paired sample | 1 | 无 | PARTIAL |
| Pass B | 10 rows | not confirmed | 无 | PARTIAL |
| Summary | 2 runs | 1（同一 36800） | 无 | PARTIAL |

页面不再把这些阶段合成一个总体准确率。

---

## 5. 修改文件

修改：

```text
frontend/colostruct_v3/src/components/LLMEvaluationPanel.vue
frontend/colostruct_v3/src/components/EvaluationPanel.vue（已在 Task18 接入 LLM 区域）
frontend/colostruct_v3/src/dev/llmEvaluationFixture.json
frontend/colostruct_v3/scripts/llm-evaluation-render-check.mjs
frontend/colostruct_v3/package.json
```

新增：

```text
docs/PHASE-3-TASK19-EVALUATION-UI-POLISH.md
```

未修改：

- LLM 生成/Prompt/Schema/模型参数；
- Quality Gate Python 规则；
- ASR/EHR/API/Pipeline；
- 历史评估数据。

---

## 6. 测试与构建

```text
npm run selfcheck
  ✓ 38/38

LLMEvaluationPanel SSR
  ✓ passed

SummaryQualityPanel SSR
  ✓ passed

vite build
  ✓ 43 modules transformed
  ✓ built in 234ms
```

浏览器检查：

- Edge headless，1440px 与 700px；
- 页面成功渲染 LLM Evaluation + Summary Quality Gate；
- 本机 `evaluation/b2536800.json` 缺失，legacy 区显示错误提示；
- LLM 区不依赖该数据，正常显示；
- 未声称 legacy 浏览器数据 E2E 通过。

截图：

```text
C:\Users\ASUS\OneDrive\Desktop\DSH工作区\colostruct_task12_analysis\task19-llm-eval\
  llm-evaluation-1440.png
  llm-evaluation-700.png
```

---

## 7. 对原有功能影响

- 原有 ASR / 15-field / report comparison 代码保留；
- Export JSON/CSV 保留；
- Export → Evaluation CTA 保留；
- Summary Quality Gate 仍只出现一次；
- App/store 路由不变；
- 未改 ASR/EHR/API/Pipeline。

---

## 8. 仍无法判断

- 医学准确率；
- Pass A 术语纠错正确性；
- Pass B 字段值正确性；
- Summary 语义覆盖；
- FLAGGED 真实行为；
- 真实浏览器 legacy demo E2E（本机无数据）。

---

## 9. Git 状态

```text
HEAD: 997d901
branch: feat/report-generation-integration
本轮修改：未 commit
push/merge/rebase/PR: 未执行
```

保留全部工作区修改，等待后续统一上传/联调。
