// ============================================================================
// export.js —— 生成 Markdown 文本和预览用的 HTML
// 对应：legacy_mvp/ui/export_panel.py 第 17-116 行
//
// 迁移说明：这里刻意保持"纯函数"，不碰任何界面。好处是导出的 Markdown
// 和 Streamlit 版逐字符一致，你可以直接把两边导出的 .md 拿去 diff 验证。
// ============================================================================

import { L, FIELD_LABELS } from './labels.js'
import {
  isFallbackProvenance,
  isSummaryV2,
  summaryFieldValue,
  summaryNarrativeSections,
  summaryProvenance,
  summaryProvenanceText,
  summaryStatusText,
  summaryStructuredFields,
} from './summary.js'

// export_panel.py:17-21
// 优先级：医生改过的值 > 后端给的值 > [Not Mentioned]
// 注意这里有个 legacy 行为被原样保留了：医生把输入框清空后，
// 导出会回退到后端原值，而不是导出空。见 MIGRATION_NOTES.md「已知遗留行为」。
export function getFieldValue(fname, fd, editedFields) {
  const edited = editedFields?.[fname]
  if (edited != null && String(edited).trim()) return String(edited).trim()
  if (fd?.value != null) return String(fd.value)
  return L.ph_not_mentioned
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function provenanceText(data, heading) {
  return summaryProvenanceText(summaryProvenance(data, heading), L)
}

function evidenceText(field) {
  return (field.evidence || [])
    .map((ev) => {
      const sid = ev.segment_id || 'unknown'
      return ev.quote ? `${sid} — ${ev.quote}` : sid
    })
    .join('; ')
}

function summaryV2Markdown(report) {
  const data = report.data || {}
  let md = `## 🧾 ${L.summary_title}\n\n`
  md += `> ${L.summary_schema_example}\n\n`
  md += `### ${data.title || L.summary_title}\n\n`
  md += `**${L.summary_v2_badge}**\n\n`
  md += `### ${L.summary_structured_diagnosis}\n\n*${L.summary_structured_note}*\n\n`
  for (const field of summaryStructuredFields(data)) {
    md += `#### ${field.label}\n`
    md += `- Status: ${summaryStatusText(field.status, L)}\n`
    md += `- Value: ${summaryFieldValue(field, L)}\n`
    const ev = evidenceText(field)
    if (ev) md += `- ${L.summary_evidence(ev)}\n`
    if (field.validation_msg) md += `- ${L.summary_field_validation(String(field.validation_msg))}\n`
    md += '\n'
  }
  for (const section of summaryNarrativeSections(data)) {
    const source = summaryProvenance(data, section.heading)
    md += `### ${section.heading}\n`
    md += `*${L.summary_provenance(provenanceText(data, section.heading))}*\n\n`
    if (isFallbackProvenance(source)) {
      md += `> ⚠️ ${L.summary_prov_fallback}\n\n`
    }
    md += `${section.body}\n\n`
    if (section.source_segment_ids?.length) {
      md += `*${L.summary_sources(section.source_segment_ids.join(', '))}*\n\n`
    }
    if (section.uncertainty) md += `> ${L.summary_uncertainty(section.uncertainty)}\n\n`
  }
  if (data.missing_information?.length) {
    md += `**${L.summary_missing}**\n`
    for (const item of data.missing_information) md += `- ${item}\n`
    md += '\n'
  }
  if (data.conflicts?.length) {
    md += `**${L.summary_conflicts}**\n`
    for (const item of data.conflicts) md += `- ${item}\n`
    md += '\n'
  }
  return md
}

function summaryV2Html(report) {
  const data = report.data || {}
  let html = `<h2 class="md-h2">🧾 ${escapeHtml(L.summary_title)}</h2>`
  html += `<p class="md-p"><i>${escapeHtml(L.summary_schema_example)}</i></p>`
  html += `<h3 class="md-h3">${escapeHtml(data.title || L.summary_title)}</h3>`
  html += `<p class="md-p"><strong>${escapeHtml(L.summary_v2_badge)}</strong></p>`
  html += `<h4 class="md-h3">${escapeHtml(L.summary_structured_diagnosis)}</h4>`
  html += `<p class="md-p" style="font-size:12px;color:#78909c;">${escapeHtml(L.summary_structured_note)}</p>`
  for (const field of summaryStructuredFields(data)) {
    html += `<div class="summary-field">`
    html += `<p class="md-p"><strong>${escapeHtml(field.label)}</strong> — ${escapeHtml(summaryStatusText(field.status, L))}</p>`
    html += `<p class="md-p">${escapeHtml(summaryFieldValue(field, L))}</p>`
    const ev = evidenceText(field)
    if (ev) html += `<p class="md-p" style="font-size:12px;color:#607d8b;">${escapeHtml(L.summary_evidence(ev))}</p>`
    if (field.validation_msg) {
      html += `<p class="md-p" style="font-size:12px;color:#b26a00;">${escapeHtml(L.summary_field_validation(String(field.validation_msg)))}</p>`
    }
    html += `</div>`
  }
  for (const section of summaryNarrativeSections(data)) {
    const source = summaryProvenance(data, section.heading)
    const fallback = isFallbackProvenance(source)
    html += `<h4 class="md-h3">${escapeHtml(section.heading)}</h4>`
    html += `<p class="md-p" style="font-size:12px;color:${fallback ? '#b26a00' : '#00695c'};"><strong>${escapeHtml(
      L.summary_provenance(provenanceText(data, section.heading)),
    )}</strong></p>`
    if (fallback) html += `<p class="md-p" style="color:#b26a00;">${escapeHtml(L.summary_prov_fallback)}</p>`
    html += `<p class="md-p">${escapeHtml(section.body)}</p>`
    if (section.source_segment_ids?.length) {
      html += `<p class="md-p" style="font-size:12px;color:#78909c;">${escapeHtml(
        L.summary_sources(section.source_segment_ids.join(', ')),
      )}</p>`
    }
    if (section.uncertainty) {
      html += `<p class="md-p" style="color:#b26a00;">${escapeHtml(L.summary_uncertainty(section.uncertainty))}</p>`
    }
  }
  if (data.missing_information?.length) {
    html += `<h4 class="md-h3">${escapeHtml(L.summary_missing)}</h4><ul>`
    for (const item of data.missing_information) html += `<li>${escapeHtml(item)}</li>`
    html += '</ul>'
  }
  if (data.conflicts?.length) {
    html += `<h4 class="md-h3">${escapeHtml(L.summary_conflicts)}</h4><ul>`
    for (const item of data.conflicts) html += `<li>${escapeHtml(item)}</li>`
    html += '</ul>'
  }
  return html
}

// Summary report is an optional, independent module from the backend.
function summaryMarkdown(payload) {
  const report = payload.summary_report || { status: 'not_requested', data: null }
  let md = `## 🧾 ${L.summary_title}\n\n`
  if (report.status === 'not_requested') {
    md += `*${L.summary_not_requested}*\n\n`
    return md
  }
  if (report.status === 'failed') {
    md += `*[Error: ${L.summary_failed}]*\n\n`
    return md
  }
  const data = report.data || {}
  if (isSummaryV2(data)) return summaryV2Markdown(report)
  md += `> ${L.summary_schema_example}\n\n`
  md += `### ${data.title || L.summary_title}\n\n`
  for (const section of data.sections || []) {
    md += `#### ${section.heading}\n${section.body}\n\n`
    if (section.source_segment_ids?.length) {
      md += `*${L.summary_sources(section.source_segment_ids.join(', '))}*\n\n`
    }
    if (section.uncertainty) {
      md += `> ${L.summary_uncertainty(section.uncertainty)}\n\n`
    }
  }
  if (data.missing_information?.length) {
    md += `**${L.summary_missing}**\n`
    for (const item of data.missing_information) md += `- ${item}\n`
    md += '\n'
  }
  if (data.conflicts?.length) {
    md += `**${L.summary_conflicts}**\n`
    for (const item of data.conflicts) md += `- ${item}\n`
    md += '\n'
  }
  return md
}

function summaryHtml(payload) {
  const report = payload.summary_report || { status: 'not_requested', data: null }
  let html = `<h2 class="md-h2">🧾 ${escapeHtml(L.summary_title)}</h2>`
  if (report.status === 'not_requested') {
    return html + `<p class="md-p">${escapeHtml(L.summary_not_requested)}</p>`
  }
  if (report.status === 'failed') {
    return html + `<p class="md-p" style="color:red;">${escapeHtml(L.summary_failed)}</p>`
  }
  const data = report.data || {}
  if (isSummaryV2(data)) return summaryV2Html(report)
  html += `<p class="md-p"><i>${escapeHtml(L.summary_schema_example)}</i></p>`
  html += `<h3 class="md-h3">${escapeHtml(data.title || L.summary_title)}</h3>`
  for (const section of data.sections || []) {
    html += `<h4 class="md-h3">${escapeHtml(section.heading)}</h4>`
    html += `<p class="md-p">${escapeHtml(section.body)}</p>`
    if (section.source_segment_ids?.length) {
      html += `<p class="md-p" style="font-size:12px;color:#78909c;">${escapeHtml(
        L.summary_sources(section.source_segment_ids.join(', ')),
      )}</p>`
    }
    if (section.uncertainty) {
      html += `<p class="md-p" style="color:#b26a00;">${escapeHtml(
        L.summary_uncertainty(section.uncertainty),
      )}</p>`
    }
  }
  if (data.missing_information?.length) {
    html += `<h4 class="md-h3">${escapeHtml(L.summary_missing)}</h4><ul>`
    for (const item of data.missing_information) html += `<li>${escapeHtml(item)}</li>`
    html += '</ul>'
  }
  if (data.conflicts?.length) {
    html += `<h4 class="md-h3">${escapeHtml(L.summary_conflicts)}</h4><ul>`
    for (const item of data.conflicts) html += `<li>${escapeHtml(item)}</li>`
    html += '</ul>'
  }
  return html
}

// export_panel.py:24-52
export function buildMarkdown(payload, editedFields, macroText, microText) {
  let md = `# ${L.doc_title}\n\n`

  md += '## 🩺 Diagnosis\n\n'
  const diag = payload.diagnosis
  if (diag.status === 'not_uploaded') {
    md += `*${L.not_uploaded}*\n\n`
  } else if (diag.status === 'failed') {
    md += `*[Error: ${L.service_failed}]*\n\n`
  } else {
    for (const [fname, fd] of Object.entries(diag.data.fields || {})) {
      const label = FIELD_LABELS[fname] || fname
      md += `### ${label}\n${getFieldValue(fname, fd, editedFields)}\n\n`
    }
  }

  md += '## 🔬 Pathological Section\n\n'

  md += '### Macro\n'
  if (payload.macro.status === 'not_uploaded') {
    md += `*${L.not_uploaded}*\n\n`
  } else if (payload.macro.status === 'failed') {
    md += `*[Error: ${L.service_failed}]*\n\n`
  } else {
    md += `${macroText}\n\n`
  }

  md += '### Micro\n'
  if (payload.micro.status === 'not_uploaded') {
    md += `*${L.not_uploaded}*\n\n`
  } else if (payload.micro.status === 'failed') {
    md += `*[Error: ${L.service_failed}]*\n\n`
  } else {
    md += `${microText}\n\n`
  }

  md += summaryMarkdown(payload)

  return md
}

// export_panel.py:83-116
// 注意：Streamlit 版是逐段拼 HTML 字符串再 st.markdown(unsafe_allow_html=True)，
// Vue 里用 v-html 渲染，所以所有用户可控文本都必须转义。
export function buildPreviewHtml(payload, editedFields, macroText, microText) {
  let html = '<div class="watermark-bg">'
  html += `<h1 class="md-h1">${escapeHtml(L.doc_title)}</h1>`

  html += '<h2 class="md-h2">🩺 Diagnosis</h2>'
  const diag = payload.diagnosis
  if (diag.status === 'not_uploaded') {
    html += `<p class="md-p" style="color:red;">${L.not_uploaded}</p>`
  } else if (diag.status === 'failed') {
    html += `<p class="md-p" style="color:red;">[Error: ${L.service_failed}]</p>`
  } else {
    for (const [fname, fd] of Object.entries(diag.data.fields || {})) {
      const label = FIELD_LABELS[fname] || fname
      html += `<h3 class="md-h3">${escapeHtml(label)}</h3>`
      html += `<p class="md-p">${escapeHtml(getFieldValue(fname, fd, editedFields))}</p>`
    }
  }

  html += '<h2 class="md-h2">🔬 Pathological Section</h2>'

  html += '<h3 class="md-h3">Macro</h3>'
  if (payload.macro.status === 'not_uploaded') {
    html += `<p class="md-p" style="color:red;">${L.not_uploaded}</p>`
  } else if (payload.macro.status === 'failed') {
    html += `<p class="md-p" style="color:red;">[Error: ${L.service_failed}]</p>`
  } else {
    html += `<p class="md-p">${escapeHtml(macroText)}</p>`
  }

  html += '<h3 class="md-h3">Micro</h3>'
  if (payload.micro.status === 'not_uploaded') {
    html += `<p class="md-p" style="color:red;">${L.not_uploaded}</p>`
  } else if (payload.micro.status === 'failed') {
    html += `<p class="md-p" style="color:red;">[Error: ${L.service_failed}]</p>`
  } else {
    html += `<p class="md-p">${escapeHtml(microText)}</p>`
  }

  html += summaryHtml(payload)

  html += '</div>'
  return html
}

// export_panel.py:61 —— 替代 st.download_button
export function downloadMarkdown(content, filename = 'clinical_report.md') {
  const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  // 等待 1 秒再释放。如果紧跟着 click 就 revoke，部分浏览器会来不及接管
  // 这个 Blob，表现为"点了下载没反应"或下到一个空文件。
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
