# ASR 候选模型池（A4 对照）

> 2026-11-24。目标：在 13 条正式金标上尽可能覆盖“通用强模型 / 轻量模型 / 粤语专用 / 领域专用 / 不同推理格式”，用同一 A3 指标比较。
> 说明：当前正式金标以英文病理口述为主，粤语专用模型仍保留，用于判断“通用英文模型是否已足够”。

## 一、本轮已接入/已下载（HF Whisper 格式，可直接 `--extra-whisper`）

| 模型 | 参数量 | 权重 | 语言 | 许可 | 状态 | 选择理由 |
|---|---:|---:|---|---|---|---|
| `whisper-small-yue`（JackyHoCL small 粤英） | 244M | ~1.0 GB | 粤/英 | MIT | 本地已有 | 当前基线 |
| `whisper-large-v3` | 1.55B | 3.09 GB | 多语 | MIT | 本地已有 | 当前最强通用基线 |
| `whisper-large-v3-turbo` | 809M | 1.51 GB | 多语 | MIT | 已下载，13 条跑通 11 条 | 接近 large-v3 质量、速度快 |
| `whisper-medium` | 769M | 2.85 GB | 多语 | Apache-2.0 | 已下载，9/13 成功 | 中等容量通用基线；部分文件时间戳越界 |
| `distil-whisper/distil-large-v3` | 756M | 1.51 GB | 英文 | MIT | 已下载，13 条跑通 | 英文蒸馏，速度快；病理英文口述表现中等 |
| `whisper-small.en` | 244M | 0.97 GB | 英文 | Apache-2.0 | 已下载，**当前后端不支持** | English-only 模型不能传 `language/task`；需后端适配 |
| `whisper-small-cantonese`（alvanlii） | 244M | 0.97 GB | 粤语 | Apache-2.0 | 已下载，**时间戳解析失败** | 可加载但末尾无闭合时间戳；需容错解析 |
| `whisper-base.en` | 74M | 0.15 GB | 英文 | Apache-2.0 | 已删除 | English-only，当前后端不支持；价值低 |

### 首轮结果

A3 现在优先用每个模型的 `model_segments` 只计一次，并可用 `--common-cases` 固定同一批 case。

**7 条共同 case（large-v3 / turbo / distil / domain-turbo / small-yue 都成功）：**

| 模型 | CER | MER | 术语命中 |
|---|---:|---:|---:|
| `whisper-large-v3` | **0.1030** | **0.2162** | **0.8082** |
| `extra-whisper-large-v3-turbo-cantonese-yue-english` | 0.1585 | 0.3964 | 0.5068 |
| `extra-whisper-large-v3-turbo` | 0.1717 | 0.3694 | 0.5753 |
| `extra-whisper-distil-large-v3` | 0.1835 | 0.4474 | 0.4384 |
| `whisper-small-yue` | 0.2845 | 0.5766 | 0.3425 |

**全量（各模型成功条数不同，仅作描述，不作公平排名）：**

| 模型 | 成功音频 | CER | MER | 术语命中 |
|---|---:|---:|---:|---:|
| `whisper-large-v3` | 11 | **0.1077** | **0.2207** | **0.8214** |
| `extra-whisper-large-v3-turbo` | 10 | 0.1649 | 0.3439 | 0.6038 |
| `extra-whisper-large-v3-turbo-cantonese-yue-english` | 9 | 0.1663 | 0.4042 | 0.5000 |
| `extra-whisper-distil-large-v3` | 12 | 0.2027 | 0.4577 | 0.4836 |
| `extra-whisper-medium` | 8 | 0.2497 | 0.4507 | 0.5783 |
| `whisper-small-yue` | 12 | 0.2801 | 0.5775 | 0.3934 |

> 结论：**large-v3 三项均第一**（术语命中 0.8214 vs 第二名 0.6038），主基座建议已形成；turbo 是速度/质量折中，domain-turbo 留作粤语候选，medium/distil 不推荐作主基座。术语命中用 A1 `HOTWORDS.csv` 的 118 条 PATH 子集计算。

## 二、高价值补充（建议下一批）

