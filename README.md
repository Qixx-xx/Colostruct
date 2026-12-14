# ColoStruct

**Local-first clinical audio → structured colorectal pathology draft.**

ColoStruct 是一个面向结直肠外科/病理场景的本地优先 Web 应用：将诊断、大体、镜下三段口述音频转换为可审阅的 15 项病理报告草稿，并为每个字段保留证据、校验状态和人工审核入口。

> **项目状态：Technical MVP / research prototype。**
> 当前版本适合本地演示、技术评估和受控内网试点，**不适合直接用于临床诊断**，也不应直接暴露到公网。

---

## 目录

- [1. 项目概况](#1-项目概况)
- [2. 当前验收状态](#2-当前验收状态)
- [3. 核心能力](#3-核心能力)
- [4. 系统架构](#4-系统架构)
- [5. 仓库结构](#5-仓库结构)
- [6. 快速开始](#6-快速开始)
- [7. 配置说明](#7-配置说明)
- [8. API](#8-api)
- [9. 评测方法与结果](#9-评测方法与结果)
- [10. 安全、隐私与合规](#10-安全隐私与合规)
- [11. 部署说明](#11-部署说明)
- [12. 测试](#12-测试)
- [13. 已知限制](#13-已知限制)
- [14. Roadmap](#14-roadmap)
- [15. 贡献规范](#15-贡献规范)
- [16. 文档索引](#16-文档索引)
- [17. License 与第三方组件](#17-license-与第三方组件)

---

## 1. 项目概况

### 1.1 解决什么问题

病理报告口述通常包含：

- 诊断：肿瘤部位、术式、大小、分化、浸润深度、淋巴结等；
- 大体：标本类型、肿瘤描述、切缘等；
- 镜下：组织学类型、分级、脉管/神经侵犯、切缘等。

传统流程需要医生在音频、报告模板和病理系统之间反复切换。ColoStruct 将这些信息结构化为 15 个字段，并提供：

1. 可追溯的 evidence quote；
2. 数字/单位/极性校验；
3. 严重冲突的 `flagged` / `has_block`；
4. 医生审阅、修改和导出；
5. 可选的报告级 summary（默认关闭）。

### 1.2 设计原则

- **Local-first**：模型和音频默认在本机处理，不依赖公有云 API。
- **Evidence-first**：字段必须尽量绑定原文证据；没有证据时留空或 flagged，不静默编造。
- **Human-in-the-loop**：AI 只生成草稿；临床值需要医生审阅。
- **Fail-closed**：严重证据/极性冲突阻止导出，而不是自动接受。
- **No silent PHI**: 仓库不提交音频、报告正文、患者信息或真实 `.env`。

### 1.3 适用边界

适合：

- 本地技术演示；
- 受控内网的科研/教学试点；
- ASR、字段抽取、证据校验的离线评测；
- 医生审阅流程原型的可用性研究。

不适合：

- 直接临床诊断；
- 无人审阅自动写回 EHR；
- 公网无认证部署；
- 用项目指标替代医院级临床验证。

---

## 2. 当前验收状态

以下数据来自 2026-12-13 的本地评测，**不是独立盲测**。

| 项目 | 目标 | 当前结果 | 状态 |
|---|---:|---:|---|
| ASR CER（12 条可用） | ≤ 15% | **8.85%** | 通过 |
| ASR 术语命中（A1 词表） | ≥ 85% | **86.07%** | 通过 |
| 15 字段 strict F1（gold transcript） | ≥ 85% | **84.85%** | 未通过 |
| 15 字段 strict F1（真实端到端） | ≥ 85% | **68.97%** | 未通过 |
| numeric accuracy（真实端到端） | 高 | **72.22%** | 不足 |
| 严重极性冲突拦截 | 必须 | `flagged` + `has_block` | 已实现 |
| 交互延迟 | ≤ 15 s | **22–75 s** | 未通过 |
| 独立字段测试集 | 必须有 | **没有更多数据** | 未完成 |
| 真实 EHR 写入 | 真实接入 | preview / dry-run only | 未完成 |

### 关键结论

- **ASR 已达到验收线**，但不是临床事实正确率的替代指标；
- **gold transcript 84.85% 不能当作生产准确率**；
- **真实端到端 68.97%** 说明 ASR 链路带来约 15.9pp 的 strict F1 损失；
- 9 条 reference 已参与字段修复，因此不是 independent test；
- 当前建议按 **Technical MVP 有条件验收**，字段准确率和 EHR 写入列为未关闭项。

评测详情：

- [End-to-end 字段 F1 报告](docs/field_level_f1_e2e_2026-12-13.md)
- [Gold transcript 字段 F1 报告](docs/field_level_f1_promptfix_2026-12-13.md)
- [模型准确率验收复核](docs/model_accuracy_acceptance_review_2026-12-13.md)

---

## 3. 核心能力

### 3.1 ASR

- 支持 `faster-whisper`（默认）和 Hugging Face Whisper 后端；
- 默认模型：`whisper-large-v3`；
- 原生分段 + word timestamps；
- 16 kHz 单声道拼接，段间 0.5 s 静音；
- 可选 hotwords，但**默认关闭**；
- 支持 CPU / CUDA。

当前采用的 ASR 配置：

```ini
COLOSTRUCT_ASR_BACKEND=faster-whisper
ASR_MODEL=/path/to/faster-whisper-large-v3-ct2
ASR_DEVICE=cuda
ASR_COMPUTE_TYPE=float16
ASR_WORD_TIMESTAMPS=1
```

### 3.2 15 字段抽取

字段定义在 `core/pathology_schema.py` 与 `data/field_rules.yaml`，包括：

- 肿瘤部位、术式、大小、穿孔；
- 阑尾/腹膜反折关系、直肠系膜切除平面；
- 组织学类型、分级；
- 浸润深度、脉管/神经侵犯；
- 淋巴结状态、肿瘤沉积；
- 近端/远端切缘、环周切缘。

字段抽取为两阶段：

1. **Pass A**：口误修复、术语归一化、时序覆盖；
2. **Pass B**：15 字段结构化抽取，要求 evidence quote。

### 3.3 证据审计与安全 guard

`core/validate.py` 负责：

- evidence quote 是否能在对应 segment 找到；
- 字段值是否被引用支持；
- 数字/单位一致性；
- 否定/肯定极性冲突；
- 相邻上下文极性冲突；
- 严重冲突 → `flagged`、`has_block=true`、阻止导出。

严重冲突会显示在 Review 页的红色 banner 中，提示医生重点核对具体字段；系统**不会自动改写临床值**。

### 3.4 审阅与导出

前端 `frontend/colostruct_v3` 提供：

- 上传诊断/大体/镜下音频；
- 字段、证据、原文联动；
- 冲突提示与人工修改；
- Markdown/JSON 导出；
- Evaluation 页（ASR/字段/报告对比）。

导出内容带 AI 生成/需人工复核标识。

### 3.5 EHR（preview only）

`core/ehr/` 提供 FHIR R4 preview / dry-run 适配：

- `COLOSTRUCT_EHR_WRITE_ENABLED=0` 默认不写入；
- `COLOSTRUCT_EHR_DRY_RUN=1` 默认只预览；
- 真实写入需要医院 endpoint、认证、字段编码映射和写权限。

**当前没有完成真实 EHR 写回。**

---

## 4. 系统架构

```text
┌─────────────────────────────┐
│ Vue 3 + Vite                │
│ upload / review / export    │
└──────────────┬──────────────┘
               │ POST /api/process (multipart)
               ▼
┌─────────────────────────────┐
│ FastAPI (api.py)            │
│  - request validation       │
│  - temp workspace           │
│  - single pipeline lock     │
└──────────────┬──────────────┘
               ▼
┌─────────────────────────────┐
│ core/pipeline.py            │
│  audio merge → ASR          │
│  → Pass A → Pass B          │
│  → audit / polarity guard   │
└───────┬─────────────┬───────┘
        │             │
        ▼             ▼
┌──────────────┐  ┌────────────────┐
│ faster-      │  │ Ollama          │
│ whisper      │  │ qwen3:8b        │
│ large-v3     │  │ JSON extraction │
└──────────────┘  └────────────────┘
        │
        ▼
┌─────────────────────────────┐
│ 15 fields + evidence        │
│ status / validation_msg     │
│ has_block                   │
└─────────────────────────────┘
```

关键实现位置：

| 层 | 文件 |
|---|---|
| API 网关 | `api.py` |
| 编排 | `core/pipeline.py` |
| ASR | `core/asr.py`、`core/asr_adapter.py` |
| 清理/归一化 | `core/cleanup.py` |
| LLM 客户端 | `core/llm/client.py` |
| Prompt / 抽取 | `core/llm/prompts.py`、`core/llm/extraction.py` |
| 字段 schema | `core/pathology_schema.py` |
| 校验/guard | `core/validate.py` |
| 导出 | `core/export.py` |
| EHR preview | `core/ehr/` |
| 前端 | `frontend/colostruct_v3/` |

---

## 5. 仓库结构

```text
.
├── api.py                       # FastAPI 入口
├── core/
│   ├── asr.py                   # ASR 接口与 faster-whisper 后端
│   ├── asr_hf_whisper.py        # Hugging Face Whisper 后端
│   ├── asr_adapter.py           # ASRResult → clean segments
│   ├── audio_merge.py           # 音频拼接
│   ├── cleanup.py               # 口误/重复/表层归一化
│   ├── pathology_schema.py      # 15 字段与报告 schema
│   ├── pipeline.py              # ASR → LLM → audit 编排
│   ├── validate.py              # 证据/数字/极性审计
│   ├── export.py                # Markdown/JSON 导出
│   ├── llm/                     # Ollama 客户端、prompt、抽取
│   └── ehr/                     # FHIR R4 preview / dry-run
├── frontend/colostruct_v3/      # Vue 3 + Vite
│   ├── src/                     # 页面、组件、store、导出
│   ├── scripts/selfcheck.mjs    # 前端自检
│   └── public/config.js         # 运行时 API 地址配置
├── data/
│   ├── field_rules.yaml         # 字段规则
│   ├── corrections.csv          # 表层形式映射
│   └── HOTWORDS.csv             # 结直肠术语表
├── scripts/
│   ├── eval_fields.py           # 15 字段 F1 评测
│   ├── build_field_eval_template.py
│   └── validate_field_reference.py
├── tests/                       # pytest
├── docs/                        # 评测、ASR、EHR、验收文档
├── legacy_mvp/                  # 已归档 Streamlit 前端
├── requirements.txt             # CPU/通用依赖
├── requirements-gpu.txt         # GPU 依赖
├── .env.example                 # 环境变量模板
└── Dockerfile                   # API-only container（见部署说明）
```

说明：

- `storage/` 为运行时目录，已被 `.gitignore` 忽略；
- `data/golden/` 只保留占位，不提交真实临床数据；
- `legacy_mvp/` 不再维护，仅用于历史对照；
- 真实模型权重、音频、报告和 `.env` 不进入仓库。

---

## 6. 快速开始

### 6.1 前置要求

| 依赖 | 要求 |
|---|---|
| Python | 3.11 |
| Node.js | `^22.18.0` 或 `>=24.12.0`（见 `package.json`） |
| ASR | 推荐 NVIDIA GPU + CUDA；CPU 可运行但慢 |
| LLM | Ollama，默认 `qwen3:8b` |
| 音频 | `ffmpeg` / `imageio-ffmpeg` |
| 操作系统 | Windows / Linux；当前主要验证环境为 Windows |

> 真实部署建议至少 12–16 GB 显存；CPU-only 只适合功能验证，不适合交互式使用。

### 6.2 获取代码

```bash
git clone https://github.com/Qixx-xx/Colostruct.git
cd Colostruct
git checkout release/local-2026-12-04
```

### 6.3 Python 环境

Linux / macOS：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Windows PowerShell：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

说明：

- `requirements.txt` 包含 CPU 版 torch，适合通用安装；
- 如需 GPU，请参考 [ASR 模型配置](docs/asr_model_profiles.md) 与 `requirements-gpu.txt`；
- 如果只使用 `faster-whisper`，不需要 HF Whisper 的 torch 后端。

### 6.4 启动 LLM

```bash
ollama serve
ollama pull qwen3:8b
```

`ollama serve` 通常由桌面安装程序自动管理；确认 `http://127.0.0.1:11434` 可访问。

### 6.5 准备 ASR 模型

推荐使用本地 CT2 模型目录，避免运行时下载：

```bash
export ASR_MODEL=/opt/models/faster-whisper-large-v3-ct2
export ASR_DEVICE=cuda
export ASR_COMPUTE_TYPE=float16
```

Windows PowerShell：

```powershell
$env:ASR_MODEL = "D:\models\faster-whisper-large-v3-ct2"
$env:ASR_DEVICE = "cuda"
$env:ASR_COMPUTE_TYPE = "float16"
```

如果使用 Hugging Face 后端：

```ini
COLOSTRUCT_ASR_BACKEND=hf
WHISPER_MODEL_PATH=/opt/models/whisper-large-v3
WHISPER_DEVICE=cuda
```

首次使用 HF 后端时，`WHISPER_MODEL_ID` 可触发下载；离线机器请设置本地路径和 `WHISPER_LOCAL_FILES_ONLY=1`。

### 6.6 配置

```bash
cp .env.example .env
```

至少检查并替换：

- `ASR_MODEL` / `WHISPER_MODEL_PATH` 中的示例路径；
- `ASR_DEVICE`（`cpu` / `cuda`）；
- `COLOSTRUCT_OLLAMA_URL`；
- `COLOSTRUCT_LLM_MODEL`；
- `STORAGE_DIR`；
- `API_HOST` / `API_PORT`。

> `.env` 已被 `.gitignore` 忽略。不要提交真实 endpoint、token、模型路径或患者信息。

### 6.7 启动后端

```bash
python api.py
```

默认地址：

```text
http://127.0.0.1:8000
```

健康检查：

```bash
curl http://127.0.0.1:8000/api/health
```

### 6.8 启动前端

```bash
cd frontend/colostruct_v3
npm install
npm run dev
```

打开：

```text
http://127.0.0.1:5173
```

开发模式下，Vite 将 `/api` 和 `/storage` 代理到 `127.0.0.1:8000`。生产构建：

```bash
npm run build
```

静态产物在 `frontend/colostruct_v3/dist/`，可由 Nginx 等静态服务器托管；通过 `dist/config.js` 配置 API 地址，无需重新构建。

### 6.9 一次最小验证

```bash
curl http://127.0.0.1:8000/api/health
python -m pytest -q
cd frontend/colostruct_v3 && npm run selfcheck
```

---

## 7. 配置说明

完整模板见 [`.env.example`](.env.example)。

### 7.1 ASR

| 变量 | 默认/示例 | 说明 |
|---|---|---|
| `COLOSTRUCT_ASR_BACKEND` | `faster-whisper` | `hf` 使用 Hugging Face 后端 |
| `ASR_MODEL` | 本地 CT2 目录 | faster-whisper 模型路径 |
| `ASR_DEVICE` | `cpu` / `cuda` | 计算设备 |
| `ASR_COMPUTE_TYPE` | `int8` / `float16` | CPU/GPU 对应精度 |
| `ASR_WORD_TIMESTAMPS` | `1` | 生成词级时间戳 |
| `ASR_VAD_FILTER` | `0` | 默认关闭；未证明稳定收益 |
| `WHISPER_MODEL_PATH` | 本地 HF 目录 | HF 后端模型路径 |
| `WHISPER_LOCAL_FILES_ONLY` | `0` | 离线环境设为 `1` |

### 7.2 LLM

| 变量 | 默认/示例 | 说明 |
|---|---|---|
| `COLOSTRUCT_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama 地址 |
| `COLOSTRUCT_LLM_MODEL` | `qwen3:8b` | 抽取模型 |
| `COLOSTRUCT_LLM_TIMEOUT` | `180` | 单次请求超时（秒） |
| `COLOSTRUCT_LLM_TEMPERATURE` | `0` | 默认确定性输出 |
| `COLOSTRUCT_OLLAMA_THINK` | `false` | 关闭 thinking 输出 |

### 7.3 API / 存储

| 变量 | 默认 | 说明 |
|---|---|---|
| `API_HOST` | `127.0.0.1` | **默认仅本机** |
| `API_PORT` | `8000` | API 端口 |
| `STORAGE_DIR` | `./storage` | 拼接音频/运行时文件 |
| `FFMPEG_BINARY` | 未设置 | 可选 ffmpeg 路径 |

### 7.4 EHR

| 变量 | 默认 | 说明 |
|---|---|---|
| `COLOSTRUCT_EHR_BASE_URL` | 空 | 医院 FHIR endpoint |
| `COLOSTRUCT_EHR_AUTH_MODE` | `none` | 认证方式 |
| `COLOSTRUCT_EHR_WRITE_ENABLED` | `0` | 默认不写入 |
| `COLOSTRUCT_EHR_DRY_RUN` | `1` | 默认 dry-run |
| `COLOSTRUCT_EHR_TIMEOUT` | `15` | 请求超时（秒） |

> 真实 EHR 接入需要医院提供 endpoint、认证方式、患者/order 映射、LOINC/SNOMED 编码和写权限。当前仓库只完成 preview/dry-run。

---

## 8. API

当前 API 无认证，默认仅监听 `127.0.0.1`。**不要直接将 `API_HOST=0.0.0.0` 暴露到不可信网络。**

| Method | Path | 说明 |
|---|---|---|
| `GET` | `/api/health` | 健康检查、ASR 配置摘要 |
| `POST` | `/api/process` | 上传音频并执行 ASR/LLM/audit |
| `GET` | `/storage/audio/{case_dir}/{filename}` | 回放拼接音频 |
| `GET` | `/api/ehr/health` | EHR 配置检查 |
| `GET` | `/api/ehr/orders` | preview 用 order 查询 |
| `POST` | `/api/ehr/preview` | 生成 FHIR preview |
| `POST` | `/api/ehr/export` | 受开关控制的导出（默认 dry-run） |

### `/api/process`

`multipart/form-data` 字段：

| 字段 | 必填 | 说明 |
|---|---|---|
| `diag_audio` | 至少一个 | 诊断音频 |
| `macro_audio` | 否 | 大体音频 |
| `micro_audio` | 否 | 镜下音频 |
| `generate_summary` | 否 | `true` 时增加 summary module |

响应顶层：

```json
{
  "status": "success",
  "diagnosis": { "status": "success", "data": { "...": "..." } },
  "macro": { "status": "success", "data": { "...": "..." } },
  "micro": { "status": "success", "data": { "...": "..." } },
  "summary_report": { "status": "not_requested" }
}
```

字段状态：

- `status`: `success` / `failed` / `not_uploaded` / `not_requested`
- `has_block`: 是否阻止导出
- `fields[*].status`: `explicit` / `inferred` / `flagged` / `absent`
- `fields[*].validation_msg`: 需要人工关注的原因

---

## 9. 评测方法与结果

### 9.1 数据

- 13 条真实诊断音频；
- 12 条形成可用 ASR 金标；
- 9 条有 OCR-derived 15 字段 reference，共 **135 fields**；
- 3 条无标准报告，只做 ASR 人工核对；
- `41451 / b2541451` 人工判定转写质量过差，整条 excluded；
- **9 条 reference 已用于字段修复，不是独立盲测。**

### 9.2 ASR

| 方法 | CER | MER | 术语 |
|---|---:|---:|---:|
| HF large-v3 初始（11 条） | 10.77% | 22.07% | 82.14% |
| native faster-whisper（同 11 条） | 8.41% | 18.81% | 85.71% |
| native faster-whisper（12 条） | **8.85%** | **19.37%** | **86.07%** |

### 9.3 字段 F1

| 口径 | strict macro F1 | containment macro F1 |
|---|---:|---:|
| Gold transcript | 84.85% | 89.98% |
| Real end-to-end | **68.97%** | 77.63% |

关键差异：

- gold transcript 84.85% 是人工转写后的 LLM 结果，**不是生产链路**；
- 真实端到端 68.97%，ASR 链路带来约 **15.9pp** 损失；
- numeric accuracy 从 100% 降到 **72.22%**；
- missing 从 10 增加到 **23**，wrong 从 5 增加到 **11**；
- `containment` 只作为辅助，不替代 `strict`。

### 9.4 复现

评测脚本：

```bash
python scripts/build_field_eval_template.py --help
python scripts/validate_field_reference.py --help
python scripts/eval_fields.py --help
```

示例：

```bash
python scripts/eval_fields.py \
  --reference /path/to/field_reference.csv \
  --predictions /path/to/predictions/ \
  --out-dir outputs/field_eval_strict \
  --match-mode strict
```

> Reference CSV、音频、报告正文不在仓库中，需在符合数据治理要求的环境单独提供。字段标注规范见 [field_annotation_guide.md](docs/field_annotation_guide.md)。

---

## 10. 安全、隐私与合规

### 10.1 当前安全边界

- API **没有认证/授权**；
- `CORS allow_origins=["*"]`；
- 没有 TLS；
- 没有上传频率/大小限制；
- 没有持久化数据库和审计日志；
- 默认只监听 `127.0.0.1`。

因此：

> **不要将当前版本直接部署到公网或不可信校园网段。**

### 10.2 数据

- 仓库不提交音频、患者文本、报告正文或真实 `.env`；
- `storage/`、`data/golden/*`、模型权重均在 `.gitignore` 中；
- 评测 reference 不随仓库分发；
- 演示/试点应使用合成或去标识数据。

### 10.3 临床安全

- 输出是 AI 草稿，不是诊断结论；
- 严重冲突会 `flagged` 并阻止导出，但仍需医生核对；
- `not applicable` 等需要临床推断的字段不会被自动推断；
- 医生修改/拒绝记录是后续数据闭环的基础。

### 10.4 部署前最低安全要求

- Nginx/反向代理 + HTTPS；
- SSO / OAuth / LDAP / 至少 Basic Auth；
- CORS 白名单；
- 上传大小/时长/频率限制；
- 网络 ACL / 防火墙；
- 日志脱敏；
- PostgreSQL 持久化；
- 任务队列与超时；
- 备份与恢复。

---

## 11. 部署说明

### 11.1 当前支持的部署方式

**单机本地部署**：`python api.py` + `npm run dev` / `npm run build`。

这是当前验证最充分的路径。

### 11.2 服务器部署可行性

技术上可部署到 Linux GPU 服务器，但当前仓库不是 production-ready：

- 需要 NVIDIA GPU、CUDA、ffmpeg、Python 3.11；
- 需要 Ollama 和本地模型；
- 需要 TLS、认证、CORS 白名单、队列、数据库；
- 需要单 GPU worker / 任务串行控制；
- 需要真实 EHR 的 endpoint 和认证。

建议最低配置：

| 项 | 建议 |
|---|---|
| GPU | NVIDIA，12 GB 显存起，16 GB 更稳 |
| 内存 | 32 GB |
| 磁盘 | 100 GB+ |
| 系统 | Ubuntu 22.04/24.04 LTS |
| 驱动 | CUDA 12.x + NVIDIA Container Toolkit |

### 11.3 Container

根目录 `Dockerfile` 提供 **API-only** 镜像入口：

- 不包含模型权重；
- 不包含 Ollama；
- 运行时通过 volume 挂载模型；
- 前端需单独构建并由 Nginx 托管。

```bash
docker build -t colostruct-api .
docker run --gpus all \
  -p 8000:8000 \
  -v /opt/models:/models:ro \
  --env-file .env \
  colostruct-api
```

> 容器构建不是当前验收环境的主要路径；生产部署前需在目标服务器重新验证 CUDA、模型路径、健康检查和延迟。

### 11.4 不建议

- 直接 `API_HOST=0.0.0.0` 暴露；
- 多 uvicorn worker 同时抢 GPU；
- 把模型/音频打进镜像；
- 用 SQLite 承担多用户并发；
- 未完成认证/EHR 映射就写回临床系统。

---

## 12. 测试

### 后端

```bash
python -m pytest -q
```

当前结果：

```text
291 passed, 3 skipped
```

跳过项通常是需要真实模型/音频的可选测试。

### 前端

```bash
cd frontend/colostruct_v3
npm run selfcheck
npm run build
```

当前结果：

```text
38/38 selfcheck checks passed
vite build passed
```

### 测试边界

- 单元/集成测试不等同于临床验证；
- `pytest` 通过不代表字段准确率达标；
- 端到端指标需在固定 reference 和真实音频上单独评测。

---

## 13. 已知限制

1. **字段准确率未达标**
   - E2E strict 68.97%，目标 85%；
   - gold transcript 84.85%，仍差 0.15pp；
   - 没有独立 test set。

2. **ASR 值承载信息损失**
   - 淋巴结分数、perineural、operative、pericolic 等关键短语/数字仍会丢失或读错。

3. **relation / plane 语义**
   - 报告写 `not applicable`，但口述没有明确说；
   - 模型按“不推断”原则留空，导致 strict F1 为 0/低值。

4. **延迟**
   - 当前 22–75 s，目标 ≤15 s；
   - 受 ASR、模型加载、长音频影响。

5. **安全边界**
   - 无认证、无 TLS、CORS 全开；
   - 只能本机/受控环境运行。

6. **EHR**
   - 只有 FHIR preview/dry-run；
   - 没有真实写回。

7. **数据**
   - reference 与音频不随仓库分发；
   - 无法从公开仓库直接复现完整 9 条评测。

---

## 14. Roadmap

### P0：真实端到端质量

- ASR 数字/否定/关键短语定向修复；
- perineural、lymph node、operative 的字段级 fallback；
- relation/plane 的 `not applicable` 产品语义决策。

### P0：独立验证

- 对 3 条 no-report 病例补 15 字段 reference；
- 新增 9–12 条独立 blind test；
- 冻结 test 后再做 error analysis。

### P1：可部署性

- 认证、TLS、CORS 白名单；
- PostgreSQL、任务队列、审计日志；
- 单 GPU worker + 队列 + 监控；
- Docker/Compose 在目标服务器验证。

### P1：EHR

- 医院 endpoint / 认证；
- 患者/order/accession 映射；
- LOINC/SNOMED 映射；
- 只写 draft，人工确认后再 final。

### P2：数据闭环

- 保存医生 pre/post edit；
- 错误类型统计；
- 真实数据 few-shot / 微调评估；
- 扩到 50 条完整 reference。

---

## 15. 贡献规范

### 分支

- 从 `release/local-2026-12-04` 或最新 `main` 创建 feature branch；
- 命名：`feat/<scope>`、`fix/<scope>`、`docs/<scope>`；
- 不直接向 release 分支 push 未验证改动。

### 提交前

```bash
python -m pytest -q
cd frontend/colostruct_v3 && npm run selfcheck && npm run build
```

- 不提交 `.env`、音频、报告正文、模型权重、患者信息；
- 不提交真实 endpoint/token；
- 更新相关 docs；
- 变更评测口径时同步更新报告。

### PR 描述

请包含：

1. 变更目的；
2. 影响范围；
3. 测试命令与结果；
4. 是否影响指标/数据；
5. 风险与回滚方式。

### 安全

发现安全问题请不要公开 issue 粘贴患者数据或凭据；先联系维护者并脱敏。

---

## 16. 文档索引

| 文档 | 内容 |
|---|---|
| [ASR 模型配置](docs/asr_model_profiles.md) | ASR 后端、模型与 GPU/CPU 配置 |
| [ASR 调参路线](docs/asr_tuning_methods.md) | 答辩版：各方法结构、尝试顺序、区别与决策 |
| [Validate 安全规则](docs/validation_safety_rules.md) | 证据/极性/覆盖限制，字段医学关系与防错设计 |
| [ASR A/B](docs/asr_faster_whisper_ab.md) | faster-whisper 对照结果 |
| [字段 F1（E2E）](docs/field_level_f1_e2e_2026-12-13.md) | 真实端到端 9 条评测 |
| [字段 F1（gold）](docs/field_level_f1_promptfix_2026-12-13.md) | gold transcript 评测 |
| [字段标注规范](docs/field_annotation_guide.md) | reference CSV 标注方法 |
| [极性 guard](docs/polarity_guard_2026-12-13.md) | 冲突检测与拦截行为 |
| [EHR 接口](docs/ehr_interface.md) | FHIR preview/dry-run 设计 |
| [EHR 检查清单](docs/b_ehr_interface_checklist.md) | 真实接入前置条件 |
| [模型验收复核](docs/model_accuracy_acceptance_review_2026-12-13.md) | 指标口径与验收结论 |
| [前端入门](frontend/colostruct_v3/introduction/FRONTEND_PRIMER.md) | 前端运行与结构 |
| [API 契约](frontend/colostruct_v3/introduction/API_CONTRACT.md) | 前后端接口约定 |
| [AGENTS.md](AGENTS.md) | 项目协作约束 |

---

## 17. License 与第三方组件

### License

本仓库当前**没有声明开源许可证**。代码和文档仅用于本项目内部/学术评审；未经维护者书面许可，不应对外再分发或用于商业用途。

### 第三方组件

本项目依赖并使用以下第三方组件，其许可证由各自项目规定：

- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- [CTranslate2](https://github.com/OpenNMT/CTranslate2)
- [OpenAI Whisper](https://github.com/openai/whisper)
- [Ollama](https://ollama.com/)
- [Qwen](https://github.com/QwenLM/Qwen)
- [FastAPI](https://fastapi.tiangolo.com/)
- [Vue.js](https://vuejs.org/)
- [Vite](https://vite.dev/)

部署/分发前请分别核对模型权重、训练数据和第三方库的许可证与医院合规要求。

---

## Acknowledgements

感谢参与 ASR 评测、字段标注、临床审阅和前端联调的同学与老师。项目的负结果（hotwords、N-best、TTS 微调等）同样记录在 `docs/` 中，用于避免重复走弯路。

---

**维护状态：** research prototype / technical MVP
**最后更新：** 2026-12-13
