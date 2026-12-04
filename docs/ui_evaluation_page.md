# UI 评测对比页（Evaluation）

> 2026-12-03。首版 demo：`b2536800 / report 36800`。GitHub PR: #11。

## 需求问卷结论

- 放置：`Export` 之后新增 `Evaluation` 页；
- 范围：ASR + LLM 抽取 + 结构化报告；
- 基准：Sample report + A2 金标 ASR + 15 字段参考；
- 层级：总览 + 单病例下钻；
- 指标：CER/MER/术语命中、时间戳一致性、ASR diff、15 字段 exact/partial/wrong/missing、证据一致性、Macro/Micro 相似度、字段 diff；
- 数据：预计算 JSON；
- 隐私/导出：本地明文 + JSON/CSV；
- 首版：单病例 `b2536800/36800` demo。

## 页面结构

1. 顶部四个指标卡：ASR、LLM extraction、Report、Checks；
2. 三个 stage tab：ASR → 15 fields → Report；
3. ASR：CER/MER/术语/段数 + 生成端与 A2 gold 双栏；
4. Fields：15 字段 generated/reference/status/evidence 表，可只看待复核；
5. Report：生成报告 vs sample report OCR + 内嵌扫描图；
6. 页面右上：Export JSON / Export CSV / Back to Export。

## 数据与隐私

- 页面数据：`public/evaluation/b2536800.json`（本地生成，**已 gitignore**）；
- 样图：`public/evaluation/image*.png`（同样 gitignore）；
- 生成脚本：`scripts/build_ui_eval.py`；
- 输入：真实 API payload、A2 gold、`test_materials_v1/reference_answers.json`、36800 OCR；
- 不提交临床报告文本或扫描图；换机器需本地重建后才能看到 demo 数据。

## 当前 demo 指标

| 环节 | 指标 | 值 |
|---|---|---:|
| ASR | CER | 0.0733 |
| ASR | MER | 0.1224 |
| ASR | 术语命中 | 10/11 |
| LLM | 字段准确率 | 50.0%（exact 5 / partial 5 / wrong 4 / missing 1） |
| LLM | 证据一致 | 15/15 |
| Report | 字段覆盖 | 50.0% |
| Report | Macro/Micro 相似度 | 32.7% / 15.7% |

Raw report similarity 为 1.8%，仅作辅助：sample report 是 OCR 全文，存在错字、长度和段落顺序差异。

## 验证

- `node node_modules/vite/bin/vite.js build` 通过；
- `node scripts/selfcheck.mjs` 29 项通过；
- 已用 Edge headless 截图验证 ASR/Fields/Report 三个 tab 的布局。
