/**
 * Docling v2 Studio — Client Workbench
 * Purely powered by local Docling v2 FastAPI backend.
 */

const state = {
  info: null,
  corpus: [],
  customSamples: [],
  stagedFile: null,
  stagedPreviewUrl: null,
  job: null,
  rawBlocks: [],
  editedBlocks: [],
  blocksDirty: false,
  syncPromise: null,
  currentPageIndex: 0,
  scope: 'all', // 'all' | 'page'
  activeTab: 'tab-rendered',
  courses: [],
  activeCourseId: null,
  activeCourseDetail: null,
  activeStudyArtifact: null,
  courseScopedJobs: new Map(), // courseId -> Set<jobId> (unchecked docs excluded)
  courseThreads: new Map(), // courseId -> Array<qaTurn>
  activeCitationOverlay: null, // { jobId, pageNo, bbox, refs, label, preview }
  busy: false,
  timerHandle: null,
  timerStart: 0,
};

const el = {
  runtimeMeta: document.getElementById('runtime-meta'),
  pipelineSelect: document.getElementById('pipeline-select'),
  openOptionsBtn: document.getElementById('open-options-btn'),
  openCorpusBtn: document.getElementById('open-corpus-btn'),
  corpusCount: document.getElementById('corpus-count'),
  openHistoryBtn: document.getElementById('open-history-btn'),
  historyCount: document.getElementById('history-count'),
  convertBtn: document.getElementById('convert-btn'),
  exportBtn: document.getElementById('export-btn'),
  unloadBtn: document.getElementById('unload-btn'),
  themeBtn: document.getElementById('theme-btn'),

  errorBanner: document.getElementById('error-banner'),
  errorMessage: document.getElementById('error-message'),
  dismissErrorBtn: document.getElementById('dismiss-error-btn'),

  progressWrap: document.getElementById('progress-bar-wrap'),
  progressLabel: document.getElementById('progress-label'),
  progressTimer: document.getElementById('progress-timer'),

  currentFilename: document.getElementById('current-filename'),
  openFileBtn: document.getElementById('open-file-btn'),
  fileInput: document.getElementById('file-input'),
  prevPageBtn: document.getElementById('prev-page-btn'),
  nextPageBtn: document.getElementById('next-page-btn'),
  pageIndicator: document.getElementById('page-indicator'),
  overlayToggle: document.getElementById('overlay-toggle'),
  zoomSelect: document.getElementById('zoom-select'),

  dropzone: document.getElementById('dropzone'),
  emptyDropState: document.getElementById('empty-drop-state'),
  emptyOpenBtn: document.getElementById('empty-open-btn'),
  stagedFileState: document.getElementById('staged-file-state'),
  stagedName: document.getElementById('staged-name'),
  stagedMeta: document.getElementById('staged-meta'),
  stagedPreviewWrap: document.getElementById('staged-preview-wrap'),
  stagedConvertBtn: document.getElementById('staged-convert-btn'),
  stagedChangeBtn: document.getElementById('staged-change-btn'),

  pageStage: document.getElementById('page-stage'),
  pageCanvasWrap: document.getElementById('page-canvas-wrap'),
  pageImage: document.getElementById('page-image'),
  bboxOverlay: document.getElementById('bbox-overlay'),
  bboxInspector: document.getElementById('bbox-inspector'),
  bboxLabelBadge: document.getElementById('bbox-label-badge'),
  bboxTextPreview: document.getElementById('bbox-text-preview'),
  overlayLegend: document.getElementById('overlay-legend'),

  jobStatsChip: document.getElementById('job-stats-chip'),
  scopePageBtn: document.getElementById('scope-page-btn'),
  scopeAllBtn: document.getElementById('scope-all-btn'),
  reconvertBtn: document.getElementById('reconvert-btn'),
  addToCourseBtn: document.getElementById('add-to-course-btn'),
  copyLmsBtn: document.getElementById('copy-lms-btn'),
  copyActiveBtn: document.getElementById('copy-active-btn'),

  wcagBar: document.getElementById('wcag-bar'),
  wcagBadge: document.getElementById('wcag-badge'),
  wcagSummaryText: document.getElementById('wcag-summary-text'),
  wcagRefineCropsBtn: document.getElementById('wcag-refine-crops-btn'),
  wcagEnrichFiguresBtn: document.getElementById('wcag-enrich-figures-btn'),
  wcagAutofixBtn: document.getElementById('wcag-autofix-btn'),
  wcagIssuesDetails: document.getElementById('wcag-issues-details'),
  wcagIssuesSummary: document.getElementById('wcag-issues-summary'),
  wcagIssuesList: document.getElementById('wcag-issues-list'),

  tablist: document.getElementById('output-tablist'),
  readerPrefsBar: document.getElementById('reader-prefs-bar'),
  readerFontSelect: document.getElementById('reader-font-select'),
  readerSizeSelect: document.getElementById('reader-size-select'),
  readerSpacingBtn: document.getElementById('reader-spacing-btn'),
  readerHcBtn: document.getElementById('reader-hc-btn'),
  readerExpandBtn: document.getElementById('reader-expand-btn'),
  renderedEmpty: document.getElementById('rendered-empty'),
  renderedOutput: document.getElementById('rendered-output'),
  nativeHtmlFrame: document.getElementById('native-html-frame'),
  markdownOutput: document.getElementById('markdown-output'),
  latexOutput: document.getElementById('latex-output'),
  doclangOutput: document.getElementById('doclang-output'),
  statsSummary: document.getElementById('stats-summary'),
  figuresEnrichmentControls: document.getElementById('figures-enrichment-controls'),
  figureVlmSelect: document.getElementById('figure-vlm-select'),
  enrichAllFiguresBtn: document.getElementById('enrich-all-figures-btn'),
  figuresGallery: document.getElementById('figures-gallery'),
  jsonOutput: document.getElementById('json-output'),

  optionsDialog: document.getElementById('options-dialog'),
  pipelineDescriptionBox: document.getElementById('pipeline-description-box'),
  optPageRange: document.getElementById('opt-page-range'),
  optImagesScale: document.getElementById('opt-images-scale'),
  optVlmEngine: document.getElementById('opt-vlm-engine'),
  vlmEngineField: document.getElementById('vlm-engine-field'),
  standardOptionsFieldset: document.getElementById('standard-options-fieldset'),
  optOcr: document.getElementById('opt-ocr'),
  optFormula: document.getElementById('opt-formula'),
  optTable: document.getElementById('opt-table'),
  optCode: document.getElementById('opt-code'),
  optHybridCrop: document.getElementById('opt-hybrid-crop'),
  optCropVlmField: document.getElementById('opt-crop-vlm-field'),
  optCropVlm: document.getElementById('opt-crop-vlm'),
  optFigureMode: document.getElementById('opt-figure-mode'),
  optFigureVlmField: document.getElementById('opt-figure-vlm-field'),
  optFigureVlm: document.getElementById('opt-figure-vlm'),
  optWcagAutofix: document.getElementById('opt-wcag-autofix'),
  optPicClass: document.getElementById('opt-pic-class'),
  optPicDesc: document.getElementById('opt-pic-desc'),

  exportDialog: document.getElementById('export-dialog'),
  exportSummary: document.getElementById('export-summary'),
  dlHtml: document.getElementById('dl-html'),
  dlEpub: document.getElementById('dl-epub'),
  dlLmsHtml: document.getElementById('dl-lms-html'),
  dialogCopyLmsBtn: document.getElementById('dialog-copy-lms-btn'),
  dlNativeHtml: document.getElementById('dl-native-html'),
  dlMd: document.getElementById('dl-md'),
  dlTex: document.getElementById('dl-tex'),
  dlDoclang: document.getElementById('dl-doclang'),
  dlJson: document.getElementById('dl-json'),

  historyDialog: document.getElementById('history-dialog'),
  historyList: document.getElementById('history-list'),

  corpusDialog: document.getElementById('corpus-dialog'),
  corpusSummaryBanner: document.getElementById('corpus-summary-banner'),
  customCorpusList: document.getElementById('custom-corpus-list'),
  corpusList: document.getElementById('corpus-list'),

  editorEmpty: document.getElementById('editor-empty'),
  editorWorkspace: document.getElementById('editor-workspace'),
  gtDocSelect: document.getElementById('gt-doc-select'),
  gtCustomIdWrap: document.getElementById('gt-custom-id-wrap'),
  gtCustomId: document.getElementById('gt-custom-id'),
  gtSplitSelect: document.getElementById('gt-split-select'),
  gtNotes: document.getElementById('gt-notes'),
  gtAddBlockBtn: document.getElementById('gt-add-block-btn'),
  gtResetBtn: document.getElementById('gt-reset-btn'),
  gtSyncBtn: document.getElementById('gt-sync-btn'),
  gtSaveBtn: document.getElementById('gt-save-btn'),
  gtSaveStatus: document.getElementById('gt-save-status'),
  gtBlocksList: document.getElementById('gt-blocks-list'),

  coursesTabCount: document.getElementById('courses-tab-count'),
  courseHubSelect: document.getElementById('course-hub-select'),
  hubNewCourseBtn: document.getElementById('hub-new-course-btn'),
  hubAddCurrentBtn: document.getElementById('hub-add-current-btn'),
  hubDeleteCourseBtn: document.getElementById('hub-delete-course-btn'),
  hubCreateForm: document.getElementById('hub-create-form'),
  hubNewName: document.getElementById('hub-new-name'),
  hubNewCode: document.getElementById('hub-new-code'),
  hubCancelCreateBtn: document.getElementById('hub-cancel-create-btn'),
  courseHubEmpty: document.getElementById('course-hub-empty'),
  courseHubWorkspace: document.getElementById('course-hub-workspace'),
  courseDocsDetails: document.getElementById('course-docs-details'),
  courseDocsSummary: document.getElementById('course-docs-summary'),
  courseDocsList: document.getElementById('course-docs-list'),
  courseQaModel: document.getElementById('course-qa-model'),
  courseQaForm: document.getElementById('course-qa-form'),
  courseQaInput: document.getElementById('course-qa-input'),
  courseQaClearBtn: document.getElementById('course-qa-clear-btn'),
  courseQaSubmitBtn: document.getElementById('course-qa-submit-btn'),
  courseQaThread: document.getElementById('course-qa-thread'),

  studySavedCount: document.getElementById('study-saved-count'),
  courseStudyForm: document.getElementById('course-study-form'),
  studyTopicInput: document.getElementById('study-topic-input'),
  studyCountField: document.getElementById('study-count-field'),
  studyProblemCount: document.getElementById('study-problem-count'),
  studyGenerateBtn: document.getElementById('study-generate-btn'),
  studyViewerShell: document.getElementById('study-viewer-shell'),
  studySavedSelect: document.getElementById('study-saved-select'),
  studyExpandSolutionsBtn: document.getElementById('study-expand-solutions-btn'),
  studyDeleteBtn: document.getElementById('study-delete-btn'),
  studyDlHtml: document.getElementById('study-dl-html'),
  studyDlEpub: document.getElementById('study-dl-epub'),
  studyCopyLmsBtn: document.getElementById('study-copy-lms-btn'),
  studyDlMd: document.getElementById('study-dl-md'),
  studyDlTex: document.getElementById('study-dl-tex'),
  studyRenderedBody: document.getElementById('study-rendered-body'),

  mcpConfigSnippet: document.getElementById('mcp-config-snippet'),
  copyMcpConfigBtn: document.getElementById('copy-mcp-config-btn'),

  courseAssignDialog: document.getElementById('course-assign-dialog'),
  courseAssignForm: document.getElementById('course-assign-form'),
  assignCurrentMemberships: document.getElementById('assign-current-memberships'),
  assignDocTitle: document.getElementById('assign-doc-title'),
  assignCourseSelect: document.getElementById('assign-course-select'),
  assignNewCourseFieldset: document.getElementById('assign-new-course-fieldset'),
  assignNewCourseName: document.getElementById('assign-new-course-name'),
  assignNewCourseCode: document.getElementById('assign-new-course-code'),
  assignSubmitBtn: document.getElementById('assign-submit-btn'),

  announcer: document.getElementById('status-announcer'),
};

const SAFE_HTML_TAGS = new Set([
  'ARTICLE', 'SECTION', 'DIV', 'P', 'SPAN', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6',
  'UL', 'OL', 'LI', 'TABLE', 'CAPTION', 'THEAD', 'TBODY', 'TFOOT', 'TR', 'TH', 'TD',
  'PRE', 'CODE', 'FIGURE', 'FIGCAPTION', 'IMG', 'DETAILS', 'SUMMARY', 'BLOCKQUOTE', 'HR',
  'STRONG', 'EM', 'B', 'I', 'SUB', 'SUP', 'BR', 'BUTTON',
]);

const SAFE_HTML_ATTRS = new Set([
  'id', 'class', 'scope', 'rowspan', 'colspan', 'src', 'alt', 'width', 'height', 'loading',
  'tabindex', 'role', 'aria-label', 'aria-labelledby', 'open', 'type',
  'data-page', 'data-label', 'data-ref', 'data-cite',
]);

/**
 * Safely insert backend-generated HTML using native Sanitizer API (`setHTML`)
 * when available, with a strict allowlist DOMParser fallback for Safari/older engines.
 */
function safeSetDocumentHTML(target, htmlString) {
  if ('setHTML' in Element.prototype) {
    try {
      target.setHTML(htmlString, {
        sanitizer: {
          elements: Array.from(SAFE_HTML_TAGS).map((t) => t.toLowerCase()),
          attributes: Array.from(SAFE_HTML_ATTRS),
        },
      });
      return;
    } catch {
      // Fall through to DOMParser allowlist sanitizer if browser sanitizer config differs
    }
  }

  const parsed = new DOMParser().parseFromString(htmlString, 'text/html');
  const sanitizeNode = (node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      return document.createTextNode(node.textContent || '');
    }
    if (node.nodeType !== Node.ELEMENT_NODE) {
      return null;
    }
    const tag = node.tagName.toUpperCase();
    if (!SAFE_HTML_TAGS.has(tag)) {
      return null;
    }
    const clean = document.createElement(tag.toLowerCase());
    for (const attr of Array.from(node.attributes)) {
      const name = attr.name.toLowerCase();
      if (!SAFE_HTML_ATTRS.has(name)) continue;
      if (name === 'src') {
        const val = attr.value.trim();
        if (!(val.startsWith('/api/jobs/') || val.startsWith('data:image/'))) {
          continue;
        }
      }
      if (name === 'type' && attr.value.trim().toLowerCase() !== 'button') {
        continue;
      }
      clean.setAttribute(name, attr.value);
    }
    for (const child of Array.from(node.childNodes)) {
      const sanitizedChild = sanitizeNode(child);
      if (sanitizedChild) clean.appendChild(sanitizedChild);
    }
    return clean;
  };

  const frag = document.createDocumentFragment();
  for (const child of Array.from(parsed.body.childNodes)) {
    const sanitized = sanitizeNode(child);
    if (sanitized) frag.appendChild(sanitized);
  }
  target.replaceChildren(frag);
}

function announce(msg) {
  el.announcer.textContent = '';
  requestAnimationFrame(() => {
    el.announcer.textContent = msg;
  });
}

function showError(msg) {
  el.errorMessage.textContent = msg;
  el.errorBanner.hidden = false;
}

function clearError() {
  el.errorBanner.hidden = true;
  el.errorMessage.textContent = '';
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function setBusy(isBusy, label = 'Converting with Docling v2…') {
  state.busy = isBusy;
  el.progressLabel.textContent = label;
  el.progressWrap.hidden = !isBusy;
  el.convertBtn.disabled = isBusy || (!state.stagedFile && !state.job);
  el.stagedConvertBtn.disabled = isBusy;
  el.reconvertBtn.disabled = isBusy;
  el.unloadBtn.disabled = isBusy;

  if (isBusy) {
    state.timerStart = performance.now();
    el.progressTimer.textContent = '0.0s';
    clearInterval(state.timerHandle);
    state.timerHandle = setInterval(() => {
      const sec = (performance.now() - state.timerStart) / 1000;
      el.progressTimer.textContent = `${sec.toFixed(1)}s`;
    }, 100);
  } else {
    clearInterval(state.timerHandle);
    state.timerHandle = null;
  }
}

/* ---------------- Tabs (Accessible roving + focusgroup + beforematch) ---------------- */
function initTabs() {
  const tabs = Array.from(el.tablist.querySelectorAll('[role="tab"]'));
  const panelFor = (tab) => document.getElementById(tab.id.replace(/^tab-/, 'panel-'));

  async function selectTab(targetTab, { moveFocus = false } = {}) {
    const leavingEditor = state.activeTab === 'tab-editor' && targetTab.id !== 'tab-editor';
    state.activeTab = targetTab.id;
    for (const tab of tabs) {
      const isSelected = tab === targetTab;
      tab.setAttribute('aria-selected', String(isSelected));
      tab.toggleAttribute('focusgroupstart', isSelected);
      tab.tabIndex = isSelected ? 0 : -1;

      const panel = panelFor(tab);
      if (!panel) continue;
      if (isSelected) {
        panel.hidden = false;
        panel.tabIndex = 0;
      } else {
        panel.hidden = 'until-found';
        panel.removeAttribute('tabindex');
      }
    }
    targetTab.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    if (moveFocus) targetTab.focus();
    updateCopyButtonAvailability();
    if (leavingEditor && state.blocksDirty) {
      await syncEditedBlocksToJob({ silent: true });
    }
    if (['tab-editor', 'tab-figures', 'tab-courses'].includes(targetTab.id)) {
      loadRuntimeInfo({ silent: true });
    }
  }

  for (const tab of tabs) {
    const isInitial = tab.getAttribute('aria-selected') === 'true';
    tab.tabIndex = isInitial ? 0 : -1;

    tab.addEventListener('click', () => selectTab(tab));

    // Keyboard navigation fallback for browsers without native focusgroup
    tab.addEventListener('keydown', (e) => {
      const idx = tabs.indexOf(tab);
      let nextIdx = null;
      if (e.key === 'ArrowRight') nextIdx = (idx + 1) % tabs.length;
      else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + tabs.length) % tabs.length;
      else if (e.key === 'Home') nextIdx = 0;
      else if (e.key === 'End') nextIdx = tabs.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        selectTab(tabs[nextIdx], { moveFocus: true });
      }
    });

    const panel = panelFor(tab);
    if (panel) {
      panel.addEventListener('beforematch', () => selectTab(tab));
    }
  }
}

