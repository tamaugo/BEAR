const { app, BrowserWindow, clipboard, dialog, ipcMain, shell } = require('electron');
const { execFile } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');

const PHOTO_EXTS = new Set(['.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif']);
const UPPER_WORDS = new Set([
  'ABS', 'AC', 'A/C', 'AUX', 'AWD', 'BCM', 'CAN', 'CD', 'CVT', 'DC', 'DPF',
  'DSC', 'DSG', 'ECU', 'EGR', 'EPS', 'ESP', 'FWD', 'GPS', 'HID', 'HVAC',
  'ISG', 'LED', 'LHS', 'LSD', 'MAF', 'MAP', 'MP3', 'NSF', 'NSR', 'OBD',
  'OEM', 'OSF', 'OSR', 'PCM', 'PDC', 'RHS', 'RWD', 'SRS', 'TCM', 'TPMS',
  'USB', 'VVT', '2WD', '4WD', '4X4',
]);
const SMALL_WORDS = new Set(['a', 'an', 'and', 'at', 'by', 'for', 'in', 'of', 'on', 'or', 'the', 'to', 'with']);
const PART_NUMBER_RE = /^[A-Z0-9][A-Z0-9\-./ ]{2,28}[A-Z0-9]$/;
const NOISE_PREFIX_RE = /^(?:LOT|DATE|REV|BATCH|SN|S\/N|QTY)\b/;

let mainWindow = null;
const ocrCache = new Map();

function defaultOutputDir() {
  return path.join(os.homedir(), 'Documents', 'BEAR-Review');
}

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
    if (token.includes('/')) {
      return token.split('/').map((p) => capPiece(p, true)).join('/');
    }
    if (token.includes('-')) {
      return token.split('-').map((p) => capPiece(p, true)).join('-');
    }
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

function rankOcrLines(lines) {
  const numbers = [];
  const other = [];
  const seen = new Set();

  function add(target, value) {
    const key = value.replace(/[\s\-./]/g, '').toUpperCase();
    if (!key || seen.has(key)) return;
    seen.add(key);
    target.push(value);
  }

  const scored = [];
  for (const item of lines || []) {
    const text = String(item.text || item || '').trim().replace(/\s+/g, ' ');
    if (!text) continue;
    const upper = text.toUpperCase();
    const digits = (upper.match(/\d/g) || []).length;
    const letters = (upper.match(/[A-Z]/g) || []).length;
    const compact = upper.replace(/[\s\-./]/g, '');
    if (compact.length >= 4 && digits >= 2 && PART_NUMBER_RE.test(upper) && !NOISE_PREFIX_RE.test(upper)) {
      let score = 0;
      if (letters >= 1 && digits >= 2) score += 4;
      if (compact.length >= 6 && compact.length <= 16) score += 3;
      if (upper.includes('-')) score += 1;
      if (letters === 0 && compact.length >= 5) score += 2;
      scored.push({ score, len: compact.length, value: upper });
    } else {
      other.push(text);
    }
  }

  scored.sort((a, b) => (b.score - a.score) || (b.len - a.len) || a.value.localeCompare(b.value));
  for (const s of scored) add(numbers, s.value);

  const cleanOther = [];
  for (const t of other) {
    if (t.length >= 2) add(cleanOther, t);
  }
  return { numbers: numbers.slice(0, 12), other: cleanOther.slice(0, 8) };
}

function loadAnswers(outputDir) {
  const file = path.join(outputDir, 'answers.jsonl');
  if (!fs.existsSync(file)) return [];
  const rows = [];
  for (const line of fs.readFileSync(file, 'utf8').split('\n')) {
    if (!line.trim()) continue;
    try {
      const obj = JSON.parse(line);
      if (obj && obj.photo) rows.push(obj);
    } catch (_) {
      // Skip damaged line
    }
  }
  return rows;
}

