# ASR 调参路线总览（答辩版）

- 项目：ColoStruct
- 日期：2026-12-14
- 数据：13 条真实音频 → 12 条可用 ASR 金标；正式对比以同口径为准
- 指标：CER / MER / A1 术语命中；术语命中不等于临床事实正确
- 最终采用：**faster-whisper large-v3 + 原生长分段 + word_timestamps，beam=5，VAD off，无 hotwords、无 N-best、无微调**

---

## 0. 一句话版本

我们不是“先上 hotwords 再调 prompt”，而是先建立基线，再依次排查：

```text
模型/后端
→ 输入条件（VAD）
→ 词表偏置（hotwords）
→ 候选重排（case / segment / native N-best）
→ 分段策略（fixed 10s vs native）
→ 时间对齐（word_timestamps）
→ 数据与微调（TTS / LoRA）
```

最终发现：

> **真正有效的不是“加词表”或“重排”，而是保留 faster-whisper 的原生长上下文，并启用 word_timestamps。**

---

## 1. 评测口径

### 1.1 指标

- **CER**：字符错误率，越低越好；
- **MER**：实体/混合错误率，越低越好；
- **A1 术语命中**：结直肠病理词表中的术语在转写中出现的比例，越高越好，但**只代表出现，不代表事实正确**。

### 1.2 为什么不能只看术语命中

hotwords 的典型陷阱：

```text
术语命中 82.14% → 88.52%
但 CER 10.77% → 10.57%，MER 22.07% → 24.82%
```

术语“出现”了，但数字、否定、上下文可能更差。临床字段更关心：

- 数字是否对；
- present/absent 是否对；
- 淋巴结分数是否对；
- 术式/切缘是否对。

所以决策时优先看 CER/MER 和字段错误，而不是单独追术语。

---

## 2. 方法总表

| 编号 | 方法 | 类别 | CER | MER | 术语 | 结论 |
|---|---|---|---:|---:|---:|---|
| M0 | HF Whisper large-v3 | 模型基线 | 10.77% | 22.07% | 82.14% | 基线 |
| M1 | HF Whisper large-v3-turbo | 模型速度档 | 16.49% | 34.39% | 60.38% | 拒绝 |
| M2 | whisper-small-yue | 小模型/粤语候选 | 28.01% | 57.75% | 39.34% | 拒绝 |
| M3 | faster-whisper large-v3 base | 后端/解码优化 | 9.68% | 20.60% | 84.43% | 采用为 base |
| M4 | fw + VAD | 输入条件 | 9.63% | 20.07% | 83.61% | 混合，未采用 |
| M5 | fw + hotwords | 词表偏置 | 10.57% | 24.82% | 88.52% | 拒绝 |
| M6 | fw + VAD + hotwords | 组合 | 9.86% | 24.30% | 87.70% | 拒绝 |
| M7 | 固定 10s 分段 | 分段策略 | 11.65% | 23.77% | 80.33% | 拒绝 |
| M8 | case-level N-best | 候选重排 | val 10.93% | val 26.04% | val 88.14% | 拒绝 |
| M9 | segment-level N-best（fixed 10s） | 候选重排 | 11.65% | 23.77% | 80.33% | 无收益 |
| M10 | **native word_timestamps** | 原生分段+对齐 | **8.85%** | **19.37%** | **86.07%** | **采用** |
| M11 | native-segment N-best | 候选重排验证 | 8.85% | 19.37% | 86.07% | 无额外收益 |
| M12 | A6/A7 TTS 数据 | 数据生成 | 英文 2.12% / 粤语失败 | — | — | 仅英文可用 |
| M13 | A9 LoRA 微调 | 权重微调 | 800 小升 / 2400 回归 | 回归 | 不稳 | 不采用 |

> M0/M1/M2 的可用病例数不完全相同（10/11/12 条），表中用于方向判断；严格同 11 条对比见第 4 节。

---

## 3. 每种方法的结构、流程、原理

### 3.0 共用前置/后处理（不是单独模型）

