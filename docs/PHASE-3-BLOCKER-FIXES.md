# Phase 3 Blocker Fixes

日期：2026-12-04  
分支：`fix/llm-delivery-blockers`（基于 `feat/llm-module-delivery`）

## 修复内容

### 1. Summary-only 绝对路径

`scripts/summary_only_from_artifact.py` 不再写死：

```text
C:\Users\ASUS\...\colostruct_phase2b_36800\api_response_final.json
```

默认改为仓库内 synthetic fixture：

```text
tests/fixtures/summary_only/api_response_final.json
tests/fixtures/summary_only/summary_only_input_manifest.json
```

对应测试已改为使用该 fixture，可在干净 checkout 运行。

### 2. Quality Gate W1 病例绑定

`run_summary_quality_gates(..., expected_facts=None)`：

- 未提供 `expected_facts`：W1 = `NOT_EVALUABLE`，不再把 36800 的 18.0/6.9/4.0/16/2 套到其他病例；
- 提供 `expected_facts`：才执行 key-fact retention 检查；
- 36800 历史回归仍显式传 `EXPECTED`；
- CLI 新增 `--expected`。

### 3. 测试依赖

`httpx2>=2.17` 已加入 `requirements.txt` / `requirements-gpu.txt`。

### 4. Summary UI 开关

`UploadPanel.vue` 新增可选勾选框：

```text
Generate structured summary report (LLM, optional)
```

默认关闭；勾选后才发送 `generate_summary=true`，不改变旧诊断流程。

## 验证

```text
pytest -q
272 passed, 3 skipped
```

前端：

```text
selfcheck: 38/38
vite build: passed
```
