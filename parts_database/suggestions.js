// The Check suggestions tab: one line at a time, with the photos the AI thinks show it, to say yes or no to.
// page.html loads this before its own script; D (everything in the database) and the helpers every tab uses are there.
// photoName, mainPhotos, copyNumber and freshenPhotos are in match.js.
const FOLDER_KEPT = 'bear-suggestions-folder';   // so coming back opens the same folder
const checking = { line: null, photo: null, main: null, out: new Set(), undo: [], busy: false };

const partOf = s => D.parts.find(p => p.id === s.line);
const photoById = id => D.photos.find(p => p.id === id);
const suggestedNow = () => D.suggestions.lines.find(s => s.line === checking.line);
const photosMatched = s => D.photos.filter(p => p.part_id === s.line).length;
// A line answered when it had no photo is asked about again once a later file has one for it.
const answered = s => partOf(s).suggested_photos !== 'not answered' && !(partOf(s).suggested_photos === 'no photo found' && s.photos.length);
const stillToAnswer = s => !answered(s) && !photosMatched(s);
const inFolder = () => D.suggestions.lines.filter(s => !$('#s-folder').value || s.folder === $('#s-folder').value);

// Why a suggested photo can't be matched to this line, or ''.
function taken(s, p) {
  if (p.part_id === s.line) return '';
  if (p.part_id) return 'on ' + (D.parts.find(x => x.id === p.part_id)?.part_name ?? 'another line');
  return p.label === 'not needed' ? 'not needed' : '';
}

const photosKept = s => s.photos.filter(id => !checking.out.has(id) && !taken(s, photoById(id)));

function drawSuggestions() {
  const all = D.suggestions.lines, left = all.filter(stillToAnswer);
  const count = (list, name) => list.filter(s => s.folder === name).length;
  folderMenu('#s-folder', FOLDER_KEPT, all.map(s => s.folder),
    name => name + ': ' + count(left, name) + ' of ' + count(all, name) + ' left', 'All folders: ' + left.length + ' left');
  const byHand = all.filter(s => photosMatched(s) && partOf(s).suggested_photos !== 'yes').length;
  $('#s-count').textContent = left.length + ' of ' + all.length + ' lines left, ' + left.filter(s => s.look_closer.length).length + ' to look at closely'
    + (byHand ? ', ' + byHand + ' already had photos' : '');
  $('#s-fill').style.width = percent(all.length - left.length, all.length);
  $('#s-problems').textContent = D.suggestions.problems.join('. ');
  $('#s-empty').hidden = all.length > 0;
  $('#s-card').hidden = !all.length;
  checking.undo = checking.undo.filter(u => !D.changes.find(c => c.id === u.change)?.undone);   // undone in Changes
  $('#s-undo').disabled = !checking.undo.length;
  if (!all.length) return;
  const here = inFolder();
  if (!here.some(s => s.line === checking.line)) openLine((here.find(stillToAnswer) ?? here[0]).line);
  else drawCard();
}

function openLine(line) {
  const s = D.suggestions.lines.find(x => x.line === line);
  Object.assign(checking, { line, out: new Set(), main: s.main });
  checking.photo = mainKept(s) ?? s.photos[0] ?? null;
  drawCard();
}

// The chosen main photo, unless it is left out or can't be used: then the first one that can. Putting it back makes it
// the main one again, because checking.main only changes when a person presses Main photo.
function mainKept(s) {
  const kept = photosKept(s);
  return kept.includes(checking.main) ? checking.main : kept[0] ?? null;
}

