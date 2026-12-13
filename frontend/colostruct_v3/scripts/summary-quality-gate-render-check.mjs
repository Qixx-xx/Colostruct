/**
 * SSR render check for the sanitized Summary Quality Gate fixture.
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
  const mod = await server.ssrLoadModule('/src/components/SummaryQualityPanel.vue')
  const html = await renderToString(createSSRApp(mod.default))
  assert.ok(html.includes('Summary Quality Gate'))
  assert.ok(html.includes('Engineering quality checks'))
  assert.ok(html.includes('WARNING'))
  assert.ok(html.includes('NOT_EVALUABLE'))
  assert.ok(html.includes('Task 15B-R2'))
  assert.ok(html.includes('Task 17A'))
  assert.ok(html.includes('Hard failures'))
  assert.ok(html.includes('Warnings'))
  assert.ok(html.includes('H1'))
  assert.ok(html.includes('W1'))
  assert.ok(html.includes('same case'))
  assert.ok(!html.includes('apopulia'))
  console.log('✓ SummaryQualityPanel SSR checks passed')
} finally {
  await server.close()
}
