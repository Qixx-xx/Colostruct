# 被 `has_block` 拦截后如何继续

## 结论

`has_block=true` 不是永久死锁，但也不是“点一下忽略”。

Review 页新增了受控放行流程：

```text
逐项查看 severe conflict 字段和引用证据
→ 勾选每个“I reviewed … against the cited evidence”
→ 填写可选复核备注
→ 点击 Acknowledge and release export
→ 勾选总确认
→ Confirm and Proceed to Export
```

如果存在 **module service failure**（diagnosis/macro/micro 任一 `failed`），则不会出现放行按钮，必须先修复服务/重新生成。

## 为什么这样设计

原逻辑：

```text
hasBlock=true
→ tryExport() 直接 Validation Failed
→ 没有任何人工复核后的出口
```

这会导致：

- 医生看得到冲突，但无法完成报告；
- 只能返回上传页，无法带审计地继续；
- 如果直接移除 block，又违反 fail-closed。

新逻辑把“阻断”改成“必须人工确认的阻断”：

- 后端 `has_block` 原值保留，不删除；
- 前端记录 `reviewAck`：
  - `acknowledged: true`
  - `fields: [被确认的字段]`
  - `note: 复核备注`
  - `releasedAt`
- 只有 `blockingFields` 全部被勾选，才允许 `resolveExportBlockers` 返回可导出；
- 任何服务失败都不会被这个流程绕过；
- 导出页也做二次检查：直接跳到 Export 但没有 ack 时，会提示返回 Review。

## 什么样的字段需要勾选

优先取 `validation_msg` 包含：

```text
严重冲突
```

的字段。

如果后端 `has_block` 但没有 severe 标记，则退化为所有 `flagged` 字段。

## Demo 数据中的操作

使用过滤演示数据时：

- severe fields：
  - `tumour_perforation`
  - `perineural_invasion`
- 两个都勾选；
- 可填写例如：

```text
Reviewed against transcript; perforation is explicitly absent; perineural continuation corrected.
```

- 点击 `Acknowledge and release export`；
- 再勾选总确认；
- 点击 `Confirm and Proceed to Export`；
- Export 页会出现：

```text
Clinician acknowledged blocking fields: perineural_invasion, tumour_perforation
```

## 不会发生什么

- 不会自动把 `present` 改成 `absent`；
- 不会删除 warning 或改写原始 `validation_msg`；
- 不会把模块 failure 当作可放行；
- 不会在没有逐项确认的情况下允许导出。

## 证据

- `resolveExportBlockers`：`frontend/colostruct_v3/src/transcript.js`
- Review UI：`frontend/colostruct_v3/src/components/ReviewPanel.vue`
- Export guard：`frontend/colostruct_v3/src/components/ExportPanel.vue`
- 过滤演示数据：`frontend/colostruct_v3/src/dev/demoPayload.json`
- 自动化检查：`frontend/colostruct_v3/scripts/filter-demo-check.mjs`
