<template>
  <SummaryQualityPanel />

  <div v-if="loading" class="eval-page">
    <p class="info-box">Loading precomputed evaluation...</p>
  </div>

  <div v-else-if="error" class="eval-page">
    <p class="error-box">{{ error }}</p>
    <button class="btn" @click="goto('export')">Back to Export</button>
  </div>

  <div v-else class="eval-page">
    <header class="eval-hero">
      <div>
        <div class="eyebrow">POST-REPORT EVALUATION · DEMO</div>
        <h2>Generated Report vs Sample Report</h2>
        <p class="hero-sub">
          {{ evaluation.case_title }} · report {{ evaluation.report_no }}
          <span class="chip">precomputed</span>
        </p>
        <p class="hero-note">
          ASR 对 A2 金标；15 字段与报告对 `reference_answers.json` / 36800 OCR。
          本页数据为本地演示，不进入仓库。
        </p>
      </div>
      <div class="hero-actions">
        <button class="btn" @click="exportJson">Export JSON</button>
        <button class="btn" @click="exportCsv">Export CSV</button>
        <button class="btn" @click="goto('export')">Back to Export</button>
      </div>
    </header>

    <section class="summary-grid">
      <article class="metric-card" :class="gateClass(asrGate)">
        <span class="metric-kicker">ASR</span>
        <b class="metric-value">{{ pct(asr.cer) }}</b>
        <span class="metric-label">CER</span>
        <small>MER {{ pct(asr.mer) }} · term {{ pct(asr.term_hit) }}</small>
        <span class="gate" :class="gateClass(asrGate)">{{ gateLabel(asrGate) }}</span>
      </article>

      <article class="metric-card" :class="gateClass(extractGate)">
        <span class="metric-kicker">LLM extraction</span>
        <b class="metric-value">{{ pct(extract.accuracy) }}</b>
        <span class="metric-label">field accuracy</span>
        <small>{{ extract.exact }} exact · {{ extract.partial }} partial · {{ extract.wrong }} wrong · {{ extract.missing }} missing</small>
        <span class="gate" :class="gateClass(extractGate)">{{ gateLabel(extractGate) }}</span>
      </article>

      <article class="metric-card" :class="gateClass(reportGate)">
        <span class="metric-kicker">Report</span>
        <b class="metric-value">{{ pct(extract.accuracy) }}</b>
        <span class="metric-label">field coverage</span>
        <small>Macro {{ pct(report.macro_similarity) }} · Micro {{ pct(report.micro_similarity) }}</small>
        <span class="gate" :class="gateClass(reportGate)">{{ gateLabel(reportGate) }}</span>
      </article>

      <article class="metric-card neutral">
        <span class="metric-kicker">Checks</span>
        <b class="metric-value">{{ issues.length }}</b>
        <span class="metric-label">fields need review</span>
        <small>evidence {{ extract.evidence_consistent }}/{{ extract.total }} consistent</small>
        <span class="gate neutral">local demo</span>
      </article>
    </section>

    <section class="stage-strip">
      <button class="stage" :class="{ active: activeTab === 'asr' }" @click="activeTab = 'asr'">
        <span class="stage-index">01</span>
        <b>ASR transcription</b>
        <small>CER / MER / terms / segments</small>
      </button>
      <button class="stage" :class="{ active: activeTab === 'fields' }" @click="activeTab = 'fields'">
        <span class="stage-index">02</span>
        <b>LLM extraction</b>
        <small>15-field exact / partial / diff</small>
      </button>
      <button class="stage" :class="{ active: activeTab === 'report' }" @click="activeTab = 'report'">
        <span class="stage-index">03</span>
        <b>Structured report</b>
        <small>report / macro / micro diff</small>
      </button>
    </section>

    <section v-if="activeTab === 'asr'" class="panel">
      <div class="panel-head">
        <div>
          <div class="eyebrow">STAGE 01</div>
          <h3>ASR transcription</h3>
        </div>
        <span class="muted">A2 gold · human-reviewed</span>
      </div>

      <div class="mini-metrics">
        <div><span>CER</span><b>{{ pct(asr.cer) }}</b></div>
        <div><span>MER</span><b>{{ pct(asr.mer) }}</b></div>
        <div><span>Term hit</span><b>{{ asr.hit_terms }}/{{ asr.expected_terms }}</b></div>
        <div><span>Segments</span><b>{{ asr.generated_segments }} vs {{ asr.reference_segments }}</b></div>
      </div>

      <p class="note">{{ asr.note }}</p>

      <div class="diff-columns">
        <article class="diff-col">
          <h4>Generated ASR <span class="count">{{ evaluation.generated.asr_segments.length }}</span></h4>
          <div class="scroll-list">
            <div v-for="(seg, i) in evaluation.generated.asr_segments" :key="'g' + i" class="seg-row">
              <span class="seg-time">{{ fmt(seg.start) }}–{{ fmt(seg.end) }}s</span>
              <p>{{ seg.text }}</p>
            </div>
          </div>
        </article>
        <article class="diff-col">
          <h4>A2 gold <span class="count">{{ evaluation.reference.asr_segments.length }}</span></h4>
          <div class="scroll-list">
            <div v-for="(seg, i) in evaluation.reference.asr_segments" :key="'r' + i" class="seg-row">
              <span class="seg-time">{{ fmt(seg.start) }}–{{ fmt(seg.end) }}s</span>
              <p>{{ seg.text }}</p>
            </div>
          </div>
        </article>
      </div>
    </section>

    <section v-if="activeTab === 'fields'" class="panel">
      <div class="panel-head">
        <div>
          <div class="eyebrow">STAGE 02</div>
          <h3>15-field extraction</h3>
        </div>
        <label class="toggle">
          <input v-model="onlyIssues" type="checkbox" />
          only fields needing review
        </label>
      </div>

      <div class="mini-metrics">
        <div><span>Accuracy</span><b>{{ pct(extract.accuracy) }}</b></div>
        <div><span>Exact</span><b>{{ extract.exact }}</b></div>
        <div><span>Partial</span><b>{{ extract.partial }}</b></div>
        <div><span>Wrong / missing</span><b>{{ extract.wrong }} / {{ extract.missing }}</b></div>
      </div>

      <div class="table-wrap">
        <table class="eval-table">
          <thead>
            <tr>
              <th>Field</th>
              <th>Generated</th>
              <th>Reference</th>
              <th>Match</th>
              <th>Evidence</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in filteredFields" :key="row.key">
              <td class="field-name">
                {{ row.label }}
                <small v-if="row.reference_confidence">ref: {{ row.reference_confidence }}</small>
              </td>
              <td>
                <span class="value" :class="{ empty: !row.generated }">
                  {{ row.generated ?? '[not mentioned]' }}
                </span>
                <small v-if="row.validation_msg" class="validation">{{ row.validation_msg }}</small>
              </td>
              <td><span class="value ref">{{ row.reference ?? '[not stated]' }}</span></td>
              <td><span class="badge" :class="row.status">{{ statusLabel(row.status) }}</span></td>
              <td>
                <span class="evidence" :class="{ ok: row.evidence_consistent, bad: !row.evidence_consistent }">
                  {{ row.evidence_count }} quote(s) {{ row.evidence_consistent ? '✓' : '✗' }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section v-if="activeTab === 'report'" class="panel">
      <div class="panel-head">
        <div>
          <div class="eyebrow">STAGE 03</div>
          <h3>Report comparison</h3>
        </div>
        <span class="muted">generated report ↔ sample report</span>
      </div>

      <div class="mini-metrics">
        <div><span>Field coverage</span><b>{{ pct(extract.accuracy) }}</b></div>
        <div><span>Macro sim.</span><b>{{ pct(report.macro_similarity) }}</b></div>
        <div><span>Micro sim.</span><b>{{ pct(report.micro_similarity) }}</b></div>
        <div><span>Raw report sim.</span><b>{{ pct(report.similarity) }}</b></div>
      </div>

      <p class="note">
        Raw report similarity 使用 OCR 全文 SequenceMatcher，受 OCR 错字、长度和段落顺序影响，仅作辅助指标。
      </p>

      <div class="report-grid">
        <article class="report-card">
          <h4>Generated report</h4>
          <pre>{{ evaluation.generated.report_text }}</pre>
        </article>
        <article class="report-card sample">
          <h4>Sample report · {{ evaluation.report_no }}.docx</h4>
          <div class="image-strip">
            <a
              v-for="(image, i) in evaluation.sample_report.images"
              :key="image"
              :href="image"
              target="_blank"
              rel="noreferrer"
            >
              <img :src="image" :alt="'sample report image ' + (i + 1)" />
            </a>
          </div>
          <p class="note">{{ evaluation.sample_report.note }}</p>
          <pre>{{ evaluation.sample_report.text }}</pre>
        </article>
      </div>
    </section>

    <details class="method">
      <summary>Methodology & data sources</summary>
      <ul>
        <li>ASR：生成端 10s 固定窗口，A2 金标为人工合并语义段；CER/MER 用 `scripts/eval_asr.py`。</li>
        <li>15 字段：`reference_answers.json` 的 normalized value；exact / partial / wrong / missing 规则在 `scripts/build_ui_eval.py`。</li>
        <li>报告：sample report 由 DOCX 内嵌扫描图 OCR 得到，存在 OCR 错字；raw similarity 仅辅助。</li>
        <li>来源：<code>{{ evaluation.sources.generated }}</code>；<code>{{ evaluation.sources.asr_gold }}</code>。</li>
      </ul>
    </details>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { goto } from '../store.js'
import SummaryQualityPanel from './SummaryQualityPanel.vue'

const loading = ref(true)
const error = ref('')
const evaluation = ref(null)
const initialTab = new URLSearchParams(window.location.search).get('tab')
const activeTab = ref(['asr', 'fields', 'report'].includes(initialTab) ? initialTab : 'asr')
const onlyIssues = ref(false)

onMounted(async () => {
  try {
    const res = await fetch('/evaluation/b2536800.json', { cache: 'no-store' })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    evaluation.value = await res.json()
  } catch (e) {
    error.value = `Evaluation demo data unavailable (${e.message}). Run scripts/build_ui_eval.py locally.`
  } finally {
    loading.value = false
  }
})

const asr = computed(() => evaluation.value?.metrics.asr || {})
const extract = computed(() => evaluation.value?.metrics.extraction || {})
const report = computed(() => evaluation.value?.metrics.report || {})
const issues = computed(() =>
  (evaluation.value?.field_rows || []).filter((r) => !['exact', 'partial'].includes(r.status)),
)
const filteredFields = computed(() =>
  onlyIssues.value ? issues.value : evaluation.value?.field_rows || [],
)

const asrGate = computed(() => {
  if (!evaluation.value) return 'warn'
  if ((asr.value.cer ?? 1) < 0.1 && (asr.value.mer ?? 1) < 0.2 && (asr.value.term_hit ?? 0) >= 0.8) return 'pass'
  return 'warn'
})
const extractGate = computed(() => {
  const acc = extract.value.accuracy ?? 0
  return acc >= 0.8 ? 'pass' : acc >= 0.5 ? 'warn' : 'fail'
})
const reportGate = computed(() => {
  const acc = extract.value.accuracy ?? 0
  return acc >= 0.8 ? 'pass' : acc >= 0.5 ? 'warn' : 'fail'
})

function pct(value) {
  if (value === null || value === undefined) return '—'
  return `${(value * 100).toFixed(1)}%`
}
function fmt(value) {
  return Number(value ?? 0).toFixed(1)
}
function statusLabel(status) {
  return { exact: 'Exact', partial: 'Partial', wrong: 'Wrong', missing: 'Missing', extra: 'Extra' }[status] || status
}
function gateLabel(gate) {
  return { pass: 'PASS', warn: 'REVIEW', fail: 'FAIL' }[gate] || gate
}
function gateClass(gate) {
  return gate
}

function download(filename, content, type) {
  const blob = new Blob([content], { type })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

function exportJson() {
  download('evaluation_b2536800.json', JSON.stringify(evaluation.value, null, 2), 'application/json')
}

function quote(value) {
  const text = value === null || value === undefined ? '' : String(value)
  return `"${text.replaceAll('"', '""')}"`
}

function exportCsv() {
  const rows = [
    ['field', 'generated', 'reference', 'status', 'evidence_count', 'evidence_consistent'],
    ...evaluation.value.field_rows.map((row) => [
      row.label,
      row.generated ?? '',
      row.reference ?? '',
      row.status,
      row.evidence_count,
      row.evidence_consistent,
    ]),
  ]
  download(
    'evaluation_b2536800_fields.csv',
    rows.map((row) => row.map(quote).join(',')).join('\n'),
    'text/csv;charset=utf-8',
  )
}
</script>

<style scoped>
.eval-page {
  padding: 8px 0 28px;
}

.eval-hero {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: flex-start;
  border: 1px solid #dfe7ef;
  border-radius: 14px;
  padding: 22px 24px;
  background: linear-gradient(135deg, #f7fbff, #ffffff 60%);
  margin-bottom: 18px;
}

.eyebrow {
  color: #1e88e5;
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.eval-hero h2 {
  margin: 6px 0 6px;
  font-size: 1.7rem;
  color: #1c2b36;
}

.hero-sub {
  margin: 0;
  color: #37474f;
  font-weight: 600;
}

.hero-note {
  max-width: 760px;
  margin: 10px 0 0;
  color: #5b6b77;
  font-size: 13px;
  line-height: 1.55;
}

.chip {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #e3f2fd;
  color: #1565c0;
  font-size: 11px;
}

.hero-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
  flex: 0 0 auto;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.metric-card {
  position: relative;
  border: 1px solid #e2e8ef;
  border-radius: 12px;
  padding: 16px;
  background: #ffffff;
  min-height: 138px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.metric-card.pass { border-top: 4px solid #2e7d32; }
.metric-card.warn { border-top: 4px solid #f9a825; }
.metric-card.fail { border-top: 4px solid #c62828; }
.metric-card.neutral { border-top: 4px solid #546e7a; }

.metric-kicker {
  color: #607d8b;
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.08em;
}
.metric-value {
  font-size: 2rem;
  color: #1c2b36;
  line-height: 1.15;
  margin-top: 8px;
}
.metric-label {
  color: #546e7a;
  font-size: 12px;
  font-weight: 700;
}
.metric-card small {
  color: #78909c;
  font-size: 11px;
  line-height: 1.45;
  margin-top: 3px;
}
.gate {
  margin-top: auto;
  align-self: flex-start;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.05em;
}
.gate.pass { background: #e8f5e9; color: #2e7d32; }
.gate.warn { background: #fff8e1; color: #8d6e00; }
.gate.fail { background: #ffebee; color: #c62828; }
.gate.neutral { background: #eceff1; color: #546e7a; }

.stage-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}
.stage {
  text-align: left;
  border: 1px solid #e2e8ef;
  background: #fafcff;
  border-radius: 12px;
  padding: 14px 16px;
  cursor: pointer;
  display: grid;
  grid-template-columns: 32px 1fr;
  gap: 2px 10px;
}
.stage.active {
  border-color: #1e88e5;
  background: #f1f8ff;
  box-shadow: inset 3px 0 0 #1e88e5;
}
.stage-index { grid-row: span 2; color: #90a4ae; font-weight: 800; font-size: 13px; }
.stage b { color: #263238; font-size: 14px; }
.stage small { color: #78909c; font-size: 11px; }

.panel {
  border: 1px solid #e2e8ef;
  border-radius: 14px;
  padding: 20px;
  background: #ffffff;
}
.panel-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: flex-start;
  margin-bottom: 14px;
}
.panel-head h3 { margin: 3px 0 0; }
.muted { color: #90a4ae; font-size: 12px; }

.mini-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 12px;
}
.mini-metrics div {
  border: 1px solid #edf1f5;
  background: #fafcff;
  border-radius: 8px;
  padding: 9px 11px;
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: #607d8b;
}
.mini-metrics b { color: #263238; }

.note {
  color: #78909c;
  font-size: 12px;
  line-height: 1.55;
  margin: 8px 0 14px;
}

.diff-columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}
.diff-col {
  border: 1px solid #edf1f5;
  border-radius: 10px;
  overflow: hidden;
}
.diff-col h4 {
  margin: 0;
  padding: 10px 12px;
  background: #f7f9fb;
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
}
.count {
  color: #90a4ae;
  font-weight: 500;
}
.scroll-list {
  max-height: 360px;
  overflow: auto;
}
.seg-row {
  display: grid;
  grid-template-columns: 88px 1fr;
  gap: 10px;
  padding: 9px 12px;
  border-top: 1px solid #f1f4f7;
}
.seg-time {
  color: #90a4ae;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.seg-row p { margin: 0; font-size: 12px; line-height: 1.5; color: #37474f; }

.toggle {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #546e7a;
  font-size: 12px;
  white-space: nowrap;
}

.table-wrap { overflow: auto; max-height: 560px; }
.eval-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.eval-table th {
  position: sticky;
  top: 0;
  background: #f7f9fb;
  color: #607d8b;
  text-align: left;
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  padding: 10px;
  border-bottom: 1px solid #e2e8ef;
}
.eval-table td {
  padding: 10px;
  border-bottom: 1px solid #f1f4f7;
  vertical-align: top;
}
.field-name { font-weight: 700; color: #263238; min-width: 180px; }
.field-name small { display: block; color: #90a4ae; font-weight: 500; margin-top: 3px; }
.value { color: #263238; line-height: 1.45; }
.value.ref { color: #37474f; }
.value.empty { color: #c62828; }
.validation { display: block; color: #ef6c00; margin-top: 4px; font-size: 10px; }
.badge {
  display: inline-block;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 800;
  white-space: nowrap;
}
.badge.exact { background: #e8f5e9; color: #2e7d32; }
.badge.partial { background: #e3f2fd; color: #1565c0; }
.badge.wrong { background: #ffebee; color: #c62828; }
.badge.missing { background: #fff8e1; color: #8d6e00; }
.badge.extra { background: #f3e5f5; color: #6a1b9a; }
.evidence { font-size: 11px; color: #78909c; }
.evidence.ok { color: #2e7d32; }
.evidence.bad { color: #c62828; }

.report-grid {
  display: grid;
  grid-template-columns: 1fr 1.25fr;
  gap: 14px;
}
.report-card {
  border: 1px solid #e2e8ef;
  border-radius: 10px;
  overflow: hidden;
  background: #fbfcfd;
}
.report-card h4 {
  margin: 0;
  padding: 10px 12px;
  background: #f7f9fb;
  font-size: 13px;
}
.report-card pre {
  margin: 0;
  padding: 12px;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 11px;
  line-height: 1.55;
  color: #37474f;
  max-height: 430px;
  overflow: auto;
}
.report-card.sample pre { max-height: 250px; }
.image-strip {
  display: flex;
  gap: 6px;
  padding: 10px 12px 0;
  overflow-x: auto;
}
.image-strip img {
  height: 86px;
  width: auto;
  border: 1px solid #dfe7ef;
  border-radius: 4px;
  background: #fff;
}

.method {
  margin-top: 16px;
  color: #607d8b;
  font-size: 12px;
}
.method summary { cursor: pointer; font-weight: 700; }
.method ul { margin: 8px 0 0; padding-left: 20px; line-height: 1.6; }
.method code { color: #37474f; }

@media (max-width: 980px) {
  .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .report-grid { grid-template-columns: 1fr; }
}
@media (max-width: 760px) {
  .eval-hero { flex-direction: column; }
  .stage-strip { grid-template-columns: 1fr; }
  .summary-grid { grid-template-columns: 1fr 1fr; }
  .diff-columns { grid-template-columns: 1fr; }
  .mini-metrics { grid-template-columns: 1fr 1fr; }
}
</style>
