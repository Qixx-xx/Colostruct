/**
 * SSR render check for SummaryReport v2.
 * No network/model calls; Vite is used only to compile the SFC.
 */
import assert from 'node:assert/strict'
import { createServer } from 'vite'
import { createSSRApp } from 'vue'
import { renderToString } from '@vue/server-renderer'

import { FIELD_LABELS } from '../src/labels.js'

function makeData({ includeCase = false, fallback = false } = {}) {
  const keys = Object.keys(FIELD_LABELS)
  const fields = Object.fromEntries(
    keys.map((key, i) => [
      key,
      {
        value: i === 0 ? 'sigmoid colon' : i === 1 ? null : `value-${key}`,
        status: i === 0 ? 'populated' : i === 1 ? 'absent' : 'flagged',
        evidence: i === 0 ? [{ segment_id: 'diagnosis:seg-001', quote: 'sigmoid colon' }] : [],
        validation_msg: i === 2 ? 'needs review' : null,
      },
    ]),
  )
  const section = (heading, body, ids) => ({
    heading,
    body,
    source_segment_ids: ids,
    field_keys: [],
    uncertainty: null,
  })
  return {
    schema_version: 'generated_report/v2',
    title: 'V2 render report',
    structured_diagnosis: { fields, provenance: 'deterministic_audited_extraction' },
    macroscopic_findings: section('Macroscopic Findings', 'Macro model body', ['macro:seg-001']),
    microscopic_findings: section('Microscopic Findings', 'Micro fallback body', ['micro:seg-001']),
    integrated_diagnosis: section('Integrated Diagnosis / Conclusion', 'Integrated body', ['diagnosis:seg-001']),
    case_summary: includeCase ? section('Case Summary', 'Case body', ['diagnosis:seg-001']) : null,
    section_provenance: {
      'Macroscopic Findings': 'generated_by_model',
      'Microscopic Findings': fallback ? 'source_text_fallback' : 'generated_by_model',
      'Integrated Diagnosis / Conclusion': 'generated_by_model',
      ...(includeCase ? { 'Case Summary': 'generated_by_model' } : {}),
    },
    sections: [],
    missing_information: ['grade'],
    conflicts: ['source conflict'],
  }
}

async function render(report) {
  const server = await createServer({
    root: process.cwd(),
    appType: 'custom',
    server: { middlewareMode: true },
    logLevel: 'error',
  })
  try {
    const mod = await server.ssrLoadModule('/src/components/SummaryReport.vue')
    return await renderToString(createSSRApp(mod.default, { report }))
  } finally {
    await server.close()
  }
}

const v2 = await render({
  status: 'success',
  data: makeData({ includeCase: false, fallback: true }),
})
assert.ok(v2.includes('Structured Diagnosis'))
assert.ok(v2.includes('Macroscopic Findings'))
assert.ok(v2.includes('Microscopic Findings'))
assert.ok(v2.includes('Integrated Diagnosis / Conclusion'))
assert.ok(!v2.includes('Case Summary'))
assert.ok(v2.includes('Source-text fallback (not a model summary)'))
assert.ok(v2.includes('Not Mentioned'))
assert.ok(v2.includes('Flagged / uncertain'))
assert.ok(v2.includes('diagnosis:seg-001'))
assert.ok(v2.includes('grade'))
assert.ok(v2.includes('source conflict'))

const withCase = await render({
  status: 'success',
  data: makeData({ includeCase: true }),
})
assert.ok(withCase.includes('Case Summary'))

const v1 = await render({
  status: 'success',
  data: {
    schema_version: 'generated_report/v1',
    title: 'V1 report',
    sections: [{ heading: 'Case Summary', body: 'legacy body', source_segment_ids: ['seg-001'] }],
    missing_information: [],
    conflicts: [],
  },
})
assert.ok(v1.includes('legacy body'))
assert.ok(v1.includes('Legacy summary (v1)'))
assert.ok(!v1.includes('Structured Diagnosis'))

console.log('✓ SummaryReport v2 SSR checks passed')
