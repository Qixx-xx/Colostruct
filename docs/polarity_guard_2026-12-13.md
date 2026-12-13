# Polarity / Medical Consistency Guard

日期：2026-12-13  
范围：`core/validate.py`、Review Panel

## 行为

### 1. 直接证据极性冲突

如果 field.value 与它引用的 evidence quote 在否定/肯定极性上相反：

- field.status = `flagged`
- validation_msg 追加：
  - `值校验失败：值与引用的否定/肯定极性相反`
  - `AI生成结果存在严重冲突，需要重点关注：值与引用的否定/肯定极性相反`
- `has_block = true`
- 导出被阻止
- 审阅页顶部显示：

> AI output contains a severe conflict and requires focused review  
> <field label>：AI 值与被引用证据极性冲突

### 2. 相邻上下文极性冲突

有些口述把一句话拆成两段，例如：

```text
circumferential margin negative
positive
```

引用段本身没有相反极性，但下一段是裸 `positive`。现在：

- 只有该段的**最后一个字段 cue** 才继承下一段极性；
- 使用字段局部极性窗口，避免把同一段里其他字段的极性借过来；
- 冲突时同样 `flagged` + 严重冲突消息 + `has_block=true`；
- 审阅页显示该字段需要重点关注。

### 3. 医学一致性范围

当前 guard 只使用：

- 字段值中的否定/肯定极性；
- 引用 quote 中的极性；
- 相邻上下文中的字段 cue 与极性；
- 已有数字/核心词证据校验。

不引入外部医学知识库，不做无证据推断，不自动改写临床值。

## 已验证的目标病例

| 病例 | 字段 | 结果 |
|---|---|---|
| b2539088 | circumferential_margin | flagged + block |
| b2539246 | lymphatic_and_venous_invasion | flagged + block |
| b2543090 | perineural_invasion | flagged + block |

## 测试

- 直接冲突场景：`polarity_conflict`
- 相邻上下文场景：`context_polarity_conflict`
- 全量测试：284 passed / 3 skipped
- 前端 selfcheck：38/38
- Vite build：passed

## 限制

- 相邻上下文规则是保守的 review/block 信号，不是医学诊断；
- 仍可能误报相邻字段，需人工核对；
- `not applicable` 等需要临床推断的字段不自动推断；
- 审阅者必须查看字段证据和原文后再解除/修改；
- 这是本地安全 guard，不替代临床审核。
