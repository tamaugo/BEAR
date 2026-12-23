// The Check parts tab: one line at a time, its main photo large beside the listing, to confirm, correct or skip.
// page.html loads this before its own script; D (everything in the database), $, el, options, post, load and totals are
// there, photoName, mainPhotos and copyNumber are in match.js, and photoById is in suggestions.js.
const CHECK_FOLDER = 'bear-check-folder', CHECK_LINE = 'bear-check-line', CHECK_TYPED = 'bear-check-typed';   // kept over a reload
const TYPED_IN = { part_name: '#c-name', part_number: '#c-number', price: '#c-price', notes: '#c-notes' };
const ON_PHOTO = { '#c-readable': 'readable', '#c-hard': 'hard to read', '#c-nonumber': 'no number' };
const lineCheck = { warned: null, line: null, main: null, photo: null, busy: false, loaded: new Set(), typed: {}, zoom: 1, x: 0, y: 0 };

const lineToCheck = () => D.parts.find(p => p.id === lineCheck.line);
const tidied = text => text.trim().replace(/\s+/g, ' ');

// Every line that has a photo, with its main photo. A line belongs to the folder its main photo is in.
function linesWithPhoto() {
  const main = mainPhotos();
  return D.parts.filter(p => main[p.id]).map(part => ({ part, main: main[part.id], folder: main[part.id].folder }));
}
const linesToCheck = () => linesWithPhoto().filter(l => !$('#c-folder').value || l.folder === $('#c-folder').value);
// The lines the sheet says came from a folder, or every line when there is none, that have no photo yet.
function linesWithoutPhoto(folder) {
  const main = mainPhotos();
  return D.parts.filter(p => !main[p.id] && (!folder || p.photo_folders.includes(folder)));
}
const photosToCheck = () => D.photos.filter(p => p.part_id === lineCheck.line);

// What is in the boxes: what was typed and not saved yet, or else what is saved.
const valueNow = (part, field) => lineCheck.typed[part.id]?.[field] ?? part[field];
const corrected = part => ['part_name', 'part_number', 'price'].some(f => tidied(valueNow(part, f)) !== part[f]);

function type(field, value) {
  const part = lineToCheck(), typed = { ...lineCheck.typed[part.id], [field]: value };
  if (value === part[field]) delete typed[field];
  if (field === 'number_on_photo') field in typed ? typed.photo = mainPhotos()[part.id].id : delete typed.photo;   // the photo it is about
  keepTyped(part.id, typed);
  drawCheckCard();
}

function keepTyped(line, typed) {
  Object.keys(typed).length ? lineCheck.typed[line] = typed : delete lineCheck.typed[line];
  localStorage.setItem(CHECK_TYPED, JSON.stringify(lineCheck.typed));
}

// An answer about the number that wasn't saved goes when the line gets another main photo, as a saved one does.
function forgetOldPhotos() {
  const main = mainPhotos();
  for (const [line, { number_on_photo, photo, ...rest }] of Object.entries(lineCheck.typed)) {
    if (number_on_photo !== undefined && photo !== main[line]?.id) keepTyped(line, rest);
  }
}