/* ---------------- Native <dialog> light-dismiss fallback for Safari ---------------- */
function initDialogs() {
  for (const btn of document.querySelectorAll('[data-close-dialog]')) {
    btn.addEventListener('click', () => {
      const dlg = document.getElementById(btn.getAttribute('data-close-dialog'));
      if (dlg && dlg.open) dlg.close();
    });
  }

  if (!('closedBy' in HTMLDialogElement.prototype)) {
    const isOutside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dialog.addEventListener('pointerdown', (e) => {
        pressedOutside = isOutside(e, dialog);
      });
      dialog.addEventListener('pointerup', (e) => {
        if (pressedOutside && isOutside(e, dialog)) dialog.close();
      });
    }
  }
}

/* ---------------- Pipeline & Info Initialization ---------------- */
async function loadRuntimeInfo({ silent = false } = {}) {
  try {
    const res = await fetch('/api/info');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const info = await res.json();
    const prevVlmCount = (state.info?.vision_models || []).length;
    state.info = info;

    const hw = info.hardware;
    const vms = info.vision_models || [];
    const chatModels = info.rag_models?.chat_models || [];
    const ollamaCount = new Set([...vms.map((m) => m.id), ...chatModels.map((m) => m.id)]).size;
    const parts = [`Docling ${hw.docling_version}`];
    if (hw.is_apple_silicon) parts.push('Apple Silicon');
    if (hw.has_mlx) parts.push('MLX ready');
    if (ollamaCount > 0) parts.push(`Ollama (${ollamaCount} model${ollamaCount === 1 ? '' : 's'})`);
    if (hw.ram_gb) parts.push(`${hw.ram_gb} GB RAM`);
    el.runtimeMeta.textContent = parts.join(' · ');

    const prevPipe = el.pipelineSelect.value;
    el.pipelineSelect.replaceChildren();
    for (const pipe of info.pipelines) {
      const opt = document.createElement('option');
      opt.value = pipe.id;
      opt.textContent = `${pipe.name} (${pipe.ram_hint})`;
      el.pipelineSelect.appendChild(opt);
    }
    if (prevPipe && Array.from(el.pipelineSelect.options).some((o) => o.value === prevPipe)) {
      el.pipelineSelect.value = prevPipe;
    }
    const brokenModels = info.broken_ollama_models || [];
    populateVisionModelSelects(vms, brokenModels);
    populateRagModelSelect(chatModels, brokenModels);
    populateMcpConfigSnippet(info.mcp_server);
    updatePipelineOptionsVisibility();
    if (state.job && prevVlmCount !== vms.length) {
      renderWcagAudit();
      renderStatsAndFigures();
      renderEditorBlocks();
    }
  } catch (err) {
    if (!silent) {
      el.runtimeMeta.textContent = 'Backend unreachable';
      showError(`Could not reach Docling v2 backend: ${err.message}`);
    }
  }
}

async function refreshVisionModelsIfEmpty() {
  if ((state.info?.vision_models || []).length > 0) return;
  await loadRuntimeInfo({ silent: true });
}

function appendBrokenModelOptions(sel, brokenModels) {
  for (const bm of brokenModels) {
    const opt = document.createElement('option');
    opt.value = bm.id;
    opt.disabled = true;
    opt.textContent = `${bm.name} · Broken in Ollama (invalid manifest)`;
    if (bm.error) opt.title = bm.error;
    sel.appendChild(opt);
  }
}

function populateVisionModelSelects(visionModels, brokenModels = []) {
  const generalFigureVlms = visionModels.filter((m) => !m.is_ocr_specialist);
  const figurePool = generalFigureVlms.length > 0 ? generalFigureVlms : visionModels;

  const configs = [
    [el.optCropVlm, visionModels],
    [el.optFigureVlm, figurePool],
    [el.figureVlmSelect, figurePool],
  ];

  for (const [sel, pool] of configs) {
    if (!sel) continue;
    const prevVal = sel.value;
    sel.replaceChildren();
    if (pool.length > 0) {
      const autoOpt = document.createElement('option');
      autoOpt.value = 'auto';
      const defaultHint = pool[0].name;
      autoOpt.textContent = `Auto (${defaultHint})`;
      sel.appendChild(autoOpt);
      for (const vm of pool) {
        const opt = document.createElement('option');
        opt.value = vm.id;
        const sizeLabel = vm.size_gb ? ` · ${vm.size_gb} GB` : '';
        const roleTag = vm.is_ocr_specialist ? ' · Pure OCR' : '';
        opt.textContent = `${vm.name}${sizeLabel}${roleTag}`;
        sel.appendChild(opt);
      }
      appendBrokenModelOptions(sel, brokenModels);
      if (prevVal && Array.from(sel.options).some((o) => !o.disabled && o.value === prevVal)) {
        sel.value = prevVal;
      }
    } else {
      const ctxOpt = document.createElement('option');
      ctxOpt.value = '__context__';
      ctxOpt.textContent = 'Unavailable (No local Ollama VLM found)';
      sel.appendChild(ctxOpt);
      appendBrokenModelOptions(sel, brokenModels);
    }
  }
}

function populateRagModelSelect(chatModels, brokenModels = []) {
  if (!el.courseQaModel) return;
  const prev = el.courseQaModel.value;
  el.courseQaModel.replaceChildren();
  if (chatModels.length > 0) {
    const autoOpt = document.createElement('option');
    autoOpt.value = 'auto';
    autoOpt.textContent = `Auto (${chatModels[0].name})`;
    el.courseQaModel.appendChild(autoOpt);
    for (const m of chatModels) {
      const opt = document.createElement('option');
      opt.value = m.id;
      const sizeStr = m.size_gb ? ` · ${m.size_gb} GB` : '';
      opt.textContent = `${m.name}${sizeStr}`;
      el.courseQaModel.appendChild(opt);
    }
    appendBrokenModelOptions(el.courseQaModel, brokenModels);
    if (prev && Array.from(el.courseQaModel.options).some((o) => !o.disabled && o.value === prev)) {
      el.courseQaModel.value = prev;
    }
  } else {
    const fallbackOpt = document.createElement('option');
    fallbackOpt.value = 'auto';
    fallbackOpt.textContent = 'Retrieval Excerpts Only (No Ollama LLM)';
    el.courseQaModel.appendChild(fallbackOpt);
    appendBrokenModelOptions(el.courseQaModel, brokenModels);
  }
}

function populateMcpConfigSnippet(mcpInfo) {
  if (!el.mcpConfigSnippet) return;
  const cmd = mcpInfo?.command || '/path/to/.venv/bin/python';
  const args = mcpInfo?.args || ['/path/to/backend/mcp_server.py'];
  const jsonObj = {
    mcpServers: {
      'docling-v2-studio': {
        command: cmd,
        args,
      },
    },
  };
  el.mcpConfigSnippet.textContent = JSON.stringify(jsonObj, null, 2);
}

function updatePipelineOptionsVisibility() {
  const pid = el.pipelineSelect.value;
  const isStandard = pid === 'standard';
  const isFixedMlx = pid === 'granite_docling_v2_2b_mlx_4bit' || pid === 'granite_docling_v2_500m_personal_mlx';
  el.standardOptionsFieldset.hidden = !isStandard;
  el.vlmEngineField.hidden = isStandard || isFixedMlx;
  if (el.optFigureVlmField && el.optFigureMode) {
    el.optFigureVlmField.hidden = el.optFigureMode.value !== 'vlm';
  }

  const meta = state.info?.pipelines?.find((p) => p.id === pid);
  if (meta) {
    el.pipelineDescriptionBox.replaceChildren();
    const strong = document.createElement('strong');
    strong.textContent = `${meta.name} — ${meta.badge}`;
    const p = document.createElement('p');
    p.style.margin = '0.3rem 0 0';
    p.textContent = `${meta.description} (${meta.ram_hint} · Model: ${meta.model_id})`;
    el.pipelineDescriptionBox.append(strong, p);
  }
}

/* ---------------- Staging Files & Drag-and-Drop ---------------- */
function stageFile(file) {
  if (!file) return;
  clearError();
  if (state.stagedPreviewUrl) {
    URL.revokeObjectURL(state.stagedPreviewUrl);
    state.stagedPreviewUrl = null;
  }
  state.stagedFile = file;
  el.currentFilename.textContent = file.name;
  el.convertBtn.disabled = state.busy;

  // Show staged card if no job is currently open, otherwise keep workspace ready
  el.emptyDropState.hidden = true;
  el.pageStage.hidden = true;
  el.overlayLegend.hidden = true;
  el.stagedFileState.hidden = false;

  el.stagedName.textContent = file.name;
  el.stagedMeta.textContent = `${formatBytes(file.size)} · Ready to convert with ${el.pipelineSelect.selectedOptions[0]?.textContent || el.pipelineSelect.value}`;
  el.stagedPreviewWrap.replaceChildren();

  if (file.type.startsWith('image/')) {
    const url = URL.createObjectURL(file);
    state.stagedPreviewUrl = url;
    const img = document.createElement('img');
    img.src = url;
    img.alt = `Preview of ${file.name}`;
    el.stagedPreviewWrap.appendChild(img);
  }
  announce(`Selected ${file.name}. Ready to convert.`);
}

function collectConversionFormData(includeFile = true) {
  const fd = new FormData();
  if (includeFile && state.stagedFile) {
    fd.append('file', state.stagedFile);
  }
  fd.append('pipeline', el.pipelineSelect.value);
  fd.append('vlm_engine', el.optVlmEngine.value);
  fd.append('do_ocr', String(el.optOcr.checked));
  fd.append('do_formula_enrichment', String(el.optFormula.checked));
  fd.append('do_table_structure', String(el.optTable.checked));
  fd.append('do_code_enrichment', String(el.optCode.checked));
  fd.append('do_picture_classification', String(el.optPicClass.checked));
  fd.append('do_picture_description', String(el.optPicDesc.checked));
  fd.append('figure_enrichment_mode', el.optFigureMode ? el.optFigureMode.value : 'context');
  const vlmVal = el.optFigureVlm?.value && el.optFigureVlm.value !== '__context__' ? el.optFigureVlm.value : 'auto';
  fd.append('figure_vlm_model', vlmVal);
  fd.append('auto_fix_wcag', String(el.optWcagAutofix ? el.optWcagAutofix.checked : true));
  fd.append('hybrid_crop_ocr', String(el.optHybridCrop ? el.optHybridCrop.checked : false));
  const cropVlmVal = el.optCropVlm?.value && el.optCropVlm.value !== '__context__' ? el.optCropVlm.value : 'auto';
  fd.append('crop_vlm_model', cropVlmVal);
  fd.append('images_scale', el.optImagesScale.value);
  fd.append('page_range', el.optPageRange.value.trim());
  return fd;
}