所有 ASR 路线共享：

```text
上传 → 16 kHz mono WAV（段间 0.5s 静音）
→ ASR → cleanup（语气词/重复/空段/表层归一化）
→ corrections（术语表层形式映射）
→ transcript
```

这部分不是“换模型”，但会影响 CER。尤其是：

- 音频拼接错误会直接破坏时间戳；
- cleanup 只能去噪，不能改写临床含义；
- corrections 只做表层归一化，不做事实推断。

### M0. HF Whisper large-v3（初始基线）

**结构**

```text
音频 → Hugging Face Transformers Whisper large-v3
     → 生成 token → transcript
```

**流程**

1. 用 HF `pipeline` / `generate` 加载 `openai/whisper-large-v3`；
2. GPU float16；
3. 语言设为 English；
4. 不做 hotwords、不做 N-best、不做强制分段。

**原理**

- Whisper 是 encoder-decoder 语音模型；
- encoder 把 mel 频谱编码，decoder 自回归生成 token；
- large-v3 参数量大、训练数据多，泛化较好；
- 但 HF 推理对长音频的分段、时间戳和显存利用不如 CT2 优化。

**结果**

- CER 10.77% / MER 22.07% / 术语 82.14%（11 条）；
- 是后续所有方法的共同基线。

**决策**

保留作为 baseline；但 82.14% 术语未过 85%，需要继续。

---

### M1. HF Whisper large-v3-turbo（速度档）

**结构**

```text
音频 → Whisper large-v3-turbo → transcript
```

**流程**

- 与 M0 相同，只换模型为 distilled/turbo 版本；
- 目的是降低延迟。

**原理**

- turbo 减少 decoder 层/参数，速度更快；
- 但声学/语言容量下降，CER/MER 明显变差。

**结果**

- CER 16.49% / MER 34.39% / 术语 60.38%（10 条）；
- 精度远低于 large-v3。

**决策**

不采用为默认；仅保留为“速度硬约束”备选，不在质量验收中使用。

---

### M2. whisper-small-yue（粤语小模型候选）

**结构**

```text
音频 → whisper-small-yue → transcript
```

**流程**

- 用更小的、偏粤语的 Whisper checkpoint；
- 语言/数据域与英文病理口述不完全匹配。

**原理**

- 小模型容量低；
- 粤语训练数据与英文结直肠病理术语不匹配；
- 对数字、否定、专业术语更不稳定。

**结果**

- CER 28.01% / MER 57.75% / 术语 39.34%（12 条）；
- 明显不可用。

**决策**

拒绝。也提醒我们：**“粤语模型”不等于“粤英混合病理口述模型”**。

---

### M3. faster-whisper large-v3 base（后端/解码优化）

**结构**

```text
音频 → CTranslate2 (CT2) faster-whisper large-v3
     → 原生分段 → transcript
```

**流程**

1. 把 large-v3 转成 CT2 格式；
2. `WhisperModel` 用 GPU float16；
3. `beam_size=5`；
4. `vad_filter=False`；
5. 不做 word_timestamps；
6. 让 faster-whisper 自己决定分段。

**原理**

- CT2 是专门优化 Transformer 推理的引擎；
- 量化/融合 kernel、显存管理更好；
- 原生长分段保留跨句上下文，比 HF pipeline 更稳定；
- beam search 在解码时保留多条候选。

**结果**

- CER 9.68% / MER 20.60% / 术语 84.43%（12 条）；
- 相比 HF 基线三项都改善。

**决策**

采用为新的 base；但它仍离术语 85% 差 0.57pp。

---

### M4. fw + VAD（输入条件）

**结构**

```text
音频 → VAD 检测语音段 → faster-whisper → transcript
```

**流程**

- `vad_filter=True`；
- 先用人声活动检测去掉静音/噪声，再送入 ASR。

**原理**

- VAD 可以减少静音导致的 hallucination/重复；
- 但会切断长句、丢失弱语音、改变上下文；
- 对本来就较干净的口述，收益不一定存在。