function drawCheck() {
  forgetOldPhotos();
  const all = linesWithPhoto(), count = (list, said) => list.filter(l => l.part.checked === said).length;
  const names = [...new Set(all.map(l => l.folder))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  const was = $('#c-folder').options.length ? $('#c-folder').value : localStorage.getItem(CHECK_FOLDER) ?? '';
  const says = (name, list, without) => [name + ': ' + count(list, 'no') + ' of ' + list.length + ' left' + (without.length ? ', ' + without.length + ' with no photo' : ''), name];
  options($('#c-folder'), names.map(n => says(n, all.filter(l => l.folder === n), linesWithoutPhoto(n))), says('All folders', all, linesWithoutPhoto())[0]);
  $('#c-folder').value = names.includes(was) ? was : '';
  const here = linesToCheck(), checked = count(here, 'yes'), skipped = count(here, 'skipped'), folder = $('#c-folder').value, noPhoto = linesWithoutPhoto(folder).length;
  $('#c-count').textContent = checked + ' of ' + here.length + ' checked, ' + skipped + ' skipped, ' + count(here, 'no') + ' left'
    + (noPhoto ? '. ' + noPhoto + (noPhoto === 1 ? ' line' : ' lines') + (folder ? ' from this folder' : '') + (noPhoto === 1 ? ' has' : ' have') + ' no photo, so can\'t be checked here' : '');
  $('#c-fill').style.width = (here.length ? checked / here.length * 100 : 0) + '%';
  $('#c-fill-skipped').style.width = (here.length ? skipped / here.length * 100 : 0) + '%';
  $('#c-undo').disabled = !D.last_check.id && !D.last_check.passed.length;
  $('#c-next-skipped').disabled = !here.some(l => l.part.checked === 'skipped');
  $('#c-empty').hidden = all.length > 0;
  $('#c-card').hidden = !all.length;
  if (!all.length) return;
  if (lineCheck.line === null) lineCheck.line = Number(localStorage.getItem(CHECK_LINE));
  const now = here.find(l => l.part.id === lineCheck.line) ?? here.find(l => l.part.checked === 'no') ?? here[0];
  if (now.part.id === lineCheck.line && now.main.id === lineCheck.main && photosToCheck().some(p => p.id === lineCheck.photo)) drawCheckCard();
  else openCheck(now);
}

function openCheck(l) {
  lineCheck.line = l.part.id;
  lineCheck.warned = null;
  lineCheck.main = lineCheck.photo = l.main.id;
  if (!$('#check').hidden) localStorage.setItem(CHECK_LINE, l.part.id);
  drawCheckCard();
  $('#c-line').scrollTop = 0;
}

function drawCheckCard() {
  const part = lineToCheck(), here = linesToCheck(), main = mainPhotos()[part.id], first = { ...part, ...part.original };
  $('#c-where').textContent = 'Line ' + (here.findIndex(l => l.part === part) + 1) + ' of ' + here.length + ', '
    + { yes: 'checked', skipped: 'skipped', no: 'not checked yet' }[part.checked];
  $('#c-where').dataset.said = part.checked;
  $('#c-title').textContent = first.title;
  $('#c-was-name').textContent = (first.part_name || 'no name') + ' ' + copyNumber(first);
  $('#c-was-number').textContent = first.part_number || 'no number';
  $('#c-was-price').textContent = first.price ? '£' + first.price : 'no price';
  $('#c-from').textContent = part.sheet ? part.sheet + ', row ' + part.sheet_row : 'not from a sheet';
  for (const [field, id] of Object.entries(TYPED_IN)) {
    const value = valueNow(part, field);
    if ($(id).value !== value) $(id).value = value;
    $(id).classList.toggle('differs', field !== 'notes' && tidied(value) !== first[field]);
  }
  const onPhoto = valueNow(part, 'number_on_photo');
  for (const [id, value] of Object.entries(ON_PHOTO)) {
    $(id).setAttribute('aria-pressed', onPhoto === value);
    $(id).disabled = !lineCheck.loaded.has(main.id);      // nobody can say before seeing it
  }
  const unsaved = Object.keys(lineCheck.typed[part.id] ?? {}).length > 0, left = here.some(l => l.part.checked === 'no');
  const wait = !lineCheck.loaded.has(main.id) ? 'Look at the main photo first.'
    : !tidied(valueNow(part, 'part_name')) ? 'The part needs a name.'
    : onPhoto === 'not looked' ? 'Say whether the number can be read in the main photo.'
    : onPhoto === 'readable' && !tidied(valueNow(part, 'part_number')) ? 'Type in the number you can read, or choose No number.' : '';
  const done = part.checked === 'yes' && !unsaved;
  $('#c-says').textContent = (unsaved ? 'Not saved yet. ' : '') + (wait && !done ? wait
    : !left ? allDone() : '');
  $('#c-yes').firstChild.textContent = corrected(part) ? 'Save correction' : 'Confirm';
  $('#c-yes').disabled = !!wait || done;
  $('#c-skip').disabled = part.checked === 'skipped' && !['notes', 'number_on_photo'].some(f => valueNow(part, f) !== part[f]);
  $('#c-strip').replaceChildren(...photosToCheck().map(p => {
    const b = el('button', { className: 'thumb', onclick: () => { lineCheck.photo = p.id; drawCheckCard(); } },
      el('img', { src: '/api/photo?id=' + p.id, alt: '' }), photoName(p), el('span', { className: 'tag', textContent: p === main ? 'Main photo' : '' }));
    b.setAttribute('aria-current', p.id === lineCheck.photo);
    return b;
  }));
  $('#c-strip').querySelector('[aria-current=true]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  showCheckPhoto();
  const next = !$('#check').hidden && nextToCheck('no');
  if (next) new Image().src = '/api/photo?big=1&id=' + next.main.id;   // ready before it is asked for
}

function allDone() {
  const folder = $('#c-folder').value, where = folder ? 'this folder' : 'every folder', n = linesWithoutPhoto(folder).length;
  return n ? 'Every line with a photo in ' + where + ' is checked or skipped. ' + n + (n === 1 ? ' line still needs' : ' lines still need') + ' a photo: use Match photos.'
    : 'Every line in ' + where + ' is checked or skipped.';
}

// ---- the large photo ----

// Each photo gets its own <img>, so the last line's photo is never left up beside this line while the next one loads.
function showCheckPhoto() {
  const p = photoById(lineCheck.photo), shown = $('#c-view').firstElementChild;
  if ($('#check').hidden || shown?.dataset.id === String(p.id)) return;
  const i = el('img', { alt: photoName(p), draggable: false });
  i.dataset.id = p.id;
  i.onload = () => { if (i.isConnected && !lineCheck.loaded.has(p.id)) { lineCheck.loaded.add(p.id); drawCheckCard(); } };
  i.onerror = () => { const no = el('p', { textContent: photoName(p) + " can't be shown" }); no.dataset.id = p.id; i.replaceWith(no); };
  i.src = '/api/photo?big=1&id=' + p.id;
  $('#c-view').replaceChildren(i);
  fitPhoto();
}

function fitPhoto() {
  Object.assign(lineCheck, { zoom: 1, x: 0, y: 0 });
  placePhoto();
}

// Keeps the photo over the whole view, so it can't be dragged out of sight.
function placePhoto() {
  const view = $('#c-view'), inside = (at, size) => Math.min(0, Math.max(size * (1 - lineCheck.zoom), at));
  lineCheck.x = inside(lineCheck.x, view.clientWidth);
  lineCheck.y = inside(lineCheck.y, view.clientHeight);
  const i = view.querySelector('img');
  if (i) i.style.transform = `translate(${lineCheck.x}px,${lineCheck.y}px) scale(${lineCheck.zoom})`;
  view.style.touchAction = lineCheck.zoom > 1 ? 'none' : 'pan-y';      // on a phone, a finger scrolls the page until it is zoomed in
  $('#c-fit').textContent = Math.round(lineCheck.zoom * 100) + '%';
}

// Zoom in or out around one point of the view: the pointer, or the middle.
function zoomPhoto(by, x = $('#c-view').clientWidth / 2, y = $('#c-view').clientHeight / 2) {
  const to = Math.min(12, Math.max(1, lineCheck.zoom * by)), ratio = to / lineCheck.zoom;
  Object.assign(lineCheck, { zoom: to, x: x - (x - lineCheck.x) * ratio, y: y - (y - lineCheck.y) * ratio });
  placePhoto();
  const i = $('#c-view img');
  if (to > 1 && i && !i.dataset.full) {      // small print needs every pixel the photo has
    i.dataset.full = 'yes';
    const full = new Image();
    full.onload = () => { i.src = full.src; };
    full.src = '/api/photo?full=1&id=' + i.dataset.id;
  }
}

// ---- going through the lines ----

// The next line after this one with that answer, going round to the start.
function nextToCheck(said) {
  const here = linesToCheck(), at = here.findIndex(l => l.part.id === lineCheck.line);
  return [...here.slice(at + 1), ...here.slice(0, Math.max(at, 0))].find(l => l.part.checked === said);
}

function stepCheck(by) {
  const here = linesToCheck(), to = here[here.findIndex(l => l.part.id === lineCheck.line) + by];
  if (to) openCheck(to);
}

function stepCheckPhoto(by) {
  const photos = photosToCheck(), to = photos[photos.findIndex(p => p.id === lineCheck.photo) + by];
  if (to) { lineCheck.photo = to.id; drawCheckCard(); }
}

// Keys do nothing until the answer is saved, so a quick second press can't answer a line nobody has seen.
async function saveCheck(said) {
  if (lineCheck.busy) return;
  lineCheck.busy = true;
  try {
    const part = lineToCheck(), now = f => valueNow(part, f);
    const typed = Object.fromEntries(['part_name', 'part_number', 'price', 'number_on_photo', 'notes'].map(f => [f, now(f)]));
    const seen = { main: mainPhotos()[part.id].id };
    for (const f of ['title', 'part_name', 'part_number', 'price', 'number_on_photo', 'notes', 'checked']) seen[f] = part[f];
    const r = await post('/api/check', { line: part.id, answer: said, typed, seen });
    if (!r) return;
    Object.assign(part, r.part);
    D.last_check = r.last_check;
    // A skip doesn't save a name, number or price, so they stay typed in for when the line is looked at again.
    const { notes, number_on_photo, photo, ...rest } = lineCheck.typed[part.id] ?? {};
    keepTyped(part.id, said === 'skipped' ? rest : {});
    lineCheck.warned = null;
    const next = nextToCheck('no');
    if (next) openCheck(next);
    drawCheck();
    totals();
  } finally { lineCheck.busy = false; }
}

// When the last answers can't be undone any more, the first press says which and names the older one it would undo instead.
async function undoCheck() {
  const { id, row_id, passed } = D.last_check, warning = passed.join() + ' ' + id;
  const name = line => { const p = D.parts.find(x => x.id === line); return (p.part_name + ' ' + copyNumber(p)).trim() + ' (row ' + p.sheet_row + ')'; };
  if (lineCheck.busy || !id && !passed.length) return;
  if (passed.length && (!id || lineCheck.warned !== warning)) {
    lineCheck.warned = warning;
    const more = passed.length - 3, names = passed.slice(0, 3).map(name).join(', ') + (more > 0 ? ' and ' + more + ' more' : '');
    return problem((passed.length === 1 ? 'Your last answer, ' + names + ", can't be undone here because that line has changed since. Check that line again to put it right."
      : 'Your last answers on ' + passed.length + ' lines, ' + names + ", can't be undone here because those lines have changed since. Check them again to put them right.")
      + (id ? ' Or press Undo again to undo ' + name(row_id) + ' instead.' : ''));
  }
  lineCheck.busy = true;
  lineCheck.warned = null;
  try {
    if (!await post('/api/undo', { id })) {      // changed in another window: show the lines as they are now
      const why = $('#msg').textContent;
      try { await load(); } catch { return; }
      const now = D.last_check;
      problem(why + '. This page is up to date again' + (now.id && !now.passed.length ? '. Undo would now undo ' + name(now.row_id) : ''));
      return;
    }
    $('#msg').hidden = true;
    await load();
    const l = linesWithPhoto().find(x => x.part.id === row_id);
    if (!l) return;
    if (!linesToCheck().some(x => x.part.id === row_id)) { pickCheckFolder(l.folder); drawCheck(); }
    openCheck(l);
  } finally { lineCheck.busy = false; }
}

function pickCheckFolder(name) {
  $('#c-folder').value = name;
  localStorage.setItem(CHECK_FOLDER, name);
}

function startCheck() {
  try { lineCheck.typed = JSON.parse(localStorage.getItem(CHECK_TYPED)) ?? {}; } catch { /* nothing kept that can be read */ }
  $('#c-folder').onchange = e => {
    pickCheckFolder(e.target.value);
    e.target.blur();
    const here = linesToCheck();
    openCheck(here.find(l => l.part.checked === 'no') ?? here[0]);
    drawCheck();
  };
  for (const [field, id] of Object.entries(TYPED_IN)) {
    $(id).oninput = e => type(field, e.target.value);
    $(id).onkeydown = e => { if (['Enter', 'Escape'].includes(e.key) && !e.isComposing) { e.preventDefault(); e.stopPropagation(); e.target.blur(); } };   // then the keys work again
  }
  const press = { '#c-yes': () => saveCheck('yes'), '#c-skip': () => saveCheck('skipped'), '#c-undo': undoCheck,
    '#c-next-skipped': () => { const l = nextToCheck('skipped'); if (l) openCheck(l); },
    '#c-in': () => zoomPhoto(1.5), '#c-out': () => zoomPhoto(1 / 1.5), '#c-fit': fitPhoto };
  for (const [id, value] of Object.entries(ON_PHOTO)) press[id] = () => type('number_on_photo', value);
  for (const [id, act] of Object.entries(press)) $(id).onclick = e => { e.currentTarget.blur(); if (!lineCheck.busy) act(); };

  const view = $('#c-view'), at = e => { const r = view.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  view.addEventListener('wheel', e => { e.preventDefault(); zoomPhoto(Math.exp(-e.deltaY * (e.deltaMode ? .05 : .002)), ...at(e)); }, { passive: false });
  view.ondblclick = e => lineCheck.zoom > 1 ? fitPhoto() : zoomPhoto(3, ...at(e));
  view.onpointerdown = e => { if (e.button === 0) view.setPointerCapture(e.pointerId); };
  view.onpointermove = e => {
    if (!view.hasPointerCapture(e.pointerId)) return;
    lineCheck.x += e.movementX;
    lineCheck.y += e.movementY;
    placePhoto();
  };
  window.addEventListener('resize', placePhoto);

  document.addEventListener('keydown', e => {
    if ($('#check').hidden || $('#c-card').hidden || $('#big').open || e.altKey || e.metaKey || e.ctrlKey || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    const k = e.key.toLowerCase(), click = id => () => $(id).click();
    const act = { arrowdown: () => stepCheckPhoto(1), arrowup: () => stepCheckPhoto(-1), arrowright: () => stepCheck(1), arrowleft: () => stepCheck(-1),
      y: click('#c-yes'), s: click('#c-skip'), u: click('#c-undo'), k: click('#c-next-skipped'), 1: click('#c-readable'), 2: click('#c-hard'), 3: click('#c-nonumber'),
      e: () => { $('#c-name').focus(); $('#c-name').select(); }, '+': click('#c-in'), '=': click('#c-in'), '-': click('#c-out'), 0: click('#c-fit') }[k];
    if (act) { e.preventDefault(); if (!lineCheck.busy && (!e.repeat || /^(arrow.*|[-+=])$/.test(k))) act(); }
  });
}
