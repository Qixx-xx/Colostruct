# ASR 模型档位：quality / speed

> 2026-12-03。配置只涉及 `.env`，不改 A 组 `core/asr.py`、`core/asr_hf_whisper.py` 的接口签名。

## 当前默认：quality（large-v3）

| 项 | 值 |
|---|---|
| `COLOSTRUCT_ASR_BACKEND` | `hf` |
| `WHISPER_MODEL_ID` | `openai/whisper-large-v3` |
| `WHISPER_MODEL_PATH` | `D:\Colostruct-Models\whisper-large-v3` |
| `WHISPER_REVISION` | `main`（本地目录时忽略） |
| `WHISPER_DEVICE` | `cuda` |
| `WHISPER_LANGUAGE` | `en`（粤语测试时改 `zh`） |
| `WHISPER_LOCAL_FILES_ONLY` | `1`（本地权重已就绪） |

正式金标：CER 0.1077 / MER 0.2207 / 术语命中 0.8214（11 条可用）。

## 速度档：turbo

| 项 | 值 |
|---|---|
| `WHISPER_MODEL_ID` | `openai/whisper-large-v3-turbo` |
| `WHISPER_MODEL_PATH` | `D:\Colostruct-Models\whisper-large-v3-turbo` |
| 其他 | 与 quality 相同 |

正式金标：CER 0.1649 / MER 0.3439 / 术语命中 0.6038（10 条可用）。**精度低于 large-v3，仅在延迟硬约束时使用。**

## 如何切换

编辑 `repo-cuda/.env`（或 `repository/Colostruct/.env`）中这两行：

```dotenv
# quality
WHISPER_MODEL_ID=openai/whisper-large-v3
WHISPER_MODEL_PATH=D:\Colostruct-Models\whisper-large-v3

# speed
# WHISPER_MODEL_ID=openai/whisper-large-v3-turbo
# WHISPER_MODEL_PATH=D:\Colostruct-Models\whisper-large-v3-turbo
```

切换后**重启 API 进程**；`_build_real_asr_engine()` 在进程内缓存，不重启不会生效。

## 验证

```powershell
$env:PYTHONUTF8 = "1"
& "D:\download\Anaconda\envs\colostruct-cuda\python.exe" -c @"
import os, sys
from pathlib import Path
from dotenv import dotenv_values
root = Path(r'repo-cuda')
values = dotenv_values(root / '.env')
for key in ('COLOSTRUCT_ASR_BACKEND','WHISPER_MODEL_ID','WHISPER_MODEL_PATH','WHISPER_DEVICE','WHISPER_REVISION'):
    os.environ[key] = str(values.get(key) or '')
sys.path.insert(0, str(root))
from core.pipeline import _build_real_asr_engine
engine = _build_real_asr_engine()
backend = engine.backend
print(type(backend).__name__, backend.model_path, backend._effective_device)
"@
```

预期输出包含 `HFWhisperBackend D:\Colostruct-Models\whisper-large-v3 cuda`。

## 不做的事

- 不修改 `ASRConfig` / `HFWhisperBackend` 的构造参数或返回结构。
- 不把 `.env`、模型权重、真实音频提交到 git。
- 不删除 turbo 权重；它是保留的速度档。