function writeMarkdown(outputDir, rows) {
  const active = rows.filter((r) => !r.skipped);
  const lines = [
    '# Hand-checked part answers',
    '',
    'Created by hand with the local Mac review app (zero AI guesses).',
    '',
    '| Photo | Car | Part | Right number | Price | Null part | Set | Confirmed |',
    '|---|---|---|---|---|---|---|---|',
  ];
  for (const r of active) {
    const cells = [
      r.photo || '',
      r.car || '',
      r.part_name || '',
      r.part_number || 'none',
      r.price || '',
      r.null_part ? 'yes' : 'no',
      r.set || 'working',
      'yes',
    ].map((c) => String(c).replace(/\|/g, '/'));
    lines.push(`| ${cells.join(' | ')} |`);
  }
  const mdPath = path.join(outputDir, 'answers.md');
  fs.writeFileSync(mdPath, `${lines.join('\n')}\n`, 'utf8');
}

function saveAnswer(outputDir, record) {
  fs.mkdirSync(outputDir, { recursive: true });
  const rows = loadAnswers(outputDir);
  const isNull = Boolean(record.null_part);
  const skipped = Boolean(record.skipped);
  const cleaned = {
    photo: String(record.photo || '').trim(),
    photo_sha256: String(record.photo_sha256 || ''),
    car: String(record.car || '').trim().replace(/\s+/g, ' '),
    part_name: formatPartName(record.part_name || ''),
    part_number: isNull ? 'none' : String(record.part_number || '').trim().replace(/\s+/g, ' ').toUpperCase(),
    price: formatPrice(record.price || ''),
    null_part: isNull,
    skipped,
    set: record.set === 'exam' ? 'exam' : 'working',
    confirmed: skipped ? 'skip' : 'yes',
    saved_at: new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
  };

  let replaced = false;
  for (let i = 0; i < rows.length; i += 1) {
    const sameSha = cleaned.photo_sha256 && rows[i].photo_sha256 === cleaned.photo_sha256;
    const sameKey = rows[i].photo === cleaned.photo && rows[i].car === cleaned.car;
    if (sameSha || sameKey) {
      rows[i] = cleaned;
      replaced = true;
      break;
    }
  }
  if (!replaced) rows.push(cleaned);

  const jsonlPath = path.join(outputDir, 'answers.jsonl');
  const tmpPath = `${jsonlPath}.tmp`;
  fs.writeFileSync(tmpPath, `${rows.map((r) => JSON.stringify(r)).join('\n')}\n`, 'utf8');
  fs.renameSync(tmpPath, jsonlPath);
  writeMarkdown(outputDir, rows);
  return cleaned;
}

function listPhotos(folderPath) {
  const entries = fs.readdirSync(folderPath, { withFileTypes: true });
  const photos = entries
    .filter((e) => e.isFile() && !e.name.startsWith('.') && PHOTO_EXTS.has(path.extname(e.name).toLowerCase()))
    .map((e) => {
      const fullPath = path.join(folderPath, e.name);
      const stat = fs.statSync(fullPath);
      return { name: e.name, path: fullPath, mtimeMs: stat.mtimeMs };
    });

  // Keep natural filename order (IMG_0001, IMG_0002, ...)
  photos.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }));
  return photos;
}

