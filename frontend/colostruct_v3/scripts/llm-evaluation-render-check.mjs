/**
 * SSR render check for LLMEvaluationPanel + reusable SummaryQualityPanel.
 * No network/model calls; Vite only compiles the SFC.
 */
import assert from 'node:assert/strict'
import { createServer } from 'vite'
import { createSSRApp } from 'vue'
import { renderToString } from '@vue/server-renderer'

const server = await createServer({
  root: process.cwd(),
  appType: 'custom',
  server: { middlewareMode: true },
  logLevel: 'error',
})

try {
  const mod = await server.ssrLoadModule('/src/components/LLMEvaluationPanel.vue')
  const html = await renderToString(createSSRApp(mod.default))
  assert.ok(html.includes('LLM pipeline metrics'))
  assert.ok(html.includes('Pass A'))
  assert.ok(html.includes('Pass B'))
  assert.ok(html.includes('Summary v2'))
  assert.ok(html.includes('Gold: no'))
  assert.ok(html.includes('NOT_EVALUABLE'))
  assert.ok(html.includes('DATA_NOT_AVAILABLE'))
  assert.ok(html.includes('INFO'))
  assert.ok(html.includes('same 36800 case'))
  assert.ok(html.includes('independent cases: 1'))
  assert.ok(html.includes('Summary Quality Gate'))
  assert.ok(html.includes('SANITIZED OFFLINE FIXTURE'))
  assert.ok(html.includes('not clinical accuracy'))
  assert.ok(html.includes('not a clinical validation'))
  assert.ok(!html.includes('apopulia'))
  assert.ok(!html.includes('4.0 cm'))
  console.log('✓ LLMEvaluationPanel SSR checks passed')
} finally {
  await server.close()
}
