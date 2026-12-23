// The Check parts tab: one line at a time, its main photo large beside the listing, to confirm, correct or skip.
// page.html loads this before its own script; D (everything in the database) and the helpers every tab uses are there.
// photoName, mainPhotos and copyNumber are in match.js, and photoById is in suggestions.js.

// What this browser remembers, so a reload changes nothing.
const CHECK_FOLDER = 'bear-check-folder';
const CHECK_LINE = 'bear-check-line';
const CHECK_TYPED = 'bear-check-typed';

const TYPED_IN = { part_name: '#c-name', part_number: '#c-number', price: '#c-price', notes: '#c-notes' };
const ON_PHOTO = { '#c-readable': 'readable', '#c-hard': 'hard to read', '#c-nonumber': 'no number' };

const lineCheck = {
  line: null, main: null, photo: null,      // the ids of the open line, its main photo and the photo shown
  loaded: new Set(),                        // the photos that have been on the screen
  broken: new Set(),                        // the photos that can't be shown
  typed: {},                                // {line: what was typed and not saved yet}
  zoom: 1, x: 0, y: 0,
  busy: false,
  warned: null,                             // the undo the last warning was about
};

// ---- the lines and their photos ----

// Every line that has a photo, with its main photo. A line belongs to the folder its main photo is in.
function linesWithPhoto() {
  const main = mainPhotos();
  return D.parts.filter(p => main[p.id]).map(part => ({ part, main: main[part.id], folder: main[part.id].folder }));
}

// The lines the sheet says came from a folder, or every line when there is none, that have no photo yet.
function linesWithoutPhoto(folder) {
  const main = mainPhotos();
  return D.parts.filter(p => !main[p.id] && (!folder || p.photo_folders.includes(folder)));
}

const folderPicked = () => $('#c-folder').value;
const linesToCheck = () => linesWithPhoto().filter(l => !folderPicked() || l.folder === folderPicked());
const lineToCheck = () => D.parts.find(p => p.id === lineCheck.line);
const placeInFolder = () => linesToCheck().findIndex(l => l.part.id === lineCheck.line);
const nextToCheck = said => roundFrom(linesToCheck(), placeInFolder()).find(l => l.part.checked === said);
const photosToCheck = () => D.photos.filter(p => p.part_id === lineCheck.line);

// ---- what is typed in ----

const tidied = text => text.trim().replace(/\s+/g, ' ');

// What is in a box: what was typed and not saved yet, or else what is saved.
const valueNow = (part, field) => lineCheck.typed[part.id]?.[field] ?? part[field];

function keepTyped(line, typed) {
  if (Object.keys(typed).length) lineCheck.typed[line] = typed;
  else delete lineCheck.typed[line];
  localStorage.setItem(CHECK_TYPED, JSON.stringify(lineCheck.typed));
}

function type(field, value) {
  const part = lineToCheck(), typed = { ...lineCheck.typed[part.id], [field]: value };
  if (value === part[field]) delete typed[field];
  if (field === 'number_on_photo') typed.photo = lineCheck.main;      // the photo it is about
  if (!('number_on_photo' in typed)) delete typed.photo;
  keepTyped(part.id, typed);
  drawCheckCard();
}

// An answer about the number that wasn't saved goes when the line gets another main photo, as a saved one does.
function forgetOldPhotos() {
  const main = mainPhotos();
  for (const [line, { number_on_photo, photo, ...rest }] of Object.entries(lineCheck.typed)) {
    if (number_on_photo !== undefined && photo !== main[line]?.id) keepTyped(line, rest);
  }
}

// ---- drawing the tab ----

function drawCheck() {
  forgetOldPhotos();
  const all = linesWithPhoto();
  drawCheckFolders(all);
  drawCheckProgress();
  $('#c-empty').hidden = all.length > 0;
  $('#c-card').hidden = !all.length;
  if (!all.length) return;
  if (lineCheck.line === null) lineCheck.line = Number(localStorage.getItem(CHECK_LINE));
  const here = linesToCheck();
  const now = here[placeInFolder()] ?? firstToCheck();
  const sameLine = now.part.id === lineCheck.line && now.main.id === lineCheck.main;
  if (sameLine && photosToCheck().some(p => p.id === lineCheck.photo)) drawCheckCard();
  else openCheck(now);
}

const countSaid = (lines, said) => lines.filter(l => l.part.checked === said).length;
const firstToCheck = () => linesToCheck().find(l => l.part.checked === 'no') ?? linesToCheck()[0];

function drawCheckFolders(all) {
  const says = (name, lines, noPhoto) => name + ': ' + countSaid(lines, 'no') + ' of ' + lines.length + ' left'
    + (noPhoto ? ', ' + noPhoto + ' with no photo' : '');
  folderMenu('#c-folder', CHECK_FOLDER, all.map(l => l.folder),
    name => says(name, all.filter(l => l.folder === name), linesWithoutPhoto(name).length),
    says('All folders', all, linesWithoutPhoto().length));
}