function runMacOcr(imagePath, rotateDegrees = 0, crop = null) {
  return new Promise((resolve) => {
    const key = `${imagePath}|${rotateDegrees}|${crop ? crop.join(',') : ''}`;
    if (ocrCache.has(key)) {
      resolve(ocrCache.get(key));
      return;
    }

    const compiledBin = path.join(__dirname, 'mac_ocr');
    const swiftScript = path.join(__dirname, '..', 'mac_ocr.swift');

    // Copy to os.tmpdir() first so macOS TCC never blocks the mac_ocr subprocess
    // when reading part photos inside ~/Downloads, ~/Documents or ~/Desktop.
    const ext = path.extname(imagePath) || '.jpg';
    const tmpImg = path.join(os.tmpdir(), `bear-ocr-${process.pid}-${Date.now()}-${Math.random().toString(36).slice(2)}${ext}`);
    try {
      fs.copyFileSync(imagePath, tmpImg);
    } catch (copyErr) {
      resolve({ numbers: [], other: [], error: `Could not read photo: ${copyErr.message}` });
      return;
    }

    const ocrArgs = [tmpImg, '--rotate', String(rotateDegrees || 0)];
    if (crop && crop.length === 4) {
      ocrArgs.push('--crop', crop.map((v) => Number(v).toFixed(4)).join(','));
    }

    const useCompiled = fs.existsSync(compiledBin);
    const cmd = useCompiled ? compiledBin : 'swift';
    const args = useCompiled ? ocrArgs : [swiftScript, ...ocrArgs];

    execFile(cmd, args, { timeout: 25000, maxBuffer: 2 * 1024 * 1024 }, (err, stdout, stderr) => {
      try { fs.unlinkSync(tmpImg); } catch (_) { /* ignore */ }
      if (err) {
        const detail = (stderr || err.message || 'OCR failed').trim().split('\n')[0];
        resolve({ numbers: [], other: [], error: `Local OCR error: ${detail}` });
        return;
      }
      try {
        const parsed = JSON.parse(stdout.trim());
        const ranked = rankOcrLines(parsed.lines || []);
        const result = { ...ranked, error: parsed.error || null };
        ocrCache.set(key, result);
        resolve(result);
      } catch (_) {
        resolve({ numbers: [], other: [], error: 'Could not read OCR output' });
      }
    });
  });
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1560,
    height: 960,
    minWidth: 1120,
    minHeight: 720,
    title: 'BEAR Part Review',
    backgroundColor: '#12151b',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      webviewTag: true,
    },
  });

  mainWindow.loadFile(path.join(__dirname, 'index.html'));
}

app.whenReady().then(() => {
  createWindow();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

ipcMain.handle('get-defaults', () => ({
  outputDir: defaultOutputDir(),
}));

ipcMain.handle('pick-folder', async () => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: 'Choose a folder of part photos',
    properties: ['openDirectory'],
  });
  if (res.canceled || !res.filePaths.length) return null;
  return res.filePaths[0];
});

ipcMain.handle('pick-output-dir', async () => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: 'Choose where to save answers',
    properties: ['openDirectory', 'createDirectory'],
  });
  if (res.canceled || !res.filePaths.length) return null;
  return res.filePaths[0];
});

ipcMain.handle('load-folder', async (_event, folderPath, outputDir) => {
  const dir = outputDir || defaultOutputDir();
  const photos = listPhotos(folderPath);
  const answers = loadAnswers(dir);
  return {
    folderPath,
    folderName: path.basename(folderPath),
    photos,
    answers,
    outputDir: dir,
  };
});

ipcMain.handle('photo-hash', async (_event, photoPath) => {
  const data = fs.readFileSync(photoPath);
  return crypto.createHash('sha256').update(data).digest('hex');
});

ipcMain.handle('run-ocr', async (_event, photoPath, rotateDegrees, crop) => {
  return runMacOcr(photoPath, rotateDegrees, crop);
});

ipcMain.handle('save-answer', async (_event, outputDir, record) => {
  return saveAnswer(outputDir || defaultOutputDir(), record);
});

ipcMain.handle('load-answers', async (_event, outputDir) => {
  return loadAnswers(outputDir || defaultOutputDir());
});

ipcMain.handle('copy-text', (_event, text) => {
  clipboard.writeText(String(text || ''));
  return true;
});

ipcMain.handle('reveal-output', async (_event, outputDir) => {
  const dir = outputDir || defaultOutputDir();
  fs.mkdirSync(dir, { recursive: true });
  const mdPath = path.join(dir, 'answers.md');
  if (fs.existsSync(mdPath)) {
    shell.showItemInFolder(mdPath);
  } else {
    shell.openPath(dir);
  }
});
