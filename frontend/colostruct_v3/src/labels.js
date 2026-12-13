// ============================================================================
// labels.js —— 全部界面文案
// 对应：legacy_mvp/ui/common.py 第 9-72 行（L / FIELD_LABELS / MSG_MAPPING）
//
// 迁移说明：文案一个字都没改，保证 Vue 版和 Streamlit 版显示完全一致。
// 唯一的变化是原来用 str.format 的几条（"{}"，"{:.1f}"）改成了箭头函数，
// 因为 JS 没有 .format() 这种写法。
// ============================================================================

export const L = {
  title: 'Clinical Audio Proofreading Workstation',

  // 顶部导航（common.py:115-121）
  nav_upload: 'Upload',
  nav_review: 'Review',
  nav_export: 'Export',

  // 上传页
  upload_sub: 'Create New Report',
  upload_cap: 'Upload required audio files. You can upload multiple files per category.',
  btn_submit: '🚀 Generate Combined Report',

  // 处理状态区
  status_title: 'Processing Status',
  status_waiting: 'Waiting for file upload...',
  status_info: 'Please click the [Generate Combined Report] button to start.',
  steps: ['ASR transcription...', 'Extracting fields...', 'Formatting text...', 'Verifying...'],
  status_success: '✅ Report generated successfully!',
  btn_proceed_review: '👉 Proceed to Review',

  // 审校页
  review_left: 'Original Transcript / Audio Tracks',
  review_right: 'Final Report Draft',
  confirm_title: 'Confirmation',
  chk_confirm: '✅ I have reviewed and confirmed this draft.',
  btn_export: '👉 Confirm and Proceed to Export',
  btn_return_upload: '🔙 Return to Upload',
  err_not_confirm: '⛔ Please check the confirmation box first.',
  err_validation: '🚨 Validation Failed! Block-level issues or service errors remain.',

  // 导出被拦截时逐条列出原因（新增，legacy 只有上面那句笼统提示）
  export_blocked_title: 'Export is blocked because:',
  blocker_module_failed: (m) => `Module "${m}" returned a service failure.`,
  blocker_has_block:
    'Backend set has_block = true: a severe evidence/polarity conflict (or no verified evidence) remains.',
  flagged_does_not_block: 'Flagged fields do not block export by themselves.',
  severe_conflict_title: '🚨 AI output contains a severe conflict and requires focused review',
  severe_conflict_field: (label, key) =>
    `${label} (${key}): the AI value contradicts the cited evidence (negation/polarity conflict).`,
  severe_conflict_note:
    'Export is blocked. Verify the source transcript and correct or reject this field before continuing.',
  review_release_title: 'Resolve blocking conflicts',
  review_release_intro:
    'The backend blocked export because of severe evidence conflicts. Review every field below against its cited evidence, then explicitly release export.',
  review_release_field: (label, key) =>
    `I reviewed ${label} (${key}) against the cited evidence.`,
  review_release_note_label: 'Review note (optional)',
  review_release_note_placeholder:
    'e.g. corrected against transcript; accepted after checking source',
  review_release_btn: 'Acknowledge and release export',
  review_release_need_fields: 'Confirm every blocking field first.',
  review_release_done:
    'Export released after clinician acknowledgement. The backend has_block is still recorded as reviewed, not erased.',
  review_release_fields: (names) => `Reviewed blocking fields: ${names}`,
  export_blocked_direct:
    'Export is blocked. Return to Review and acknowledge every blocking field.',
  export_ack_note: (names) => `Clinician acknowledged blocking fields: ${names}`,

  // 上传了但后端没返回该模块（组员反馈第 3 条）
  warn_uploaded_but_not_processed: (list) =>
    `You uploaded audio for ${list}, but the backend returned status "not_uploaded" for ` +
    `that module — so its transcript and timeline are missing. This is a backend issue: ` +
    `/api/process must run each uploaded module separately and return per-module results.`,

  // 总结性报告
  summary_title: 'Summary Report',
  summary_not_requested: 'Summary report was not requested for this case.',
  summary_generate: 'Generate a summary report from the audited diagnosis fields.',
  summary_failed: 'Summary report generation failed.',
  summary_sources: (list) => `Sources: ${list}`,
  summary_missing: 'Missing information',
  summary_conflicts: 'Conflicts / uncertainty',
  summary_uncertainty: (text) => `Uncertainty: ${text}`,
  summary_schema_example: 'AI-assisted summary draft — not for clinical use.',
  summary_legacy_v1: 'Legacy summary (v1) — structured diagnosis is not available for this report.',
  summary_structured_diagnosis: 'Structured Diagnosis',
  summary_structured_note: 'Deterministically assembled from audited fields; not model-generated.',
  summary_status_populated: 'Populated',
  summary_status_absent: 'Absent / not mentioned',
  summary_status_flagged: 'Flagged / uncertain',
  summary_absent_value: '[Not Mentioned]',
  summary_evidence: (list) => `Evidence: ${list}`,
  summary_field_validation: (msg) => `Audit note: ${msg}`,
  summary_provenance: (label) => `Provenance: ${label}`,
  summary_prov_generated: 'Model-generated',
  summary_prov_fallback: 'Source-text fallback (not a model summary)',
  summary_prov_assembled: 'Deterministically assembled from audited fields',
  summary_prov_deterministic: 'Deterministic audited extraction',
  summary_prov_unknown: 'Unknown provenance',
  summary_optional_omitted: 'Optional section omitted.',
  summary_v2_badge: 'Summary v2',

  // 导出页
  export_left: 'Confirm Export',
  export_ready: '✔ Document reviewed',
  export_confirmed: '✔ Doctor confirmed',
  export_fmt: '**Export Format:** Markdown',
  btn_download: '⬇️ Export Markdown',
  btn_return_edit: 'Return to Edit',
  export_right: 'Final Document Preview',
  export_note: '💡 Note: This document is an AI-assisted draft and is **not** directly written into the EHR.',

  // 文档
  doc_title: 'Surgical Pathology Report',
  watermark: 'AI-Assisted Draft',

  // 占位符
  ph_not_mentioned: '[Not Mentioned]',
  not_uploaded: '[Not Uploaded]',
  service_failed: 'AI service temporarily unavailable. Please retry this section.',
  ph_to_verify: '[To Be Verified]',

  // 时间轴
  timeline_hint: 'Click a timeline block to seek audio. Click segment buttons to highlight fields.',
  // common.py:44 —— 原来是 "Active segment: `{}` · {:.1f}s – {:.1f}s"
  active_segment: (sid, start, end) =>
    `Active segment: \`${sid}\` · ${start.toFixed(1)}s – ${end.toFixed(1)}s`,
  clear_highlight: 'Clear highlight',

  // 字段卡片
  override_log: 'View override log',
  source_old: (sid, quote) => `Old evidence (${sid}): ${quote}`,
  source_new: (sid, quote) => `New evidence (${sid}): ${quote}`,
  badge_absent: 'Not Mentioned',
  badge_ok: 'Populated',
  badge_flagged: '⚠ Verify',
  override_badge: '🔄 Overridden',
  flagged_summary: (n) => `${n} field(s) are flagged for verification.`,
  load_error: (e) => `Load failed: ${e}`,
}

