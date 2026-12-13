/**
 * Contract checks for the filtering demo payload.
 *
 * This is intentionally separate from selfcheck.mjs so the legacy UI contract
 * fixture can stay frozen while the video demo exercises every audit branch.
 */
import assert from 'node:assert/strict'
import demo from '../src/dev/demoPayload.json' with { type: 'json' }
import { displayMessage } from '../src/labels.js'
import { blockingFields, exportBlockers, resolveExportBlockers } from '../src/transcript.js'

const fields = demo.fields
const statuses = Object.values(fields).map((f) => f.status)

assert.equal(Object.keys(fields).length, 15)
assert.equal(statuses.filter((s) => s === 'populated').length, 6)
assert.equal(statuses.filter((s) => s === 'flagged').length, 8)
assert.equal(statuses.filter((s) => s === 'absent').length, 1)
assert.equal(demo.has_block, true)
assert.equal(demo.audio_url, '')
assert.equal(demo.override_logs.length, 3)

const severe = Object.entries(fields)
  .filter(([, f]) => String(f.validation_msg || '').includes('严重冲突'))
  .map(([k]) => k)
assert.deepEqual(severe.sort(), ['perineural_invasion', 'tumour_perforation'])

const envelope = {
  diagnosis: { status: 'success', data: demo },
  macro: { status: 'not_uploaded', data: null },
  micro: { status: 'not_uploaded', data: null },
}
const baseBlockers = exportBlockers(envelope)
assert.equal(baseBlockers.blocked, true)
assert.deepEqual(blockingFields(envelope).sort(), severe.sort())
assert.equal(
  resolveExportBlockers(envelope, { acknowledged: false, fields: [] }).blocked,
  true,
)
assert.equal(
  resolveExportBlockers(envelope, {
    acknowledged: true,
    fields: [severe[0]],
  }).blocked,
  true,
)
assert.equal(
  resolveExportBlockers(envelope, {
    acknowledged: true,
    fields: severe,
  }).blocked,
  false,
)
const serviceFailure = {
  ...envelope,
  macro: { status: 'failed', data: null },
}
assert.equal(
  resolveExportBlockers(serviceFailure, {
    acknowledged: true,
    fields: severe,
  }).blocked,
  true,
)

const allMessages = Object.values(fields)
  .map((f) => String(f.validation_msg || ''))
  .join('；')

for (const expected of [
  '证据缺失：字段有值但未提供任何证据',
  '证据匹配失败：原文片段中未找到该引用',
  '证据匹配失败：转写文本中不存在该 segment_id',
  '证据匹配失败：LLM 不应生成 start/end 时间戳',
  '值校验失败：引用未支持值中的核心词',
  '值校验失败：值中的数字与引用不一致',
  '值校验失败：值与引用的否定/肯定极性相反',
  'AI生成结果存在严重冲突，需要重点关注：值与引用的否定/肯定极性相反',
  'AI生成结果存在严重冲突，需要重点关注：相邻上下文与字段极性相反',
  '未引用冲突：转写文本中存在与字段相关但未引用的陈述',
  '时序异常：覆盖动作的时间顺序错误',
  '时序异常：覆盖动作的证据无法定位',
]) {
  assert.ok(allMessages.includes(expected), `missing message: ${expected}`)
}

// Combined Chinese messages must be translated into readable English.
const combined = fields.tumour_perforation.validation_msg
const translated = displayMessage(combined)
assert.ok(translated.includes('severe conflict'))
assert.ok(translated.includes('polarity'))
assert.ok(!translated.includes('值校验失败'))

const idx = {}
for (const [field, fd] of Object.entries(fields)) {
  for (const ev of fd.evidence || []) {
    ;(idx[ev.segment_id] ||= []).push(field)
  }
}
assert.ok(idx['seg-001'].includes('tumour_site'))
assert.ok(idx['seg-008'].includes('proximal_and_distal_margins'))
assert.ok(idx['seg-009'].includes('circumferential_margin'))

// The positive override is present and later than the old evidence.
const override = demo.override_logs.find((o) => o.field_name === 'circumferential_margin')
assert.ok(override)
assert.ok(override.new_evidence.start > override.old_evidence.start)

console.log('✓ filtering demo checks passed')
console.log(`  fields=${Object.keys(fields).length} populated=6 flagged=8 absent=1`)
console.log(`  severe=${severe.join(',')} has_block=${demo.has_block}`)