async function runConversion({ reconvertExisting = false } = {}) {
  if (state.busy) return;
  clearError();

  const pipeName = el.pipelineSelect.selectedOptions[0]?.textContent || el.pipelineSelect.value;
  let endpoint = '/api/convert';
  let formData;

  if (reconvertExisting && state.job) {
    endpoint = `/api/jobs/${encodeURIComponent(state.job.job_id)}/reconvert`;
    formData = collectConversionFormData(false);
    setBusy(true, `Re-converting ${state.job.filename} with ${pipeName}…`);
  } else if (state.stagedFile) {
    formData = collectConversionFormData(true);
    setBusy(true, `Converting ${state.stagedFile.name} with ${pipeName} (first run downloads model weights)…`);
  } else if (state.job) {
    endpoint = `/api/jobs/${encodeURIComponent(state.job.job_id)}/reconvert`;
    formData = collectConversionFormData(false);
    setBusy(true, `Re-converting ${state.job.filename} with ${pipeName}…`);
  } else {
    return;
  }

  try {
    const res = await fetch(endpoint, { method: 'POST', body: formData });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Conversion failed (HTTP ${res.status})`);
    }
    state.stagedFile = null;
    loadJobIntoView(data);
    refreshHistory();
    announce(`Converted ${data.filename} in ${data.elapsed_seconds} seconds.`);
  } catch (err) {
    showError(err.message || 'Conversion failed.');
    announce(`Conversion failed: ${err.message}`);
  } finally {
    setBusy(false);
  }
}

/* ---------------- Rendering Conversion Results ---------------- */
function labelCategory(label) {
  const l = String(label || '').toLowerCase();
  if (l.includes('header') || l === 'title') return 'heading';
  if (l.includes('formula')) return 'formula';
  if (l.includes('table')) return 'table';
  if (l.includes('picture') || l.includes('figure')) return 'picture';
  return 'text';
}

function boxColorVar(category) {
  return `var(--box-${category})`;
}

function updateAddToCourseButton() {
  if (!el.addToCourseBtn) return;
  const job = state.job;
  if (!job) {
    el.addToCourseBtn.disabled = true;
    delete el.addToCourseBtn.dataset.indexed;
    el.addToCourseBtn.textContent = '+ Add to Course';
    if (el.hubAddCurrentBtn) el.hubAddCurrentBtn.hidden = true;
    return;
  }
  el.addToCourseBtn.disabled = false;
  const memberships = job.courses || [];
  if (memberships.length > 0) {
    el.addToCourseBtn.dataset.indexed = 'true';
    el.addToCourseBtn.textContent = `✓ In ${memberships.length} Course${memberships.length === 1 ? '' : 's'}`;
  } else {
    delete el.addToCourseBtn.dataset.indexed;
    el.addToCourseBtn.textContent = '+ Add to Course';
  }
  if (el.hubAddCurrentBtn) {
    const alreadyInActive = state.activeCourseId
      && memberships.some((m) => m.course_id === state.activeCourseId);
    el.hubAddCurrentBtn.hidden = !state.activeCourseId;
    el.hubAddCurrentBtn.textContent = alreadyInActive ? '↻ Re-index Current Doc' : '+ Index Current Doc';
  }
}

function loadJobIntoView(job) {
  state.job = job;
  state.currentPageIndex = 0;
  if (state.activeCitationOverlay?.jobId !== job.job_id) {
    state.activeCitationOverlay = null;
  }
  if (!(state.info?.vision_models || []).length) {
    refreshVisionModelsIfEmpty().then(() => {
      if (state.job === job) {
        renderWcagAudit();
        renderStatsAndFigures();
        renderEditorBlocks();
      }
    });
  }

  document.title = `${job.filename} — Docling v2 Studio`;
  el.currentFilename.textContent = job.filename;
  el.jobStatsChip.hidden = false;
  el.jobStatsChip.textContent = `${job.pipeline_name} (${job.resolved_engine}) · ${job.elapsed_seconds}s · ${job.page_count}p`;
  if (job.warnings?.length) {
    showError(`Docling reported warnings: ${job.warnings.join(' | ')}`);
  }
  el.exportBtn.disabled = false;
  if (el.copyLmsBtn) el.copyLmsBtn.disabled = false;
  el.copyActiveBtn.disabled = false;
  el.reconvertBtn.hidden = false;
  el.convertBtn.disabled = false;
  updateAddToCourseButton();

  el.emptyDropState.hidden = true;
  el.stagedFileState.hidden = true;
  el.pageStage.hidden = job.pages.length === 0;
  el.overlayLegend.hidden = job.pages.length === 0;

  // Wire export links
  const base = `/api/jobs/${encodeURIComponent(job.job_id)}/export`;
  el.exportSummary.textContent = `${job.filename} · ${job.pipeline_name} · ${job.page_count} page(s) · ${job.figures.length} figure(s)`;
  el.dlHtml.href = `${base}/html`;
  if (el.dlEpub) el.dlEpub.href = `${base}/epub`;
  if (el.dlLmsHtml) el.dlLmsHtml.href = `${base}/lms_html`;
  el.dlNativeHtml.href = `${base}/native_html`;
  el.dlMd.href = `${base}/md`;
  el.dlTex.href = `${base}/tex`;
  el.dlDoclang.href = `${base}/doclang`;
  el.dlJson.href = `${base}/json`;

  renderCurrentPage();
  renderWcagAudit();
  renderOutputs();
  renderStatsAndFigures();
  loadJobBlocksForEditor(job);
  renderCourseDocsList();
}

function focusReferenceInWorkspace(ref, pageNo) {
  highlightBboxByRef(ref, pageNo);
  if (!ref) return;
  if (state.activeTab === 'tab-editor') {
    const card = el.gtBlocksList.querySelector(`[data-ref="${CSS.escape(ref)}"]`);
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'center' });
      const firstInput = card.querySelector('textarea, input, select');
      firstInput?.focus();
    }
    return;
  }
  document.getElementById('tab-rendered')?.click();
  for (const prev of el.renderedOutput.querySelectorAll('.is-highlighted')) {
    prev.classList.remove('is-highlighted');
  }
  const match = el.renderedOutput.querySelector(`[data-ref="${CSS.escape(ref)}"]`);
  if (match) {
    match.classList.add('is-highlighted');
    match.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
}

function renderWcagAudit() {
  const job = state.job;
  const audit = job?.wcag_audit;
  if (!job || !audit || !el.wcagBar) {
    if (el.wcagBar) el.wcagBar.hidden = true;
    return;
  }
  el.wcagBar.hidden = false;

  const { score, status, counts = {}, issues = [] } = audit;
  el.wcagBadge.dataset.status = status;
  const statusMark = status === 'pass' ? '✓ Pass' : status === 'needs_review' ? '! Review' : '✕ Issues';
  el.wcagBadge.textContent = `WCAG 2.2 AA · ${score}% ${statusMark}`;

  const summaryParts = [`${counts.passed ?? 0} checks passed`];
  if (counts.errors) summaryParts.push(`${counts.errors} error(s)`);
  if (counts.warnings) summaryParts.push(`${counts.warnings} warning(s)`);
  el.wcagSummaryText.textContent = summaryParts.join(' · ');

  const hasVlm = (state.info?.vision_models || []).length > 0;
  const flaggedCount = (job.flagged_crops || []).length;
  if (el.wcagRefineCropsBtn) {
    el.wcagRefineCropsBtn.hidden = !(hasVlm && flaggedCount > 0);
    el.wcagRefineCropsBtn.textContent = `Refine ${flaggedCount} Flagged Crop${flaggedCount === 1 ? '' : 's'}`;
  }
  el.wcagEnrichFiguresBtn.hidden = (job.figures || []).length === 0;
  el.wcagEnrichFiguresBtn.textContent = hasVlm ? 'Enrich Figures (VLM)' : 'Enrich Figures';
  el.wcagAutofixBtn.hidden = !(counts.auto_fixable > 0);

  el.wcagIssuesList.replaceChildren();
  if (!issues.length) {
    el.wcagIssuesDetails.hidden = true;
    el.wcagIssuesDetails.open = false;
    return;
  }

  el.wcagIssuesDetails.hidden = false;
  el.wcagIssuesSummary.textContent = `Inspect ${issues.length} accessibility item(s)`;
  issues.forEach((issue, idx) => {
    const li = document.createElement('li');
    li.className = 'wcag-issue-row';
    li.dataset.severity = issue.severity;

    const textDiv = document.createElement('div');
    textDiv.className = 'wcag-issue-text';
    const crit = document.createElement('span');
    crit.className = 'wcag-issue-criterion';
    const sevTag = issue.severity === 'error' ? 'Error' : 'Review';
    crit.textContent = `[${sevTag} · ${issue.criterion} · p.${issue.page_no}]`;
    const msg = document.createElement('span');
    msg.textContent = `${issue.message} `;
    textDiv.append(crit, msg);

    li.appendChild(textDiv);
    if (issue.self_ref) {
      const jumpBtn = document.createElement('button');
      jumpBtn.type = 'button';
      jumpBtn.className = 'btn btn-ghost btn-sm';
      jumpBtn.textContent = 'Locate';
      jumpBtn.setAttribute('aria-label', `Locate accessibility item ${idx + 1} on page ${issue.page_no}`);
      jumpBtn.addEventListener('click', () => focusReferenceInWorkspace(issue.self_ref, issue.page_no));
      li.appendChild(jumpBtn);
    }
    el.wcagIssuesList.appendChild(li);
  });
}

async function runFigureEnrichment({ targetRef = null } = {}) {
  if (!state.job || state.busy) return;
  clearError();
  const chosenVlm = el.figureVlmSelect?.value || el.optFigureVlm?.value || 'auto';
  const useVlm = chosenVlm !== '__context__' && (state.info?.vision_models || []).length > 0;
  const mode = useVlm ? 'vlm' : 'context';
  const label = useVlm
    ? `Describing figure(s) with local vision model (${chosenVlm === 'auto' ? state.info.vision_models[0].name : chosenVlm})…`
    : 'Synthesizing context-grounded figure descriptions…';

  setBusy(true, label);
  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(state.job.job_id)}/enrich-figures`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        mode,
        vlm_model: useVlm ? chosenVlm : 'auto',
        target_ref: targetRef,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    const summary = data.enrichment_summary || {};
    loadJobIntoView(data);
    announce(
      `Enriched ${summary.enriched ?? 0} figure(s) using ${summary.model_used || summary.mode_used || mode}.`,
    );
  } catch (err) {
    showError(`Figure enrichment failed: ${err.message}`);
  } finally {
    setBusy(false);
  }
}

async function runWcagAutofix() {
  if (!state.job || state.busy) return;
  clearError();
  setBusy(true, 'Applying WCAG 2.2 AA structural auto-remediations…');
  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(state.job.job_id)}/wcag-autofix`, {
      method: 'POST',
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    const fixes = data.remediation_summary?.fixes_applied || [];
    loadJobIntoView(data);
    announce(fixes.length ? `Applied ${fixes.length} WCAG auto-fix(es).` : 'WCAG structure checked.');
  } catch (err) {
    showError(`WCAG auto-fix failed: ${err.message}`);
  } finally {
    setBusy(false);
  }
}

async function runHybridCropRefine() {
  if (!state.job || state.busy) return;
  clearError();
  const chosenModel = el.optCropVlm?.value && el.optCropVlm.value !== '__context__' ? el.optCropVlm.value : 'auto';
  setBusy(true, 'Re-reading flagged equation & handwriting crops with specialist VLM…');
  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(state.job.job_id)}/hybrid-refine`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: chosenModel, max_crops: 8 }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    const cr = data.crop_refinement || {};
    loadJobIntoView(data);
    announce(
      `Refined ${cr.refined_count ?? 0} of ${cr.flagged_count ?? 0} flagged crop(s) using ${cr.model_used || 'specialist VLM'}.`,
    );
  } catch (err) {
    showError(`Crop refinement failed: ${err.message}`);
  } finally {
    setBusy(false);
  }
}

function activePageNumber() {
  if (!state.job || !state.job.pages.length) return 1;
  return state.job.pages[state.currentPageIndex]?.page_no ?? 1;
}

function renderCurrentPage() {
  const job = state.job;
  if (!job || !job.pages.length) {
    el.prevPageBtn.disabled = true;
    el.nextPageBtn.disabled = true;
    el.pageIndicator.textContent = '0 / 0';
    return;
  }

  const total = job.pages.length;
  state.currentPageIndex = Math.max(0, Math.min(total - 1, state.currentPageIndex));
  const page = job.pages[state.currentPageIndex];

  el.prevPageBtn.disabled = state.currentPageIndex <= 0;
  el.nextPageBtn.disabled = state.currentPageIndex >= total - 1;
  el.pageIndicator.textContent = `${state.currentPageIndex + 1} / ${total}`;

  el.pageImage.src = page.url;
  el.pageImage.alt = `Original page ${page.page_no} of ${job.filename}`;
  applyZoom();
  renderBoundingBoxes(page);
}

function applyZoom() {
  const mode = el.zoomSelect.value;
  if (mode === 'fit') {
    el.pageCanvasWrap.classList.add('zoom-fit');
    el.pageImage.style.width = '';
  } else {
    el.pageCanvasWrap.classList.remove('zoom-fit');
    const scale = parseFloat(mode);
    const page = state.job?.pages?.[state.currentPageIndex];
    const baseWidth = page?.width ? Math.min(page.width * 0.55, 760) : 680;
    el.pageImage.style.width = `${Math.round(baseWidth * scale)}px`;
  }
}

