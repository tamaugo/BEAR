const UPPER_WORDS = new Set([
  'ABS', 'AC', 'A/C', 'AUX', 'AWD', 'BCM', 'CAN', 'CD', 'CVT', 'DC', 'DPF',
  'DSC', 'DSG', 'ECU', 'EGR', 'EPS', 'ESP', 'FWD', 'GPS', 'HID', 'HVAC',
  'ISG', 'LED', 'LHS', 'LSD', 'MAF', 'MAP', 'MP3', 'NSF', 'NSR', 'OBD',
  'OEM', 'OSF', 'OSR', 'PCM', 'PDC', 'RHS', 'RWD', 'SRS', 'TCM', 'TPMS',
  'USB', 'VVT', '2WD', '4WD', '4X4',
]);
const SMALL_WORDS = new Set(['a', 'an', 'and', 'at', 'by', 'for', 'in', 'of', 'on', 'or', 'the', 'to', 'with']);

const state = {
  outputDir: '',
  folderPath: '',
  photos: [],
  answersByKey: new Map(),
  recentNames: [],
  lastSaved: null,
  index: 0,
  currentHash: '',
  rotate: 0,
  zoom: 1,
  panX: 0,
  panY: 0,
  cropMode: false,
  activeTab: 'ebay',
  lastQuery: '',
  searchTimer: null,
};

const el = {
  openFolderBtn: document.getElementById('openFolderBtn'),
  carInput: document.getElementById('carInput'),
  setSelect: document.getElementById('setSelect'),
  progressText: document.getElementById('progressText'),
  progressFill: document.getElementById('progressFill'),
  revealBtn: document.getElementById('revealBtn'),
  photoName: document.getElementById('photoName'),
  rotateBtn: document.getElementById('rotateBtn'),
  zoomOutBtn: document.getElementById('zoomOutBtn'),
  zoomFitBtn: document.getElementById('zoomFitBtn'),
  zoomInBtn: document.getElementById('zoomInBtn'),
  cropOcrBtn: document.getElementById('cropOcrBtn'),
  viewerStage: document.getElementById('viewerStage'),
  emptyState: document.getElementById('emptyState'),
  photoImg: document.getElementById('photoImg'),
  cropBox: document.getElementById('cropBox'),
  ocrStatus: document.getElementById('ocrStatus'),
  ocrChips: document.getElementById('ocrChips'),
  partIndex: document.getElementById('partIndex'),
  savedState: document.getElementById('savedState'),
  pnInput: document.getElementById('pnInput'),
  nullBtn: document.getElementById('nullBtn'),
  nameInput: document.getElementById('nameInput'),
  recentNamesList: document.getElementById('recentNamesList'),
  recentNameChips: document.getElementById('recentNameChips'),
  priceInput: document.getElementById('priceInput'),
  quickPriceChips: document.getElementById('quickPriceChips'),
  saveNextBtn: document.getElementById('saveNextBtn'),
  sameLastBtn: document.getElementById('sameLastBtn'),
  skipBtn: document.getElementById('skipBtn'),
  prevBtn: document.getElementById('prevBtn'),
  nextBtn: document.getElementById('nextBtn'),
  tabEbay: document.getElementById('tabEbay'),
  tabGoogle: document.getElementById('tabGoogle'),
  webBackBtn: document.getElementById('webBackBtn'),
  webFwdBtn: document.getElementById('webFwdBtn'),
  webReloadBtn: document.getElementById('webReloadBtn'),
  searchBarInput: document.getElementById('searchBarInput'),
  searchNowBtn: document.getElementById('searchNowBtn'),
  ebayView: document.getElementById('ebayView'),
  googleView: document.getElementById('googleView'),
  toast: document.getElementById('toast'),
};

function capPiece(word, firstWord) {
  const clean = word.trim();
  if (!clean) return '';
  const upper = clean.toUpperCase();
  if (UPPER_WORDS.has(upper)) return upper;
  if (!firstWord && SMALL_WORDS.has(clean.toLowerCase())) return clean.toLowerCase();
  if (/\d/.test(clean) && /[A-Za-z]/.test(clean) && clean.length <= 4) return upper;
  return clean[0].toUpperCase() + clean.slice(1).toLowerCase();
}

