<template>
  <section class="llm-eval-panel">
    <header class="llm-eval-head">
      <div>
        <div class="llm-eval-eyebrow">PHASE 3 · LLM EVALUATION</div>
        <h3>LLM pipeline metrics</h3>
        <p class="llm-eval-sub">
          Gold/reference-based metrics and engineering quality checks are shown separately.
        </p>
        <p class="llm-eval-sub-zh">
          参考基准指标与工程检查分开呈现；未把不同阶段合并成总准确率。
        </p>
      </div>
      <div class="llm-eval-chips">
        <span class="llm-chip">{{ data.is_fixture ? 'SANITIZED OFFLINE FIXTURE' : 'LIVE DATA' }}</span>
        <span class="llm-chip">{{ data.case_scope }}</span>
      </div>
    </header>

    <div class="llm-eval-callout">
      <strong>Gold/reference-based</strong>：只有存在 reference 的指标才属于这一类；未标为准确率。
      <br />
      <strong>Engineering checks</strong>：PASS / WARNING / NOT_EVALUABLE 只是工程检查或风险，不是医学正确率。
    </div>

    <section class="llm-overview" aria-label="LLM evaluation overview">
      <article v-for="(stage, i) in stageList" :key="stage.key" class="llm-overview-item">
        <span class="llm-overview-index">0{{ i + 1 }}</span>
        <b>{{ stage.data.label }} · {{ stage.data.title }}</b>
        <p>{{ stage.data.stage_question }}</p>
        <small>{{ stage.data.scope_note }}</small>
      </article>
    </section>

    <div class="llm-legend">
      <strong>Status legend</strong>
      <span v-for="item in data.legend" :key="item.status" class="llm-legend-item">
        <span class="llm-status" :class="statusClass(item.status)">{{ item.status }}</span>
        <span>{{ item.meaning }}</span>
      </span>
    </div>

    <section v-for="stage in stageList" :key="stage.key" class="llm-stage">
      <header class="llm-stage-head">
        <div>
          <div class="llm-stage-kicker">{{ stage.data.label }} · {{ stage.data.title }}</div>
          <h4>{{ stage.data.title }}</h4>
          <p class="llm-stage-question">{{ stage.data.stage_question }}</p>
        </div>
        <div class="llm-stage-meta">
          <span class="llm-status" :class="statusClass(stage.data.data_status)">
            {{ stage.data.data_status }}
          </span>
          <span class="llm-meta-item">Gold: {{ stage.data.gold_available ? 'yes' : 'no' }}</span>
          <span class="llm-meta-item">rows/samples: {{ stage.data.sample_n }}</span>
          <span class="llm-meta-item">independent cases: {{ stage.data.independent_case_count ?? 'not claimed' }}</span>
        </div>
      </header>

      <p class="llm-scope-note">{{ stage.data.scope_note }}</p>
      <p v-if="stage.data.run_note" class="llm-run-note">{{ stage.data.run_note }}</p>
      <p v-if="stage.data.independent_case_note" class="llm-run-note">{{ stage.data.independent_case_note }}</p>

      <div class="llm-table-wrap">
        <table class="llm-table">
          <thead>
            <tr>
              <th>Metric</th>
              <th>Value</th>
              <th>Status</th>
              <th>Sample</th>
              <th>Note</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="metric in stage.data.metrics" :key="metric.metric_id">
              <td class="llm-metric-label" data-label="Metric">{{ metric.label }}</td>
              <td class="llm-metric-value" data-label="Value">{{ metric.display }}</td>
              <td data-label="Status">
                <span class="llm-status" :class="statusClass(metric.status)">
                  {{ metric.status }}
                </span>
              </td>
              <td data-label="Sample">{{ metric.sample_n }}</td>
              <td class="llm-note" data-label="Note">{{ metric.note }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <p v-if="stage.data.audit_summary" class="llm-audit">
        Audit: {{ stage.data.audit_summary.cases }} cases ·
        {{ stage.data.audit_summary.flagged_fields_total }} FLAGGED fields ·
        {{ stage.data.audit_summary.validation_messages_total }} validation messages.
        <span>{{ stage.data.audit_summary.note }}</span>
      </p>

      <p class="llm-source">{{ stage.data.source }}</p>

      <p v-if="stage.key === 'summary'" class="llm-gate-bridge">
        Below: Task 17C engineering gates. These are separate from the Summary content metrics above and are not a clinical validation.
      </p>

      <SummaryQualityPanel v-if="stage.key === 'summary'" />
    </section>

    <details class="llm-limits">
      <summary>Data sources, samples & limitations</summary>
      <p>{{ data.source }}</p>
      <ul>
        <li v-for="(item, i) in data.limitations" :key="i">{{ item }}</li>
      </ul>
    </details>
  </section>
</template>

<script setup>
import SummaryQualityPanel from './SummaryQualityPanel.vue'
import fixture from '../dev/llmEvaluationFixture.json'

const data = fixture
const stageList = ['pass_a', 'pass_b', 'summary'].map((key) => ({
  key,
  data: data.stages[key],
}))

function statusClass(status) {
  return {
    PASS: 'status-pass',
    WARNING: 'status-warning',
    BLOCKED: 'status-blocked',
    NOT_EVALUABLE: 'status-na',
    DATA_NOT_AVAILABLE: 'status-data',
    INFO: 'status-info',
  }[status] || 'status-na'
}
</script>

<style scoped>
.llm-eval-panel {
  margin: 18px 0;
  padding: 18px 20px;
  border: 1px solid #d8e2ec;
  border-radius: 14px;
  background: #ffffff;
}

.llm-eval-head {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  align-items: flex-start;
  border-bottom: 1px solid #edf2f6;
  padding-bottom: 14px;
}

.llm-eval-eyebrow {
  color: #1565c0;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.12em;
}

.llm-eval-head h3 {
  margin: 4px 0;
  color: #1c2b36;
}

.llm-eval-sub {
  margin: 0;
  color: #37474f;
  font-size: 13px;
  font-weight: 600;
}

.llm-eval-sub-zh {
  margin: 4px 0 0;
  color: #607d8b;
  font-size: 12px;
}

.llm-eval-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.llm-chip {
  padding: 3px 8px;
  border-radius: 999px;
  background: #eef4fb;
  color: #455a64;
  font-size: 10px;
  font-weight: 700;
  white-space: nowrap;
}

.llm-eval-callout {
  margin: 12px 0;
  padding: 10px 12px;
  border-left: 3px solid #1565c0;
  background: #f5faff;
  color: #455a64;
  font-size: 12px;
  line-height: 1.55;
}

.llm-overview {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin: 12px 0;
}

.llm-overview-item {
  border: 1px solid #e4ebf1;
  border-radius: 10px;
  padding: 10px 12px;
  background: #ffffff;
}

.llm-overview-index {
  color: #90a4ae;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.08em;
}

.llm-overview-item b {
  display: block;
  margin-top: 2px;
  color: #263238;
  font-size: 12px;
}

.llm-overview-item p {
  margin: 4px 0;
  color: #546e7a;
  font-size: 11px;
  line-height: 1.4;
}

.llm-overview-item small {
  color: #78909c;
  font-size: 10px;
}

.llm-legend {
  display: flex;
  gap: 8px 12px;
  flex-wrap: wrap;
  align-items: baseline;
  margin: 10px 0 2px;
  padding: 9px 11px;
  border-radius: 8px;
  background: #fafcfd;
  border: 1px solid #edf2f6;
  color: #607d8b;
  font-size: 10px;
}

.llm-legend strong {
  color: #455a64;
  font-size: 11px;
}

.llm-legend-item {
  display: inline-flex;
  gap: 4px;
  align-items: center;
}

.llm-stage {
  margin: 16px 0;
  padding: 14px;
  border: 1px solid #e4ebf1;
  border-radius: 12px;
  background: #fbfdff;
}

.llm-stage-question {
  margin: 4px 0 0;
  color: #546e7a;
  font-size: 12px;
  max-width: 720px;
}

.llm-scope-note {
  margin: 9px 0 0;
  padding: 6px 8px;
  border-radius: 6px;
  background: #f3f7fa;
  color: #607d8b;
  font-size: 11px;
}

.llm-run-note {
  margin: 6px 0 0;
  color: #b26a00;
  font-size: 11px;
}

.llm-gate-bridge {
  margin: 14px 0 0;
  padding-top: 10px;
  border-top: 1px dashed #d7e2ec;
  color: #607d8b;
  font-size: 12px;
}

.llm-stage {
  margin: 16px 0;
  padding: 14px;
  border: 1px solid #e4ebf1;
  border-radius: 12px;
  background: #fbfdff;
}

.llm-stage-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
  flex-wrap: wrap;
}

