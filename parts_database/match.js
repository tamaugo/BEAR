// The Match photos tab: a folder's photos on the left, one of them large in the middle, its lines on the right.
// page.html loads this first; D (everything in the database), $, el, options, post, save, problem, load and totals are there.
const matching = { folder: null, photo: null, line: null, waiting: Promise.resolve(), uploading: false };

// {part id: its main photo}
const mainPhotos = () => Object.fromEntries(D.photos.filter(p => p.is_main === 'yes').map(p => [p.part_id, p]));

const photoName = p => p.path.split('/').pop();
const folderPhotos = () => D.photos.filter(p => p.folder === matching.folder);
const folderLines = () => linesOf(matching.folder);

// The lines the sheet says came from a folder, and any other line matched to one of its photos.
function linesOf(folder) {
  const matched = new Set(D.photos.filter(p => p.folder === folder).map(p => p.part_id));
  return D.parts.filter(p => p.photo_folders.includes(folder) || matched.has(p.id));
}

const photoNow = () => D.photos.find(p => p.id === matching.photo);
const lineNow = () => D.parts.find(p => p.id === matching.line);

function folderSays(name, main) {
  const lines = linesOf(name);
  return name + ': ' + lines.filter(p => main[p.id]).length + ' of ' + lines.length + ' lines';
}