function formatPartName(text) {
  const raw = String(text || '').trim().replace(/\s+/g, ' ');
  if (!raw) return '';
  return raw.split(' ').map((token, idx) => {
    const isFirst = idx === 0;
    if (UPPER_WORDS.has(token.toUpperCase())) return token.toUpperCase();
    if (token.includes('/')) return token.split('/').map((p) => capPiece(p, true)).join('/');
    if (token.includes('-')) return token.split('-').map((p) => capPiece(p, true)).join('-');
    return capPiece(token, isFirst);
  }).join(' ');
}

function formatPrice(text) {
  const cleaned = String(text || '').trim().replace(/[£$,\s]/g, '');
  if (!cleaned) return '';
  if (/^\d+$/.test(cleaned)) return `${parseInt(cleaned, 10)}.99`;
  if (/^\d+\.\d{1,2}$/.test(cleaned)) return parseFloat(cleaned).toFixed(2);
  return cleaned;
}

function showToast(msg) {
  el.toast.textContent = msg;
  el.toast.classList.remove('hidden');
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.toast.classList.add('hidden'), 1600);
}

function answerKey(photoName, sha) {
  return sha || photoName;
}

function findSavedAnswer(photoName, sha) {
  if (sha && state.answersByKey.has(sha)) return state.answersByKey.get(sha);
  return state.answersByKey.get(photoName) || null;
}

function refreshProgress() {
  const total = state.photos.length;
  if (!total) {
    el.progressText.textContent = 'No folder loaded';
    el.progressFill.style.width = '0%';
    return;
  }
  let done = 0;
  for (const p of state.photos) {
    if (state.answersByKey.has(p.sha || p.name) || state.answersByKey.has(p.name)) done += 1;
  }
  el.progressText.textContent = `${done} / ${total} done`;
  el.progressFill.style.width = `${Math.round((done / total) * 100)}%`;
}

function pushRecentName(name) {
  const clean = formatPartName(name);
  if (!clean) return;
  state.recentNames = [clean, ...state.recentNames.filter((n) => n !== clean)].slice(0, 20);
  renderRecentNames();
}

function renderRecentNames() {
  el.recentNamesList.innerHTML = state.recentNames
    .map((n) => `<option value="${n.replace(/"/g, '&quot;')}"></option>`)
    .join('');

  el.recentNameChips.innerHTML = '';
  for (const name of state.recentNames.slice(0, 6)) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'chip';
    btn.textContent = name;
    btn.addEventListener('click', () => {
      el.nameInput.value = name;
      scheduleAutoSearch(true);
      el.priceInput.focus();
    });
    el.recentNameChips.appendChild(btn);
  }
}

function applyPhotoTransform() {
  el.photoImg.style.transform = `translate(${state.panX}px, ${state.panY}px) scale(${state.zoom}) rotate(${state.rotate}deg)`;
}

function resetView() {
  state.zoom = 1;
  state.panX = 0;
  state.panY = 0;
  applyPhotoTransform();
}

function setNullMode(isNull) {
  el.nullBtn.classList.toggle('active', isNull);
  el.pnInput.disabled = isNull;
  if (isNull) {
    el.pnInput.value = '';
    el.nameInput.focus();
  }
}

function isNullMode() {
  return el.nullBtn.classList.contains('active');
}

function buildSearchQuery() {
  const car = el.carInput.value.trim();
  const pn = isNullMode() ? '' : el.pnInput.value.trim();
  const name = el.nameInput.value.trim();
  if (pn) return `${car} ${pn}`.trim();
  if (name) return `${car} ${name}`.trim();
  return car;
}

function runBrowserSearch(query, force = false) {
  const clean = String(query || '').trim();
  if (!clean) return;
  if (!force && clean === state.lastQuery) return;
  state.lastQuery = clean;
  el.searchBarInput.value = clean;
  const encoded = encodeURIComponent(clean);
  el.ebayView.loadURL(`https://www.ebay.co.uk/sch/i.html?_nkw=${encoded}&LH_PrefLoc=1`);
  el.googleView.loadURL(`https://www.google.co.uk/search?q=${encoded}`);
}

function scheduleAutoSearch(immediate = false) {
  clearTimeout(state.searchTimer);
  const query = buildSearchQuery();
  if (!query) return;
  if (immediate) {
    runBrowserSearch(query, true);
  } else {
    state.searchTimer = setTimeout(() => runBrowserSearch(query, false), 450);
  }
}