function renderBoundingBoxes(page) {
  const svg = el.bboxOverlay;
  svg.replaceChildren();
  el.bboxInspector.hidden = true;

  if (!el.overlayToggle.checked || !state.job) {
    svg.hidden = true;
    return;
  }
  svg.hidden = false;
  svg.setAttribute('viewBox', '0 0 1000 1000');
  svg.setAttribute('preserveAspectRatio', 'none');

  const pageElements = (state.job.elements || []).filter((item) => item.page_no === page.page_no);
  const NS = 'http://www.w3.org/2000/svg';

  for (const item of pageElements) {
    const { x0, y0, x1, y1 } = item.bbox;
    const w = Math.max(2, (x1 - x0) * 1000);
    const h = Math.max(2, (y1 - y0) * 1000);
    const cat = labelCategory(item.label);
    const color = boxColorVar(cat);

    const rect = document.createElementNS(NS, 'rect');
    rect.setAttribute('x', String(x0 * 1000));
    rect.setAttribute('y', String(y0 * 1000));
    rect.setAttribute('width', String(w));
    rect.setAttribute('height', String(h));
    rect.setAttribute('class', 'bbox-rect');
    rect.setAttribute('stroke', color);
    rect.setAttribute('fill', color);

    const title = document.createElementNS(NS, 'title');
    title.textContent = `${item.label}: ${item.text || '(no text)'}`;
    rect.appendChild(title);

    const highlight = () => {
      for (const prev of svg.querySelectorAll('.is-active')) prev.classList.remove('is-active');
      rect.classList.add('is-active');
      el.bboxLabelBadge.textContent = item.label;
      el.bboxTextPreview.textContent = item.text || '(no text preview)';
      el.bboxInspector.hidden = false;

      // Also highlight matching element in rendered view if present
      for (const prev of el.renderedOutput.querySelectorAll('.is-highlighted')) {
        prev.classList.remove('is-highlighted');
      }
      if (item.self_ref) {
        const match = el.renderedOutput.querySelector(`[data-ref="${CSS.escape(item.self_ref)}"]`);
        if (match) {
          match.classList.add('is-highlighted');
          match.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
      }
    };

    rect.addEventListener('click', highlight);
    svg.appendChild(rect);
  }

  // Render active Course Hub citation highlight if targeting this job & page
  const citeOv = state.activeCitationOverlay;
  if (citeOv && citeOv.jobId === state.job.job_id && citeOv.pageNo === page.page_no) {
    const refSet = new Set(citeOv.refs || []);
    const allRects = Array.from(svg.querySelectorAll('.bbox-rect'));
    pageElements.forEach((item, idx) => {
      if (item.self_ref && refSet.has(item.self_ref) && allRects[idx]) {
        allRects[idx].classList.add('is-active');
      }
    });
    if (citeOv.bbox) {
      const { x0, y0, x1, y1 } = citeOv.bbox;
      const pad = 6;
      const rx = Math.max(0, x0 * 1000 - pad);
      const ry = Math.max(0, y0 * 1000 - pad);
      const rw = Math.min(1000 - rx, Math.max(8, (x1 - x0) * 1000 + pad * 2));
      const rh = Math.min(1000 - ry, Math.max(8, (y1 - y0) * 1000 + pad * 2));
      const citeRect = document.createElementNS(NS, 'rect');
      citeRect.setAttribute('x', String(rx));
      citeRect.setAttribute('y', String(ry));
      citeRect.setAttribute('width', String(rw));
      citeRect.setAttribute('height', String(rh));
      citeRect.setAttribute('rx', '6');
      citeRect.setAttribute('class', 'bbox-cite-highlight');
      svg.appendChild(citeRect);
    }
    el.bboxLabelBadge.textContent = citeOv.label || 'Source';
    el.bboxTextPreview.textContent = citeOv.preview || '';
    el.bboxInspector.hidden = false;
  }
}

async function renderOutputs() {
  const job = state.job;
  if (!job) return;

  const pno = String(activePageNumber());
  const usePage = state.scope === 'page';

  const accessibleHtml = usePage
    ? (job.outputs.accessible_html_by_page?.[pno] ?? job.outputs.accessible_html)
    : job.outputs.accessible_html;
  const nativeHtml = usePage
    ? (job.outputs.native_html_by_page?.[pno] || job.outputs.native_html)
    : job.outputs.native_html;
  const markdown = usePage
    ? (job.outputs.markdown_by_page?.[pno] ?? job.outputs.markdown)
    : job.outputs.markdown;

  el.renderedEmpty.hidden = true;
  if (el.readerPrefsBar) el.readerPrefsBar.hidden = false;
  el.renderedOutput.hidden = false;
  safeSetDocumentHTML(
    el.renderedOutput,
    accessibleHtml || '<p class="muted">No elements detected on this page.</p>',
  );
  if (el.readerExpandBtn) {
    const detailsEls = el.renderedOutput.querySelectorAll('details.doc-figure-details');
    el.readerExpandBtn.hidden = detailsEls.length === 0;
    const expanded = el.readerExpandBtn.getAttribute('aria-pressed') === 'true';
    for (const d of detailsEls) d.open = expanded;
  }

  // Typeset MathJax formulas asynchronously if MathJax is loaded
  if (window.MathJax?.typesetPromise) {
    try {
      window.MathJax.typesetClear?.([el.renderedOutput]);
      await window.MathJax.typesetPromise([el.renderedOutput]);
    } catch {
      // Non-fatal: formulas still display as raw LaTeX
    }
  }

  // Native unmodified Docling HTML inside sandboxed iframe
  el.nativeHtmlFrame.srcdoc = nativeHtml || '<p>No HTML output.</p>';

  el.markdownOutput.textContent = markdown || '(empty)';
  el.latexOutput.textContent = job.outputs.latex || '(empty)';
  el.doclangOutput.textContent = job.outputs.doclang || '(DocLang not available for this document)';
  el.jsonOutput.textContent = JSON.stringify(job.outputs.json, null, 2);
}

function renderStatsAndFigures() {
  const job = state.job;
  if (!job) return;

  el.statsSummary.replaceChildren();
  const baseStats = [
    ['Pages', job.page_count],
    ['Elapsed', `${job.elapsed_seconds}s`],
    ['Figures', job.figures.length],
    ['Engine', job.resolved_engine],
  ];
  for (const [label, val] of baseStats) {
    el.statsSummary.appendChild(makeStatCard(label, val));
  }
  for (const [label, count] of Object.entries(job.element_counts || {})) {
    el.statsSummary.appendChild(makeStatCard(label.replace(/_/g, ' '), count));
  }

  el.figuresGallery.replaceChildren();
  if (el.figuresEnrichmentControls) {
    el.figuresEnrichmentControls.hidden = job.figures.length === 0;
  }
  if (!job.figures.length) {
    const p = document.createElement('p');
    p.className = 'muted';
    p.textContent = 'No pictures or figures were extracted from this document.';
    el.figuresGallery.appendChild(p);
    return;
  }

  for (const fig of job.figures) {
    const card = document.createElement('article');
    card.className = 'figure-card';
    if (fig.url) {
      const img = document.createElement('img');
      img.src = fig.url;
      img.alt = fig.alt || fig.caption || fig.description || `Figure ${fig.index} on page ${fig.page_no}`;
      if (fig.width && fig.height) {
        img.width = fig.width;
        img.height = fig.height;
      }
      img.loading = 'lazy';
      card.appendChild(img);
    }
    const body = document.createElement('div');
    body.className = 'figure-card-body';

    const meta = document.createElement('div');
    meta.className = 'figure-card-meta';
    const clsPart = fig.classification ? ` · ${fig.classification}` : '';
    meta.textContent = `Figure ${fig.index} · Page ${fig.page_no}` + (fig.width ? ` · ${fig.width}×${fig.height}px` : '') + clsPart;
    body.appendChild(meta);

    if (fig.alt) {
      const altRow = document.createElement('div');
      altRow.className = 'figure-card-field';
      const st = document.createElement('strong');
      st.textContent = 'Short alt: ';
      altRow.append(st, document.createTextNode(fig.alt));
      body.appendChild(altRow);
    }
    if (fig.caption) {
      const capRow = document.createElement('div');
      capRow.className = 'figure-card-field';
      const st = document.createElement('strong');
      st.textContent = 'Caption: ';
      capRow.append(st, document.createTextNode(fig.caption));
      body.appendChild(capRow);
    }
    if (fig.description) {
      const det = document.createElement('details');
      det.className = 'doc-figure-details';
      const sum = document.createElement('summary');
      sum.textContent = 'Visual description';
      const p = document.createElement('p');
      p.textContent = fig.description;
      det.append(sum, p);
      body.appendChild(det);
    }
    if (fig.chart_table_html) {
      const detTbl = document.createElement('details');
      detTbl.className = 'doc-figure-details';
      const sumTbl = document.createElement('summary');
      sumTbl.textContent = 'Extracted chart data table';
      const wrapTbl = document.createElement('div');
      safeSetDocumentHTML(wrapTbl, fig.chart_table_html);
      detTbl.append(sumTbl, wrapTbl);
      body.appendChild(detTbl);
    }

    const actions = document.createElement('div');
    actions.className = 'figure-card-actions';
    const descBtn = document.createElement('button');
    descBtn.type = 'button';
    descBtn.className = 'btn btn-secondary btn-sm';
    const hasVlm = (state.info?.vision_models || []).length > 0;
    descBtn.textContent = hasVlm ? 'Describe with VLM' : 'Refresh Description';
    descBtn.setAttribute(
      'aria-label',
      `${descBtn.textContent} for Figure ${fig.index}`,
    );
    descBtn.addEventListener('click', () => runFigureEnrichment({ targetRef: fig.self_ref }));
    actions.appendChild(descBtn);
    body.appendChild(actions);

    card.appendChild(body);
    el.figuresGallery.appendChild(card);
  }
}

function makeStatCard(label, value) {
  const div = document.createElement('div');
  div.className = 'stat-card';
  const v = document.createElement('div');
  v.className = 'stat-val';
  v.textContent = String(value);
  const l = document.createElement('div');
  l.className = 'stat-lbl';
  l.textContent = String(label);
  div.append(v, l);
  return div;
}

/* ---------------- History ---------------- */
async function refreshHistory() {
  try {
    const res = await fetch('/api/jobs');
    if (!res.ok) return;
    const { jobs } = await res.json();
    el.historyCount.textContent = String(jobs.length);

    el.historyList.replaceChildren();
    if (!jobs.length) {
      const p = document.createElement('p');
      p.className = 'muted';
      p.textContent = 'No saved conversions yet.';
      el.historyList.appendChild(p);
      return;
    }

    for (const item of jobs) {
      const row = document.createElement('div');
      row.className = 'history-item';

      const info = document.createElement('div');
      info.className = 'history-item-info';
      const title = document.createElement('div');
      title.className = 'history-item-title';
      title.textContent = item.filename;
      const meta = document.createElement('div');
      meta.className = 'history-item-meta';
      meta.textContent = `${item.pipeline_name} (${item.resolved_engine}) · ${item.page_count}p · ${item.elapsed_seconds}s`;
      info.append(title, meta);

      const actions = document.createElement('div');
      actions.className = 'history-item-actions';

      const openBtn = document.createElement('button');
      openBtn.type = 'button';
      openBtn.className = 'btn btn-secondary btn-sm';
      openBtn.textContent = 'Open';
      openBtn.addEventListener('click', async () => {
        try {
          const r = await fetch(`/api/jobs/${encodeURIComponent(item.job_id)}`);
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          const full = await r.json();
          loadJobIntoView(full);
          el.historyDialog.close();
          announce(`Opened ${full.filename}.`);
        } catch (err) {
          showError(`Could not open job: ${err.message}`);
        }
      });

      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'btn btn-ghost btn-sm';
      delBtn.textContent = 'Delete';
      delBtn.setAttribute('aria-label', `Delete ${item.filename}`);
      delBtn.addEventListener('click', async () => {
        await fetch(`/api/jobs/${encodeURIComponent(item.job_id)}`, { method: 'DELETE' });
        refreshHistory();
        refreshCourses();
      });

      actions.append(openBtn, delBtn);
      row.append(info, actions);
      el.historyList.appendChild(row);
    }
  } catch {
    // Non-fatal
  }
}

/* ---------------- Copy Active Output ---------------- */
function courseHubCopyableMarkdown() {
  if (state.activeStudyArtifact && state.activeStudyArtifact.course_id === state.activeCourseId) {
    return `# ${state.activeStudyArtifact.title}\n\n${state.activeStudyArtifact.markdown_content || ''}`;
  }
  const turns = (state.activeCourseId && state.courseThreads.get(state.activeCourseId)) || [];
  if (turns.length > 0) {
    return `## Q: ${turns[0].question}\n\n${turns[0].answer_markdown || ''}`;
  }
  return '';
}

function updateCopyButtonAvailability() {
  if (!el.copyActiveBtn) return;
  if (state.activeTab === 'tab-courses') {
    el.copyActiveBtn.disabled = !courseHubCopyableMarkdown() && !state.job;
  } else {
    el.copyActiveBtn.disabled = !state.job;
  }
}

async function copyActiveTabContent() {
  let text = '';
  if (state.activeTab === 'tab-courses') {
    text = courseHubCopyableMarkdown();
    if (!text && state.job) {
      text = state.job.outputs.markdown || '';
    }
    if (!text) return;
  } else {
    if (!state.job) return;
    if (state.blocksDirty) {
      await syncEditedBlocksToJob({ silent: true });
    }
    const job = state.job;
    const pno = String(activePageNumber());
    const usePage = state.scope === 'page';

    switch (state.activeTab) {
      case 'tab-rendered':
        text = usePage
          ? (job.outputs.accessible_html_by_page?.[pno] ?? job.outputs.accessible_html)
          : job.outputs.accessible_html;
        break;
      case 'tab-native':
        text = usePage
          ? (job.outputs.native_html_by_page?.[pno] || job.outputs.native_html)
          : job.outputs.native_html;
        break;
      case 'tab-markdown':
        text = usePage
          ? (job.outputs.markdown_by_page?.[pno] ?? job.outputs.markdown)
          : job.outputs.markdown;
        break;
      case 'tab-latex':
        text = job.outputs.latex;
        break;
      case 'tab-doclang':
        text = job.outputs.doclang;
        break;
      case 'tab-json':
        text = JSON.stringify(job.outputs.json, null, 2);
        break;
      default:
        text = job.outputs.markdown;
    }
  }

  try {
    await navigator.clipboard.writeText(text);
    const prev = el.copyActiveBtn.textContent;
    el.copyActiveBtn.textContent = 'Copied';
    announce('Copied output to clipboard.');
    setTimeout(() => {
      el.copyActiveBtn.textContent = prev;
    }, 1400);
  } catch (err) {
    showError(`Clipboard copy failed: ${err.message}`);
  }
}

async function copyLmsHtml(triggerBtn) {
  if (!state.job) return;
  clearError();
  try {
    if (state.blocksDirty) {
      await syncEditedBlocksToJob({ silent: true });
    }
    const job = state.job;
    let lmsHtml = job.outputs?.lms_html || '';
    if (!lmsHtml) {
      const res = await fetch(`/api/jobs/${encodeURIComponent(job.job_id)}/export/lms_html`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      lmsHtml = await res.text();
    }
    await navigator.clipboard.writeText(lmsHtml);
    if (triggerBtn) {
      const prev = triggerBtn.textContent;
      triggerBtn.textContent = 'Copied for LMS!';
      setTimeout(() => {
        triggerBtn.textContent = prev;
      }, 1500);
    }
    announce('Copied sanitizer-safe Canvas and LMS HTML snippet to clipboard.');
  } catch (err) {
    showError(`Copy for Canvas / LMS failed: ${err.message}`);
  }
}

function initReaderPrefs() {
  const applyPrefs = () => {
    const font = el.readerFontSelect?.value || 'sans';
    const size = parseFloat(el.readerSizeSelect?.value || '1');
    const spacing = el.readerSpacingBtn?.getAttribute('aria-pressed') === 'true';
    const hc = el.readerHcBtn?.getAttribute('aria-pressed') === 'true';

    if (font === 'sans') delete el.renderedOutput.dataset.font;
    else el.renderedOutput.dataset.font = font;

    el.renderedOutput.style.fontSize = size === 1 ? '' : `${size}rem`;

    if (spacing) el.renderedOutput.dataset.spacing = 'wide';
    else delete el.renderedOutput.dataset.spacing;

    if (hc) el.renderedOutput.dataset.contrast = 'hc';
    else delete el.renderedOutput.dataset.contrast;
  };

  el.readerFontSelect?.addEventListener('change', applyPrefs);
  el.readerSizeSelect?.addEventListener('change', applyPrefs);
  el.readerSpacingBtn?.addEventListener('click', () => {
    const next = el.readerSpacingBtn.getAttribute('aria-pressed') !== 'true';
    el.readerSpacingBtn.setAttribute('aria-pressed', String(next));
    applyPrefs();
    announce(next ? 'Enabled WCAG 1.4.12 text spacing.' : 'Disabled extra text spacing.');
  });
  el.readerHcBtn?.addEventListener('click', () => {
    const next = el.readerHcBtn.getAttribute('aria-pressed') !== 'true';
    el.readerHcBtn.setAttribute('aria-pressed', String(next));
    applyPrefs();
    announce(next ? 'Enabled high-contrast reader preview.' : 'Disabled high-contrast reader preview.');
  });
  el.readerExpandBtn?.addEventListener('click', () => {
    const next = el.readerExpandBtn.getAttribute('aria-pressed') !== 'true';
    el.readerExpandBtn.setAttribute('aria-pressed', String(next));
    el.readerExpandBtn.textContent = next ? 'Collapse Descriptions' : 'Expand Descriptions';
    for (const d of el.renderedOutput.querySelectorAll('details.doc-figure-details')) {
      d.open = next;
    }
    announce(next ? 'Expanded all figure descriptions.' : 'Collapsed figure descriptions.');
  });
}

/* ---------------- Theme Toggle (<meta name="color-scheme"> per Modern Web Guidance) ---------------- */
function initTheme() {
  const schemeMeta = document.querySelector('meta[name="color-scheme"]');
  const darkMql = window.matchMedia('(prefers-color-scheme: dark)');

  const getStoredScheme = () => {
    try {
      const v = localStorage.getItem('color-scheme');
      return v === 'light' || v === 'dark' ? v : null;
    } catch {
      return null;
    }
  };

  const syncThemeUI = () => {
    const stored = getStoredScheme();
    if (schemeMeta) {
      schemeMeta.content = stored || 'light dark';
    }
    const rendered = stored || (darkMql.matches ? 'dark' : 'light');
    el.themeBtn.textContent = stored ? `Theme: ${stored === 'dark' ? 'Dark' : 'Light'}` : 'Theme';
    el.themeBtn.setAttribute(
      'aria-label',
      `Switch to ${rendered === 'dark' ? 'light' : 'dark'} theme`,
    );
  };

  syncThemeUI();
  darkMql.addEventListener('change', syncThemeUI);
  window.addEventListener('storage', (e) => {
    if (e.key === 'color-scheme') syncThemeUI();
  });

  el.themeBtn.addEventListener('click', () => {
    const stored = getStoredScheme();
    const systemScheme = darkMql.matches ? 'dark' : 'light';
    const currentRendered = stored || systemScheme;
    const target = currentRendered === 'dark' ? 'light' : 'dark';
    try {
      if (target === systemScheme) {
        localStorage.removeItem('color-scheme');
      } else {
        localStorage.setItem('color-scheme', target);
      }
    } catch {}
    syncThemeUI();
    announce(
      target === systemScheme
        ? `Color scheme reset to system default (${target}).`
        : `Color scheme set to ${target}.`,
    );
  });
}

/* ---------------- Corpus & Ground Truth Block Editor ---------------- */
const BLOCK_LABELS = [
  ['title', 'Title'],
  ['section_header', 'Heading'],
  ['text', 'Paragraph (Text)'],
  ['formula', 'Formula (Display LaTeX)'],
  ['list_item', 'List Item'],
  ['caption', 'Caption'],
  ['code', 'Code'],
  ['footnote', 'Footnote'],
  ['picture', 'Picture / Figure'],
  ['table', 'Table'],
];

function makeRemoveSampleButton(docId, displayLabel) {
  const rmBtn = document.createElement('button');
  rmBtn.type = 'button';
  rmBtn.className = 'btn btn-ghost btn-sm';
  rmBtn.textContent = 'Remove';
  rmBtn.setAttribute('aria-label', `Remove saved training sample ${displayLabel}`);
  let armTimer = null;
  rmBtn.addEventListener('click', async () => {
    if (rmBtn.dataset.armed !== 'true') {
      rmBtn.dataset.armed = 'true';
      rmBtn.textContent = 'Confirm?';
      clearTimeout(armTimer);
      armTimer = setTimeout(() => {
        delete rmBtn.dataset.armed;
        rmBtn.textContent = 'Remove';
      }, 3500);
      return;
    }
    clearTimeout(armTimer);
    rmBtn.disabled = true;
    clearError();
    try {
      const res = await fetch(`/api/dataset/${encodeURIComponent(docId)}`, { method: 'DELETE' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await refreshCorpus();
      announce(`Removed saved training sample ${docId}.`);
    } catch (err) {
      showError(`Could not remove training sample: ${err.message}`);
      rmBtn.disabled = false;
      delete rmBtn.dataset.armed;
      rmBtn.textContent = 'Remove';
    }
  });
  return rmBtn;
}

async function refreshCorpus() {
  try {
    const res = await fetch('/api/corpus');
    if (!res.ok) return;
    const data = await res.json();
    state.corpus = data.corpus || [];
    state.customSamples = data.custom_samples || [];
    const total = state.corpus.length || 10;
    const captured = state.corpus.filter((c) => c.captured).length;
    const customCount = state.customSamples.length;
    el.corpusCount.textContent = customCount > 0 ? `${captured}/${total} + ${customCount}` : `${captured}/${total}`;

    if (el.corpusSummaryBanner) {
      const allSaved = [
        ...state.corpus.filter((c) => c.captured).map((c) => c.saved_summary),
        ...state.customSamples,
      ].filter(Boolean);
      const trainDocs = allSaved.filter((s) => (s.split || 'train') === 'train');
      const holdoutDocs = allSaved.filter((s) => s.split === 'holdout');
      const trainPages = trainDocs.reduce((acc, s) => acc + (s.page_count || 1), 0);
      el.corpusSummaryBanner.textContent =
        `Total saved for LoRA training: ${allSaved.length} document(s) — ` +
        `${trainDocs.length} Train (${trainPages} page${trainPages === 1 ? '' : 's'}) · ` +
        `${holdoutDocs.length} Holdout Test.`;
    }

    // Populate Corpus ID selector inside Ground Truth Editor
    const prevVal = el.gtDocSelect.value;
    el.gtDocSelect.replaceChildren();
    const refGroup = document.createElement('optgroup');
    refGroup.label = 'Starter Calibration Sheets';
    for (const item of state.corpus) {
      const opt = document.createElement('option');
      opt.value = item.id;
      const mark = item.captured ? '✓ ' : '';
      const splitTag = item.split === 'holdout' ? 'Holdout' : 'Train';
      opt.textContent = `${mark}${item.id} (${splitTag}) — ${item.title}`;
      refGroup.appendChild(opt);
    }
    el.gtDocSelect.appendChild(refGroup);

    if (state.customSamples.length > 0) {
      const customGroup = document.createElement('optgroup');
      customGroup.label = 'Saved Custom Samples';
      for (const s of state.customSamples) {
        const opt = document.createElement('option');
        opt.value = s.doc_id;
        const splitTag = s.split === 'holdout' ? 'Holdout' : 'Train';
        opt.textContent = `✓ ${s.doc_id} (${splitTag}) — ${s.source_filename || 'Custom note'}`;
        customGroup.appendChild(opt);
      }
      el.gtDocSelect.appendChild(customGroup);
    }

    const customOpt = document.createElement('option');
    customOpt.value = '__custom__';
    customOpt.textContent = '+ New custom document ID…';
    el.gtDocSelect.appendChild(customOpt);
    if (prevVal && Array.from(el.gtDocSelect.options).some((o) => o.value === prevVal)) {
      el.gtDocSelect.value = prevVal;
    }
    syncCorpusSelectionUI();

    // Populate Custom Samples list inside Corpus modal
    if (el.customCorpusList) {
      el.customCorpusList.replaceChildren();
      if (!state.customSamples.length) {
        const emptyP = document.createElement('p');
        emptyP.className = 'muted';
        emptyP.textContent =
          'No custom samples saved yet. In Ground Truth Editor, choose "+ New custom document ID…" and click Save Ground Truth.';
        el.customCorpusList.appendChild(emptyP);
      } else {
        for (const s of state.customSamples) {
          const row = document.createElement('div');
          row.className = 'history-item';

          const info = document.createElement('div');
          info.className = 'history-item-info';
          const title = document.createElement('div');
          title.className = 'history-item-title';
          title.textContent = `${s.doc_id} · ${s.source_filename || 'Custom Note'}`;
          const meta = document.createElement('div');
          meta.className = 'history-item-meta';
          const splitStr = s.split === 'holdout' ? 'Holdout Test' : 'Train';
          const simPct = Math.round((s.metrics?.markdown_similarity || 0) * 100);
          const notesPart = s.notes ? ` · "${s.notes}"` : '';
          meta.textContent = `${splitStr} · ${s.page_count || 1}p · ${simPct}% raw match${notesPart}`;
          info.append(title, meta);

          const actions = document.createElement('div');
          actions.className = 'history-item-actions';

          const editBtn = document.createElement('button');
          editBtn.type = 'button';
          editBtn.className = 'btn btn-primary btn-sm';
          editBtn.textContent = 'Edit GT';
          editBtn.addEventListener('click', async () => {
            await openSavedGroundTruth(s.doc_id);
          });

          const dlJson = document.createElement('a');
          dlJson.href = `/api/dataset/${encodeURIComponent(s.doc_id)}/download/corrected/json`;
          dlJson.className = 'btn btn-ghost btn-sm';
          dlJson.textContent = 'JSON';
          dlJson.download = '';

          const dlHtml = document.createElement('a');
          dlHtml.href = `/api/dataset/${encodeURIComponent(s.doc_id)}/download/corrected/html`;
          dlHtml.className = 'btn btn-ghost btn-sm';
          dlHtml.textContent = 'HTML';
          dlHtml.download = '';

          const rmBtn = makeRemoveSampleButton(s.doc_id, s.doc_id);
          actions.append(editBtn, dlJson, dlHtml, rmBtn);
          row.append(info, actions);
          el.customCorpusList.appendChild(row);
        }
      }
    }

    // Populate Starter Reference Corpus list inside Corpus modal
    el.corpusList.replaceChildren();
    for (const item of state.corpus) {
      const row = document.createElement('div');
      row.className = 'history-item';

      const info = document.createElement('div');
      info.className = 'history-item-info';
      const title = document.createElement('div');
      title.className = 'history-item-title';
      title.textContent = `${item.id.toUpperCase()} · ${item.title}`;
      const meta = document.createElement('div');
      meta.className = 'history-item-meta';
      const splitStr = item.split === 'holdout' ? 'Holdout Test' : 'Train';
      const statusStr = item.captured
        ? `Captured (${Math.round((item.saved_summary?.metrics?.markdown_similarity || 0) * 100)}% raw match)`
        : 'Not captured yet';
      meta.textContent = `${item.topic} · ${splitStr} · ${item.pages}p · ${item.graphs} graph(s) · ${statusStr}`;
      info.append(title, meta);

      const actions = document.createElement('div');
      actions.className = 'history-item-actions';

      const sheetLink = document.createElement('a');
      sheetLink.href = item.url;
      sheetLink.target = '_blank';
      sheetLink.rel = 'noopener';
      sheetLink.className = 'btn btn-secondary btn-sm';
      sheetLink.textContent = 'Open sheet ↗';
      actions.appendChild(sheetLink);

      if (item.captured) {
        const editGtBtn = document.createElement('button');
        editGtBtn.type = 'button';
        editGtBtn.className = 'btn btn-primary btn-sm';
        editGtBtn.textContent = 'Edit GT';
        editGtBtn.addEventListener('click', async () => {
          await openSavedGroundTruth(item.id);
        });
        actions.appendChild(editGtBtn);

        const dlJson = document.createElement('a');
        dlJson.href = `/api/dataset/${encodeURIComponent(item.id)}/download/corrected/json`;
        dlJson.className = 'btn btn-ghost btn-sm';
        dlJson.textContent = 'JSON';
        dlJson.download = '';
        actions.appendChild(dlJson);

        const dlHtml = document.createElement('a');
        dlHtml.href = `/api/dataset/${encodeURIComponent(item.id)}/download/corrected/html`;
        dlHtml.className = 'btn btn-ghost btn-sm';
        dlHtml.textContent = 'HTML';
        dlHtml.download = '';
        actions.appendChild(dlHtml);

        actions.appendChild(makeRemoveSampleButton(item.id, item.id.toUpperCase()));
      }

      row.append(info, actions);
      el.corpusList.appendChild(row);
    }
  } catch {
    // Non-fatal
  }
}

function syncCorpusSelectionUI() {
  const val = el.gtDocSelect.value;
  el.gtCustomIdWrap.hidden = val !== '__custom__';
  const foundRef = state.corpus.find((c) => c.id === val);
  if (foundRef) {
    el.gtSplitSelect.value = foundRef.split;
    return;
  }
  const foundCustom = state.customSamples.find((s) => s.doc_id === val);
  if (foundCustom?.split) {
    el.gtSplitSelect.value = foundCustom.split;
  }
}

async function openSavedGroundTruth(docId) {
  clearError();
  try {
    const openRes = await fetch(`/api/dataset/${encodeURIComponent(docId)}/open`, { method: 'POST' });
    const payload = await openRes.json().catch(() => ({}));
    if (!openRes.ok) throw new Error(payload.detail || `HTTP ${openRes.status}`);
    const { sample, job: fullJob } = payload;

    loadJobIntoView(fullJob);
    await loadJobBlocksForEditor(fullJob);

    if (sample.blocks?.length) {
      state.editedBlocks = structuredClone(sample.blocks);
      renderEditorBlocks();
      markBlocksDirty();
      await syncEditedBlocksToJob({ silent: true });
    }
    if (Array.from(el.gtDocSelect.options).some((o) => o.value === docId)) {
      el.gtDocSelect.value = docId;
      syncCorpusSelectionUI();
    }
    if (sample.meta?.split) el.gtSplitSelect.value = sample.meta.split;
    if (sample.meta?.notes) el.gtNotes.value = sample.meta.notes;
    if (fullJob.status === 'restored') {
      refreshHistory();
    }

    el.corpusDialog.close();
    document.getElementById('tab-editor')?.click();
    announce(`Loaded saved ground truth for ${docId}.`);
  } catch (err) {
    showError(`Could not open saved ground truth: ${err.message}`);
  }
}

async function loadJobBlocksForEditor(job) {
  el.gtSaveStatus.hidden = true;
  if (!job) {
    el.editorEmpty.hidden = false;
    el.editorWorkspace.hidden = true;
    return;
  }

  // Auto-select matching corpus doc if filename mentions doc01..doc10
  const m = String(job.filename || '').match(/(doc(?:0[1-9]|10))/i);
  if (m) {
    const matched = m[1].toLowerCase();
    if (Array.from(el.gtDocSelect.options).some((o) => o.value === matched)) {
      el.gtDocSelect.value = matched;
      syncCorpusSelectionUI();
    }
  }

  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(job.job_id)}/blocks`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.rawBlocks = data.raw_blocks || data.blocks || [];
    state.editedBlocks = structuredClone(data.blocks || []);
    setBlocksDirty(false);
    el.editorEmpty.hidden = true;
    el.editorWorkspace.hidden = false;
    renderEditorBlocks();
  } catch (err) {
    showError(`Could not load editable blocks: ${err.message}`);
  }
}

function serializeEditedBlocks() {
  return state.editedBlocks.map((b) => ({
    self_ref: b.self_ref || null,
    merged_refs: b.merged_refs || [],
    page_no: b.page_no || 1,
    label: b.label || 'text',
    text: b.text || '',
    level: b.level || 1,
    enumerated: Boolean(b.enumerated),
    alt_text: b.alt_text || '',
    long_description: b.long_description || '',
    classification: b.classification || '',
    figure_index: b.figure_index ?? null,
    table_num_rows: b.table_num_rows || 0,
    table_num_cols: b.table_num_cols || 0,
    table_cells: Array.isArray(b.table_cells) ? b.table_cells : null,
  }));
}

function setBlocksDirty(isDirty) {
  state.blocksDirty = isDirty;
  if (!el.gtSyncBtn) return;
  el.gtSyncBtn.disabled = !isDirty;
  el.gtSyncBtn.textContent = isDirty ? 'Apply to Views & Exports' : 'Views in sync';
}

function markBlocksDirty() {
  setBlocksDirty(true);
}

function updateJobOutputsInPlace(updatedJob) {
  if (!updatedJob) return;
  state.job = updatedJob;
  updateAddToCourseButton();
  el.exportSummary.textContent = `${updatedJob.filename} · ${updatedJob.pipeline_name} · ${updatedJob.page_count} page(s) · ${updatedJob.figures.length} figure(s)`;
  renderCurrentPage();
  renderWcagAudit();
  renderOutputs();
  renderStatsAndFigures();
  if ((updatedJob.courses || []).length > 0) {
    refreshCourses({ keepSelection: true });
  }
}

async function syncEditedBlocksToJob({ resetToRaw = false, silent = false } = {}) {
  if (!state.job) return;
  if (state.syncPromise) {
    await state.syncPromise;
    if (!resetToRaw && !state.blocksDirty) return;
  }

  if (el.gtSyncBtn) {
    el.gtSyncBtn.disabled = true;
    el.gtSyncBtn.textContent = 'Syncing…';
  }

  const run = (async () => {
    try {
      const res = await fetch(`/api/jobs/${encodeURIComponent(state.job.job_id)}/apply-blocks`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          blocks: resetToRaw ? [] : serializeEditedBlocks(),
          reset_to_raw: resetToRaw,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      updateJobOutputsInPlace(data);
      setBlocksDirty(false);
      renderEditorBlocks();
      if (!silent) {
        announce(
          resetToRaw
            ? 'Restored all views and exports to untouched raw output.'
            : 'Applied Ground Truth edits across all views and exports.',
        );
      }
    } catch (err) {
      setBlocksDirty(true);
      showError(`Could not sync edits to views: ${err.message}`);
    } finally {
      state.syncPromise = null;
    }
  })();

  state.syncPromise = run;
  await run;
}

function smartMergeBlocks(prev, cur) {
  const prevRefs = prev.merged_refs?.length ? prev.merged_refs : (prev.self_ref ? [prev.self_ref] : []);
  const curRefs = cur.merged_refs?.length ? cur.merged_refs : (cur.self_ref ? [cur.self_ref] : []);
  const mergedRefs = [...prevRefs, ...curRefs];

  let prevText = (prev.text || '').trim();
  let curText = (cur.text || '').trim();
  let mergedLabel = prev.label;

  if (prev.label === 'formula' && cur.label !== 'formula') {
    prevText = prevText ? `$${prevText}$` : '';
    mergedLabel = cur.label === 'list_item' ? 'list_item' : 'text';
  } else if (prev.label !== 'formula' && cur.label === 'formula') {
    curText = curText ? `$${curText}$` : '';
  }

  return {
    ...prev,
    label: mergedLabel,
    merged_refs: mergedRefs,
    text: [prevText, curText].filter(Boolean).join(' '),
  };
}

function highlightBboxByRef(ref, pageNo) {
  if (!state.job) return;
  if (pageNo && state.job.pages.length) {
    const idx = state.job.pages.findIndex((p) => p.page_no === pageNo);
    if (idx >= 0 && idx !== state.currentPageIndex) {
      state.currentPageIndex = idx;
      renderCurrentPage();
    }
  }
  if (!ref) return;
  const rects = Array.from(el.bboxOverlay.querySelectorAll('.bbox-rect'));
  const els = (state.job.elements || []).filter((e) => e.page_no === activePageNumber());
  const matchIdx = els.findIndex((e) => e.self_ref === ref);
  if (matchIdx >= 0 && rects[matchIdx]) {
    for (const r of rects) r.classList.remove('is-active');
    rects[matchIdx].classList.add('is-active');
  }
}

function updateMathPreview(previewEl, label, text) {
  const trimmed = (text || '').trim();
  const hasMath = label === 'formula' || trimmed.includes('$') || trimmed.includes('\\(') || trimmed.includes('\\[');
  if (!trimmed || !hasMath) {
    previewEl.hidden = true;
    return;
  }
  previewEl.hidden = false;
  previewEl.textContent = label === 'formula' ? `\\[${trimmed}\\]` : trimmed;
  if (window.MathJax?.typesetPromise) {
    window.MathJax.typesetClear?.([previewEl]);
    window.MathJax.typesetPromise([previewEl]).catch(() => {});
  }
}

function renderEditorBlocks() {
  const list = el.gtBlocksList;
  list.replaceChildren();
  const filterPage = state.scope === 'page' ? activePageNumber() : null;
  const flaggedByRef = new Map(
    (state.job?.flagged_crops || []).map((f) => [f.self_ref, f]),
  );
  const hasCropVlm = (state.info?.vision_models || []).length > 0;

  state.editedBlocks.forEach((block, idx) => {
    if (filterPage !== null && block.page_no !== filterPage) return;

    const card = document.createElement('article');
    card.className = 'gt-card';
    if (block.self_ref) {
      card.dataset.ref = block.self_ref;
    }
    const flagInfo = block.self_ref ? flaggedByRef.get(block.self_ref) : null;
    if (flagInfo) {
      card.classList.add('is-flagged');
    }

    const head = document.createElement('div');
    head.className = 'gt-card-head';

    const meta = document.createElement('div');
    meta.className = 'gt-card-meta';

    const num = document.createElement('span');
    num.className = 'gt-card-num mono';
    num.textContent = `#${idx + 1} · p.${block.page_no}`;

    const labelSelect = document.createElement('select');
    labelSelect.className = 'select-sm';
    labelSelect.setAttribute('aria-label', `Block ${idx + 1} type`);
    for (const [val, lbl] of BLOCK_LABELS) {
      const opt = document.createElement('option');
      opt.value = val;
      opt.textContent = lbl;
      labelSelect.appendChild(opt);
    }
    labelSelect.value = block.label;
    labelSelect.disabled = block.label === 'table';
    labelSelect.addEventListener('change', () => {
      state.editedBlocks[idx].label = labelSelect.value;
      markBlocksDirty();
      renderEditorBlocks();
    });
    meta.append(num, labelSelect);

    if (block.label === 'section_header') {
      const levelSelect = document.createElement('select');
      levelSelect.className = 'select-sm';
      levelSelect.setAttribute('aria-label', `Block ${idx + 1} heading level`);
      for (const [lvlVal, lvlText] of [
        ['1', 'H2 (Main)'],
        ['2', 'H3 (Sub)'],
        ['3', 'H4 (Detail)'],
      ]) {
        const opt = document.createElement('option');
        opt.value = lvlVal;
        opt.textContent = lvlText;
        levelSelect.appendChild(opt);
      }
      levelSelect.value = String(Math.max(1, Math.min(3, Number(block.level) || 1)));
      levelSelect.addEventListener('change', () => {
        state.editedBlocks[idx].level = parseInt(levelSelect.value, 10) || 1;
        markBlocksDirty();
      });
      meta.appendChild(levelSelect);
    } else if (block.label === 'list_item') {
      const listKindSelect = document.createElement('select');
      listKindSelect.className = 'select-sm';
      listKindSelect.setAttribute('aria-label', `Block ${idx + 1} list style`);
      for (const [enumVal, enumText] of [
        ['false', '• Bullet'],
        ['true', '1. Numbered'],
      ]) {
        const opt = document.createElement('option');
        opt.value = enumVal;
        opt.textContent = enumText;
        listKindSelect.appendChild(opt);
      }
      listKindSelect.value = String(Boolean(block.enumerated));
      listKindSelect.addEventListener('change', () => {
        state.editedBlocks[idx].enumerated = listKindSelect.value === 'true';
        markBlocksDirty();
      });
      meta.appendChild(listKindSelect);
    }
    if (flagInfo) {
      const flagPill = document.createElement('span');
      flagPill.className = 'gt-flag-pill';
      flagPill.textContent = `! ${flagInfo.reasons?.[0] || 'Check OCR'}`;
      meta.appendChild(flagPill);
    }

    const actions = document.createElement('div');
    actions.className = 'gt-card-actions';

    const blockRefs = block.merged_refs?.length ? block.merged_refs : (block.self_ref ? [block.self_ref] : []);
    if (hasCropVlm && blockRefs.length > 0 && block.label !== 'table' && block.label !== 'picture') {
      const rereadBtn = document.createElement('button');
      rereadBtn.type = 'button';
      rereadBtn.className = 'btn btn-secondary btn-sm';
      rereadBtn.textContent = 'Re-read crop';
      rereadBtn.setAttribute('aria-label', `Re-read crop for block ${idx + 1}`);
      rereadBtn.addEventListener('click', async () => {
        if (!state.job) return;
        clearError();
        rereadBtn.disabled = true;
        rereadBtn.textContent = 'Reading…';
        highlightBboxByRef(block.self_ref || blockRefs[0], block.page_no);
        const chosenModel = el.optCropVlm?.value && el.optCropVlm.value !== '__context__' ? el.optCropVlm.value : 'auto';
        try {
          const res = await fetch(`/api/jobs/${encodeURIComponent(state.job.job_id)}/reread-crop`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              refs: blockRefs,
              label: state.editedBlocks[idx].label,
              model: chosenModel,
            }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          state.editedBlocks[idx].text = data.text;
          state.editedBlocks[idx]._cropPreview = data.crop_data_uri || null;
          markBlocksDirty();
          renderEditorBlocks();
          announce(`Re-read block ${idx + 1} with ${data.model_used}.`);
        } catch (err) {
          showError(`Crop re-read failed: ${err.message}`);
          rereadBtn.disabled = false;
          rereadBtn.textContent = 'Re-read crop';
        }
      });
      actions.appendChild(rereadBtn);
    }

    if (idx > 0 && block.label !== 'table' && block.label !== 'picture' && state.editedBlocks[idx - 1].label !== 'table' && state.editedBlocks[idx - 1].label !== 'picture') {
      const mergeBtn = document.createElement('button');
      mergeBtn.type = 'button';
      mergeBtn.className = 'btn btn-secondary btn-sm';
      mergeBtn.textContent = 'Merge ↑';
      mergeBtn.title = 'Merge into previous block (wraps formula in $...$)';
      mergeBtn.addEventListener('click', () => {
        state.editedBlocks[idx - 1] = smartMergeBlocks(state.editedBlocks[idx - 1], state.editedBlocks[idx]);
        state.editedBlocks.splice(idx, 1);
        markBlocksDirty();
        renderEditorBlocks();
      });
      actions.appendChild(mergeBtn);
    }

    if (idx > 0) {
      const upBtn = document.createElement('button');
      upBtn.type = 'button';
      upBtn.className = 'btn btn-ghost btn-sm';
      upBtn.textContent = '↑';
      upBtn.setAttribute('aria-label', `Move block ${idx + 1} up`);
      upBtn.addEventListener('click', () => {
        [state.editedBlocks[idx - 1], state.editedBlocks[idx]] = [state.editedBlocks[idx], state.editedBlocks[idx - 1]];
        markBlocksDirty();
        renderEditorBlocks();
      });
      actions.appendChild(upBtn);
    }

    if (idx < state.editedBlocks.length - 1) {
      const dnBtn = document.createElement('button');
      dnBtn.type = 'button';
      dnBtn.className = 'btn btn-ghost btn-sm';
      dnBtn.textContent = '↓';
      dnBtn.setAttribute('aria-label', `Move block ${idx + 1} down`);
      dnBtn.addEventListener('click', () => {
        [state.editedBlocks[idx + 1], state.editedBlocks[idx]] = [state.editedBlocks[idx], state.editedBlocks[idx + 1]];
        markBlocksDirty();
        renderEditorBlocks();
      });
      actions.appendChild(dnBtn);
    }

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'btn btn-ghost btn-sm';
    delBtn.textContent = 'Delete';
    delBtn.setAttribute('aria-label', `Delete block ${idx + 1}`);
    delBtn.addEventListener('click', () => {
      state.editedBlocks.splice(idx, 1);
      markBlocksDirty();
      renderEditorBlocks();
    });
    actions.appendChild(delBtn);

    head.append(meta, actions);
    card.appendChild(head);

    const previewEl = document.createElement('div');
    previewEl.className = 'gt-math-preview';
    previewEl.hidden = true;

    if (block.label === 'table') {
      if (Array.isArray(block.table_cells) && block.table_cells.length > 0) {
        const wrap = document.createElement('div');
        wrap.className = 'gt-table-wrap';
        const tbl = document.createElement('table');
        tbl.className = 'gt-table-editor';
        const tbody = document.createElement('tbody');

        // Group cells by start_row_offset_idx
        const rowsMap = new Map();
        for (const cell of block.table_cells) {
          const r = cell.start_row_offset_idx ?? 0;
          if (!rowsMap.has(r)) rowsMap.set(r, []);
          rowsMap.get(r).push(cell);
        }
        const sortedRows = Array.from(rowsMap.keys()).sort((a, b) => a - b);
        for (const rIdx of sortedRows) {
          const tr = document.createElement('tr');
          const rowCells = rowsMap.get(rIdx).sort((a, b) => (a.start_col_offset_idx ?? 0) - (b.start_col_offset_idx ?? 0));
          for (const cell of rowCells) {
            const cellEl = document.createElement(cell.column_header || cell.row_header ? 'th' : 'td');
            if ((cell.row_span || 1) > 1) cellEl.rowSpan = cell.row_span;
            if ((cell.col_span || 1) > 1) cellEl.colSpan = cell.col_span;

            const ta = document.createElement('textarea');
            ta.className = 'gt-cell-input';
            ta.rows = Math.min(4, Math.max(1, Math.ceil((cell.text || '').length / 26)));
            ta.value = cell.text || '';
            ta.setAttribute('aria-label', `Table row ${rIdx + 1} col ${(cell.start_col_offset_idx ?? 0) + 1}`);
            ta.addEventListener('input', () => {
              cell.text = ta.value;
              markBlocksDirty();
            });
            ta.addEventListener('focus', () => highlightBboxByRef(block.self_ref, block.page_no));
            cellEl.appendChild(ta);
            tr.appendChild(cellEl);
          }
          tbody.appendChild(tr);
        }
        tbl.appendChild(tbody);
        wrap.appendChild(tbl);
        card.appendChild(wrap);
      } else {
        const p = document.createElement('p');
        p.className = 'muted';
        p.textContent = block.text || 'Table structure preserved automatically.';
        card.appendChild(p);
      }
    } else if (block.label === 'picture') {
      const figWrap = document.createElement('div');
      figWrap.className = 'gt-figure-editor';

      const jobFig = (state.job?.figures || []).find(
        (f) => (block.self_ref && f.self_ref === block.self_ref) || (block.figure_index && f.index === block.figure_index),
      );
      if (jobFig?.url || block.classification || jobFig?.classification) {
        const previewRow = document.createElement('div');
        previewRow.className = 'gt-figure-preview-row';
        if (jobFig?.url) {
          const thumb = document.createElement('img');
          thumb.className = 'gt-figure-thumb';
          thumb.src = jobFig.url;
          thumb.alt = block.alt_text || jobFig.alt || `Figure preview on page ${block.page_no}`;
          previewRow.appendChild(thumb);
        }
        const infoCol = document.createElement('div');
        const clsText = jobFig?.classification || block.classification;
        if (clsText) {
          const clsBadge = document.createElement('span');
          clsBadge.className = 'pill';
          clsBadge.textContent = clsText;
          infoCol.appendChild(clsBadge);
        }
        previewRow.appendChild(infoCol);
        figWrap.appendChild(previewRow);
      }

      const makeSubfield = (idSuffix, labelText, initialVal, rows, placeholder, onInput) => {
        const field = document.createElement('div');
        field.className = 'gt-subfield';
        const lbl = document.createElement('label');
        const inputId = `gt-fig-${idx}-${idSuffix}`;
        lbl.htmlFor = inputId;
        lbl.textContent = labelText;
        const ta = document.createElement('textarea');
        ta.id = inputId;
        ta.className = 'gt-textarea';
        ta.rows = rows;
        ta.value = initialVal || '';
        ta.placeholder = placeholder;
        ta.addEventListener('input', () => {
          markBlocksDirty();
          onInput(ta.value);
        });
        ta.addEventListener('focus', () => highlightBboxByRef(block.self_ref, block.page_no));
        field.append(lbl, ta);
        return field;
      };

      figWrap.append(
        makeSubfield(
          'caption',
          'Visible Figure Caption (<figcaption>)',
          block.text,
          2,
          'e.g. Figure 1: Shaded area under y = x√(1+x²) on [0, √3].',
          (v) => { state.editedBlocks[idx].text = v; },
        ),
        makeSubfield(
          'alt',
          'Short Alt Text (plain text for img[alt] — avoid $ or LaTeX commands)',
          block.alt_text,
          2,
          'Concise plain-text summary announced by screen readers…',
          (v) => { state.editedBlocks[idx].alt_text = v; },
        ),
        makeSubfield(
          'desc',
          'Long Visual Description (expandable <details>, \\(...\\) math supported)',
          block.long_description,
          3,
          'Detailed description of axes, curves, arrows, shaded regions, or chart trends…',
          (v) => {
            state.editedBlocks[idx].long_description = v;
            updateMathPreview(previewEl, 'text', v);
          },
        ),
      );
      figWrap.appendChild(previewEl);
      updateMathPreview(previewEl, 'text', block.long_description || '');
      card.appendChild(figWrap);
    } else {
      if (block._cropPreview) {
        const cropImg = document.createElement('img');
        cropImg.className = 'gt-crop-strip';
        cropImg.src = block._cropPreview;
        cropImg.alt = `Cropped handwriting region for block ${idx + 1}`;
        card.appendChild(cropImg);
      }
      const ta = document.createElement('textarea');
      ta.className = 'gt-textarea';
      ta.value = block.text || '';
      ta.rows = Math.min(8, Math.max(2, Math.ceil((block.text || '').length / 64)));
      ta.setAttribute('aria-label', `Block ${idx + 1} content`);
      let debounce = null;
      ta.addEventListener('input', () => {
        state.editedBlocks[idx].text = ta.value;
        markBlocksDirty();
        clearTimeout(debounce);
        debounce = setTimeout(() => updateMathPreview(previewEl, state.editedBlocks[idx].label, ta.value), 220);
      });
      ta.addEventListener('focus', () => highlightBboxByRef(block.self_ref, block.page_no));
      card.append(ta, previewEl);
      updateMathPreview(previewEl, block.label, block.text);
    }

    list.appendChild(card);
  });
}

async function saveGroundTruth() {
  if (!state.job) return;
  clearError();
  const docId = el.gtDocSelect.value === '__custom__' ? el.gtCustomId.value.trim() : el.gtDocSelect.value;
  if (!docId) {
    showError('Please choose a Corpus ID or enter a Custom ID before saving ground truth.');
    return;
  }

  el.gtSaveBtn.disabled = true;
  el.gtSaveBtn.textContent = 'Saving…';
  try {
    const res = await fetch('/api/dataset/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        job_id: state.job.job_id,
        doc_id: docId,
        split: el.gtSplitSelect.value,
        notes: el.gtNotes.value.trim(),
        blocks: serializeEditedBlocks(),
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

    const m = data.meta.metrics;
    const simPct = Math.round((m.markdown_similarity || 0) * 100);
    if (data.updated_job) {
      updateJobOutputsInPlace(data.updated_job);
      setBlocksDirty(false);
      renderEditorBlocks();
    } else if (data.wcag_audit && state.job) {
      state.job.wcag_audit = data.wcag_audit;
      renderWcagAudit();
    }
    el.gtSaveStatus.replaceChildren();
    const msg = document.createElement('div');
    const wcagNote = m.wcag_score !== undefined ? ` · WCAG 2.2 AA: ${m.wcag_score}%` : '';
    msg.textContent = `Saved ground truth for "${data.meta.doc_id}" (${data.meta.split}) · Raw vs. Edited match: ${simPct}%${wcagNote} · ${m.blocks_changed} edited, ${m.blocks_merged} merged, ${m.blocks_deleted} deleted, ${m.blocks_added} added.`;
    const links = document.createElement('div');
    links.className = 'gt-save-links';
    const dbase = `/api/dataset/${encodeURIComponent(data.meta.doc_id)}/download`;
    for (const [label, url] of [
      ['Corrected HTML', `${dbase}/corrected/html`],
      ['Corrected EPUB 3', `${dbase}/corrected/epub`],
      ['Corrected LMS HTML', `${dbase}/corrected/lms_html`],
      ['Corrected JSON', `${dbase}/corrected/json`],
      ['Corrected DocLang', `${dbase}/corrected/doclang`],
      ['Raw HTML', `${dbase}/raw/html`],
    ]) {
      const a = document.createElement('a');
      a.href = url;
      a.download = '';
      a.textContent = label;
      links.appendChild(a);
    }
    el.gtSaveStatus.append(msg, links);
    el.gtSaveStatus.hidden = false;

    await refreshCorpus();
    if (Array.from(el.gtDocSelect.options).some((o) => o.value === data.meta.doc_id)) {
      el.gtDocSelect.value = data.meta.doc_id;
      el.gtCustomId.value = '';
      syncCorpusSelectionUI();
    }
    announce(`Saved ground truth for ${data.meta.doc_id}.`);
  } catch (err) {
    showError(`Save ground truth failed: ${err.message}`);
  } finally {
    el.gtSaveBtn.disabled = false;
    el.gtSaveBtn.textContent = 'Save Ground Truth';
  }
}

/* ---------------- Course Collections, Opt-in Indexing & Cited Q&A ---------------- */
function defaultLectureTitleForJob(job) {
  if (!job?.filename) return 'Lecture Notes';
  return job.filename.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').trim() || job.filename;
}

async function refreshCourses({ keepSelection = true, selectCourseId = null } = {}) {
  try {
    const res = await fetch('/api/courses');
    if (!res.ok) return;
    const data = await res.json();
    state.courses = data.courses || [];
    if (el.coursesTabCount) {
      el.coursesTabCount.textContent = String(state.courses.length);
    }

    if (selectCourseId) {
      state.activeCourseId = selectCourseId;
    } else if (!keepSelection || !state.courses.some((c) => c.course_id === state.activeCourseId)) {
      state.activeCourseId = state.courses[0]?.course_id || null;
    }

    renderCourseHubHeader();
    if (state.activeCourseId) {
      await loadActiveCourseDetail(state.activeCourseId);
    } else {
      state.activeCourseDetail = null;
      renderCourseWorkspace();
    }
    updateAddToCourseButton();
  } catch {
    // Non-fatal
  }
}

function renderCourseHubHeader() {
  if (!el.courseHubSelect) return;
  el.courseHubSelect.replaceChildren();
  if (!state.courses.length) {
    const emptyOpt = document.createElement('option');
    emptyOpt.value = '';
    emptyOpt.textContent = 'No courses created yet';
    el.courseHubSelect.appendChild(emptyOpt);
    el.courseHubSelect.disabled = true;
    if (el.hubDeleteCourseBtn) el.hubDeleteCourseBtn.hidden = true;
    return;
  }

  el.courseHubSelect.disabled = false;
  for (const c of state.courses) {
    const opt = document.createElement('option');
    opt.value = c.course_id;
    const codePrefix = c.code ? `${c.code} · ` : '';
    opt.textContent = `${codePrefix}${c.name} (${c.doc_count} doc${c.doc_count === 1 ? '' : 's'})`;
    el.courseHubSelect.appendChild(opt);
  }
  if (state.activeCourseId) {
    el.courseHubSelect.value = state.activeCourseId;
  }
  if (el.hubDeleteCourseBtn) {
    el.hubDeleteCourseBtn.hidden = !state.activeCourseId;
  }
}

async function loadActiveCourseDetail(courseId) {
  if (!courseId) {
    state.activeCourseDetail = null;
    renderCourseWorkspace();
    return;
  }
  try {
    const res = await fetch(`/api/courses/${encodeURIComponent(courseId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const detail = await res.json();
    state.activeCourseDetail = detail;
    if (!state.courseScopedJobs.has(courseId)) {
      state.courseScopedJobs.set(courseId, new Set());
    }
    const guides = detail.study_artifacts || [];
    if (!guides.length) {
      state.activeStudyArtifact = null;
    } else if (!state.activeStudyArtifact || state.activeStudyArtifact.course_id !== courseId || !guides.some((g) => g.artifact_id === state.activeStudyArtifact.artifact_id)) {
      await fetchAndRenderStudyArtifact(courseId, guides[0].artifact_id, { skipCourseRefresh: true });
    }
    renderCourseWorkspace();
  } catch (err) {
    showError(`Could not load course details: ${err.message}`);
  }
}

function renderCourseWorkspace() {
  const detail = state.activeCourseDetail;
  if (!detail) {
    if (el.courseHubEmpty) el.courseHubEmpty.hidden = false;
    if (el.courseHubWorkspace) el.courseHubWorkspace.hidden = true;
    return;
  }
  if (el.courseHubEmpty) el.courseHubEmpty.hidden = true;
  if (el.courseHubWorkspace) el.courseHubWorkspace.hidden = false;

  renderCourseDocsList();
  renderCourseQaThread();
  renderStudyGeneratorPanel();
}

function renderCourseDocsList() {
  const detail = state.activeCourseDetail;
  if (!detail || !el.courseDocsList || !el.courseDocsSummary) return;

  const docs = detail.documents || [];
  const totalChunks = detail.total_chunks || 0;
  el.courseDocsSummary.textContent = `Indexed Course Documents (${docs.length} · ${totalChunks} chunks)`;
  el.courseDocsList.replaceChildren();

  if (!docs.length) {
    const p = document.createElement('p');
    p.className = 'muted';
    p.textContent = state.job
      ? 'No documents indexed in this course yet. Click "+ Index Current Doc" above or "+ Add to Course" in the toolbar.'
      : 'No documents indexed in this course yet. Convert a lecture scan or PDF, then click "+ Add to Course".';
    el.courseDocsList.appendChild(p);
    return;
  }

  const excluded = state.courseScopedJobs.get(detail.course_id) || new Set();

  for (const doc of docs) {
    const row = document.createElement('div');
    row.className = 'course-doc-row';
    if (state.job?.job_id === doc.job_id) {
      row.classList.add('is-active-job');
    }

    const checkId = `course-doc-chk-${detail.course_id}-${doc.job_id}`;
    const labelWrap = document.createElement('label');
    labelWrap.className = 'course-doc-check';
    labelWrap.htmlFor = checkId;

    const chk = document.createElement('input');
    chk.type = 'checkbox';
    chk.id = checkId;
    chk.checked = !excluded.has(doc.job_id);
    chk.addEventListener('change', () => {
      if (chk.checked) excluded.delete(doc.job_id);
      else excluded.add(doc.job_id);
    });

    const info = document.createElement('div');
    info.className = 'course-doc-info';
    const title = document.createElement('div');
    title.className = 'course-doc-title';
    title.textContent = doc.title;
    const meta = document.createElement('div');
    meta.className = 'course-doc-meta';
    const vecLabel = doc.has_embeddings ? ' · Hybrid + Vectors' : ' · FTS5 + Math';
    meta.textContent = `${doc.filename} · ${doc.page_count}p · ${doc.chunk_count} chunks${vecLabel}`;
    info.append(title, meta);
    labelWrap.append(chk, info);

    const actions = document.createElement('div');
    actions.className = 'course-doc-actions';

    const viewBtn = document.createElement('button');
    viewBtn.type = 'button';
    viewBtn.className = 'btn btn-secondary btn-sm';
    viewBtn.textContent = state.job?.job_id === doc.job_id ? 'Viewing' : 'Open Scan';
    viewBtn.addEventListener('click', async () => {
      await ensureJobLoadedInLeftPane(doc.job_id);
    });

    const rmBtn = document.createElement('button');
    rmBtn.type = 'button';
    rmBtn.className = 'btn btn-ghost btn-sm';
    rmBtn.textContent = 'Remove';
    rmBtn.setAttribute('aria-label', `Remove ${doc.title} from ${detail.name}`);
    rmBtn.addEventListener('click', async () => {
      await removeDocumentFromCourse(detail.course_id, doc.job_id, doc.title);
    });

    actions.append(viewBtn, rmBtn);
    row.append(labelWrap, actions);
    el.courseDocsList.appendChild(row);
  }
}

async function openCourseAssignDialog() {
  if (!state.job || !el.courseAssignDialog) return;
  if (state.blocksDirty) {
    await syncEditedBlocksToJob({ silent: true });
  }
  await refreshCourses({ keepSelection: true });

  el.assignDocTitle.value = defaultLectureTitleForJob(state.job);
  renderAssignCurrentMemberships();

  el.assignCourseSelect.replaceChildren();
  for (const c of state.courses) {
    const opt = document.createElement('option');
    opt.value = c.course_id;
    const codeStr = c.code ? `${c.code} · ` : '';
    opt.textContent = `${codeStr}${c.name}`;
    el.assignCourseSelect.appendChild(opt);
  }
  const newOpt = document.createElement('option');
  newOpt.value = '__new__';
  newOpt.textContent = '+ Create a new course collection…';
  el.assignCourseSelect.appendChild(newOpt);

  if (state.activeCourseId && state.courses.some((c) => c.course_id === state.activeCourseId)) {
    el.assignCourseSelect.value = state.activeCourseId;
  } else if (state.courses.length > 0) {
    el.assignCourseSelect.value = state.courses[0].course_id;
  } else {
    el.assignCourseSelect.value = '__new__';
  }
  syncAssignCourseFieldset();
  el.courseAssignDialog.showModal();
}

function renderAssignCurrentMemberships() {
  if (!el.assignCurrentMemberships || !state.job) return;
  const memberships = state.job.courses || [];
  el.assignCurrentMemberships.replaceChildren();
  if (!memberships.length) {
    el.assignCurrentMemberships.hidden = true;
    return;
  }
  el.assignCurrentMemberships.hidden = false;
  for (const m of memberships) {
    const row = document.createElement('div');
    row.className = 'assign-membership-row';
    const label = document.createElement('span');
    const codeStr = m.code ? `${m.code} · ` : '';
    label.textContent = `✓ Indexed in ${codeStr}${m.name} (${m.chunk_count} chunks)`;
    const rmBtn = document.createElement('button');
    rmBtn.type = 'button';
    rmBtn.className = 'btn btn-ghost btn-sm';
    rmBtn.textContent = 'Remove';
    rmBtn.addEventListener('click', async () => {
      await removeDocumentFromCourse(m.course_id, state.job.job_id, state.job.filename);
      renderAssignCurrentMemberships();
    });
    row.append(label, rmBtn);
    el.assignCurrentMemberships.appendChild(row);
  }
}

function syncAssignCourseFieldset() {
  const isNew = el.assignCourseSelect?.value === '__new__';
  if (el.assignNewCourseFieldset) {
    el.assignNewCourseFieldset.hidden = !isNew;
  }
  if (el.assignNewCourseName) {
    el.assignNewCourseName.required = isNew;
  }
}

async function handleAssignCourseSubmit(e) {
  e.preventDefault();
  if (!state.job) return;
  clearError();

  let targetCourseId = el.assignCourseSelect.value;
  const docTitle = el.assignDocTitle.value.trim() || defaultLectureTitleForJob(state.job);

  el.assignSubmitBtn.disabled = true;
  el.assignSubmitBtn.textContent = 'Indexing…';
  try {
    if (targetCourseId === '__new__') {
      const courseName = el.assignNewCourseName.value.trim();
      const courseCode = el.assignNewCourseCode.value.trim();
      if (!courseName) {
        el.assignNewCourseName.focus();
        throw new Error('Please enter a name for the new course.');
      }
      const createRes = await fetch('/api/courses', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: courseName, code: courseCode }),
      });
      const created = await createRes.json().catch(() => ({}));
      if (!createRes.ok) throw new Error(created.detail || `HTTP ${createRes.status}`);
      targetCourseId = created.course_id;
      el.assignNewCourseName.value = '';
      el.assignNewCourseCode.value = '';
    }

    const idxRes = await fetch(`/api/courses/${encodeURIComponent(targetCourseId)}/documents`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: state.job.job_id, title: docTitle, use_embeddings: true }),
    });
    const idxData = await idxRes.json().catch(() => ({}));
    if (!idxRes.ok) throw new Error(idxData.detail || `HTTP ${idxRes.status}`);

    state.job.courses = idxData.job_courses || [];
    updateAddToCourseButton();
    await refreshCourses({ selectCourseId: targetCourseId });
    el.courseAssignDialog.close();
    document.getElementById('tab-courses')?.click();
    announce(
      `Indexed "${idxData.indexed?.title || docTitle}" (${idxData.indexed?.chunk_count ?? 0} chunks) into ${idxData.course?.name || 'course'}.`,
    );
  } catch (err) {
    showError(err.message || 'Could not index document into course.');
  } finally {
    el.assignSubmitBtn.disabled = false;
    el.assignSubmitBtn.textContent = 'Index into Course';
  }
}

async function quickIndexCurrentDocIntoActiveCourse() {
  if (!state.job || !state.activeCourseId) return;
  clearError();
  if (state.blocksDirty) {
    await syncEditedBlocksToJob({ silent: true });
  }
  const docTitle = defaultLectureTitleForJob(state.job);
  setBusy(true, `Indexing ${docTitle} into course…`);
  try {
    const res = await fetch(`/api/courses/${encodeURIComponent(state.activeCourseId)}/documents`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: state.job.job_id, title: docTitle, use_embeddings: true }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    state.job.courses = data.job_courses || [];
    await refreshCourses({ selectCourseId: state.activeCourseId });
    announce(`Indexed ${docTitle} (${data.indexed?.chunk_count ?? 0} chunks).`);
  } catch (err) {
    showError(`Indexing failed: ${err.message}`);
  } finally {
    setBusy(false);
  }
}

async function removeDocumentFromCourse(courseId, jobId, labelText = 'document') {
  clearError();
  try {
    const res = await fetch(
      `/api/courses/${encodeURIComponent(courseId)}/documents/${encodeURIComponent(jobId)}`,
      { method: 'DELETE' },
    );
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    if (state.job?.job_id === jobId) {
      state.job.courses = data.job_courses || [];
      updateAddToCourseButton();
    }
    await refreshCourses({ keepSelection: true });
    announce(`Removed ${labelText} from course.`);
  } catch (err) {
    showError(`Could not remove document from course: ${err.message}`);
  }
}

async function ensureJobLoadedInLeftPane(jobId) {
  if (!jobId) return false;
  if (state.job?.job_id === jobId) return true;
  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const fullJob = await res.json();
    loadJobIntoView(fullJob);
    return true;
  } catch (err) {
    showError(`Could not load cited document scan: ${err.message}`);
    return false;
  }
}

async function jumpToCourseCitation(cite) {
  if (!cite) return;
  const ok = await ensureJobLoadedInLeftPane(cite.job_id);
  if (!ok || !state.job) return;

  el.overlayToggle.checked = true;
  const pageIdx = state.job.pages.findIndex((p) => p.page_no === cite.page_no);
  if (pageIdx >= 0) {
    state.currentPageIndex = pageIdx;
  }
  state.activeCitationOverlay = {
    jobId: cite.job_id,
    pageNo: cite.page_no || 1,
    bbox: cite.bbox || null,
    refs: cite.refs || (cite.self_ref ? [cite.self_ref] : []),
    label: `Source [${cite.cite_index}]`,
    preview: `${cite.doc_title} · p.${cite.page_no}${cite.heading_path ? ` · ${cite.heading_path}` : ''}`,
  };
  renderCurrentPage();

  // Scroll left pane smoothly toward the highlighted region
  const citeRect = el.bboxOverlay.querySelector('.bbox-cite-highlight, .bbox-rect.is-active');
  if (citeRect) {
    citeRect.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
  }
  announce(`Highlighted citation ${cite.cite_index} from ${cite.doc_title}, page ${cite.page_no}.`);
}

function getScopedCourseJobIds(courseId) {
  const detail = state.activeCourseDetail;
  if (!detail || detail.course_id !== courseId) return null;
  const docs = detail.documents || [];
  const excluded = state.courseScopedJobs.get(courseId);
  if (!excluded || excluded.size === 0) return null;
  return docs.map((d) => d.job_id).filter((id) => !excluded.has(id));
}

async function askActiveCourse(questionText) {
  const courseId = state.activeCourseId;
  if (!courseId || state.busy) return;
  const cleanQ = questionText.trim();
  if (!cleanQ) return;

  clearError();
  if (state.blocksDirty && state.job?.courses?.some((c) => c.course_id === courseId)) {
    await syncEditedBlocksToJob({ silent: true });
  }

  const scopedJobIds = getScopedCourseJobIds(courseId);
  if (Array.isArray(scopedJobIds) && scopedJobIds.length === 0) {
    showError('At least one course document must be checked to run Q&A.');
    return;
  }

  const chosenModel = el.courseQaModel?.value || 'auto';
  setBusy(true, 'Searching course chunks & generating cited answer…');
  el.courseQaSubmitBtn.disabled = true;

  try {
    const res = await fetch(`/api/courses/${encodeURIComponent(courseId)}/ask`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        question: cleanQ,
        model: chosenModel,
        top_k: 6,
        job_ids: scopedJobIds,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

    if (!state.courseThreads.has(courseId)) {
      state.courseThreads.set(courseId, []);
    }
    state.courseThreads.get(courseId).unshift(data);
    el.courseQaInput.value = '';
    await renderCourseQaThread();
    announce(`Answered question using ${data.citations?.length || 0} course source(s).`);
  } catch (err) {
    showError(`Course Q&A failed: ${err.message}`);
  } finally {
    setBusy(false);
    el.courseQaSubmitBtn.disabled = false;
  }
}

async function renderCourseQaThread() {
  if (!el.courseQaThread) return;
  const courseId = state.activeCourseId;
  const turns = (courseId && state.courseThreads.get(courseId)) || [];
  el.courseQaThread.replaceChildren();
  if (el.courseQaClearBtn) {
    el.courseQaClearBtn.hidden = turns.length === 0;
  }
  updateCopyButtonAvailability();
  if (!turns.length) return;

  const mathTargets = [];
  for (const turn of turns) {
    const card = document.createElement('article');
    card.className = 'qa-turn-card';

    const qRow = document.createElement('div');
    qRow.className = 'qa-question-row';
    const qText = document.createElement('div');
    qText.className = 'qa-question-text';
    qText.textContent = turn.question;
    const modelChip = document.createElement('span');
    modelChip.className = 'pill';
    modelChip.textContent = turn.model_used || 'Hybrid Retrieval';
    qRow.append(qText, modelChip);
    card.appendChild(qRow);

    const ansBody = document.createElement('div');
    ansBody.className = 'qa-answer-body';
    safeSetDocumentHTML(ansBody, turn.answer_html || '<p class="muted">No answer returned.</p>');

    const citeByIndex = new Map((turn.citations || []).map((c) => [Number(c.cite_index), c]));
    for (const pill of ansBody.querySelectorAll('.cite-pill')) {
      const rawNum = pill.getAttribute('data-cite') || pill.textContent?.match(/^\[(\d+)\b/)?.[1];
      const citeObj = citeByIndex.get(Number(rawNum));
      if (citeObj) {
        pill.addEventListener('click', () => jumpToCourseCitation(citeObj));
      }
    }
    card.appendChild(ansBody);
    mathTargets.push(ansBody);

    if (turn.citations?.length) {
      const det = document.createElement('details');
      det.className = 'course-sources-details';
      const sum = document.createElement('summary');
      sum.textContent = `Matched Course Sources (${turn.citations.length}) — click to highlight scan`;
      det.appendChild(sum);

      const grid = document.createElement('div');
      grid.className = 'course-sources-grid';
      for (const cite of turn.citations) {
        const srcCard = document.createElement('div');
        srcCard.className = 'course-source-card';

        const srcHead = document.createElement('div');
        srcHead.className = 'course-source-head';
        const srcTitle = document.createElement('span');
        srcTitle.className = 'course-source-title';
        const secPart = cite.heading_path ? ` · ${cite.heading_path}` : '';
        srcTitle.textContent = `[${cite.cite_index}] ${cite.doc_title} · p.${cite.page_no}${secPart}`;

        const jumpBtn = document.createElement('button');
        jumpBtn.type = 'button';
        jumpBtn.className = 'btn btn-secondary btn-sm';
        jumpBtn.textContent = 'Highlight on Scan';
        jumpBtn.addEventListener('click', () => jumpToCourseCitation(cite));
        srcHead.append(srcTitle, jumpBtn);
        srcCard.appendChild(srcHead);

        if (cite.figure_url) {
          const figThumb = document.createElement('img');
          figThumb.className = 'course-source-thumb';
          figThumb.src = cite.figure_url;
          figThumb.alt = `Cited figure from ${cite.doc_title} page ${cite.page_no}`;
          figThumb.loading = 'lazy';
          srcCard.appendChild(figThumb);
        }

        const snippet = document.createElement('div');
        snippet.className = 'course-source-snippet';
        const rawSnippet = String(cite.content || '');
        snippet.textContent = rawSnippet.length > 320 ? `${rawSnippet.slice(0, 320)}…` : rawSnippet;
        srcCard.appendChild(snippet);
        mathTargets.push(snippet);

        grid.appendChild(srcCard);
      }
      det.appendChild(grid);
      card.appendChild(det);
    }

    el.courseQaThread.appendChild(card);
  }

  if (window.MathJax?.typesetPromise && mathTargets.length) {
    try {
      window.MathJax.typesetClear?.(mathTargets);
      await window.MathJax.typesetPromise(mathTargets);
    } catch {
      // Non-fatal
    }
  }
}

/* ---------------- STEM Study Generators & MCP Helpers ---------------- */
function selectedStudyKind() {
  const checked = el.courseStudyForm?.querySelector('input[name="kind"]:checked');
  return checked?.value || 'summary_sheet';
}

function syncStudyKindFormUI() {
  if (!el.studyCountField) return;
  el.studyCountField.hidden = selectedStudyKind() !== 'practice_problems';
}

async function fetchAndRenderStudyArtifact(courseId, artifactId, { skipCourseRefresh = false } = {}) {
  if (!courseId || !artifactId) return;
  try {
    const res = await fetch(
      `/api/courses/${encodeURIComponent(courseId)}/study-guides/${encodeURIComponent(artifactId)}`,
    );
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.activeStudyArtifact = await res.json();
    if (!skipCourseRefresh) {
      await renderStudyGeneratorPanel();
    }
  } catch (err) {
    showError(`Could not load study guide: ${err.message}`);
  }
}

function syncExpandSolutionsButtonState() {
  if (!el.studyExpandSolutionsBtn || !el.studyRenderedBody) return;
  const detailsEls = Array.from(el.studyRenderedBody.querySelectorAll('details.study-solution-details'));
  if (!detailsEls.length) {
    el.studyExpandSolutionsBtn.hidden = true;
    return;
  }
  el.studyExpandSolutionsBtn.hidden = false;
  const allOpen = detailsEls.every((d) => d.open);
  el.studyExpandSolutionsBtn.setAttribute('aria-expanded', String(allOpen));
  el.studyExpandSolutionsBtn.textContent = allOpen ? 'Collapse all solutions' : 'Expand all solutions';
}

async function renderStudyGeneratorPanel() {
  const detail = state.activeCourseDetail;
  if (!detail || !el.studyViewerShell) return;

  const guides = detail.study_artifacts || [];
  if (el.studySavedCount) {
    el.studySavedCount.textContent = `${guides.length} saved`;
  }

  if (!guides.length || !state.activeStudyArtifact || state.activeStudyArtifact.course_id !== detail.course_id) {
    el.studyViewerShell.hidden = true;
    updateCopyButtonAvailability();
    return;
  }

  el.studyViewerShell.hidden = false;
  updateCopyButtonAvailability();
  el.studySavedSelect.replaceChildren();
  for (const g of guides) {
    const opt = document.createElement('option');
    opt.value = g.artifact_id;
    opt.textContent = g.title;
    el.studySavedSelect.appendChild(opt);
  }
  const art = state.activeStudyArtifact;
  el.studySavedSelect.value = art.artifact_id;

  const expBase = `/api/courses/${encodeURIComponent(detail.course_id)}/study-guides/${encodeURIComponent(art.artifact_id)}/export`;
  if (el.studyDlHtml) el.studyDlHtml.href = `${expBase}/html`;
  if (el.studyDlEpub) el.studyDlEpub.href = `${expBase}/epub`;
  if (el.studyDlMd) el.studyDlMd.href = `${expBase}/md`;
  if (el.studyDlTex) el.studyDlTex.href = `${expBase}/tex`;

  safeSetDocumentHTML(el.studyRenderedBody, art.rendered_html || '<p class="muted">(Empty study guide)</p>');

  const citeByIndex = new Map((art.citations || []).map((c) => [Number(c.cite_index), c]));
  for (const pill of el.studyRenderedBody.querySelectorAll('.cite-pill')) {
    const rawNum = pill.getAttribute('data-cite') || pill.textContent?.match(/^\[(\d+)\b/)?.[1];
    const citeObj = citeByIndex.get(Number(rawNum));
    if (citeObj) {
      pill.addEventListener('click', () => jumpToCourseCitation(citeObj));
    }
  }

  for (const det of el.studyRenderedBody.querySelectorAll('details.study-solution-details')) {
    det.addEventListener('toggle', syncExpandSolutionsButtonState);
  }
  syncExpandSolutionsButtonState();

  if (window.MathJax?.typesetPromise) {
    try {
      window.MathJax.typesetClear?.([el.studyRenderedBody]);
      await window.MathJax.typesetPromise([el.studyRenderedBody]);
    } catch {
      // Non-fatal
    }
  }
}

async function handleGenerateStudyGuide(e) {
  e.preventDefault();
  const courseId = state.activeCourseId;
  if (!courseId || state.busy) return;
  clearError();

  if (state.blocksDirty && state.job?.courses?.some((c) => c.course_id === courseId)) {
    await syncEditedBlocksToJob({ silent: true });
  }

  const scopedJobIds = getScopedCourseJobIds(courseId);
  if (Array.isArray(scopedJobIds) && scopedJobIds.length === 0) {
    showError('At least one course document must be checked to generate study materials.');
    return;
  }

  const kind = selectedStudyKind();
  const topicFocus = el.studyTopicInput?.value.trim() || '';
  const probCount = parseInt(el.studyProblemCount?.value || '4', 10) || 4;
  const chosenModel = el.courseQaModel?.value || 'auto';

  const labelMap = {
    summary_sheet: 'Generating Summary & Formula Sheet…',
    practice_problems: `Generating ${probCount} Practice Problems with Worked Solutions…`,
    study_guide: 'Generating Exam Review & Study Guide…',
  };
  setBusy(true, labelMap[kind] || 'Generating study guide…');
  el.studyGenerateBtn.disabled = true;

  try {
    const res = await fetch(`/api/courses/${encodeURIComponent(courseId)}/study-guides`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        kind,
        topic_focus: topicFocus,
        problem_count: probCount,
        model: chosenModel,
        job_ids: scopedJobIds,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

    state.activeStudyArtifact = data;
    await loadActiveCourseDetail(courseId);
    announce(`Generated ${data.title}.`);
  } catch (err) {
    showError(`Study generation failed: ${err.message}`);
  } finally {
    setBusy(false);
    el.studyGenerateBtn.disabled = false;
  }
}

async function copyStudyLmsHtml() {
  const art = state.activeStudyArtifact;
  if (!art) return;
  clearError();
  try {
    const url = `/api/courses/${encodeURIComponent(art.course_id)}/study-guides/${encodeURIComponent(art.artifact_id)}/export/lms_html`;
    const res = await fetch(url);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const lmsHtml = await res.text();
    await navigator.clipboard.writeText(lmsHtml);
    const prev = el.studyCopyLmsBtn.textContent;
    el.studyCopyLmsBtn.textContent = 'Copied for LMS!';
    setTimeout(() => {
      el.studyCopyLmsBtn.textContent = prev;
    }, 1500);
    announce('Copied study guide HTML snippet for Canvas and LMS.');
  } catch (err) {
    showError(`Copy for LMS failed: ${err.message}`);
  }
}

/* ---------------- Event Wiring ---------------- */
function wireEvents() {
  el.pipelineSelect.addEventListener('change', () => {
    updatePipelineOptionsVisibility();
    if (state.stagedFile) {
      el.stagedMeta.textContent = `${formatBytes(state.stagedFile.size)} · Ready to convert with ${el.pipelineSelect.selectedOptions[0]?.textContent}`;
    }
  });
  el.optFigureMode?.addEventListener('change', updatePipelineOptionsVisibility);
  el.wcagRefineCropsBtn?.addEventListener('click', runHybridCropRefine);
  el.wcagEnrichFiguresBtn?.addEventListener('click', () => runFigureEnrichment());
  el.enrichAllFiguresBtn?.addEventListener('click', () => runFigureEnrichment());
  el.wcagAutofixBtn?.addEventListener('click', runWcagAutofix);

  el.openOptionsBtn.addEventListener('click', () => {
    el.optionsDialog.showModal();
    loadRuntimeInfo({ silent: true });
  });
  el.openCorpusBtn.addEventListener('click', () => {
    refreshCorpus();
    el.corpusDialog.showModal();
  });
  el.exportBtn.addEventListener('click', async () => {
    if (state.blocksDirty) {
      await syncEditedBlocksToJob({ silent: true });
    }
    el.exportDialog.showModal();
  });
  el.openHistoryBtn.addEventListener('click', () => {
    refreshHistory();
    el.historyDialog.showModal();
  });

  // Course Hub & Opt-in Indexing events
  el.addToCourseBtn?.addEventListener('click', openCourseAssignDialog);
  el.assignCourseSelect?.addEventListener('change', syncAssignCourseFieldset);
  el.courseAssignForm?.addEventListener('submit', handleAssignCourseSubmit);

  el.courseHubSelect?.addEventListener('change', async () => {
    state.activeCourseId = el.courseHubSelect.value || null;
    updateAddToCourseButton();
    await loadActiveCourseDetail(state.activeCourseId);
  });
  el.hubNewCourseBtn?.addEventListener('click', () => {
    if (!el.hubCreateForm) return;
    el.hubCreateForm.hidden = false;
    el.hubNewName?.focus();
  });
  el.hubCancelCreateBtn?.addEventListener('click', () => {
    if (el.hubCreateForm) el.hubCreateForm.hidden = true;
  });
  el.hubCreateForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = el.hubNewName?.value.trim() || '';
    const code = el.hubNewCode?.value.trim() || '';
    if (!name) {
      el.hubNewName?.focus();
      return;
    }
    clearError();
    try {
      const res = await fetch('/api/courses', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, code }),
      });
      const created = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(created.detail || `HTTP ${res.status}`);
      el.hubNewName.value = '';
      el.hubNewCode.value = '';
      el.hubCreateForm.hidden = true;
      await refreshCourses({ selectCourseId: created.course_id });
      announce(`Created course ${created.name}.`);
    } catch (err) {
      showError(`Could not create course: ${err.message}`);
    }
  });
  el.hubAddCurrentBtn?.addEventListener('click', quickIndexCurrentDocIntoActiveCourse);
  let deleteArmTimer = null;
  el.hubDeleteCourseBtn?.addEventListener('click', async () => {
    const detail = state.activeCourseDetail;
    if (!detail) return;
    if (el.hubDeleteCourseBtn.dataset.armed !== 'true') {
      el.hubDeleteCourseBtn.dataset.armed = 'true';
      el.hubDeleteCourseBtn.textContent = 'Confirm Delete?';
      announce(`Press Confirm Delete again to delete course ${detail.name}.`);
      clearTimeout(deleteArmTimer);
      deleteArmTimer = setTimeout(() => {
        delete el.hubDeleteCourseBtn.dataset.armed;
        el.hubDeleteCourseBtn.textContent = 'Delete Course';
      }, 3500);
      return;
    }
    clearTimeout(deleteArmTimer);
    delete el.hubDeleteCourseBtn.dataset.armed;
    el.hubDeleteCourseBtn.textContent = 'Delete Course';
    clearError();
    try {
      const res = await fetch(`/api/courses/${encodeURIComponent(detail.course_id)}`, { method: 'DELETE' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      state.courseThreads.delete(detail.course_id);
      state.courseScopedJobs.delete(detail.course_id);
      if (state.job?.courses) {
        state.job.courses = state.job.courses.filter((c) => c.course_id !== detail.course_id);
      }
      await refreshCourses({ keepSelection: false });
      announce(`Deleted course ${detail.name}.`);
    } catch (err) {
      showError(`Could not delete course: ${err.message}`);
    }
  });
  el.courseQaForm?.addEventListener('submit', (e) => {
    e.preventDefault();
    askActiveCourse(el.courseQaInput.value);
  });
  // IME-safe Enter submit (Modern Web Guidance)
  el.courseQaInput?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      el.courseQaForm?.requestSubmit();
    }
  });
  for (const chip of document.querySelectorAll('[data-qa-prompt]')) {
    chip.addEventListener('click', () => {
      const prompt = chip.getAttribute('data-qa-prompt') || '';
      if (el.courseQaInput) {
        el.courseQaInput.value = prompt;
        el.courseQaInput.focus();
      }
      askActiveCourse(prompt);
    });
  }
  el.courseQaClearBtn?.addEventListener('click', () => {
    if (state.activeCourseId) {
      state.courseThreads.delete(state.activeCourseId);
      renderCourseQaThread();
      announce('Cleared Q&A thread.');
    }
  });

  // STEM Study Generators & MCP Config events
  for (const radio of el.courseStudyForm?.querySelectorAll('input[name="kind"]') || []) {
    radio.addEventListener('change', syncStudyKindFormUI);
  }
  syncStudyKindFormUI();
  el.courseStudyForm?.addEventListener('submit', handleGenerateStudyGuide);
  el.studySavedSelect?.addEventListener('change', async () => {
    if (state.activeCourseId && el.studySavedSelect.value) {
      await fetchAndRenderStudyArtifact(state.activeCourseId, el.studySavedSelect.value);
    }
  });
  el.studyExpandSolutionsBtn?.addEventListener('click', () => {
    const expand = el.studyExpandSolutionsBtn.getAttribute('aria-expanded') !== 'true';
    for (const det of el.studyRenderedBody?.querySelectorAll('details.study-solution-details') || []) {
      det.open = expand;
    }
    syncExpandSolutionsButtonState();
    announce(expand ? 'Expanded all worked solutions.' : 'Collapsed all worked solutions.');
  });
  let studyDeleteTimer = null;
  el.studyDeleteBtn?.addEventListener('click', async () => {
    const art = state.activeStudyArtifact;
    if (!art) return;
    if (el.studyDeleteBtn.dataset.armed !== 'true') {
      el.studyDeleteBtn.dataset.armed = 'true';
      el.studyDeleteBtn.textContent = 'Confirm?';
      clearTimeout(studyDeleteTimer);
      studyDeleteTimer = setTimeout(() => {
        delete el.studyDeleteBtn.dataset.armed;
        el.studyDeleteBtn.textContent = 'Delete';
      }, 3500);
      return;
    }
    clearTimeout(studyDeleteTimer);
    delete el.studyDeleteBtn.dataset.armed;
    el.studyDeleteBtn.textContent = 'Delete';
    try {
      const res = await fetch(
        `/api/courses/${encodeURIComponent(art.course_id)}/study-guides/${encodeURIComponent(art.artifact_id)}`,
        { method: 'DELETE' },
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      state.activeStudyArtifact = null;
      await loadActiveCourseDetail(art.course_id);
      announce(`Deleted ${art.title}.`);
    } catch (err) {
      showError(`Could not delete study guide: ${err.message}`);
    }
  });
  el.studyCopyLmsBtn?.addEventListener('click', copyStudyLmsHtml);
  el.copyMcpConfigBtn?.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(el.mcpConfigSnippet?.textContent || '');
      const prev = el.copyMcpConfigBtn.textContent;
      el.copyMcpConfigBtn.textContent = 'Copied!';
      setTimeout(() => {
        el.copyMcpConfigBtn.textContent = prev;
      }, 1500);
      announce('Copied MCP server JSON configuration to clipboard.');
    } catch (err) {
      showError(`Clipboard copy failed: ${err.message}`);
    }
  });

  el.gtDocSelect.addEventListener('change', syncCorpusSelectionUI);
  el.gtAddBlockBtn.addEventListener('click', () => {
    state.editedBlocks.push({
      self_ref: null,
      merged_refs: [],
      page_no: activePageNumber(),
      label: 'text',
      text: '',
      level: 1,
      enumerated: false,
      editable: true,
    });
    markBlocksDirty();
    renderEditorBlocks();
  });
  el.gtResetBtn.addEventListener('click', async () => {
    state.editedBlocks = structuredClone(state.rawBlocks);
    el.gtSaveStatus.hidden = true;
    renderEditorBlocks();
    await syncEditedBlocksToJob({ resetToRaw: true });
  });
  el.gtSyncBtn?.addEventListener('click', () => syncEditedBlocksToJob());
  el.gtSaveBtn.addEventListener('click', saveGroundTruth);

  el.dismissErrorBtn.addEventListener('click', clearError);

  el.openFileBtn?.addEventListener('click', () => el.fileInput.click());
  el.emptyOpenBtn.addEventListener('click', () => el.fileInput.click());
  el.stagedChangeBtn.addEventListener('click', () => el.fileInput.click());
  el.fileInput.addEventListener('change', () => {
    if (el.fileInput.files?.[0]) {
      stageFile(el.fileInput.files[0]);
      el.fileInput.value = '';
    }
  });

  // Drag-and-drop onto left dropzone (and window-wide prevent default)
  const stopDrag = (e) => {
    e.preventDefault();
    e.stopPropagation();
  };
  for (const evt of ['dragenter', 'dragover']) {
    el.dropzone.addEventListener(evt, (e) => {
      stopDrag(e);
      el.dropzone.classList.add('is-dragover');
    });
  }
  for (const evt of ['dragleave', 'drop']) {
    el.dropzone.addEventListener(evt, (e) => {
      stopDrag(e);
      el.dropzone.classList.remove('is-dragover');
    });
  }
  el.dropzone.addEventListener('drop', (e) => {
    const file = e.dataTransfer?.files?.[0];
    if (file) stageFile(file);
  });

  el.convertBtn.addEventListener('click', () => runConversion({ reconvertExisting: !state.stagedFile }));
  el.stagedConvertBtn.addEventListener('click', () => runConversion({ reconvertExisting: false }));
  el.reconvertBtn.addEventListener('click', () => runConversion({ reconvertExisting: true }));

  el.prevPageBtn.addEventListener('click', () => {
    state.currentPageIndex -= 1;
    renderCurrentPage();
    if (state.scope === 'page') {
      renderOutputs();
      renderEditorBlocks();
    }
  });
  el.nextPageBtn.addEventListener('click', () => {
    state.currentPageIndex += 1;
    renderCurrentPage();
    if (state.scope === 'page') {
      renderOutputs();
      renderEditorBlocks();
    }
  });

  el.overlayToggle.addEventListener('change', () => {
    const page = state.job?.pages?.[state.currentPageIndex];
    if (page) renderBoundingBoxes(page);
  });

  el.zoomSelect.addEventListener('change', applyZoom);

  el.scopePageBtn.addEventListener('click', () => {
    state.scope = 'page';
    el.scopePageBtn.setAttribute('aria-pressed', 'true');
    el.scopeAllBtn.setAttribute('aria-pressed', 'false');
    renderOutputs();
    renderEditorBlocks();
  });
  el.scopeAllBtn.addEventListener('click', () => {
    state.scope = 'all';
    el.scopeAllBtn.setAttribute('aria-pressed', 'true');
    el.scopePageBtn.setAttribute('aria-pressed', 'false');
    renderOutputs();
    renderEditorBlocks();
  });

  el.copyActiveBtn.addEventListener('click', copyActiveTabContent);
  el.copyLmsBtn?.addEventListener('click', () => copyLmsHtml(el.copyLmsBtn));
  el.dialogCopyLmsBtn?.addEventListener('click', () => copyLmsHtml(el.dialogCopyLmsBtn));

  el.unloadBtn.addEventListener('click', async () => {
    try {
      const res = await fetch('/api/unload', { method: 'POST' });
      const data = await res.json();
      announce(data.unloaded ? 'Released cached Docling model from RAM.' : 'No model was currently loaded in RAM.');
      el.unloadBtn.textContent = data.unloaded ? 'RAM Freed' : 'Already Free';
      setTimeout(() => {
        el.unloadBtn.textContent = 'Free RAM';
      }, 1600);
    } catch (err) {
      showError(`Unload failed: ${err.message}`);
    }
  });
}

/* ---------------- Bootstrap ---------------- */
initTabs();
initDialogs();
initTheme();
initReaderPrefs();
wireEvents();
loadRuntimeInfo();
refreshCorpus();
refreshHistory();
refreshCourses();
