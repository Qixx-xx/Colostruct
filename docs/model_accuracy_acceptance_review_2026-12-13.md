# ColoStruct 模型准确性验收对比与归因报告

- 日期：2026-12-13
- 范围：ASR、LLM 15 字段抽取、合成数据/TTS、微调、Summary
- 对照：项目验收基线 / 初始 large-v3 基线 / 当前 release
- 数据：13 条真实音频；12 条进入最终 ASR 对比；1 条 `b2541451` excluded

---

## 0. 结论摘要

| 验收项 | 目标 | 当前 | 判定 |
|---|---:|---:|---|
| ASR CER | ≤15% | **8.85%**（12 条） | **通过** |
| ASR MER（内部指标，非 PRD 硬指标） | 越低越好 | **19.37%** | 改善 |
| A1 术语命中 | A 线目标 ≥85% | **86.07%** | **通过（仅术语命中）** |
| 15 字段 Field-level F1 | ≥85% | **未测出** | **不能判定** |
| 端到端延迟 | PRD 目标 ≤15s | 22-75s（本地） | 未达标 |

**最重要的结论：**

1. **ASR 指标相对初始 large-v3 基线有明确提升**；
2. **15 字段 F1 仍没有完整参考答案**，不能把 12/12 抽取成功或 9/9 correction target 当作 F1 达标；
3. **最有效的改动是 faster-whisper 原生分段 + word_timestamps**，不是 hotwords/N-best/微调；
4. LLM 新分支主要增加 Summary/质量门和鲁棒性，没有证明 15 字段准确率提升；
5. 后续提升空间主要在**数字/否定极性、字段级金标、真实数据微调**，不是继续全局调 hotwords。

---

## 1. 验收基线与初始状态

### 1.1 项目验收口径

来自 PRD/testing：

- ASR CER ≤15%；
- 15 字段 field-level F1 ≥85%，长期 ≥95%；
- 端到端延迟目标 ≤15s（1-3 分钟音频）。

### 1.2 初始 ASR 基线

初始主模型：`whisper-large-v3`（HF 后端，非 faster-whisper）。

| 模型 | 可用音频 | CER | MER | 术语命中 |
|---|---:|---:|---:|---:|
| whisper-large-v3（初始） | 11 | 0.1077 | 0.2207 | 0.8214 |

说明：

- 初始 large-v3 少 1 条，是因为 `b2539246` 触发后端时间戳校验失败；
- 后续 faster-whisper 覆盖了 12 条可用病例；
- 为严格比较，另计算了**同 11 条共同 case** 的 native 指标。

---

## 2. 已做的调整

### 2.1 ASR 基座与解码

- HF `whisper-large-v3` → faster-whisper large-v3（CTranslate2, float16）；
- 启用 faster-whisper **原生长分段**；
- 启用 `word_timestamps=True`；
- `vad_filter=False`；
- `beam_size=5`；
- 配置化 `ASR_WORD_TIMESTAMPS` / `ASR_VAD_FILTER` / `ASR_BEAM_SIZE`；
- Windows CUDA DLL 路径自动注入。

### 2.2 词表与后处理

- A1 结直肠病理术语表 118 条；
- corrections 词表；
- 通用 hotwords prompt；
- VAD、hotwords、VAD+hotwords 对照；
- targeted hotwords 仅用于诊断过拟合，不作为生产证据。

### 2.3 N-best / 重排

- case-level：fw-base/VAD/hotwords/VAD+hotwords 4 候选，`avg_logprob + λ×term`；
- segment-level：固定 10s，每段 4 候选，逐段选择；
- native-segment N-best：原生分段 + word timestamps，逐段候选。

### 2.4 合成数据 / TTS / 微调

- A6：3007 条合成文本，118/118 术语覆盖；
- A7：edge TTS 50 clips，5 音色；
- A9：MCE 1,000 条 LoRA pilot；
- A9：域匹配 800 条 LoRA pilot；
- A9：域匹配 2,400 条全量。

### 2.5 LLM

- Pass B evidence 缺失 `segment_id` 的确定性补全（唯一 quote）；
- Pass B 非网络 shape 错误重试一次；
- Summary v2 / provenance / quality gate；
- Summary 作为 opt-in，默认关闭；
- 12 条金标 old/new A/B。

### 2.6 评测与产品链路

- A2 金标、A3 CER/MER/term、A4 模型对照；
- Evaluation 页、Export → Evaluation 入口；
- API/EHR preview、native ASR 部署配置。

---

## 3. 结果对比

### 3.1 ASR：初始 vs 当前

#### 严格同 11 条共同 case

| 模型 | CER | MER | 术语命中 |
|---|---:|---:|---:|
| whisper-large-v3（初始） | 0.1077 | 0.2207 | 0.8214 |
| native faster-whisper + word_timestamps | **0.0841** | **0.1881** | **0.8571** |

变化：

- CER：**−2.36pp**
- MER：**−3.26pp**
- 术语：**+3.57pp**

#### 最终 12 条可用病例