function applyOcrCode(code, focusName = true) {
  const clean = String(code || '').trim();
  if (!clean) return;
  setNullMode(false);
  el.pnInput.value = clean;
  window.reviewApp.copyText(clean);
  showToast(`Copied ${clean}`);
  scheduleAutoSearch(true);
  if (focusName) el.nameInput.focus();
}

function renderOcrChips(result) {
  el.ocrChips.innerHTML = '';
  if (!result) {
    el.ocrStatus.textContent = 'Idle';
    return;
  }
  if (result.error) {
    el.ocrStatus.textContent = result.error;
    return;
  }
  const numbers = result.numbers || [];
  const other = result.other || [];
  el.ocrStatus.textContent = numbers.length || other.length
    ? `${numbers.length} codes found (click to fill + copy)`
    : 'No text found (try Rotate or Crop OCR)';

  for (const code of numbers) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'chip chip-number';
    btn.textContent = code;
    btn.addEventListener('click', () => applyOcrCode(code, true));
    el.ocrChips.appendChild(btn);
  }
  for (const text of other) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'chip chip-other';
    btn.textContent = text;
    btn.addEventListener('click', () => applyOcrCode(text, true));
    el.ocrChips.appendChild(btn);
  }
}

async function runOcrForCurrent(crop = null) {
  const photo = state.photos[state.index];
  if (!photo) return;
  el.ocrStatus.textContent = crop ? 'Reading selection...' : 'Reading label...';
  const res = await window.reviewApp.runOcr(photo.path, state.rotate, crop);
  if (state.photos[state.index]?.path === photo.path) {
    renderOcrChips(res);
    if (crop && !res.error) {
      const top = (res.numbers && res.numbers[0]) || (res.other && res.other[0]);
      if (top) applyOcrCode(top, true);
    }
  }
}

function preloadNext() {
  const nextPhoto = state.photos[state.index + 1];
  if (!nextPhoto) return;
  const img = new Image();
  img.src = `file://${encodeURI(nextPhoto.path)}`;
  window.reviewApp.runOcr(nextPhoto.path, 0, null);
}

async function showPhoto(idx, { focusInput = false } = {}) {
  if (!state.photos.length) return;
  state.index = Math.max(0, Math.min(state.photos.length - 1, idx));
  const photo = state.photos[state.index];
  state.rotate = 0;
  resetView();
  setCropMode(false);

  el.emptyState.classList.add('hidden');
  el.photoImg.classList.remove('hidden');
  el.photoImg.src = `file://${encodeURI(photo.path)}`;
  el.photoName.textContent = photo.name;
  el.partIndex.textContent = `Part ${state.index + 1} of ${state.photos.length}`;

  const sha = photo.sha || await window.reviewApp.photoHash(photo.path);
  photo.sha = sha;
  state.currentHash = sha;

  const existing = findSavedAnswer(photo.name, sha);
  if (existing) {
    setNullMode(Boolean(existing.null_part));
    el.pnInput.value = existing.null_part ? '' : (existing.part_number || '');
    el.nameInput.value = existing.part_name || '';
    el.priceInput.value = existing.price || '';
    el.savedState.textContent = existing.skipped ? 'Skipped' : 'Saved';
    el.savedState.className = `saved-state ${existing.skipped ? 'skipped' : ''}`;
    if (existing.car && !el.carInput.value.trim()) el.carInput.value = existing.car;
  } else {
    setNullMode(false);
    el.pnInput.value = '';
    el.nameInput.value = '';
    el.priceInput.value = '';
    el.savedState.textContent = '';
    el.savedState.className = 'saved-state';
  }

  refreshProgress();
  if (focusInput) el.pnInput.focus();
  if (existing && (existing.part_number || existing.part_name)) {
    scheduleAutoSearch(true);
  }
  runOcrForCurrent(null);
  preloadNext();
}