function drawCard() {
  const s = suggestedNow(), part = partOf(s), matched = photosMatched(s), kept = photosKept(s), said = part.suggested_photos;
  const main = matched ? mainPhotos()[s.line]?.id : mainKept(s);
  $('#s-name').textContent = (part.part_name + ' ' + copyNumber(part)).trim();
  $('#s-title').textContent = part.title;
  $('#s-number').textContent = part.part_number || 'no number';
  $('#s-read').textContent = s.number_read || 'nothing read';
  $('#s-price').textContent = part.price ? '£' + part.price : 'no price';
  $('#s-from').textContent = s.folder;
  $('#s-why').replaceChildren(...s.look_closer.map(t => el('li', { textContent: t })));
  $('#s-why').hidden = !s.look_closer.length;
  const blocked = s.photos.filter(id => taken(s, photoById(id))).length;
  $('#s-says').textContent = matched ? (said === 'yes' ? 'You said yes. ' : 'This line already has photos. ') + matched + ' matched; change them in Match photos.'
    : said === 'no' ? 'You said no. Match it by hand in Match photos, or say yes after all.'
    : said === 'yes' ? 'You said yes, and its photos have been taken off since.'
    : !s.photos.length && answered(s) ? 'You said no. Match it by hand in Match photos.'
    : !s.photos.length ? 'Press No to leave it for Match photos.'
    : !kept.length ? 'None of these photos can be used.'
    : 'Yes matches ' + kept.length + (kept.length === 1 ? ' photo: ' : ' photos, with the main one ') + photoName(photoById(main)) + '.'
      + (blocked ? ' ' + blocked + (blocked === 1 ? ' is' : ' are') + ' already matched elsewhere or not needed, and will be left alone.' : '');
  $('#s-yes').disabled = !!matched || !kept.length;
  $('#s-no').disabled = !!matched || said === 'no' || !s.photos.length && answered(s);
  const photo = checking.photo && photoById(checking.photo), src = photo ? '/api/photo?big=1&id=' + photo.id : '';
  $('#s-big').hidden = !photo;
  $('#s-none').hidden = !!photo;
  if (photo && !$('#suggestions').hidden && $('#s-big').getAttribute('src') !== src) $('#s-big').src = src;
  $('#s-big').alt = photo ? photoName(photo) : '';
  const fixed = !photo || !!matched || !!taken(s, photo), out = checking.out.has(checking.photo);
  $('#s-main').disabled = fixed || out;
  $('#s-main').setAttribute('aria-pressed', !!photo && main === photo.id);
  $('#s-out').disabled = fixed;
  $('#s-out').firstChild.textContent = out ? 'Put back' : 'Leave out';
  drawThumbs('#s-strip', s.photos.map(photoById), checking.photo, showSuggested, p => {
    const why = taken(s, p) || (checking.out.has(p.id) ? 'left out' : '');
    return { tag: why || (p.id === main ? 'Main photo' : ''), off: !!why };
  });
  const next = !$('#suggestions').hidden && nextToAnswer();
  if (next && next.main) new Image().src = '/api/photo?big=1&id=' + next.main;   // ready before it is asked for
}

// The next unanswered line after this one, going round to the start.
function nextToAnswer() {
  const here = inFolder();
  return roundFrom(here, here.findIndex(s => s.line === checking.line)).find(stillToAnswer);
}

function showSuggested(id) {
  checking.photo = id;
  drawCard();
}

function stepSuggestion(by) {
  const here = inFolder(), to = here[here.findIndex(s => s.line === checking.line) + by];
  if (to) openLine(to.line);
}

function stepSuggestedPhoto(by) {
  const photos = suggestedNow().photos, to = photos[photos.indexOf(checking.photo) + by];
  if (to) showSuggested(to);
}

function leaveOut() {
  const id = checking.photo;
  checking.out.has(id) ? checking.out.delete(id) : checking.out.add(id);
  drawCard();
}

// Keys do nothing until the answer is saved, so a quick second press can't answer a line nobody has seen.
async function answerLine(yes) {
  if (checking.busy) return;
  checking.busy = true;
  try {
    const s = suggestedNow();
    const r = await post('/api/suggestion', { line: s.line, answer: yes ? 'yes' : s.photos.length ? 'no' : 'no photo found', photos: yes ? photosKept(s) : [], main: yes ? mainKept(s) : null });
    if (!r) return;
    freshenPhotos(r.photos);
    Object.assign(partOf(s), r.part);
    checking.undo.push({ change: r.change, line: s.line });
    const next = nextToAnswer();
    if (next) openLine(next.line);
    drawSuggestions();
    totals();
    if (!next) problem($('#s-folder').value ? 'That was the last one in this folder' : 'That was the last one');
  } finally { checking.busy = false; }
}

async function undoAnswer() {
  if (checking.busy || !checking.undo.length) return;
  checking.busy = true;
  try {
    const last = checking.undo.at(-1);
    if (!await post('/api/undo', { id: last.change })) return;
    checking.undo.pop();
    await load();
    if (!inFolder().some(s => s.line === last.line)) $('#s-folder').value = '';
    if (D.suggestions.lines.some(s => s.line === last.line)) openLine(last.line);
  } finally { checking.busy = false; }
}

function startSuggestions() {
  $('#s-folder').onchange = e => { localStorage.setItem(FOLDER_KEPT, e.target.value); checking.line = null; e.target.blur(); drawSuggestions(); };
  const press = { '#s-yes': () => answerLine(true), '#s-no': () => answerLine(false), '#s-undo': undoAnswer, '#s-out': leaveOut,
    '#s-main': () => { checking.main = checking.photo; drawCard(); } };
  for (const [id, act] of Object.entries(press)) $(id).onclick = e => { e.currentTarget.blur(); if (!checking.busy || id === '#s-undo') act(); };
  $('#s-big').onclick = () => { $('#big img').src = $('#s-big').src; $('#big').showModal(); };
  tabKeys('#suggestions', '#s-card', checking, {
    arrowdown: () => stepSuggestedPhoto(1), arrowup: () => stepSuggestedPhoto(-1),
    arrowright: () => stepSuggestion(1), arrowleft: () => stepSuggestion(-1),
    y: '#s-yes', n: '#s-no', m: '#s-main', x: '#s-out', u: '#s-undo',
  });
}
