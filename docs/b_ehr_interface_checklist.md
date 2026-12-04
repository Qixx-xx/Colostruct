# B 端接口改造 & EHR 接入清单

> 2026-12-04。范围：`repo-cuda/api.py`、`core/pipeline.py`、现有前端契约。
> **本轮已实现 vendor-neutral FHIR R4 preview / dry-run export**（`core/ehr/`、`/api/ehr/*`），
> 真实医院联调仍待 endpoint/认证/编码映射。详见 `docs/ehr_interface.md`。

---

## 1. B 端现状

已有：

- `POST /api/process`：上传最多 3 段音频，返回 `{diagnosis, macro, micro}`；
- `GET /storage/audio/{case_dir}/{filename}`：回放拼接音频；
- `GET /api/health`：存活检查；
- `pipeline.process_case_real()`：ASR → cleanup → Pass A/B → `audit_extraction`；
- `core/export.py`：Markdown/JSON 导出能力（但 API 未暴露）；
- `core/pathology_schema.py`：15 字段 / evidence / FullClinicalReport 结构。

没有：

- case_id / 患者/标本元数据；
- SQLite/数据库持久化；
- review 保存、审核记录；
- 服务端 Markdown/JSON/PDF 导出；
- 评测结果接口；
- 生产 EHR 写回（FHIR preview/dry-run 已有，真实写入待厂商确认）；
- 鉴权、限流、上传大小限制、保留策略；
- 批量/异步任务、幂等键；
- readiness（模型是否已加载）。

---

## 2. B 端接口改造清单

### P0：A10 前端/联调必需

- [ ] **配置切换** `core/pipeline.py`
  - `COLOSTRUCT_ASR_BACKEND=faster-whisper`
  - `ASR_MODEL=D:\Colostruct-Models\faster-whisper-large-v3-ct2`
  - `ASR_WORD_TIMESTAMPS=1`
  - `ASR_VAD_FILTER=0`
  - `ASR_BEAM_SIZE=5`
  - 目前 `ASRConfig` 默认 `word_timestamps=False`、`vad_filter=True`，pipeline 未从 env 读取这三项；必须补，否则拿不到 native base 的指标。
- [ ] **健康检查区分 liveness/readiness**
  - `GET /api/health` 继续轻量；
  - 新增 `GET /api/ready`：模型是否已加载、Ollama 是否可用、当前 backend/model。
- [ ] **case_id 进入响应**
  - 当前 `pipeline` 的 `case_id` 只用于 storage 路径，不返回；
  - 返回 `case_id`、`created_at`、`asr_model`、`audit_version`。
- [ ] **case 持久化**
  - 建 SQLite（AGENTS 允许）：`cases`、`reports`、`review_events`、`export_events`、`eval_results`；
  - 存 `case_id`、状态、模型、音频路径、payload、reviewer、时间戳。
- [ ] **review 保存接口**
  - `PATCH /api/cases/{case_id}/review`：15 字段值、macro/micro、reviewer、备注；
  - 服务端重新 audit，返回新的 `has_block`/validation；
  - 必须保留原始值与修改前后 diff。
- [ ] **导出接口**
  - `POST /api/cases/{case_id}/export`：`markdown|json|pdf`；
  - 复用 `core/export.py`；强制 AI 水印；
  - 只导出 clinician-reviewed 值。
- [ ] **错误码规范化**
  - 现在模块失败只给 `error` 字符串；
  - 增加 `error_code`：`ASR_FAILED`、`LLM_FAILED`、`AUDIT_BLOCKED`、`INVALID_AUDIO`、`NO_SPEECH`、`TIMEOUT`。
- [ ] **宏/微模块完整化**
  - 当前 macro/micro 只返回 `text`；
  - 若产品要求叙事报告，需要返回结构化的 `narrative_section`，并接入 review/export。

### P1：A10 回归与可运维

- [ ] `GET /api/cases`：病例列表/状态/时间；
- [ ] `GET /api/cases/{case_id}`：payload + review 状态；
- [ ] `POST /api/cases/{case_id}/reprocess`：重跑 ASR/LLM，保留历史版本；
- [ ] `GET /api/cases/{case_id}/evaluation`：A3/字段评测结果（供 Evaluation 页从静态 JSON 切到真实接口）；
- [ ] 上传限制：max bytes、max duration、空音频、损坏格式；
- [ ] 并发/队列：当前全局 `_PIPELINE_LOCK` 单请求串行，只适合单机演示；
- [ ] 模型 warmup：启动时预加载，避免首个请求 6-10s；
- [ ] 日志脱敏：文件名可能含 accession；不要记录患者标识；
- [ ] 保留策略：`storage/audio` 当前不会自动清理，需要 TTL/手动删除；
- [ ] 鉴权/CORS：当前 `allow_origins=["*"]`，仅本地 MVP；上线前限制来源。

