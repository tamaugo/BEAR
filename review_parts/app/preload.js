const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('reviewApp', {
  getDefaults: () => ipcRenderer.invoke('get-defaults'),
  pickFolder: () => ipcRenderer.invoke('pick-folder'),
  pickOutputDir: () => ipcRenderer.invoke('pick-output-dir'),
  loadFolder: (folderPath, outputDir) => ipcRenderer.invoke('load-folder', folderPath, outputDir),
  photoHash: (photoPath) => ipcRenderer.invoke('photo-hash', photoPath),
  runOcr: (photoPath, rotateDegrees, crop) => ipcRenderer.invoke('run-ocr', photoPath, rotateDegrees, crop),
  saveAnswer: (outputDir, record) => ipcRenderer.invoke('save-answer', outputDir, record),
  loadAnswers: (outputDir) => ipcRenderer.invoke('load-answers', outputDir),
  copyText: (text) => ipcRenderer.invoke('copy-text', text),
  revealOutput: (outputDir) => ipcRenderer.invoke('reveal-output', outputDir),
});
