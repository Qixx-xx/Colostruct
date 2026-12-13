# faster-whisper VAD / hotwords A/B

> 2026-12-04。离线实验，不改生产默认。

## 结论（12 条可用金标确认）

- **faster-whisper large-v3 base**：
  - CER **0.0968**（HF 0.1077）
  - MER **0.2060**（HF 0.2207）
  - 术语命中 **0.8443**（HF 0.8214）
- **VAD**：CER 0.0963、MER **0.2007**、术语 0.8361。
- **全量 32 个 hotwords**：术语 **0.8852**，但 CER 0.1057、MER 0.2482。
- **VAD + hotwords**：术语 0.8770，CER 0.0986、MER 0.2430。
- fw-base 离术语 85% 只差 **0.57pp**；hotwords 能过 85% 但伤 MER。
- 跑完 13 条 ×4 组的实测计算时间：**83 秒**。

## 3. N-best 术语重排（6/6 train/val）

候选：fw-base、VAD、hotwords、VAD+hotwords；case-level 分数：
`avg_logprob + lambda * A1 term count`，lambda 仅在 train 调，val 完全留出。

| split | 模型 | CER | MER | 术语 |
|---|---|---:|---:|---:|
| train | base | 0.0943 | 0.1750 | 0.8730 |
| train | selected | 0.0865 | 0.2036 | 0.9365 |
| val | base | 0.0987 | 0.2361 | 0.8136 |
| val | selected | 0.1093 | 0.2604 | **0.8814** |
| val | oracle | **0.0904** | **0.2222** | 0.8475 |

结论：

- λ=0.2 时 val 术语从 81.4%→88.1%，但 CER 0.0987→0.1093、MER 0.2361→0.2604，**回归不可接受**；
- 即使 oracle 按 case 选最优候选，val 术语也只有 84.75%，说明 **4 个候选池不够**；
- 6 条验证集太小，不能据此选生产策略；
- 下一步应是 true N-best / **segment-level** 重排，并扩大训练/验证集；case-level 已证伪。

报告：[outputs/a9_fw_nbest/rescore/report.md](outputs/a9_fw_nbest/rescore/report.md)

## 4. Segment-level N-best（修正后）

固定 10s 分段，每段 4 个候选（base/hotwords × beam5/10），逐段选择；λ 用 leave-one-out。

| 模型 | CER | MER | 术语 |
|---|---:|---:|---:|
| base fw-beam5（固定 10s） | 0.1165 | 0.2377 | 0.8033 |
| segment selected（LOO 全选 λ=0） | 0.1165 | 0.2377 | 0.8033 |
| oracle terms-only | 0.1176 | 0.2588 | **0.8770** |

结论：

- LOO 12/12 都选择 **λ=0（base）**，segment 重排没有收益；
- 强制 10s 分段本身让 fw-base 从 CER 9.68% 退到 11.65%，说明 **faster-whisper 原生长分段上下文更重要**；
- oracle terms-only 术语 87.7%，但 CER/MER 更差，仍不可交付；
- 下一步必须基于 **faster-whisper 原生分段 + word timestamps 对齐** 做候选重排，不能强行 10s。

报告：[outputs/a9_segment_nbest/report.md](outputs/a9_segment_nbest/report.md)

## 5. Native word_timestamps（最终有效项）

faster-whisper 原生分段 + `word_timestamps=True`，base-beam5，不做 N-best 重排：

| 模型 | CER | MER | 术语 |
|---|---:|---:|---:|
| 原 fw-base（无 word timestamps） | 0.0968 | 0.2060 | 0.8443 |
| **native word_timestamps base** | **0.0885** | **0.1937** | **0.8607** |

结论：

- **术语 86.07% ≥85%，CER 8.85%，MER 19.37%**；三项均优于原 fw-base；
- 外部 A3 复核一致（12 条可用金标，`native-base`）；
- N-best segment 重排 LOO 12/12 仍选 λ=0，**未带来额外收益**；
- 因此 A 线应优先采用 **native word_timestamps base**，而不是 hotwords/N-best。

报告：[outputs/a9_native_nbest/a3/report.md](outputs/a9_native_nbest/a3/report.md)

## 当前判断

- A 线仍有空间，且 **faster-whisper base 本身**就是明确的 A 线收益；
- 85% 术语目标可以触及，但 generic hotwords 会伤 MER，targeted hotwords 有过拟合风险；
- 下一步应在 **训练/验证划分** 上做 N-best 术语重排，而不是继续在 12 条金标上反向挑 hotwords。

## 复现

```powershell
# CT2 large-v3 已本地转换
python scripts/eval_faster_whisper.py --out outputs/a9_fw_eval/transcripts.json
python scripts/eval_faster_whisper.py --hotwords-text "..." --out outputs/a9_fw_eval_target/transcripts.json

python scripts/eval_asr.py `
  --gold-dir tests/data/gold_asr `
  --predictions outputs/a9_fw_eval/transcripts.json `
  --out-dir outputs/a9_fw_eval/report `
  --common-cases `
  --models whisper-large-v3,fw-large-v3,fw-large-v3-vad,fw-large-v3-hotwords,fw-large-v3-vad-hotwords `
  --lexicon repository/Colostruct/data/HOTWORDS.csv `
  --lexicon-category 结直肠病理
```

## 产物

- `outputs/a9_fw_eval/report/report.md`
- `outputs/a9_fw_eval_target/report/report.md`
- `D:\Colostruct-Models\faster-whisper-large-v3-ct2`