### P2：EHR / 产品化

- [ ] EHR adapter 抽象与 stub；
- [ ] FHIR/HL7 映射；
- [ ] worklist/order 拉取；
- [ ] SSO / SMART on FHIR / mTLS；
- [ ] 审计导出、版本回滚、权限角色。

---

## 3. A10 当前实际阻塞

1. `ASRConfig` 默认值与 native best 不一致（VAD/word_timestamps）；
2. `ASR_MODEL=base` 不是 large-v3 CT2；
3. A10 验收写“微调权重”，但当前最佳是 **native base + word_timestamps**，不是 A9 权重；
4. 原生长分段会改变 evidence/audit/前端 segment 联动；
5. B 无 case/review/export/audit 持久化；
6. A10 需要 12 条真实音频端到端回归，当前 API 没有批量回归入口。

---

## 4. EHR 接入：B 端需要的接口逻辑

> 原则：**MVP 只读/预览/导出，不自动写 EHR**（AGENTS 要求）。

### 4.1 入站上下文

- [ ] 接收/查询 `patient_id`、`encounter_id`、`order_id`、`accession`、`specimen_id`；
- [ ] 接收 `clinician_id` / `reviewer_id` / `tenant`；
- [ ] 从 EHR worklist 拉取待处理病理订单；
- [ ] 把上传音频绑定到 case/order，不允许匿名病例进入生产；
- [ ] 幂等键：同一 accession 重复上传不产生重复报告。

### 4.2 认证与授权

- [ ] OAuth2 client credentials / SMART on FHIR；
- [ ] scopes：只读订单、只写 draft/export（MVP 不写 final）；
- [ ] mTLS / VPN / IP allowlist（按医院要求）；
- [ ] 密钥只放 env/secret store，不进仓库。

### 4.3 出站报告

- [ ] `DiagnosticReport`：status=`preliminary`，AI-assisted 标记，watermark；
- [ ] 15 字段映射为 `Observation`（LOINC/SNOMED，valueString/CodeableConcept）；
- [ ] `[not mentioned]` → `dataAbsentReason`，不能伪装成阴性；
- [ ] Macro/Micro 叙事 → `presentedForm` / `text`；
- [ ] `Specimen`、`ServiceRequest`、`Patient` 引用；
- [ ] PDF/Markdown/JSON 作为 `presentedForm` 或附件；
- [ ] 报告版本、reviewer、reviewed_at、导出时间；
- [ ] 不发送 evidence quote（含临床原文）除非医院明确要求。

### 4.4 审核与审计

- [ ] 草稿→医生审核→导出 的状态机；
- [ ] 保存 reviewer、修改 diff、override logs；
- [ ] 导出事件、失败重试、错误码；
- [ ] 不可变审计日志；
- [ ] 未经医生确认不得导出/写 EHR。

### 4.5 错误/重试/幂等

- [ ] `Idempotency-Key`；
- [ ] 异步任务：`202 + job_id`，`GET /jobs/{id}`；
- [ ] EHR 超时/限流/重试策略；
- [ ] 失败不回滚本地草稿；EHR 侧禁止部分写入；
- [ ] 人工重试/导出队列。

### 4.6 FHIR/HL7 MVP 映射建议

**REST/FHIR**

```text
GET  /ehr/orders?status=pending
GET  /ehr/orders/{order_id}
POST /ehr/diagnostic-reports/preview
POST /ehr/diagnostic-reports/export   # 只导出 draft，不 final
```

**HL7 v2 ORU^R01（若医院走 HL7）**

- OBR：order/accession/specimen；
- OBX：15 字段 + 叙事；
- 报告状态：preliminary；
- 不发送 final 状态，除非医生在系统内签核。

### 4.7 B 端需要新增的 adapter

```python
class EHRAdapter(Protocol):
    def fetch_order(self, order_id: str) -> dict: ...
    def preview_report(self, case_id: str) -> dict: ...
    def export_draft(self, case_id: str) -> dict: ...
    def health(self) -> dict: ...
```

MVP 的 `export_draft` 只生成文件/预览，**不调用 EHR 写接口**。

---

## 5. 建议实施顺序

1. 先做 P0 的配置、case_id、SQLite、review/export；
2. 用 12 条音频跑 A10 端到端，修 evidence/audit；
3. 加 `/api/ready`、评测接口，前端 Evaluation 从静态数据切真实数据；
4. 再做 EHR adapter + FHIR preview（只读）；
5. 最后才讨论 worklist/SSO/写回，且需要医院接口文档和安全评审。