**结果**

- CER 9.63% / MER 20.07% / 术语 83.61%；
- CER/MER 小降，术语反而下降。

**决策**

不采用为默认；属于“混合结果”，不适合作为统一策略。

---

### M5. fw + hotwords（词表偏置）

**结构**

```text
音频 → faster-whisper + initial_prompt(hotwords)
     → transcript
```

**流程**

1. 从 A1 结直肠病理词表（118 条）中取高优先级词；
2. 生成 initial prompt（实际注入 32 个重点词，限制字符数）；
3. ASR 在解码时受到 prompt 的词表偏置；
4. 不改模型权重。

**原理**

- Whisper 的 `initial_prompt` 是**文本条件**，会让 decoder 更倾向生成这些词；
- 但它不是硬约束，可能：
  - 让术语出现；
  - 也可能把无关词塞进句子；
  - 改变语言模型先验，导致重复/插入/漏词。

**结果**

- CER 10.57% / MER 24.82% / 术语 88.52%；
- 术语过 85%，但 CER/MER 回归。

**决策**

拒绝。  
答辩要点：**hotwords 是“词表偏置”，不是“临床事实校正”；术语命中提升不能抵消 MER 回归。**

---

### M6. fw + VAD + hotwords（组合）

**结构**

```text
音频 → VAD → faster-whisper + hotwords → transcript
```

**流程**

- 同时启用两个条件；
- 希望 VAD 去静音 + hotwords 提术语。

**原理**

- 两个方法作用在不同环节；
- 但 VAD 改变上下文，hotwords 改变语言先验，误差可能叠加。

**结果**

- CER 9.86% / MER 24.30% / 术语 87.70%；
- 术语高，但 MER 仍回归。

**决策**

拒绝；没有“组合出更好”的证据。

---

### M7. 固定 10s 分段（分段策略）

**结构**

```text
音频 → 强制每 10s 切块 → 逐块 ASR → 拼接 transcript
```

**流程**

1. 按固定 10 秒切音频；
2. 每块独立送 faster-whisper；
3. 拼接结果。

**原理**

- 固定窗口便于批处理和候选重排；
- 但会切断句子、丢失跨段上下文；
- 对病理口述（一句话可能跨 10s）尤其有害。

**结果**

- 固定 10s 的 fw-base：CER 11.65% / MER 23.77% / 术语 80.33%；
- 比 fw-base 的 9.68% 明显回归。

**决策**

拒绝。  
答辩要点：**“可工程化”不等于“对 ASR 更好”；原生分段比固定窗口重要。**

---

### M8. case-level N-best（候选重排）

**结构**

```text
同一病例 → 4 个整条候选：
  fw-base / VAD / hotwords / VAD+hotwords
→ 用 avg_logprob + λ·术语数 打分
→ 选整条最高分
```

**流程**

1. 对每条病例生成 4 个完整 transcript；
2. 分数：

```text
score = avg_logprob + λ × A1_term_count
```

3. λ 在 train 上调，val 完全留出；
4. 按整条分数选一个候选。

**原理**

- 候选重排利用多个解码结果；
- 但 case-level 粒度太粗：一条病例只能选一个整体，不能逐段修正；
- 4 个候选池有限；
- 术语计数奖励“出现”，会掩盖 MER 回归。

**结果**

| split | 方法 | CER | MER | 术语 |
|---|---|---|---:|---:|---:|
| train | base | 9.43% | 17.50% | 87.30% |
| train | selected | 8.65% | 20.36% | 93.65% |
| val | base | 9.87% | 23.61% | 81.36% |
| val | selected | 10.93% | 26.04% | 88.14% |
| val | oracle | 9.04% | 22.22% | 84.75% |

**结果解释**

- val 术语 81.36%→88.14%，但 CER 9.87%→10.93%，MER 23.61%→26.04%；
- 即使 oracle 按 case 选最优，val 术语也只有 84.75%；
- 说明 4 个候选池不够，case-level 粒度不对。

**决策**