function drawCheckProgress() {
  const here = linesToCheck(), noPhoto = linesWithoutPhoto(folderPicked()).length;
  const checked = countSaid(here, 'yes'), skipped = countSaid(here, 'skipped');
  const from = folderPicked() ? ' from this folder' : '';
  $('#c-count').textContent = checked + ' of ' + here.length + ' checked, ' + skipped + ' skipped, ' + countSaid(here, 'no') + ' left'
    + (noPhoto ? '. ' + (noPhoto === 1 ? '1 line' + from + ' has' : noPhoto + ' lines' + from + ' have') + " no photo, so can't be checked here" : '');
  $('#c-fill').style.width = percent(checked, here.length);
  $('#c-fill-skipped').style.width = percent(skipped, here.length);
  $('#c-undo').disabled = !D.last_check.id && !D.last_check.passed.length;
  $('#c-next-skipped').disabled = !skipped;
}

function drawCheckCard() {
  const part = lineToCheck();
  drawOriginal(part);
  drawAnswer(part);
  drawAnswerButtons(part);
  drawThumbs('#c-strip', photosToCheck(), lineCheck.photo, showInCheck, p => ({ tag: p.id === lineCheck.main ? 'Main photo' : '' }));
  drawCheckPhoto();
  const next = !$('#check').hidden && nextToCheck('no');
  if (next) new Image().src = '/api/photo?big=1&id=' + next.main.id;      // ready before it is asked for
}

// The listing as the sheet had it, whatever has been corrected since.
function drawOriginal(part) {
  const first = { ...part, ...part.original };
  $('#c-where').textContent = 'Line ' + (placeInFolder() + 1) + ' of ' + linesToCheck().length + ', '
    + { yes: 'checked', skipped: 'skipped', no: 'not checked yet' }[part.checked];
  $('#c-where').dataset.said = part.checked;
  $('#c-title').textContent = first.title;
  $('#c-was-name').textContent = (first.part_name || 'no name') + ' ' + copyNumber(first);
  $('#c-was-number').textContent = first.part_number || 'no number';
  $('#c-was-price').textContent = first.price ? '£' + first.price : 'no price';
  $('#c-from').textContent = part.sheet ? part.sheet + ', row ' + part.sheet_row : 'not from a sheet';
}

function drawAnswer(part) {
  const first = { ...part, ...part.original };
  for (const [field, id] of Object.entries(TYPED_IN)) {
    const value = valueNow(part, field);
    if ($(id).value !== value) $(id).value = value;
    $(id).classList.toggle('differs', field !== 'notes' && tidied(value) !== first[field]);
  }
  for (const [id, value] of Object.entries(ON_PHOTO)) {
    $(id).setAttribute('aria-pressed', valueNow(part, 'number_on_photo') === value);
    $(id).disabled = !lineCheck.loaded.has(lineCheck.main);      // nobody can say before seeing it
  }
}

function drawAnswerButtons(part) {
  const changed = field => tidied(valueNow(part, field)) !== part[field];
  const unsaved = part.id in lineCheck.typed, done = part.checked === 'yes' && !unsaved;
  const missing = missingFrom(part), left = countSaid(linesToCheck(), 'no');
  $('#c-says').textContent = (unsaved ? 'Not saved yet. ' : '') + (missing && !done ? missing : left ? '' : allDone());
  $('#c-yes').firstChild.textContent = ['part_name', 'part_number', 'price'].some(changed) ? 'Save correction' : 'Confirm';
  $('#c-yes').disabled = !!missing || done;
  $('#c-skip').disabled = part.checked === 'skipped' && !['notes', 'number_on_photo'].some(f => valueNow(part, f) !== part[f]);
}

// What has to be done before the line can be confirmed, or ''.
function missingFrom(part) {
  const onPhoto = valueNow(part, 'number_on_photo');
  if (lineCheck.broken.has(lineCheck.main)) return "The main photo can't be shown, so this line can only be skipped.";
  if (!lineCheck.loaded.has(lineCheck.main)) return 'Look at the main photo first.';
  if (!tidied(valueNow(part, 'part_name'))) return 'The part needs a name.';
  if (onPhoto === 'not looked') return 'Say whether the number can be read in the main photo.';
  if (onPhoto === 'readable' && !tidied(valueNow(part, 'part_number'))) return 'Type in the number you can read, or choose No number.';
  return '';
}

function allDone() {
  const where = folderPicked() ? 'this folder' : 'every folder', noPhoto = linesWithoutPhoto(folderPicked()).length;
  if (!noPhoto) return 'Every line in ' + where + ' is checked or skipped.';
  return 'Every line with a photo in ' + where + ' is checked or skipped. '
    + (noPhoto === 1 ? '1 line still needs' : noPhoto + ' lines still need') + ' a photo: use Match photos.';
}