// common.py:55-65 —— 15 个病理字段的显示名
export const FIELD_LABELS = {
  tumour_site: 'Tumour Site',
  operative_procedure: 'Operative Procedure',
  tumour_dimension: 'Tumour Dimension',
  tumour_perforation: 'Tumour Perforation',
  relation_to_anterior_peritoneal_reflection: 'Relation to Anterior Peritoneal Reflection',
  plane_of_mesorectal_excision: 'Plane of Mesorectal Excision',
  histological_tumour_type: 'Histological Tumour Type',
  histological_tumour_grade: 'Histological Tumour Grade',
  extent_of_invasion: 'Extent of Invasion',
  lymphatic_and_venous_invasion: 'Lymphatic and Venous Invasion',
  perineural_invasion: 'Perineural Invasion',
  lymph_node_status: 'Lymph Node Status',
  tumour_deposits: 'Tumour Deposits',
  proximal_and_distal_margins: 'Proximal and Distal Margins',
  circumferential_margin: 'Circumferential Margin',
}

// common.py:67-72 —— 后端返回的中文校验信息 -> 英文
export const MSG_MAPPING = {
  '证据匹配失败：原文片段中未找到该引用':
    'Evidence validation failed: The quote was not found in the cited segment.',
  '证据匹配失败：转写文本中不存在该 segment_id':
    'Evidence validation failed: The cited segment_id does not exist.',
  '证据匹配失败：片段时间戳无效':
    'Evidence validation failed: The segment timestamps are invalid.',
  '证据匹配失败：片段时间戳顺序异常':
    'Evidence validation failed: The segment timestamp order is invalid.',
  '证据匹配失败：LLM 不应生成 start/end 时间戳':
    'Evidence validation failed: The model must not generate start/end timestamps.',
  '值校验失败：引用未支持值中的核心词':
    'Value validation failed: The quote does not support the core word of the value.',
  '值校验失败：值中的数字与引用不一致':
    'Value validation failed: The number in the value does not match the quote.',
  '证据缺失：字段有值但未提供任何证据':
    'Evidence missing: A value was provided without any evidence.',
  '时序异常：覆盖动作的时间顺序错误':
    'Temporal issue: The override moves to an earlier or identical segment.',
  '时序异常：覆盖动作的证据无法定位':
    'Temporal issue: The override evidence cannot be located.',
  '未引用冲突：转写文本中存在与字段相关但未引用的陈述':
    'Unreferenced conflict: Another transcript segment mentions this field but was not cited.',
  'AI生成结果存在严重冲突，需要重点关注：值与引用的否定/肯定极性相反':
    'AI output has a severe conflict: the value contradicts the cited evidence polarity. Focused review required.',
  'AI生成结果存在严重冲突，需要重点关注：相邻上下文与字段极性相反':
    'AI output has a severe conflict: the adjacent context contradicts the field polarity. Focused review required.',
  '值校验失败：值与引用的否定/肯定极性相反':
    'Value validation failed: The polarity (positive/negative) contradicts the quote.',
}

// common.py:210 —— validation_msg 可能是字符串，也可能是 {en: "..."}
export function displayMessage(vm) {
  if (vm == null) return ''
  if (typeof vm === 'string') {
    // The audit can concatenate multiple owned messages with "；".
    return vm
      .split('；')
      .map((part) => MSG_MAPPING[part] || part)
      .join('; ')
  }
  return vm.en || ''
}