拒绝。  
答辩要点：**“术语上去了”不等于“错误率下降”；case-level 重排是粒度错误。**

---

### M9. segment-level N-best（固定 10s）

**结构**

```text
音频 → 固定 10s 分段
→ 每段 4 个候选（base/hotwords × beam5/10）
→ 逐段选择 → 拼接
```

**流程**

1. 先固定 10s；
2. 每段生成 4 个候选；
3. 候选包含 base/hotwords × beam5/beam10；
4. 用 leave-one-out 在 12 条上选 λ；
5. 逐段选分数最高。

**原理**

- 比 case-level 粒度细，理论上能逐段纠错；
- 但固定 10s 已经破坏上下文；
- 候选仍只有 4 个。

**结果**

- base（固定 10s）：11.65% / 23.77% / 80.33%；
- segment selected：11.65% / 23.77% / 80.33%；
- LOO 12/12 都选 λ=0（base）；
- oracle terms-only 术语 87.70%，但 CER 11.76% / MER 25.88%。

**决策**

拒绝。  
答辩要点：**分段方式错了，逐段重排也救不回来；LOO 已经证明没有收益。**

---

### M10. native word_timestamps（最终采用）

**结构**

```text
音频 → faster-whisper 原生分段
     → word_timestamps=True
     → 带词级时间戳的 transcript
```

**流程**

1. 不强制 10s 切块；
2. 使用 faster-whisper 原生长音频分段；
3. `word_timestamps=True`；
4. beam=5；
5. VAD off；
6. 不用 hotwords、不用 N-best。

**原理**

- 原生长分段保留跨句上下文；
- word timestamps 在解码时同时输出每个词的时间；
- 更稳定的词级对齐让 segment 边界更合理；
- 没有引入额外词表先验，也没有牺牲上下文。

**结果**

| 方法 | CER | MER | 术语 |
|---|---:|---:|---:|
| fw-base | 9.68% | 20.60% | 84.43% |
| **native word_timestamps** | **8.85%** | **19.37%** | **86.07%** |

三项均改善，术语过 85%。

**决策**

采用为最终 ASR 配置。

---

### M11. native-segment N-best（收尾验证）

**结构**

```text
native 分段 + word_timestamps
→ 每段生成候选
→ 逐段重排
```

**流程**

- 保留 M10 的原生分段；
- 只增加候选重排；
- 用 LOO 选 λ。

**原理**

- 验证“在正确分段上，N-best 是否还有增益”；
- 候选池仍然有限。

**结果**

- 与 native base 完全相同：8.85% / 19.37% / 86.07%；
- 12/12 LOO 选 λ=0。

**决策**

保留 native base，不加 N-best。  
答辩要点：**不是“没试 N-best”，而是试了 native 分段版 N-best，确认没有额外收益。**

---

### M12. A6/A7：合成文本与 TTS 数据

**结构**

```text
A6：模板/合成病理文本（3007 条，118/118 术语覆盖）
A7：TTS 生成音频
  ├─ 英文 edge TTS
  └─ 粤语 edge / canto-tts
```

**原理**

- 用合成数据扩充训练/验证；
- 英文 TTS 可控、术语覆盖好；
- 粤语 TTS 的音素/声调/口音与真实病理口述不匹配。

**结果**

- A6：3007 条，0 重复/禁用/空文本；
- 英文 TTS：CER 2.12%；
- 粤语 edge：raw 30.97% / 标准化 28.36%；
- canto-tts：raw 38.1% / 标准化 31.6%。

**决策**

英文 TTS 可用于数据生成；粤语 TTS 不用于训练/验收。

---

### M13. A9 LoRA 微调

**结构**

```text
Whisper/CT2 + LoRA adapter
训练数据：
  - MCE 1,000 条
  - domain TTS 800 条
  - domain TTS 2,400 条
→ 在共同验证集上比较 CER/MER/术语
```

**流程**

1. 生成/筛选训练音频；
2. LoRA 微调；
3. 1 epoch / 300 step，缺少充分 early stopping；
4. 在同一验证集上比较；
5. 检查时间戳稳定性。