// ---- the large photo ----

// Each photo gets its own <img>, so the last line's photo is never left up beside this line while the next one loads.
function drawCheckPhoto() {
  const photo = photoById(lineCheck.photo);
  if ($('#check').hidden || $('#c-view').firstElementChild?.dataset.id === String(photo.id)) return;
  const img = el('img', { alt: photoName(photo), draggable: false });
  img.dataset.id = photo.id;
  img.onload = () => {
    if (!img.isConnected || lineCheck.loaded.has(photo.id)) return;
    lineCheck.loaded.add(photo.id);
    lineCheck.broken.delete(photo.id);
    drawCheckCard();
  };
  img.onerror = () => {
    if (!img.isConnected) return;
    const broken = el('p', { textContent: photoName(photo) + " can't be shown" });
    broken.dataset.id = photo.id;
    img.replaceWith(broken);
    lineCheck.broken.add(photo.id);
    drawCheckCard();
  };
  img.src = '/api/photo?big=1&id=' + photo.id;
  $('#c-view').replaceChildren(img);
  fitPhoto();
}

function fitPhoto() {
  Object.assign(lineCheck, { zoom: 1, x: 0, y: 0 });
  placePhoto();
}

// Keeps the photo over the whole view, so it can't be dragged out of sight.
function placePhoto() {
  const view = $('#c-view'), img = view.querySelector('img');
  const inside = (at, size) => Math.min(0, Math.max(size * (1 - lineCheck.zoom), at));
  lineCheck.x = inside(lineCheck.x, view.clientWidth);
  lineCheck.y = inside(lineCheck.y, view.clientHeight);
  if (img) img.style.transform = `translate(${lineCheck.x}px,${lineCheck.y}px) scale(${lineCheck.zoom})`;
  view.style.touchAction = lineCheck.zoom > 1 ? 'none' : 'pan-y';      // on a phone, a finger scrolls the page until it is zoomed in
  $('#c-fit').textContent = Math.round(lineCheck.zoom * 100) + '%';
}

// Zoom in or out around one point of the view: the pointer, or the middle.
function zoomPhoto(by, x = $('#c-view').clientWidth / 2, y = $('#c-view').clientHeight / 2) {
  const zoom = Math.min(12, Math.max(1, lineCheck.zoom * by)), ratio = zoom / lineCheck.zoom;
  Object.assign(lineCheck, { zoom, x: x - (x - lineCheck.x) * ratio, y: y - (y - lineCheck.y) * ratio });
  placePhoto();
  if (zoom > 1) showFullPhoto();
}

// Small print needs every pixel the photo has. The smaller photo stays up until the full one is here.
function showFullPhoto() {
  const img = $('#c-view img');
  if (!img || img.dataset.full) return;
  img.dataset.full = 'yes';
  const full = new Image();
  full.onload = () => { img.src = full.src; };
  full.src = '/api/photo?full=1&id=' + img.dataset.id;
}

// ---- going through the lines ----

function openCheck(l) {
  Object.assign(lineCheck, { line: l.part.id, main: l.main.id, photo: l.main.id, warned: null });
  if (!$('#check').hidden) localStorage.setItem(CHECK_LINE, l.part.id);
  drawCheckCard();
  $('#c-line').scrollTop = 0;
}

function showInCheck(id) {
  lineCheck.photo = id;
  drawCheckCard();
}

function stepCheck(by) {
  const to = linesToCheck()[placeInFolder() + by];
  if (to) openCheck(to);
}

function stepCheckPhoto(by) {
  const photos = photosToCheck(), to = photos[photos.findIndex(p => p.id === lineCheck.photo) + by];
  if (to) showInCheck(to.id);
}

function nextSkipped() {
  const to = nextToCheck('skipped');
  if (to) openCheck(to);
}

function pickCheckFolder(name) {
  $('#c-folder').value = name;
  localStorage.setItem(CHECK_FOLDER, name);
}

// ---- saving and undoing ----

async function saveCheck(said) {
  const part = lineToCheck(), typed = lineCheck.typed[part.id] ?? {};
  const r = await post('/api/check', { line: part.id, answer: said, typed: { ...part, ...typed }, seen: { ...part, main: lineCheck.main } });
  if (!r) return;
  Object.assign(part, r.part);
  D.last_check = r.last_check;
  // A skip doesn't save a name, number or price, so they stay typed in for when the line is looked at again.
  const { notes, number_on_photo, photo, ...rest } = typed;
  keepTyped(part.id, said === 'skipped' ? rest : {});
  lineCheck.warned = null;
  const next = nextToCheck('no');
  if (next) openCheck(next);
  drawCheck();
  totals();
}