| 模型 | CER | MER | 术语命中 |
|---|---:|---:|---:|
| fw-base（无 word timestamps） | 0.0968 | 0.2060 | 0.8443 |
| **native word_timestamps** | **0.0885** | **0.1937** | **0.8607** |

结论：

- ASR CER 远低于 15% 验收线；
- 术语命中超过 85%；
- 但“术语命中”只表示 A1 术语在文本中出现，不等于临床事实正确。

### 3.2 ASR 各方法结果

| 方法 | CER | MER | 术语 | 判定 |
|---|---:|---:|---:|---|
| HF large-v3 初始（11） | 0.1077 | 0.2207 | 0.8214 | 基线 |
| fw-base（12） | 0.0968 | 0.2060 | 0.8443 | 有效 |
| VAD（12） | 0.0963 | 0.2007 | 0.8361 | 混合，未采用 |
| hotwords（12） | 0.1057 | 0.2482 | 0.8852 | 术语升、MER 回归 |
| VAD+hotwords（12） | 0.0986 | 0.2430 | 0.8770 | 回归 |
| **native word_timestamps（12）** | **0.0885** | **0.1937** | **0.8607** | **采用** |

### 3.3 N-best

| 方法 | 结果 | 判定 |
|---|---|---|
| case-level N-best（6/6） | val 术语 81.4→88.1%，CER/MER 同时回归；oracle 术语 84.75% | 不可接受 |
| segment-level 固定 10s | 12/12 LOO 选 λ=0；base 本身 CER 11.65% | 无收益，且分段伤上下文 |
| native-segment N-best | 12/12 LOO 选 λ=0 | 无额外收益 |

归因：

- 4 个候选池对 native 分段不够；
- 固定 10s 破坏 faster-whisper 原生长上下文；
- case-level 只按整条选，粒度过粗；
- 术语计数奖励“出现”，会把 hotwords 的 MER 回归掩盖掉。

### 3.4 合成数据 / TTS

| 项目 | 结果 | 判定 |
|---|---|---|
| A6 文本 | 3007 条，118/118 术语，0 重复/禁用/空文本 | 有效 |
| A7 英文 TTS | CER 0.0212 | 有效 |
| A7 粤语 edge TTS | raw 0.3097 / 标准化 0.2836 | 不达标 |
| canto-tts | 0.381 / 0.316 | 不采用 |
| A8 MCE | 14,017 条 / 34.8h | 可用于真人数据 |

### 3.5 A9 微调

| 实验 | 结果 | 判定 |
|---|---|---|
| MCE 1,000 条 LoRA | CER 0.1077 不变；MER 0.2207→0.2226 | 无效 |
| 域匹配 800 条 LoRA | 10 条共同：CER 0.1004→0.0974；MER 0.2094→0.2009；术语 0.8252→0.8350 | pilot 有提升 |
| 域匹配 2,400 条 LoRA | 9 条共同：CER 0.1027→0.1107；MER 0.2165→0.2235；术语不变；3 条时间戳失败 | **回归，不采用** |

归因：

- MCE 与病理口述域不匹配；
- pilot 样本太小，提升不能外推；
- 全量 TTS 过拟合到合成音色/句式；
- 1 epoch/300 step 缺少 early stopping，验证集选择不充分；
- 时间戳失败说明微调影响了时间 token。

### 3.6 LLM 15 字段 A/B

12 条金标 reviewed transcript，同一 qwen3:8b：

| 指标 | Old | New（修复后） |
|---|---:|---:|
| 抽取成功 | 10/12 | **12/12** |
| 15 字段完整 | 10/10 | 12/12 |
| correction targets | 6/6（可评部分） | **9/9** |
| flagged | 9（10 条中） | 8（12 条中） |
| has_block | 0 | 0 |

- 修复前 `b2539246`、`b2540504` Pass B 失败；
- `b2540504` 是 evidence 缺 `segment_id`，已按唯一 quote 补全；
- `b2539246` 是临时 shape 失败，已加一次非网络错误重试；
- old/new 在 10 条共同成功病例中只有 1 条 4 个字段的文本差异；
- **没有证据表明 15 字段整体准确率提升**；
- **没有完整字段参考答案，不能计算 field-level F1**。

### 3.7 Summary v2

- 单条合成病例：structured diagnosis 15 字段、provenance、质量门；
- Summary 成功，0 BLOCKED；
- W1 已改为病例特定 `expected_facts`，无 expected 时 `NOT_EVALUABLE`；
- Summary 是新增能力，不是抽取准确率提升；
- 默认关闭，opt-in。

---

## 4. 有效性分类

### 有效

1. **large-v3 替代小模型/旧基线**：三项指标均改善；
2. **native faster-whisper + word_timestamps**：当前最佳 ASR；
3. **A6 术语覆盖 + 英文 TTS**：数据生产有效；
4. **Pass B evidence 修复/重试**：把 10/12 提升到 12/12；
5. **Summary v2 + provenance/quality gate**：工程能力增强，非临床准确率。

### 无效或负结果