.llm-stage-kicker {
  color: #607d8b;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.llm-stage h4 {
  margin: 3px 0 0;
  color: #263238;
}

.llm-stage-meta {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  color: #607d8b;
  font-size: 11px;
}

.llm-meta-item {
  padding: 2px 6px;
  border-radius: 5px;
  background: #f2f6f9;
}

.llm-table-wrap {
  margin-top: 10px;
  border: 1px solid #e4ebf1;
  border-radius: 8px;
  background: #ffffff;
  overflow: hidden;
}

.llm-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.llm-table th,
.llm-table td {
  padding: 8px;
  border-bottom: 1px solid #edf2f6;
  text-align: left;
  vertical-align: top;
}

.llm-table th {
  color: #607d8b;
  background: #f7fafc;
  font-size: 10px;
  letter-spacing: 0.05em;
  text-transform: uppercase;
}

.llm-metric-label {
  color: #37474f;
  font-weight: 700;
  min-width: 150px;
}

.llm-metric-value {
  color: #1c2b36;
  font-weight: 700;
  white-space: nowrap;
}

.llm-note {
  color: #78909c;
  min-width: 220px;
}

.llm-status {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 800;
  white-space: nowrap;
}

.status-pass { background: #e8f5e9; color: #2e7d32; }
.status-warning { background: #fff8e1; color: #b26a00; }
.status-blocked { background: #ffebee; color: #c62828; }
.status-na { background: #eceff1; color: #546e7a; }
.status-data { background: #f3e5f5; color: #6a1b9a; }
.status-info { background: #e3f2fd; color: #1565c0; }

.llm-audit,
.llm-source {
  margin: 9px 0 0;
  color: #607d8b;
  font-size: 11px;
}

.llm-audit span {
  display: block;
  color: #78909c;
  margin-top: 2px;
}

.llm-limits {
  margin-top: 12px;
  color: #607d8b;
  font-size: 12px;
}

.llm-limits summary {
  cursor: pointer;
  font-weight: 700;
  color: #455a64;
}

@media (max-width: 760px) {
  .llm-eval-head { flex-direction: column; }
  .llm-eval-chips { justify-content: flex-start; }
  .llm-overview { grid-template-columns: 1fr; }

  .llm-table thead { display: none; }
  .llm-table,
  .llm-table tbody,
  .llm-table tr,
  .llm-table td { display: block; width: 100%; }
  .llm-table tr {
    padding: 8px 0;
    border-bottom: 1px solid #e4ebf1;
  }
  .llm-table tr:last-child { border-bottom: 0; }
  .llm-table td {
    display: grid;
    grid-template-columns: 92px 1fr;
    gap: 8px;
    padding: 4px 8px;
    border: 0;
  }
  .llm-table td::before {
    content: attr(data-label);
    color: #78909c;
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .llm-metric-label,
  .llm-note { min-width: 0; }
  .llm-metric-value { white-space: normal; }
}
</style>
