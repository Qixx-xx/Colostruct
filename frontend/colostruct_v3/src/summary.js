// Summary v2 data adapters. Pure functions; safe for Node selfcheck and Vue.
import { FIELD_LABELS } from './labels.js'

export const SUMMARY_V2_SCHEMA = 'generated_report/v2'

export function summaryVersion(data) {
  return data?.schema_version === SUMMARY_V2_SCHEMA ? 'v2' : 'v1'
}

export function isSummaryV2(data) {
  return summaryVersion(data) === 'v2'
}

export function summaryNarrativeSections(data) {
  if (!data) return []
  if (!isSummaryV2(data)) return Array.isArray(data.sections) ? data.sections : []
  return [
    data.case_summary,
    data.macroscopic_findings,
    data.microscopic_findings,
    data.integrated_diagnosis,
  ].filter(Boolean)
}

export function summaryStructuredFields(data) {
  const fields = data?.structured_diagnosis?.fields || {}
  return Object.entries(FIELD_LABELS).map(([key, label]) => {
    const field = fields[key] || {}
    return {
      key,
      label,
      value: field.value ?? null,
      status: field.status || 'absent',
      evidence: Array.isArray(field.evidence) ? field.evidence : [],
      validation_msg: field.validation_msg ?? null,
    }
  })
}

export function summaryProvenance(data, heading) {
  const map = data?.section_provenance
  if (map && typeof map === 'object') {
    if (map[heading]) return map[heading]
    // Tolerate a list of provenance records.
    if (Array.isArray(map)) {
      const item = map.find((entry) => entry?.heading === heading)
      if (item?.source) return item.source
    }
  }
  if (heading === 'Structured Diagnosis') {
    return data?.structured_diagnosis?.provenance || 'deterministic_audited_extraction'
  }
  const direct = {
    'Macroscopic Findings': data?.macroscopic_findings,
    'Microscopic Findings': data?.microscopic_findings,
    'Integrated Diagnosis / Conclusion': data?.integrated_diagnosis,
    'Case Summary': data?.case_summary,
  }[heading]
  return direct?.provenance || null
}

export function summaryStatusText(status, L) {
  if (status === 'populated') return L.summary_status_populated
  if (status === 'flagged') return L.summary_status_flagged
  if (status === 'absent') return L.summary_status_absent
  return status || L.summary_status_absent
}

export function summaryFieldValue(field, L) {
  if (field?.status === 'absent') return L.summary_absent_value
  if (field?.value != null && String(field.value).trim()) return String(field.value)
  return L.summary_absent_value
}

export function summaryProvenanceText(source, L) {
  if (source === 'generated_by_model') return L.summary_prov_generated
  if (source === 'source_text_fallback') return L.summary_prov_fallback
  if (source === 'assembled_from_audited_fields') return L.summary_prov_assembled
  if (source === 'deterministic_audited_extraction') return L.summary_prov_deterministic
  return source || L.summary_prov_unknown
}

export function isFallbackProvenance(source) {
  return source === 'source_text_fallback'
}
