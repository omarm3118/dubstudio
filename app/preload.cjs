const { contextBridge, ipcRenderer, webUtils } = require('electron')
contextBridge.exposeInMainWorld('studio', {
  platform: process.platform, pickFiles: ext => ipcRenderer.invoke('files', ext), pickFolder: () => ipcRenderer.invoke('folder'), savePath: name => ipcRenderer.invoke('save', name),
  reveal: p => ipcRenderer.invoke('reveal', p), openExternal: u => ipcRenderer.invoke('external', u), notify: (a, b) => ipcRenderer.invoke('notify', a, b), theme: (mode, dark) => ipcRenderer.invoke('theme', mode, dark), restart: () => ipcRenderer.invoke('restart'), filePath: f => webUtils.getPathForFile(f),
})