async function saveCurrent(skipped = false) {
  const photo = state.photos[state.index];
  if (!photo) return;
  const car = el.carInput.value.trim();
  if (!skipped && !car) {
    showToast('Type the car info at the top first');
    el.carInput.focus();
    return;
  }

  const formattedName = formatPartName(el.nameInput.value);
  const formattedPrice = formatPrice(el.priceInput.value);
  el.nameInput.value = formattedName;
  el.priceInput.value = formattedPrice;

  if (!skipped && !formattedName) {
    showToast('Enter a part name (or click Skip Photo)');
    el.nameInput.focus();
    return;
  }

  const saved = await window.reviewApp.saveAnswer(state.outputDir, {
    photo: photo.name,
    photo_sha256: state.currentHash,
    car,
    part_number: isNullMode() ? 'none' : el.pnInput.value.trim(),
    part_name: formattedName,
    price: formattedPrice,
    null_part: isNullMode(),
    skipped,
    set: el.setSelect.value,
  });

  state.answersByKey.set(answerKey(photo.name, state.currentHash), saved);
  state.answersByKey.set(photo.name, saved);
  if (!skipped) {
    state.lastSaved = saved;
    pushRecentName(saved.part_name);
  }
  refreshProgress();
  showToast(skipped ? 'Skipped' : `Saved ${saved.part_name}`);

  if (state.index + 1 < state.photos.length) {
    showPhoto(state.index + 1, { focusInput: true });
  } else {
    el.savedState.textContent = skipped ? 'Skipped' : 'Saved';
    showToast('Folder complete!');
  }
}

async function loadFolderPath(folderPath) {
  if (!folderPath) return;
  const data = await window.reviewApp.loadFolder(folderPath, state.outputDir);
  state.folderPath = data.folderPath;
  state.outputDir = data.outputDir;
  state.photos = data.photos;
  state.answersByKey.clear();
  for (const row of data.answers) {
    if (row.photo_sha256) state.answersByKey.set(row.photo_sha256, row);
    state.answersByKey.set(row.photo, row);
    if (row.part_name && !row.skipped) pushRecentName(row.part_name);
  }

  if (!data.photos.length) {
    showToast('No part photos found in that folder');
    return;
  }

  // Resume at the first unsaved photo in this folder
  let firstTodo = 0;
  for (let i = 0; i < state.photos.length; i += 1) {
    if (!state.answersByKey.has(state.photos[i].name)) {
      firstTodo = i;
      break;
    }
  }
  showPhoto(firstTodo);
  showToast(`Loaded ${data.photos.length} photos from ${data.folderName}`);
}

function setActiveTab(tab) {
  state.activeTab = tab;
  el.tabEbay.classList.toggle('active', tab === 'ebay');
  el.tabGoogle.classList.toggle('active', tab === 'google');
  el.ebayView.classList.toggle('active', tab === 'ebay');
  el.googleView.classList.toggle('active', tab === 'google');
}

function activeWebview() {
  return state.activeTab === 'ebay' ? el.ebayView : el.googleView;
}

function setCropMode(on) {
  state.cropMode = on;
  el.cropOcrBtn.classList.toggle('active', on);
  el.viewerStage.classList.toggle('cropping', on);
  el.cropBox.classList.add('hidden');
}

// Photo pan, zoom, and drag-to-crop OCR
let dragStart = null;

el.viewerStage.addEventListener('wheel', (e) => {
  if (!state.photos.length) return;
  e.preventDefault();
  const factor = e.deltaY < 0 ? 1.15 : 0.87;
  state.zoom = Math.max(0.5, Math.min(6, state.zoom * factor));
  applyPhotoTransform();
}, { passive: false });

el.viewerStage.addEventListener('mousedown', (e) => {
  if (!state.photos.length) return;
  const stageRect = el.viewerStage.getBoundingClientRect();
  if (state.cropMode) {
    dragStart = { type: 'crop', x: e.clientX - stageRect.left, y: e.clientY - stageRect.top };
    el.cropBox.style.left = `${dragStart.x}px`;
    el.cropBox.style.top = `${dragStart.y}px`;
    el.cropBox.style.width = '0px';
    el.cropBox.style.height = '0px';
    el.cropBox.classList.remove('hidden');
  } else {
    dragStart = { type: 'pan', x: e.clientX - state.panX, y: e.clientY - state.panY };
    el.viewerStage.classList.add('panning');
  }
});

