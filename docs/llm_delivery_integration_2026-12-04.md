# LLM Delivery — Blocker Fix & Integration

日期：2026-12-04  
源分支：`feat/llm-module-delivery`  
修复分支：`fix/llm-delivery-blockers`（`af22477`）  
集成分支：`release/local-2026-12-04`（`a133a95`）

## 1. 已修复

- `summary_only_from_artifact.py` 不再写死 `C:\Users\ASUS\...`；
  默认使用 `tests/fixtures/summary_only/` synthetic fixture。
- Quality Gate W1 不再写死 36800 的 18.0/6.9/4.0/16/2：
  - 无 `expected_facts` → `NOT_EVALUABLE`
  - 显式传 `expected_facts` 才检查
  - CLI 新增 `--expected`
- `httpx2>=2.17` 写入 requirements。
- Upload 页面新增可选开关：
  `Generate structured summary report (LLM, optional)`，默认关闭。
- 修复后全量测试：**272 passed / 3 skipped**。
- 前端 selfcheck：**38/38**；Vite build 通过。

## 2. 已接入（可选，默认关闭）

- release 分支已合并 LLM delivery + fixes。
- `POST /api/process` 默认行为不变；只有 `generate_summary=true` 才生成 Summary。
- 不勾选时返回老 payload，额外带 `summary_report: not_requested`。
- Summary 失败不会覆盖/丢弃 diagnosis。

## 3. 接入后验证

### 默认路径

```text
status=success
diagnosis=success
summary=not_requested
12 segments / 15 fields
22.4s
```

### 勾选 Summary

```text
status=success
diagnosis=success
summary=success
schema=generated_report/v2
structured fields=15
sections=Integrated Diagnosis / Conclusion
22.6s
```

当前服务：

- API http://127.0.0.1:8000
- UI http://127.0.0.1:5173
- Evaluation http://127.0.0.1:5173/?page=evaluation

## 4. 12 条 A/B 结果（2026-12-04 完成）

- 修复前 old/new 均 10 成功、2 Pass B 失败；修复后 new **12/12 成功**；
- 15 字段完整 10/10；
- 修复后 correction targets **9/9**；
- flagged：old 9 → new 8；
- **没有可测量的 15 字段准确率提升**，也没有观察到旧版回归。

详见 `docs/llm_ab_12cases_2026-12-04.md`。

## 5. 仍未完成

- **12 条金标/真实病例的 LLM 质量 A/B 未执行**；
- W1 需要为每个病例显式提供 expected facts，当前前端 Gate 仍使用历史 fixture；
- Summary 默认关闭，需用户主动勾选；
- 不能声称“医学准确率提升”；只能说结构化报告能力已接入并可选。

## 5. 建议

在需要正式启用 Summary 前：

1. 用 12 条金标跑 A/B；
2. 为每个病例提供 expected facts 或关闭 W1；
3. 医生审阅 Summary 的章节/字段覆盖；
4. 再考虑把默认开关改为开启。