**原理**

- LoRA 只训练低秩适配器，成本低；
- 但合成 TTS 的声学/句式与真实口述有 domain gap；
- 数据量小、验证集小，容易过拟合；
- 微调可能破坏时间 token。

**结果**

| 实验 | CER | MER | 术语 |
|---|---|---|---:|
| MCE 1,000 | 10.77→10.77 | 22.07→22.26 | 不变 |
| domain 800 | 10.04→9.74 | 20.94→20.09 | 82.52→83.50 |
| domain 2,400 | 10.27→11.07 | 21.65→22.35 | 不变；3 条时间戳失败 |

**决策**

- MCE 1k：无收益；
- domain 800：pilot 有提升，但样本小；
- domain 2.4k：全量回归，不采用；
- 当前不继续 TTS 全量微调，优先真实数据。

---

## 4. 严格同 11 条对比

为了排除“可用条数不同”的影响，初始 HF 与 native 做同 11 条对比：

| 方法 | CER | MER | 术语 |
|---|---:|---:|---:|
| HF large-v3 initial | 10.77% | 22.07% | 82.14% |
| native faster-whisper + word_timestamps | **8.41%** | **18.81%** | **85.71%** |

变化：

- CER −2.36pp；
- MER −3.26pp；
- 术语 +3.57pp。

最终 12 条：

```text
CER 8.85% / MER 19.37% / 术语 86.07%
```

---

## 5. 方法之间的核心区别

| 维度 | VAD | hotwords | N-best | fixed 10s | native word_timestamps | LoRA |
|---|---|---|---|---|---|---|
| 改什么 | 输入切分 | 解码文本先验 | 选择候选 | 输入切分 | 分段+对齐 | 模型权重 |
| 是否改权重 | 否 | 否 | 否 | 否 | 否 | 是 |
| 是否改上下文 | 可能切断 | 不改音频，但改语言先验 | 视候选 | 强切 | 保留原生上下文 | 视训练 |
| 主要风险 | 丢弱语音 | 术语↑、MER↑ | 过拟合小验证集 | 上下文断裂 | 时间戳/分段依赖模型 | domain gap/回归 |
| 最终 | 不用 | 不用 | 不用 | 不用 | **采用** | 不用 |

### 一句话区分

- **VAD**：决定“听哪些部分”；
- **hotwords**：决定“更想写出哪些词”；
- **N-best**：决定“在多个结果里选哪个”；
- **fixed 10s**：决定“怎么切音频”；
- **word_timestamps**：决定“词和时间的对齐”；
- **LoRA**：决定“模型权重怎么变”。

---

## 6. 实际尝试顺序与决策链

### 阶段 0：先有基线

1. HF large-v3 跑出 10.77% / 22.07% / 82.14%；
2. 同时看 turbo（速度）与 small-yue（粤语），都不满足质量要求。

### 阶段 1：换后端，不换任务

3. 改用 faster-whisper / CT2；
4. 得到 9.68% / 20.60% / 84.43%；
5. 确认“后端优化”本身有效。

### 阶段 2：试输入与词表

6. VAD：混合，不采用；
7. hotwords：术语 88.52%，但 CER/MER 回归；
8. VAD+hotwords：仍回归；
9. 结论：**不能靠词表偏置解决临床事实错误**。

### 阶段 3：试候选重排

10. case-level N-best：val 术语升，但 CER/MER 回归；
11. 固定 10s + segment N-best：LOO 全选 base，无收益；
12. 结论：**4 候选池 + 错误分段，重排没有价值**。

### 阶段 4：回到分段与对齐

13. 不再固定 10s，改用 faster-whisper 原生分段；
14. 开 word_timestamps；
15. 得到 8.85% / 19.37% / 86.07%，三项均改善；
16. **采用**。

### 阶段 5：验证“还能不能更好”

17. native-segment N-best：12/12 选 base，无额外收益；
18. 结论：**在正确分段上，N-best 也不是瓶颈**。

