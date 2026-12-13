# 2–3 分钟过滤能力 Demo 录制脚本

## 录制前

```powershell
cd repository/Colostruct/frontend/colostruct_v3
npm run dev
```

- 不启动后端。
- 打开 `http://127.0.0.1:5173`。
- 在 Upload 页勾选：
  - `⚙️ (Dev) Use filtering demo data — no backend needed`
- 任意选择一个本地文件，点击 Generate，进入 Review。
- 录制前把 Review 页顶部 severe banner 调进画面。

建议录屏分辨率：1920×1080 或 1440×900；浏览器缩放 100%。

---

## 0:00–0:15 · 开场

**画面**：Upload 页，Dev 开关已勾选。

**旁白**：

> 这是 ColoStruct 的离线过滤能力演示。它不依赖后端，使用一份合成的 15 字段病例。每个状态都由真实 audit 规则生成，不是前端写死的。

---

## 0:15–0:30 · 总览

**画面**：Review 页顶部；滚动字段卡片。

**旁白**：

> 这个病例有 15 个字段：6 个正常 populated，8 个 flagged，1 个 absent。因为存在严重极性冲突，`has_block = true`，所以导出会被阻止。

**重点**：

- 顶部 severe banner 出现。
- 右侧 “Export is blocked because...”。
- 不要急着点 Export。

---

## 0:30–0:50 · 直接极性冲突

**画面**：定位 `Tumour Perforation` 卡片。

**旁白**：

> 第一个严重冲突是 tumour perforation。模型给的是 present，但引用的原句是 “no perforation”。值和证据的否定/肯定极性相反，所以字段被 flagged，并且设置 has_block，阻止导出。

**画面**：点击 seg-002 证据按钮，展示 quote。

---

## 0:50–1:05 · 相邻上下文冲突

**画面**：定位 `Perineural Invasion` 卡片。

**旁白**：

> 第二个严重冲突不是同一句里的极性，而是跨段：引用段说 “Perineural invasion absent”，但下一段只有 “Present.”。audit 会检查相邻上下文，发现延续句与字段极性相反，所以同样 flagged + block。

**画面**：点 seg-004、seg-005。

---

## 1:05–1:25 · 证据问题

**画面**：依次定位三类字段，每个停 3–4 秒。

**旁白**：

> 这一组是证据链问题：
> relation 字段有值但完全没有 evidence；
> plane 字段引用了不存在的 seg-999；
> lymphatic 字段引用了原文中不存在的 quote；
> 同一个 lymphatic 字段还出现了模型自带的 start/end 时间戳，这是契约禁止的。

**重点**：

- `证据缺失`
- `segment_id` 不存在
- `quote` 找不到
- `LLM 不应生成 start/end`

---

## 1:25–1:40 · 数值与核心词

**画面**：`Lymph Node Status`、`Extent of Invasion`。

**旁白**：

> 数值也不是“有数字就通过”。淋巴结字段写的是 2 out of 16，但引用是 0 out of 22，数字不一致，直接 flagged。
> extent 字段写的是 muscularis propria，但引用是 perirectal fat，核心词不被支持，同样 flagged。

---

## 1:40–1:55 · 未引用冲突

**画面**：`Tumour Deposits`。

**旁白**：

> tumour deposits 引用的句子是 absent，但另一段没有被引用的话说 “Tumor deposits present.”。这不是当前 quote 的问题，而是未被引用的相反陈述；audit 仍会提示，避免模型只挑一段就下结论。

---

## 1:55–2:10 · 修复与 override

**画面**：`Circumferential Margin`，展示 `Overridden` badge；再滚动到 `Histological Tumour Type/Grade`、`Proximal and Distal Margins`。

**旁白**：

> 除了报错，这个 demo 也展示修复路径。
> circumferential margin 有一条 later 的 positive 纠正 earlier negative，系统保留 old/new evidence，字段显示 Overridden。
> type 和 grade 已经拆开，margins 也明确包含 proximal 和 distal，而不是只写一个 negative。

---

## 2:10–2:25 · 导出被阻止

**画面**：勾选确认框，点击 Export。

**旁白**：

> 现在即使医生勾选“已审阅”，导出仍然被阻止，因为 `has_block=true`。blocker 会列出严重冲突和服务状态，而不是只给一个笼统的 Validation Failed。

**注意**：

- 不要声称“系统自动修复了冲突”。
- 正确说法是：系统阻止了不可靠导出，要求人工核对。

---

## 2:25–2:40 · 收尾

**画面**：回到顶部 severe banner。

**旁白**：

> 这份数据的价值是把过滤规则摊开：哪些能修、哪些必须报错、哪些会阻止导出，都能在 Review 页逐条看到。它不是临床准确率证明，而是过滤与人工复核能力的技术演示。

---

## 录制注意事项

- 只显示合成数据；不要放真实患者音频/文本。
- 如果字段太多，可只滚动关键 8 个字段，但保留总览。
- 不要用“全部通过”“临床准确率 85%”等表述。
- 建议字幕标出：
  - `has_block=true`
  - direct polarity
  - adjacent context
  - evidence missing / mismatch
  - numeric mismatch
  - unreferenced conflict
  - override
  - export blocked