// When the last answers can't be undone any more, the first press says which and names the older one it would undo instead.
async function undoCheck() {
  const { id, row_id, passed } = D.last_check, warning = passed.join() + ' ' + id;
  if (passed.length && (!id || lineCheck.warned !== warning)) {
    lineCheck.warned = warning;
    return problem(cannotUndo(passed) + (id ? ' Or press Undo again to undo ' + lineName(row_id) + ' instead.' : ''));
  }
  lineCheck.warned = null;
  if (!await post('/api/undo', { id })) return showChangedElsewhere();
  $('#msg').hidden = true;
  await load();
  const line = linesWithPhoto().find(l => l.part.id === row_id);
  if (!line) return;
  if (folderPicked() && folderPicked() !== line.folder) {
    pickCheckFolder(line.folder);
    drawCheck();
  }
  openCheck(line);
}

function lineName(id) {
  const part = D.parts.find(p => p.id === id);
  return (part.part_name + ' ' + copyNumber(part)).trim() + ' (row ' + part.sheet_row + ')';
}

function cannotUndo(lines) {
  const names = firstThree(lines.map(lineName));
  if (lines.length === 1) return 'Your last answer, ' + names + ", can't be undone here because that line has changed since. Check that line again to put it right.";
  return 'Your last answers on ' + lines.length + ' lines, ' + names + ", can't be undone here because those lines have changed since. Check them again to put them right.";
}

// The undo was refused because another window changed something, so this one shows the lines as they are now.
async function showChangedElsewhere() {
  const why = $('#msg').textContent;
  await load();
  const { id, row_id, passed } = D.last_check;
  problem(why + '. This page is up to date again' + (id && !passed.length ? '. Undo would now undo ' + lineName(row_id) : ''));
}

// ---- buttons, mouse and keys ----

function startCheck() {
  lineCheck.typed = JSON.parse(localStorage.getItem(CHECK_TYPED)) ?? {};
  $('#c-folder').onchange = e => {
    pickCheckFolder(e.target.value);
    e.target.blur();
    openCheck(firstToCheck());
    drawCheck();
  };
  for (const [field, id] of Object.entries(TYPED_IN)) {
    $(id).oninput = e => type(field, e.target.value);
    $(id).onkeydown = leaveBox;
  }
  for (const [id, value] of Object.entries(ON_PHOTO)) onPress(id, () => type('number_on_photo', value));
  onPress('#c-yes', () => saveCheck('yes'));
  onPress('#c-skip', () => saveCheck('skipped'));
  onPress('#c-undo', undoCheck);
  onPress('#c-next-skipped', nextSkipped);
  onPress('#c-in', () => zoomPhoto(1.5));
  onPress('#c-out', () => zoomPhoto(1 / 1.5));
  onPress('#c-fit', fitPhoto);
  startZoom();
  tabKeys('#check', '#c-card', lineCheck, {
    arrowdown: () => stepCheckPhoto(1), arrowup: () => stepCheckPhoto(-1),
    arrowright: () => stepCheck(1), arrowleft: () => stepCheck(-1),
    y: '#c-yes', s: '#c-skip', u: '#c-undo', k: '#c-next-skipped',
    1: '#c-readable', 2: '#c-hard', 3: '#c-nonumber',
    e: () => $('#c-name').select(),
    '+': '#c-in', '=': '#c-in', '-': '#c-out', 0: '#c-fit',
  });
}

// Enter and Escape leave a box, and then the keys work again.
function leaveBox(e) {
  if (!['Enter', 'Escape'].includes(e.key) || e.isComposing) return;
  e.preventDefault();
  e.stopPropagation();
  e.target.blur();
}

// Nothing else can be pressed until an answer is saved, so a quick second press can't answer a line nobody has seen.
function onPress(id, act) {
  $(id).onclick = async e => {
    e.currentTarget.blur();
    if (lineCheck.busy) return;
    lineCheck.busy = true;
    try { await act(); } finally { lineCheck.busy = false; }
  };
}

function startZoom() {
  const view = $('#c-view');
  const pointer = e => { const box = view.getBoundingClientRect(); return [e.clientX - box.left, e.clientY - box.top]; };
  view.addEventListener('wheel', e => {
    e.preventDefault();
    zoomPhoto(Math.exp(-e.deltaY * (e.deltaMode ? .05 : .002)), ...pointer(e));
  }, { passive: false });
  view.ondblclick = e => lineCheck.zoom > 1 ? fitPhoto() : zoomPhoto(3, ...pointer(e));
  view.onpointerdown = e => { if (e.button === 0) view.setPointerCapture(e.pointerId); };
  view.onpointermove = e => {
    if (!view.hasPointerCapture(e.pointerId)) return;
    lineCheck.x += e.movementX;
    lineCheck.y += e.movementY;
    placePhoto();
  };
  window.addEventListener('resize', placePhoto);
}
