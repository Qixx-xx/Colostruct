# EHR / FHIR R4 接口实现

> 2026-12-04。实现位于 `core/ehr/` + `api.py`，默认 **preview-only / dry-run**。

## 1. 已实现接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/ehr/health` | 配置状态，不返回 secret |
| GET | `/api/ehr/orders` | `ServiceRequest` worklist 查询；未配置返回 503 |
| POST | `/api/ehr/preview` | 生成 FHIR R4 Bundle 预览，**不写 EHR** |
| POST | `/api/ehr/export` | 默认 dry-run；只有显式开启写入才 POST transaction Bundle |

### 请求体

```json
{
  "case_id": "demo-001",
  "patient_id": "patient-123",
  "accession": "A-2026-001",
  "specimen_id": "S-001",
  "payload": {
    "diagnosis": { "status": "success", "data": { "fields": {} } },
    "macro": { "status": "success", "data": { "text": "..." } },
    "micro": { "status": "success", "data": { "text": "..." } }
  }
}
```

### 预览响应

```json
{
  "mode": "preview",
  "write": false,
  "bundle": {
    "resourceType": "Bundle",
    "type": "collection",
    "entry": [
      { "resource": { "resourceType": "DiagnosticReport", "status": "preliminary" } },
      { "resource": { "resourceType": "Observation" } }
    ]
  }
}
```

## 2. FHIR 映射

- `DiagnosticReport.status` 固定 `preliminary`，不输出 final；
- 15 字段 → 15 个 `Observation`；
- `[not mentioned]` / null → `dataAbsentReason=unknown`；
- Macro/Micro + 水印 → `presentedForm` 的 Markdown；
- AI 标记 extension：`https://colostruct.local/fhir/StructureDefinition/ai-assisted-draft`；
- 不导出 evidence quote；
- 可选 `Specimen`；
- transaction Bundle 带 `ifNoneExist`，防止重复创建报告。

字段 code system 当前是本地占位：

```text
https://colostruct.local/fhir/CodeSystem/pathology-fields
```

**上线前必须由医院确认 LOINC/SNOMED 映射**，不能直接当正式编码。

## 3. 配置

```dotenv
COLOSTRUCT_EHR_BASE_URL=
COLOSTRUCT_EHR_AUTH_MODE=none        # none | bearer | client_credentials
# COLOSTRUCT_EHR_TOKEN=
# COLOSTRUCT_EHR_CLIENT_ID=
# COLOSTRUCT_EHR_CLIENT_SECRET=
# COLOSTRUCT_EHR_TOKEN_URL=
# COLOSTRUCT_EHR_SCOPE=
# COLOSTRUCT_EHR_TENANT=
COLOSTRUCT_EHR_WRITE_ENABLED=0
COLOSTRUCT_EHR_DRY_RUN=1
COLOSTRUCT_EHR_TIMEOUT=15
```

安全默认：

- `WRITE_ENABLED=0`；
- `DRY_RUN=1`；
- 只有两个都显式关闭 dry-run 并开启写，才可能 POST 到 EHR；
- 无 `patient_id` 不允许真实写入。

## 4. 测试

```powershell
pytest tests/test_ehr_adapter.py -q
# 6 passed
```

API smoke（默认 dry-run）：

```powershell
curl -X POST http://127.0.0.1:8000/api/ehr/preview `
  -H "Content-Type: application/json" `
  -d '{"case_id":"demo","payload":{"diagnosis":{"data":{"fields":{}}}},"patient_id":"p1"}'
```

## 5. 仍需医院/厂商提供

1. **标准**：FHIR R4 / HL7 v2 ORU / 厂商私有 API；
2. **沙箱/生产 URL**；
3. **认证**：OAuth2 client credentials / SMART on FHIR / mTLS / API key；
4. **scope**：只读 order、只写 draft，还是最终报告写回；
5. **患者/就诊/order/accession/specimen 的 ID 字段**；
6. **15 字段的 LOINC/SNOMED 映射**；
7. **是否允许 `preliminary` 草稿写入**，以及医生确认流；
8. **EHR 侧幂等/重试/错误码规范**；
9. **审计/保留/脱敏要求**。

## 6. 明确不做

- 不自动发 final；
- 不自动写 EHR；
- 不把 evidence quote 发送到医院；
- 不把真实 endpoint/secret 提交到仓库。

## 7. 当前结论

代码层已经具备 FHIR R4 preview + 受控 draft export 的骨架；**真实联调仍缺医院的 endpoint/认证/编码映射**，不能用 mock 代替生产确认。
