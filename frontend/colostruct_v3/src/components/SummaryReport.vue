<template>
  <section class="summary-panel">
    <h3 class="summary-heading">🧾 {{ L.summary_title }}</h3>

    <p v-if="status === 'not_requested'" class="summary-info">
      {{ L.summary_not_requested }}
    </p>

    <p v-else-if="status === 'failed'" class="summary-error">
      🚨 {{ L.summary_failed }}<span v-if="report.error"> {{ report.error }}</span>
    </p>

    <template v-else-if="status === 'success' && data">
      <p class="summary-watermark">{{ L.summary_schema_example }}</p>
      <h2 class="summary-title">{{ data.title }}</h2>

      <template v-if="isV2">
        <p class="summary-badge">{{ L.summary_v2_badge }}</p>

        <section class="summary-structured">
          <h4>{{ L.summary_structured_diagnosis }}</h4>
          <p class="summary-caption">{{ L.summary_structured_note }}</p>

          <article v-for="field in structuredFields" :key="field.key" class="summary-field">
            <div class="summary-field-head">
              <strong>{{ field.label }}</strong>
              <span class="summary-status" :class="`status-${field.status}`">
                {{ statusText(field.status) }}
              </span>
            </div>
            <p class="summary-field-value">{{ fieldValue(field) }}</p>
            <p v-if="field.evidence.length" class="summary-evidence">
              {{ evidenceText(field) }}
            </p>
            <p v-if="field.validation_msg" class="summary-field-audit">
              {{ L.summary_field_validation(String(field.validation_msg)) }}
            </p>
          </article>
        </section>

        <article
          v-for="(section, i) in narrativeSections"
          :key="`${section.heading}-${i}`"
          class="summary-section"
        >
          <h4>{{ section.heading }}</h4>
          <p class="summary-provenance" :class="{ 'prov-fallback': isFallback(section.heading) }">
            {{ L.summary_provenance(provenanceText(section.heading)) }}
          </p>
          <p>{{ section.body }}</p>
          <p v-if="section.source_segment_ids?.length" class="summary-caption">
            {{ L.summary_sources(section.source_segment_ids.join(', ')) }}
          </p>
          <p v-if="section.uncertainty" class="summary-uncertainty">
            {{ L.summary_uncertainty(section.uncertainty) }}
          </p>
        </article>
      </template>

      <template v-else>
        <p class="summary-legacy">{{ L.summary_legacy_v1 }}</p>
        <article v-for="(section, i) in legacySections" :key="`${section.heading}-${i}`" class="summary-section">
          <h4>{{ section.heading }}</h4>
          <p>{{ section.body }}</p>
          <p v-if="section.source_segment_ids?.length" class="summary-caption">
            {{ L.summary_sources(section.source_segment_ids.join(', ')) }}
          </p>
          <p v-if="section.uncertainty" class="summary-uncertainty">
            {{ L.summary_uncertainty(section.uncertainty) }}
          </p>
        </article>
      </template>

      <div v-if="data.missing_information?.length" class="summary-list">
        <h4>{{ L.summary_missing }}</h4>
        <ul>
          <li v-for="(item, i) in data.missing_information" :key="i">{{ item }}</li>
        </ul>
      </div>

      <div v-if="data.conflicts?.length" class="summary-list summary-conflicts">
        <h4>{{ L.summary_conflicts }}</h4>
        <ul>
          <li v-for="(item, i) in data.conflicts" :key="i">{{ item }}</li>
        </ul>
      </div>
    </template>

    <p v-else class="summary-info">{{ L.summary_not_requested }}</p>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import { L } from '../labels.js'
import {
  isFallbackProvenance,
  isSummaryV2,
  summaryFieldValue,
  summaryNarrativeSections,
  summaryProvenance,
  summaryProvenanceText,
  summaryStatusText,
  summaryStructuredFields,
} from '../summary.js'

const props = defineProps({
  report: { type: Object, default: null },
})