window.addEventListener('mousemove', (e) => {
  if (!dragStart) return;
  if (dragStart.type === 'pan') {
    state.panX = e.clientX - dragStart.x;
    state.panY = e.clientY - dragStart.y;
    applyPhotoTransform();
  } else if (dragStart.type === 'crop') {
    const stageRect = el.viewerStage.getBoundingClientRect();
    const curX = e.clientX - stageRect.left;
    const curY = e.clientY - stageRect.top;
    const left = Math.min(dragStart.x, curX);
    const top = Math.min(dragStart.y, curY);
    const width = Math.abs(curX - dragStart.x);
    const height = Math.abs(curY - dragStart.y);
    el.cropBox.style.left = `${left}px`;
    el.cropBox.style.top = `${top}px`;
    el.cropBox.style.width = `${width}px`;
    el.cropBox.style.height = `${height}px`;
  }
});

window.addEventListener('mouseup', (e) => {
  if (!dragStart) return;
  const currentDrag = dragStart;
  dragStart = null;
  el.viewerStage.classList.remove('panning');

  if (currentDrag.type === 'crop') {
    const boxRect = el.cropBox.getBoundingClientRect();
    const imgRect = el.photoImg.getBoundingClientRect();
    setCropMode(false);
    if (boxRect.width > 12 && boxRect.height > 12 && imgRect.width > 0 && imgRect.height > 0) {
      const x = Math.max(0, (boxRect.left - imgRect.left) / imgRect.width);
      const y = Math.max(0, (boxRect.top - imgRect.top) / imgRect.height);
      const w = Math.min(1 - x, boxRect.width / imgRect.width);
      const h = Math.min(1 - y, boxRect.height / imgRect.height);
      if (w > 0.02 && h > 0.02) {
        runOcrForCurrent([x, y, w, h]);
      }
    }
  }
});

// Resizable splitters
document.querySelectorAll('.splitter').forEach((splitter) => {
  splitter.addEventListener('mousedown', (e) => {
    e.preventDefault();
    const leftEl = document.getElementById(splitter.dataset.left);
    const rightEl = document.getElementById(splitter.dataset.right);
    const startX = e.clientX;
    const startLeft = leftEl.getBoundingClientRect().width;
    const startRight = rightEl.getBoundingClientRect().width;

    function onMove(ev) {
      const dx = ev.clientX - startX;
      const newLeft = Math.max(240, startLeft + dx);
      const newRight = Math.max(240, startRight - dx);
      leftEl.style.flex = `0 0 ${newLeft}px`;
      rightEl.style.flex = `0 0 ${newRight}px`;
    }
    function onUp() {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    }
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  });
});

// Drag-and-drop a folder onto the window
document.addEventListener('dragover', (e) => e.preventDefault());
document.addEventListener('drop', (e) => {
  e.preventDefault();
  const file = e.dataTransfer?.files?.[0];
  if (file && file.path) loadFolderPath(file.path);
});

// Button wiring
el.openFolderBtn.addEventListener('click', async () => {
  const folder = await window.reviewApp.pickFolder();
  if (folder) loadFolderPath(folder);
});

el.revealBtn.addEventListener('click', () => window.reviewApp.revealOutput(state.outputDir));
el.rotateBtn.addEventListener('click', () => {
  state.rotate = (state.rotate + 90) % 360;
  applyPhotoTransform();
  runOcrForCurrent(null);
});
el.zoomInBtn.addEventListener('click', () => { state.zoom = Math.min(6, state.zoom * 1.25); applyPhotoTransform(); });
el.zoomOutBtn.addEventListener('click', () => { state.zoom = Math.max(0.5, state.zoom / 1.25); applyPhotoTransform(); });
el.zoomFitBtn.addEventListener('click', resetView);
el.cropOcrBtn.addEventListener('click', () => setCropMode(!state.cropMode));

el.nullBtn.addEventListener('click', () => {
  setNullMode(!isNullMode());
  scheduleAutoSearch(false);
});

el.pnInput.addEventListener('input', () => scheduleAutoSearch(false));
el.nameInput.addEventListener('input', () => {
  if (isNullMode()) scheduleAutoSearch(false);
});
el.nameInput.addEventListener('blur', () => {
  el.nameInput.value = formatPartName(el.nameInput.value);
});
el.priceInput.addEventListener('blur', () => {
  el.priceInput.value = formatPrice(el.priceInput.value);
});