### 阶段 6：数据/微调

19. A6 合成文本、A7 TTS：英文可用，粤语失败；
20. A9 MCE 1k：无效；
21. domain 800：pilot 小升；
22. domain 2.4k：全量回归；
23. 结论：**不再扩大 TTS 微调，优先真实数据**。

---

## 7. 为什么最终选 native word_timestamps

不是因为“它名字最复杂”，而是因为：

1. **CER 最低**：8.85%；
2. **MER 最低**：19.37%；
3. **术语过 85%**：86.07%；
4. 不引入 hotwords 的语言先验；
5. 不引入 N-best 的小验证集过拟合；
6. 不强切 10s，保留跨句上下文；
7. word timestamps 让后续字段 evidence/segment 对齐更稳；
8. 配置简单，复现性好。

对比：

```text
hotwords:  术语 88.52% ↑，但 CER 10.57% / MER 24.82% 回归
final:     术语 86.07%，CER 8.85% / MER 19.37%
```

最终选择“整体更稳”的 86.07%，而不是“术语最高”的 88.52%。

---

## 8. 答辩 Q&A

### Q1：你们最先试了什么？

先复现 HF large-v3 基线，再做 turbo/small-yue 的模型对照；确认基线后，才换 faster-whisper 后端。

### Q2：为什么从 HF 换 faster-whisper？

HF pipeline 对长音频分段和推理效率不如 CT2；faster-whisper 原生长分段保留上下文，CER/MER 都更好。

### Q3：VAD 为什么没采用？

CER/MER 小降但术语下降，且会切断长句；没有一致收益，不作为默认。

### Q4：hotwords 不是把术语提到 88.52% 了吗？

术语命中只表示词出现，不代表数字/否定/上下文正确；hotwords 让 CER/MER 回归，且可能插入无关词。我们优先整体错误率。

### Q5：N-best 为什么失败？

- case-level 粒度太粗；
- 4 个候选池不够；
- 评分里的术语计数会奖励“出现”；
- 固定 10s 已经破坏上下文；
- 验证集只有 6 条，容易过拟合。

### Q6：segment-level 不是更细吗？

更细，但建立在错误的分段上；LOO 12/12 选 λ=0，说明没有收益。

### Q7：native word_timestamps 改了什么？

没有改模型权重；只是保留 faster-whisper 原生分段，并启用词级时间戳。它改善了分段/对齐，从而改善 CER/MER。

### Q8：为什么不再做更大模型/更多 N-best？

当前瓶颈不是候选池大小，而是 ASR 的值承载信息（数字、否定、关键短语）和真实数据不足；继续加候选/模型没有验证收益。

### Q9：为什么不做全量微调？

MCE 1k 无收益；domain 800 pilot 小升；domain 2.4k 全量回归并出现时间戳失败。合成 TTS 与真实病理口述有 domain gap。

### Q10：你们最看重的指标是什么？

CER/MER + 字段级错误（数字、极性、淋巴结分数、术式、切缘）。术语命中只作为辅助，不作为验收唯一依据。

---

## 9. 证据索引

- `docs/asr_faster_whisper_ab.md`
- `docs/asr_model_profiles.md`
- `docs/test_results_2026-12-04.md`
- `docs/model_accuracy_acceptance_review_2026-12-13.md`
- `outputs/ColoStruct_Evidence_Package_2026-12-13.zip`
- `outputs/evidence_package/charts/01_asr_methods.png`
- `outputs/evidence_package/data/asr_methods.csv`

---

## 10. 最终一句话

> 我们先建立 HF large-v3 基线，依次试了后端替换、VAD、hotwords、VAD+hotwords、case-level N-best、固定 10s segment N-best，最后回到“原生长分段 + word_timestamps”才得到三项同时改善的 8.85% / 19.37% / 86.07%；随后用 native N-best 验证无额外收益，用 A9 微调验证全量 TTS 会回归，最终停止在 native word_timestamps，而不是继续堆 hotwords 或候选。