const status = computed(() => props.report?.status || 'not_requested')
const data = computed(() => props.report?.data || null)
const isV2 = computed(() => isSummaryV2(data.value))
const structuredFields = computed(() => summaryStructuredFields(data.value))
const narrativeSections = computed(() => summaryNarrativeSections(data.value))
const legacySections = computed(() => (Array.isArray(data.value?.sections) ? data.value.sections : []))

function statusText(value) {
  return summaryStatusText(value, L)
}

function fieldValue(field) {
  return summaryFieldValue(field, L)
}

function provenanceText(heading) {
  return summaryProvenanceText(summaryProvenance(data.value, heading), L)
}

function isFallback(heading) {
  return isFallbackProvenance(summaryProvenance(data.value, heading))
}

function evidenceText(field) {
  const parts = (field.evidence || []).map((ev) => {
    const sid = ev.segment_id || 'unknown'
    const quote = ev.quote ? ` — ${ev.quote}` : ''
    return `${sid}${quote}`
  })
  return L.summary_evidence(parts.join('; '))
}
</script>

<style scoped>
.summary-panel {
  border: 1px solid #d7e3ea;
  border-radius: 8px;
  background: #f8fbfd;
  padding: 16px;
  margin-top: 18px;
}

.summary-heading {
  margin: 0 0 10px;
  color: #00695c;
}

.summary-title {
  margin: 8px 0 14px;
  font-size: 1.1rem;
  color: #263238;
}

.summary-badge {
  display: inline-block;
  margin: 0 0 10px;
  padding: 2px 8px;
  border-radius: 10px;
  background: #e0f2f1;
  color: #00695c;
  font-size: 12px;
}

.summary-structured {
  margin: 14px 0;
  padding: 12px;
  border: 1px solid #dce9ef;
  border-radius: 8px;
  background: #ffffff;
}

.summary-field {
  padding: 8px 0;
  border-bottom: 1px solid #edf3f6;
}

.summary-field:last-child {
  border-bottom: 0;
}

.summary-field-head {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  align-items: baseline;
}

.summary-status {
  flex: 0 0 auto;
  font-size: 12px;
  padding: 1px 7px;
  border-radius: 9px;
  background: #eceff1;
  color: #455a64;
}

.summary-status.status-populated {
  background: #e8f5e9;
  color: #2e7d32;
}

.summary-status.status-absent {
  background: #f5f5f5;
  color: #616161;
}

.summary-status.status-flagged {
  background: #fff8e1;
  color: #b26a00;
}

.summary-field-value {
  margin: 4px 0;
  color: #263238;
}

.summary-evidence {
  margin: 3px 0;
  font-size: 12px;
  color: #607d8b;
  overflow-wrap: anywhere;
}

.summary-field-audit {
  margin: 3px 0;
  font-size: 12px;
  color: #b26a00;
}

.summary-section {
  margin: 14px 0;
  padding-bottom: 10px;
  border-bottom: 1px solid #e3edf2;
}

.summary-section h4 {
  margin: 0 0 5px;
  color: #37474f;
}

.summary-section p {
  margin: 4px 0;
  line-height: 1.45;
}

.summary-provenance {
  font-size: 12px;
  color: #00695c;
}

.summary-provenance.prov-fallback {
  color: #b26a00;
  font-weight: 600;
}

.summary-caption {
  font-size: 12px;
  color: #78909c;
}

.summary-uncertainty {
  color: #b26a00;
  font-size: 13px;
}

.summary-watermark {
  margin: 0;
  font-size: 12px;
  color: #78909c;
}

.summary-legacy {
  font-size: 12px;
  color: #78909c;
  margin: 0 0 8px;
}

.summary-info {
  color: #607d8b;
  margin: 5px 0;
}

.summary-error {
  color: #b71c1c;
  margin: 5px 0;
}

.summary-list {
  margin-top: 12px;
}

.summary-list h4 {
  margin: 0 0 4px;
}

.summary-list ul {
  margin: 0;
  padding-left: 20px;
}

.summary-conflicts {
  color: #8e2400;
}
</style>
