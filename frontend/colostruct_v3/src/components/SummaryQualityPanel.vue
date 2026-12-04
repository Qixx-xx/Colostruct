<template>
  <section class="quality-gate-panel">
    <header class="qg-head">
      <div>
        <div class="qg-eyebrow">PHASE 3 · SUMMARY V2</div>
        <h3>Summary Quality Gate</h3>
        <p class="qg-sub">
          Engineering quality checks — not clinical accuracy or clinical validation.
        </p>
        <p class="qg-sub-zh">
          工程结构 / 来源追溯 / 风险提示，不代表医学准确率或临床验证通过。
        </p>
      </div>
      <div class="qg-badges">
        <span class="qg-chip">{{ data.is_fixture ? 'SANITIZED HISTORICAL FIXTURE' : 'LIVE RESULT' }}</span>
        <span class="qg-chip">{{ data.case_group }}</span>
      </div>
    </header>

    <div class="qg-run-tabs">
      <button
        v-for="run in data.runs"
        :key="run.run_id"
        class="qg-run-tab"
        :class="{ active: run.run_id === selectedRunId }"
        @click="selectedRunId = run.run_id"
      >
        {{ run.label }}
      </button>
    </div>

    <template v-if="selectedRun">
      <section class="qg-overview">
        <div class="qg-overall" :class="statusClass(selectedRun.overall_status)">
          <span class="qg-overall-label">Overall</span>
          <b>{{ selectedRun.overall_status }}</b>
          <span class="qg-overall-note">{{ scopeNote }}</span>
        </div>
        <div class="qg-counter-grid">
          <div class="qg-counter">
            <span>Total checks</span>
            <b>{{ selectedRun.checked_items.total }}</b>
          </div>
          <div class="qg-counter qg-pass">
            <span>PASS</span>
            <b>{{ selectedRun.checked_items.pass }}</b>
          </div>
          <div class="qg-counter qg-warning">
            <span>WARNING</span>
            <b>{{ selectedRun.checked_items.warning }}</b>
          </div>
          <div class="qg-counter qg-blocked">
            <span>BLOCKED</span>
            <b>{{ selectedRun.checked_items.blocked }}</b>
          </div>
          <div class="qg-counter qg-na">
            <span>NOT_EVALUABLE</span>
            <b>{{ selectedRun.checked_items.not_evaluable }}</b>
          </div>
        </div>
      </section>

      <section class="qg-risks">
        <article>
          <h4>Hard failures</h4>
          <p>{{ selectedRun.hard_failure_count }}</p>
        </article>
        <article>
          <h4>Warnings</h4>
          <p>{{ selectedRun.warning_count }}</p>
          <small>Warning count is not a medical error rate.</small>
        </article>
        <article>
          <h4>NOT_EVALUABLE</h4>
          <p>{{ selectedRun.not_evaluable_count }}</p>
          <small>Not PASS; not a zero score.</small>
        </article>
      </section>

      <section class="qg-gates">
        <h4>Gate details</h4>
        <div class="qg-table-wrap">
          <table class="qg-table">
            <thead>
              <tr>
                <th>Gate</th>
                <th>Category</th>
                <th>Status</th>
                <th>Message</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in selectedRun.gate_results" :key="item.gate_id">
                <td class="qg-id">{{ item.gate_id }}</td>
                <td>{{ item.category }}</td>
                <td>
                  <span class="qg-status" :class="statusClass(item.status)">
                    {{ item.status }}
                  </span>
                </td>
                <td>{{ item.message }}</td>
                <td class="qg-reason">{{ item.reason || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <details class="qg-limits">
        <summary>Data source & limitations</summary>
        <p>{{ data.source }}</p>
        <ul>
          <li v-for="(item, i) in data.limitations" :key="i">{{ item }}</li>
        </ul>
      </details>
    </template>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'
import fixture from '../dev/summaryQualityGateFixture.json'

const data = fixture
const selectedRunId = ref(data.runs[0]?.run_id || '')
const selectedRun = computed(() => data.runs.find((run) => run.run_id === selectedRunId.value) || null)
const scopeNote = computed(() =>
  selectedRun.value ? `${selectedRun.value.case_group} · ${selectedRun.value.run_scope}` : '',
)

function statusClass(status) {
  return {
    PASS: 'status-pass',
    WARNING: 'status-warning',
    BLOCKED: 'status-blocked',
    NOT_EVALUABLE: 'status-na',
  }[status] || 'status-na'
}
</script>

<style scoped>
.quality-gate-panel {
  margin: 18px 0;
  padding: 18px 20px;
  border: 1px solid #d8e2ec;
  border-radius: 14px;
  background: #ffffff;
}

.qg-head {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  align-items: flex-start;
  border-bottom: 1px solid #edf2f6;
  padding-bottom: 14px;
}

.qg-eyebrow {
  color: #1565c0;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.12em;
}

.qg-head h3 {
  margin: 4px 0 4px;
  color: #1c2b36;
}

.qg-sub {
  margin: 0;
  color: #37474f;
  font-size: 13px;
  font-weight: 600;
}

.qg-sub-zh {
  margin: 4px 0 0;
  color: #607d8b;
  font-size: 12px;
}

.qg-badges {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.qg-chip {
  padding: 3px 8px;
  border-radius: 999px;
  background: #eef4fb;
  color: #455a64;
  font-size: 10px;
  font-weight: 700;
  white-space: nowrap;
}

.qg-run-tabs {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin: 14px 0;
}

.qg-run-tab {
  border: 1px solid #d7e2ec;
  border-radius: 8px;
  padding: 7px 10px;
  background: #f8fbfd;
  color: #455a64;
  font-size: 12px;
  cursor: pointer;
}

.qg-run-tab.active {
  border-color: #1565c0;
  background: #e3f2fd;
  color: #0d47a1;
  font-weight: 700;
}

.qg-overview {
  display: grid;
  grid-template-columns: minmax(190px, 0.7fr) 2fr;
  gap: 12px;
  align-items: stretch;
}

.qg-overall {
  border-radius: 12px;
  padding: 14px;
  border: 1px solid #dfe7ef;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.qg-overall b {
  font-size: 1.45rem;
}

.qg-overall-label {
  color: #607d8b;
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.08em;
}

.qg-overall-note {
  color: #607d8b;
  font-size: 11px;
  margin-top: 5px;
}

.status-pass { border-top: 4px solid #2e7d32; }
.status-warning { border-top: 4px solid #f9a825; }
.status-blocked { border-top: 4px solid #c62828; }
.status-na { border-top: 4px solid #546e7a; }

.qg-counter-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
}

.qg-counter {
  border: 1px solid #e4ebf1;
  border-radius: 10px;
  padding: 10px;
  background: #fbfdff;
}

.qg-counter span {
  display: block;
  color: #607d8b;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.04em;
}

.qg-counter b {
  display: block;
  margin-top: 4px;
  color: #1c2b36;
  font-size: 1.25rem;
}

.qg-pass b { color: #2e7d32; }
.qg-warning b { color: #b26a00; }
.qg-blocked b { color: #c62828; }
.qg-na b { color: #546e7a; }

.qg-risks {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin: 12px 0;
}

.qg-risks article {
  border: 1px solid #e4ebf1;
  border-radius: 10px;
  padding: 10px 12px;
  background: #fbfdff;
}

.qg-risks h4 {
  margin: 0;
  color: #455a64;
  font-size: 12px;
}

.qg-risks p {
  margin: 3px 0;
  font-size: 1.3rem;
  font-weight: 700;
  color: #1c2b36;
}

.qg-risks small {
  color: #78909c;
  font-size: 11px;
}

.qg-gates h4 {
  margin: 10px 0 8px;
  color: #37474f;
}

.qg-table-wrap {
  overflow-x: auto;
  border: 1px solid #e4ebf1;
  border-radius: 10px;
}

.qg-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.qg-table th,
.qg-table td {
  padding: 8px 9px;
  text-align: left;
  border-bottom: 1px solid #edf2f6;
  vertical-align: top;
}

.qg-table th {
  color: #607d8b;
  background: #f7fafc;
  font-size: 10px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.qg-id {
  font-weight: 700;
  color: #37474f;
  white-space: nowrap;
}

.qg-reason {
  color: #78909c;
  min-width: 160px;
}

.qg-status {
  display: inline-block;
  border-radius: 999px;
  padding: 2px 7px;
  font-size: 10px;
  font-weight: 800;
  border-top: 0;
}

.qg-status.status-pass { background: #e8f5e9; color: #2e7d32; }
.qg-status.status-warning { background: #fff8e1; color: #b26a00; }
.qg-status.status-blocked { background: #ffebee; color: #c62828; }
.qg-status.status-na { background: #eceff1; color: #546e7a; }

.qg-limits {
  margin-top: 12px;
  color: #607d8b;
  font-size: 12px;
}

.qg-limits summary {
  cursor: pointer;
  font-weight: 700;
  color: #455a64;
}

@media (max-width: 900px) {
  .qg-overview { grid-template-columns: 1fr; }
  .qg-counter-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

@media (max-width: 600px) {
  .qg-head { flex-direction: column; }
  .qg-badges { justify-content: flex-start; }
  .qg-counter-grid, .qg-risks { grid-template-columns: 1fr 1fr; }
}
</style>