| 模型 | 参数量 | 权重 | 语言 | 许可 | 接入方式 | 说明 |
|---|---:|---:|---|---|---|---|
| `JackyHoCL/whisper-large-v3-turbo-cantonese-yue-english` | 809M | ~3.0 GB | 粤/英 | MIT | `--extra-whisper` | 与当前 small-yue 同作者，最对口的领域微调；已下载，10/13 成功 |
| `khleeloo/whisper-large-v3-cantonese` | 1.55B | ~3.1 GB | 粤语 | Apache-2.0 | `--extra-whisper` | large-v3 粤语微调；权重较大 |
| `Scrya/whisper-large-v2-cantonese` | 1.55B | ~3.1 GB | 粤语 | Apache-2.0 | `--extra-whisper` | 旧代 large-v2 粤语微调，作历史对照 |
| `FunAudioLLM/SenseVoiceSmall` | ~234M | ~0.9 GB | 多语/粤 | 需确认（other） | build_gold 内置 SenseVoice 分支 | 非 Whisper、无时间戳；A3 已支持全文级，需 `pip install funasr modelscope` |
| `Shelton1013/Whisper_MCE` | small/medium? | 外部 | 粤/英 | 研究用途 | Google Drive + `--extra-whisper` | 报告 T2 指定领域模型；HF 无官方发布 |
| `Systran/faster-whisper-large-v3` | 1.55B | ~3.1 GB | 多语 | MIT | 需 CT2/faster-whisper 后端 | 与 large-v3 同权重，主要比较延迟/显存，不是新质量点 |

## 三、实验性/暂不纳入主表

| 模型 | 原因 |
|---|---|
| `Qwen/Qwen3-ASR-0.6B` / `1.7B` | 新架构，不是 Whisper `AutoModelForSpeechSeq2Seq`；需单独适配，不能直接进 `HFWhisperBackend` |
| `Qwen3-ASR-*-Cantonese-HK`（koelony 等） | GGUF/自定义格式，需 llama.cpp 或专门 runner；先作为后续探索 |
| `nvidia/parakeet-tdt-0.6b-v3` | 英语/欧洲语为主，非粤语；架构不同 |
| `ibm-granite/granite-speech-3.3-8b` | 8B，显存/速度成本高，英文为主 |
| ONNX/MLX/GGUF/4bit 变体 | 是格式转换，不是独立质量模型；适合部署延迟对照 |

## 四、建议的主对照集（本轮优先）

1. `whisper-small-yue`（当前基线）
2. `whisper-large-v3`（强通用基线）
3. `whisper-large-v3-turbo`（速度/质量折中）
4. `distil-large-v3`（英文蒸馏）
5. `whisper-medium`（中等容量，需接受部分文件失败）
6. `JackyHoCL/whisper-large-v3-turbo-cantonese-yue-english`（领域 turbo，已下载，10/13 成功）

`small.en` / `base.en` 先不做：当前 HF 后端会把 `language/task` 传给 English-only 模型而报错；`small-cantonese` 需要时间戳容错解析。两者留作“后端适配后”的补充，不阻塞主对照。

## 五、运行方式

```powershell
# 1) 通用 Whisper 模型：本地目录传给 --extra-whisper
python scripts/build_gold.py `
  --audio-dir "...\Sample2\Diagnosis" `
  --out-dir outputs/gold_models `
  --large-v3-id "D:\Colostruct-Models\whisper-large-v3" `
  --extra-whisper "D:\Colostruct-Models\whisper-large-v3-turbo" `
  --extra-whisper "D:\Colostruct-Models\whisper-medium" `
  --extra-whisper "D:\Colostruct-Models\whisper-distil-large-v3" `
  --extra-whisper "D:\Colostruct-Models\whisper-small.en" `
  --extra-whisper "D:\Colostruct-Models\whisper-small-cantonese" `
  --extra-whisper "D:\Colostruct-Models\whisper-base.en" `
  --language en

# 2) A3 用正式金标比较任意预测 run
python scripts/eval_asr.py `
  --gold-dir tests/data/gold_asr `
  --predictions outputs/gold_models/transcripts.json `
  --out-dir outputs/asr_eval_models
```

A3 会按 `model_segments` 取每个模型完整的段、按可用金标区间过滤，避免窗口重复计分。

## 六、选择原则

- **主指标**：CER / MER（A3，正式金标 65 个 usable 段；1 条 case 已 excluded）。
- **辅助**：术语命中率（A1 词表就绪后）、延迟、显存、模型大小、许可。
- **决策**：先用 8 模型筛出前 3，再补领域 turbo/MCE/SenseVoice 做最终选型；不要用单一 `whisper-small-yue` 直接下结论。
