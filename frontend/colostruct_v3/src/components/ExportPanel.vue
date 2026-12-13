<template>
  <div v-if="!state.payload" class="export-page">
    <p class="warn-box">{{ L.status_info }}</p>
    <button class="btn" @click="goto('upload')">{{ L.btn_return_upload }}</button>
  </div>

  <div v-else class="export-page">
    <div v-if="blockers.blocked" class="warn-box">
      <p>{{ L.export_blocked_direct }}</p>
      <button class="btn" @click="goto('review')">{{ L.btn_return_edit }}</button>
    </div>

    <template v-else>
    <p v-if="state.reviewAck.acknowledged" class="success-box">
      {{ L.export_ack_note(state.reviewAck.fields.join(', ')) }}
    </p>
    <!-- export_panel.py:23 —— st.columns([3, 7]) -->
    <div class="export-grid">
      <!-- 左栏：确认信息 + 下载 -->
      <section class="card export-left">
        <h3>{{ L.export_left }}</h3>
        <p class="success-box">{{ L.export_ready }}</p>
        <p class="success-box">{{ L.export_confirmed }}</p>
        <!-- L.export_fmt 原文是 Markdown 的 "**Export Format:** Markdown" -->
        <p class="caption"><b>Export Format:</b> Markdown</p>

        <button class="submit-btn" @click="download">{{ L.btn_download }}</button>
        <button class="btn" @click="goto('evaluation')">📊 View Evaluation</button>
        <button class="btn" @click="goto('review')">{{ L.btn_return_edit }}</button>
      </section>

      <!-- 右栏：文档预览 -->
      <section class="card export-right">
        <h3>{{ L.export_right }}</h3>
        <!--
          export_panel.py:81-116 —— v-html 等价于 st.markdown(unsafe_allow_html=True)。
          注意：v-html 注入的内容拿不到 scoped 样式，所以 .md-h1 / .md-p / .watermark-bg
          这些类写在 src/style.css 的全局样式里。
        -->
        <div class="doc-preview" v-html="previewHtml" />
      </section>
    </div>

    <!-- 明确的下一步：评估页 -->
    <section class="next-step">
      <div>
        <div class="next-kicker">NEXT STEP</div>
        <h3>Compare this draft with the sample report</h3>
        <p>查看 ASR / 15 字段 / 报告对比，导出评测 JSON 或 CSV。</p>
      </div>
      <button class="next-btn" @click="goto('evaluation')">
        Continue to Evaluation →
      </button>
    </section>

    <p class="info-box">{{ L.export_note }}</p>
    </template>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { L } from '../labels.js'
import { goto, resolveExportBlockers, state } from '../store.js'
import { buildMarkdown, buildPreviewHtml, downloadMarkdown } from '../export.js'

const blockers = computed(() => resolveExportBlockers(state.payload, state.reviewAck))

const markdown = computed(() =>
  state.payload ? buildMarkdown(state.payload, state.editedFields, state.macroText, state.microText) : '',
)

const previewHtml = computed(() =>
  state.payload
    ? buildPreviewHtml(state.payload, state.editedFields, state.macroText, state.microText)
    : '',
)

// export_panel.py:61 —— st.download_button(data=md_content, file_name="clinical_report.md")
function download() {
  downloadMarkdown(markdown.value, 'clinical_report.md')
}
</script>

<style scoped>
.export-grid {
  display: grid;
  grid-template-columns: 3fr 7fr;
  gap: 24px;
  align-items: start;
}

@media (max-width: 900px) {
  .export-grid {
    grid-template-columns: 1fr;
  }
}

.card {
  border: 1px solid #e0e0e0;
  border-radius: 8px;
  padding: 20px;
  background: #fafafa;
}

.card h3 {
  margin-top: 0;
}

.export-left .submit-btn {
  width: 100%;
  margin-top: 12px;
  padding: 14px;
  background: #ff4b4b;
  color: #ffffff;
  border: none;
  border-radius: 8px;
  font-size: 1rem;
  font-weight: bold;
  cursor: pointer;
}

.export-left .submit-btn:hover {
  background: #f43b3b;
}

.doc-preview {
  max-height: 620px;
  overflow-y: auto;
  background: #ffffff;
  border: 1px solid #eeeeee;
  border-radius: 6px;
}

.next-step {
  margin-top: 18px;
  padding: 18px 20px;
  border: 1px solid #cfe3f7;
  border-radius: 12px;
  background: linear-gradient(135deg, #f5faff, #ffffff 65%);
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 18px;
}

.next-kicker {
  color: #1e88e5;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.12em;
}

.next-step h3 {
  margin: 4px 0 4px;
  color: #263238;
  font-size: 1rem;
}

.next-step p {
  margin: 0;
  color: #607d8b;
  font-size: 12px;
}

.next-btn {
  flex: 0 0 auto;
  border: none;
  border-radius: 8px;
  background: #1e88e5;
  color: #ffffff;
  padding: 12px 17px;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
}

.next-btn:hover {
  background: #1565c0;
}

@media (max-width: 700px) {
  .next-step {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