1. VAD：无一致收益；
2. 全量 hotwords：术语↑但 MER/CER 回归；
3. case-level N-best：val 术语↑但 CER/MER 回归，oracle 也不足；
4. 固定 10s segment N-best：无收益，且伤 ASR；
5. A9 MCE 微调：无效；
6. A9 域匹配全量：回归；
7. 粤语 edge/canto TTS：CER 不达标；
8. LLM 新分支对 15 字段抽取：无准确率提升证据。

### 尚未验证

1. 15 字段完整 field-level F1；
2. 真实粤语/混合语言 ASR；
3. 数字/否定极性的字段级正确率；
4. 真实宏观/镜下三段音频的 Summary 质量；
5. 更大 LLM（14B/32B）；
6. 端到端 ≤15s 延迟。

---

## 5. 归因分析

### 5.1 为什么有效的部分有效

**large-v3 + native word_timestamps：**

- 更大模型带来更好的声学/语言建模；
- 原生长分段保留了跨句上下文；
- word timestamps 让分段/时间对齐更稳定；
- 不是 hotwords 带来的，也不是 N-best 带来的。

### 5.2 为什么 hotwords 看起来“术语更高”但不可用

- 术语命中是**是否出现**，不是**是否正确/位置是否正确**；
- 强 hotword bias 会让模型把相似词替换成词表词；
- 这会提高 term hit，同时破坏其他 token，导致 MER/CER 回归；
- targeted hotwords 曾达到 90%+，但来自测试集信息泄漏，不可作为生产证据。

### 5.3 为什么 N-best 失败

- 候选池只有 4 组，且来自不同解码配置，不等价于真正的 beam N-best；
- 评分使用 avg_logprob + 术语计数，术语计数与 CER/MER 不同向；
- case-level 选择粒度过粗；
- 固定 10s 破坏上下文；
- 6/6 验证集太小，oracle 都不到 85%，说明候选池/对齐是主要瓶颈。

### 5.4 为什么 A9 微调失败

- MCE 是粤语通用语音，不是病理报告口述；
- 域匹配 TTS 仍带合成音色/固定句式；
- pilot 800 条提升无法外推到 2,400 条；
- 全量 CER/MER 回归 + 时间戳失败；
- 数据规模、验证集、early stopping 都不足。

### 5.5 为什么 LLM 分支没有提升抽取

- 分支主要改的是 Summary、tracing、observability；
- Pass A/B prompt 没有实质性改写；
- 因此 15 字段抽取输出基本不变是符合预期的；
- 真正的收益是鲁棒性（失败 2→0）和可观测性，不是准确率。

### 5.6 为什么字段 F1 仍不能判定

- 金标有 13 条音频，但只有 9 条 report validation，5 条有 corrections；
- 没有完整 15 字段 clinician reference；
- correction targets 9/9 只覆盖少量已知修正，不是全字段 precision/recall；
- 因此不能报告 F1 ≥85%。

---

## 6. 验收判定

| 项 | 状态 |
|---|---|
| ASR CER ≤15% | **通过** |
| 术语命中 ≥85% | **通过（仅术语指标）** |
| 15 字段 F1 ≥85% | **未验证，不能判定通过** |
| 端到端 ≤15s | **未通过**（本地 22-75s） |
| 粤语 ASR/TTS | 未达标/未充分验证 |
| Pass B 稳定性 | 12/12 成功 |
| Summary | 可选能力，未做临床验证 |

---

## 7. 建议

### P0：补字段级评测

- 为 12 条（最好 50 条）建立完整 15 字段 reference；
- 计算 per-field precision/recall/F1；
- 分开统计：exact / normalized / partial / wrong / missing；
- 单独统计数字、单位、否定极性。

### P0：数字/否定安全

- value 含数字时，evidence 必须包含该数字；
- `positive/negative/absent/present` 与 quote 极性一致；
- 不一致直接 flagged，不自动修临床事实。

### P1：定向 ASR 优化

- 只对数字/单位/否定词做候选重排；
- 不再全局 hotwords；
- 不用测试集构造 hotword。

### P1：真实数据微调

- 用真实病理报告口述，不用 TTS 作为唯一训练源；
- 固定 val/test，early stopping；
- 先证明不回归，再扩大。

### 不做

- 继续 case-level N-best；
- 继续全局 hotwords；
- 直接用全量 TTS 微调；
- 把 Summary 的 PASS 当医学准确率；
- 在 12 条上继续反向调参。

---

## 8. 复现与产物

- ASR 对比：`docs/asr_faster_whisper_ab.md`
- N-best：`outputs/a9_fw_nbest/rescore/report.md`
- Segment N-best：`outputs/a9_segment_nbest/report.md`
- Native A3：`outputs/a9_native_nbest/a3/report.md`
- 同 11 条 native A3：`outputs/a9_native_nbest/a3_no_b2539246/report.md`
- LLM 12 条 A/B：`docs/llm_ab_12cases_2026-12-04.md`
- LLM 接入：`docs/llm_delivery_integration_2026-12-04.md`
- A6/A7/A9：`docs/a6_a7_plan.md`
- 初始模型决定：`docs/asr_base_model_decision.md`