el.quickPriceChips.addEventListener('click', (e) => {
  const btn = e.target.closest('[data-price]');
  if (!btn) return;
  el.priceInput.value = btn.dataset.price;
  el.priceInput.focus();
});

el.saveNextBtn.addEventListener('click', () => saveCurrent(false));
el.skipBtn.addEventListener('click', () => saveCurrent(true));
el.prevBtn.addEventListener('click', () => showPhoto(state.index - 1));
el.nextBtn.addEventListener('click', () => showPhoto(state.index + 1));

el.sameLastBtn.addEventListener('click', () => {
  if (!state.lastSaved) {
    showToast('No previous part saved yet');
    return;
  }
  setNullMode(Boolean(state.lastSaved.null_part));
  el.pnInput.value = state.lastSaved.null_part ? '' : (state.lastSaved.part_number || '');
  el.nameInput.value = state.lastSaved.part_name || '';
  el.priceInput.value = state.lastSaved.price || '';
  showToast(`Copied ${state.lastSaved.part_name}`);
  el.priceInput.focus();
});

el.tabEbay.addEventListener('click', () => setActiveTab('ebay'));
el.tabGoogle.addEventListener('click', () => setActiveTab('google'));
el.webBackBtn.addEventListener('click', () => activeWebview().goBack());
el.webFwdBtn.addEventListener('click', () => activeWebview().goForward());
el.webReloadBtn.addEventListener('click', () => activeWebview().reload());
el.searchNowBtn.addEventListener('click', () => runBrowserSearch(el.searchBarInput.value, true));
el.searchBarInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    runBrowserSearch(el.searchBarInput.value, true);
  }
});

// Enter inside form inputs saves and jumps to the next photo
[el.pnInput, el.nameInput, el.priceInput].forEach((input) => {
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      if (input === el.pnInput && !el.nameInput.value.trim()) {
        scheduleAutoSearch(true);
        el.nameInput.focus();
      } else {
        saveCurrent(false);
      }
    }
  });
});

// Global shortcuts: arrow keys browse photos; Alt/Cmd+key works even while typing
window.addEventListener('keydown', (e) => {
  const active = document.activeElement;
  const tag = active?.tagName;
  const inField = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';

  if (e.altKey || e.metaKey) {
    const k = e.key.toLowerCase();
    if (e.altKey && k === 'n') { e.preventDefault(); el.nullBtn.click(); return; }
    if (e.altKey && k === 'd') { e.preventDefault(); el.sameLastBtn.click(); return; }
    if (e.altKey && k === 's') { e.preventDefault(); el.skipBtn.click(); return; }
    if (e.altKey && k === 'r') { e.preventDefault(); el.rotateBtn.click(); return; }
    if (e.altKey && k === 'c') { e.preventDefault(); el.cropOcrBtn.click(); return; }
    if (e.altKey && k === '1') { e.preventDefault(); setActiveTab('ebay'); return; }
    if (e.altKey && k === '2') { e.preventDefault(); setActiveTab('google'); return; }
    if (e.key === 'ArrowLeft') { e.preventDefault(); if (inField) active.blur(); showPhoto(state.index - 1); return; }
    if (e.key === 'ArrowRight') { e.preventDefault(); if (inField) active.blur(); showPhoto(state.index + 1); return; }
    return;
  }

  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    const emptyTextInput = tag === 'INPUT' && active.id !== 'carInput' && active.id !== 'searchBarInput' && !active.value;
    if (!inField || emptyTextInput) {
      e.preventDefault();
      if (inField) active.blur();
      showPhoto(state.index + (e.key === 'ArrowRight' ? 1 : -1));
      return;
    }
  }

  if (inField) return;
  const k = e.key.toLowerCase();
  if (k === 'r') { e.preventDefault(); el.rotateBtn.click(); }
  else if (k === 'c') { e.preventDefault(); el.cropOcrBtn.click(); }
  else if (k === '0') { e.preventDefault(); resetView(); }
});

// Init defaults
(async () => {
  const defaults = await window.reviewApp.getDefaults();
  state.outputDir = defaults.outputDir;
  const existing = await window.reviewApp.loadAnswers(state.outputDir);
  for (const row of existing) {
    if (row.part_name && !row.skipped) pushRecentName(row.part_name);
  }
})();