// The #2 the title ends with, to tell identical parts apart.
const copyNumber = p => p.title.match(/#\d+\s*$/)?.[0].trim() ?? '';

function linesShown() {
  const words = $('#m-search').value.toLowerCase().split(/\s+/).filter(Boolean);
  const from = $('#m-all').checked ? D.parts : folderLines();
  return from.filter(p => words.every(w => (p.title + ' ' + p.part_name + ' ' + p.part_number).toLowerCase().includes(w)));
}

function drawMatch() {
  const names = [...new Set(D.photos.map(p => p.folder))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  $('#m-empty').hidden = names.length > 0;
  document.querySelector('.panes').hidden = !names.length;
  if (!names.includes(matching.folder)) matching.folder = names[0] ?? null;
  const withPhoto = mainPhotos();
  options($('#m-folder'), names.map(n => [folderSays(n, withPhoto), n]));
  $('#m-folder').value = matching.folder ?? '';
  const photos = folderPhotos();
  if (!photos.some(p => p.id === matching.photo)) matching.photo = photos[0]?.id ?? null;
  drawStrip();
  drawLines();
  showPhoto();
}

function drawStrip() {
  $('#strip').replaceChildren(...folderPhotos().map(p => {
    const b = el('button', { className: 'thumb', onclick: () => { matching.photo = p.id; showPhoto(); b.blur(); } },
      el('img', { src: '/api/photo?id=' + p.id, loading: 'lazy', alt: '' }), photoName(p), el('span', { className: 'tag' }));
    b.dataset.id = p.id;
    return b;
  }));
  markStrip();
}

function markStrip() {
  const main = mainPhotos();
  for (const b of $('#strip').children) {
    const p = D.photos.find(x => x.id === +b.dataset.id), part = p.part_id && D.parts.find(x => x.id === p.part_id);
    b.classList.toggle('no', p.label === 'not needed');
    b.setAttribute('aria-current', p.id === matching.photo);
    b.querySelector('.tag').textContent = part ? (main[part.id] === p ? 'Main: ' : '') + part.part_name : p.label === 'not needed' ? 'not needed' : '';
  }
}

function drawLines() {
  const main = mainPhotos(), list = linesShown(), lines = folderLines();
  if (!list.some(p => p.id === matching.line)) matching.line = (list.find(p => !main[p.id]) ?? list[0])?.id ?? null;
  $('#m-lines').replaceChildren(...list.map(p => {
    const n = D.photos.filter(x => x.part_id === p.id).length;
    const b = el('button', { className: 'line', onclick: () => { pickLine(p.id); b.blur(); } },
      el('span', {}, el('b', { textContent: (p.part_name + ' ' + copyNumber(p)).trim() }), el('span', { className: 'num', textContent: p.part_number || 'no number' }),
        el('span', { className: 'dim', textContent: [p.price && '£' + p.price, $('#m-all').checked ? p.car + ' ' + p.folder : '', n > 1 ? n + ' photos' : ''].filter(Boolean).join(', ') })),
      main[p.id] ? el('img', { src: '/api/photo?id=' + main[p.id].id, alt: 'Main photo' }) : el('span', { className: 'none', textContent: 'no photo' }));
    b.dataset.id = p.id;
    b.setAttribute('aria-current', p.id === matching.line);
    return b;
  }));
  if (!list.length) {
    $('#m-lines').append(el('p', { className: 'dim', style: 'padding:0 14px', textContent: lines.length || $('#m-all').checked
      ? 'No line matches that search.' : 'No line in the sheet names this folder. Tick "Show lines from every folder" and search for the part.' }));
  }
  const done = lines.filter(p => main[p.id]).length;
  if (!matching.uploading) {
    $('#m-count').textContent = done + ' of ' + lines.length + ' lines have a photo, ' + folderPhotos().filter(p => p.label === 'not looked').length + ' photos to look at';
    $('#m-fill').style.width = (lines.length ? done / lines.length * 100 : 0) + '%';
  }
  for (const o of $('#m-folder').options) if (o.value === matching.folder) o.textContent = folderSays(matching.folder, main);
  const any = folderPhotos().some(p => main[p.part_id] === p);
  any ? $('#m-zip').href = '/api/main-photos.zip?folder=' + encodeURIComponent(matching.folder) : $('#m-zip').removeAttribute('href');
  $('#m-zip').style.opacity = any ? '' : .45;
}

function pickLine(id) {
  matching.line = id;
  for (const b of $('#m-lines').querySelectorAll('.line')) {
    b.setAttribute('aria-current', +b.dataset.id === id);
    if (+b.dataset.id === id) b.scrollIntoView({ block: 'nearest' });
  }
  showWhatItShows();
}

function showPhoto() {
  const p = photoNow();
  if ($('#match').hidden || !p) return;
  const src = '/api/photo?big=1&id=' + p.id;
  if ($('#m-big').getAttribute('src') !== src) $('#m-big').src = src;
  $('#m-big').alt = photoName(p);
  const list = folderPhotos(), next = list[list.indexOf(p) + 1];
  if (next) new Image().src = '/api/photo?big=1&id=' + next.id;   // ready before it is asked for
  markStrip();
  $('#strip').querySelector('[aria-current=true]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  showWhatItShows();
}

function showWhatItShows() {
  const p = photoNow(), line = lineNow();
  if (!p) return;
  const its = p.part_id && D.parts.find(x => x.id === p.part_id), here = !!its && its === line;
  $('#m-says').replaceChildren(el('b', { textContent: photoName(p) }), its ? ' shows ' + its.part_name + (its.part_number ? ' ' + its.part_number : '')
    : line ? ' with ' + line.part_name + (line.part_number ? ' ' + line.part_number : '') + '?' : '');
  $('#m-match').firstChild.textContent = here ? 'Matched, press to take off' : its ? 'Move to chosen line' : 'Match to line';
  $('#m-match').setAttribute('aria-pressed', here);
  $('#m-match').disabled = !line;
  $('#m-main').setAttribute('aria-pressed', !!its && mainPhotos()[its.id] === p);
  $('#m-main').disabled = !its;
  $('#m-no').setAttribute('aria-pressed', p.label === 'not needed');
}

// Put the photos a press changed, as the server sent them back, in place of the old ones.
function freshenPhotos(changed) {
  const fresh = new Map(changed.map(p => [p.id, p]));
  D.photos = D.photos.map(p => fresh.get(p.id) ?? p);
}

// Changes are sent one after the other, so quick key presses can't overtake each other.
function send(url, body) {
  matching.waiting = matching.waiting.then(async () => {
    const r = await post(url, body);
    if (!r) return;
    freshenPhotos(r.photos);
    markStrip();
    drawLines();
    showWhatItShows();
    totals();
  });
}

function step(by) {
  const list = folderPhotos(), to = list[list.findIndex(p => p.id === matching.photo) + by];
  if (to) { matching.photo = to.id; showPhoto(); }
}

function stepLine(by) {
  const list = linesShown(), to = list[list.findIndex(p => p.id === matching.line) + by];
  if (to) pickLine(to.id);
}

function nextEmptyLine() {
  const list = linesShown(), main = mainPhotos(), at = list.findIndex(p => p.id === matching.line);
  const to = [...list.slice(at + 1), ...list.slice(0, at)].find(p => !main[p.id]);
  to ? pickLine(to.id) : problem('Every line shown has a photo');
}

function matchNow() {
  const p = photoNow();
  if (!p || !matching.line) return;
  const off = p.part_id === matching.line;
  send('/api/match', { photo: p.id, part: off ? null : matching.line });
  if (!off) step(1);
}

function notNeeded() {
  const p = photoNow();
  if (!p) return;
  const off = p.label === 'not needed';
  if (p.part_id) return problem('That photo is matched to a line. Take it off the line first');
  send('/api/label', { photo: p.id, label: off ? 'not looked' : 'not needed' });
  if (!off) step(1);
}

// ---- adding folders ----

async function addFolders(files) {   // [{name: "folder/sub/photo.jpg", file}]
  const photos = files.filter(f => /\.(jpe?g|png|webp|heic|heif)$/i.test(f.name) && !f.name.split('/').pop().startsWith('.'));
  if (!photos.length) return problem('No photos found in that folder');
  if (matching.uploading) return problem('Photos are still being added. Wait for them to finish');
  matching.uploading = true;
  const count = { new: 0, 'already here': 0 }, failed = [], queue = [...photos];
  const worker = async () => {
    for (let f; (f = queue.shift());) {
      try {
        const r = await fetch('/api/upload', { method: 'POST', body: f.file, headers: { 'X-BEAR': '1', 'X-Photo-Name': encodeURIComponent(f.name) } });
        const j = await r.json();
        if (!r.ok) throw Error(j.error);
        count[j.result]++;
      } catch (e) { failed.push(f.name + ' (' + e.message + ')'); }
      const done = photos.length - queue.length;
      $('#m-count').textContent = 'Adding photos: ' + done + ' of ' + photos.length + '. Keep this page open.';
      $('#m-fill').style.width = done / photos.length * 100 + '%';
    }
  };
  await Promise.all([worker(), worker(), worker()]);
  matching.uploading = false;
  await load();
  $('#m-count').textContent = count.new + ' photos added' + (count['already here'] ? ', ' + count['already here'] + ' were already here' : '') + (failed.length ? ', ' + failed.length + ' failed' : '');
  if (failed.length) problem('Not added, add the folder again to retry: ' + failed.slice(0, 5).join(', ') + (failed.length > 5 ? ' and ' + (failed.length - 5) + ' more' : ''));
}

async function dropped(items) {
  const out = [];
  const walk = async entry => {
    if (entry.isFile) return out.push({ name: entry.fullPath.slice(1), file: await new Promise((yes, no) => entry.file(yes, no)) });
    const reader = entry.createReader();
    for (let some; (some = await new Promise((yes, no) => reader.readEntries(yes, no))).length;) for (const e of some) await walk(e);
  };
  for (const entry of items) await walk(entry);
  return out;
}

function startMatch() {
  $('#m-folder').onchange = e => { matching.folder = e.target.value; matching.photo = matching.line = null; e.target.blur(); drawMatch(); };
  $('#m-search').oninput = $('#m-all').onchange = () => { drawLines(); showWhatItShows(); };
  $('#m-search').onkeydown = e => { if (e.key === 'Enter') { e.stopPropagation(); e.target.blur(); } };   // then the keys work again
  $('#m-all').addEventListener('change', e => e.target.blur());
  $('#m-match').onclick = matchNow;
  $('#m-no').onclick = notNeeded;
  $('#m-main').onclick = () => photoNow()?.part_id && send('/api/main', { photo: matching.photo });
  $('#m-big').onclick = () => { $('#big img').src = $('#m-big').src; $('#big').showModal(); };
  $('#m-open').onclick = () => $('#m-pick').click();
  $('#m-pick').onchange = e => { addFolders([...e.target.files].map(f => ({ name: f.webkitRelativePath || f.name, file: f }))); e.target.value = ''; };
  $('#find').onclick = async () => { const r = await post('/api/find-photos', {}); if (r) { await load(); $('#m-count').textContent = r.new + ' new photos found'; } };
  document.addEventListener('keydown', e => {
    if ($('#match').hidden || $('#big').open || e.altKey || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName) && e.target.type !== 'checkbox') return;
    const k = e.key.toLowerCase(), command = e.metaKey || e.ctrlKey;
    if (command && !['x', 'o', 's'].includes(k) || k === 'enter' && /^(BUTTON|A)$/.test(e.target.tagName)) return;
    const act = { arrowdown: () => step(1), arrowup: () => step(-1), arrowright: () => stepLine(1), arrowleft: () => stepLine(-1), enter: nextEmptyLine,
      x: matchNow, n: notNeeded, m: () => $('#m-main').click(), o: () => $('#m-open').click(), s: () => $('#m-zip').hasAttribute('href') && $('#m-zip').click() }[k];
    if (act) { e.preventDefault(); if (!e.repeat || k.startsWith('arrow')) act(); }
  });
  const files = e => [...(e.dataTransfer?.types ?? [])].includes('Files') && !$('#match').hidden;
  document.addEventListener('dragover', e => { if (files(e)) { e.preventDefault(); $('#dropping').hidden = false; } });
  document.addEventListener('dragleave', e => { if (!e.relatedTarget) $('#dropping').hidden = true; });
  document.addEventListener('drop', async e => {
    if (!files(e)) return;
    e.preventDefault();
    $('#dropping').hidden = true;
    const items = [...e.dataTransfer.items].map(i => i.webkitGetAsEntry()).filter(Boolean);
    try { addFolders(await dropped(items)); } catch (err) { problem('Could not read that folder: ' + err.message); }
  });
  window.addEventListener('beforeunload', e => { if (matching.uploading) e.preventDefault(); });
}
