// Puente mínimo entre la página y la ventana.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("rinaWindow", {
  getState: () => ipcRenderer.invoke("window:state"),
  setView: (view) => ipcRenderer.invoke("window:view", view),
  scaleBy: (factor) => ipcRenderer.invoke("window:scale", factor),
  togglePin: () => ipcRenderer.invoke("window:pin"),
  moveBy: (dx, dy) => ipcRenderer.send("window:move", dx, dy),
  setBoard: (open) => ipcRenderer.invoke("window:board", open),
  setPresent: (present, focus) => ipcRenderer.send("window:present", present, focus),
  setShape: (rects) => ipcRenderer.send("window:shape", rects),
  setOutfit: (outfit) => ipcRenderer.send("window:outfit", outfit),
  openLink: (url) => ipcRenderer.send("window:open-link", url),
  close: () => ipcRenderer.send("window:close"),
  takeShow: () => ipcRenderer.sendSync("window:take-show"),
  onShowRequested: (listener) => ipcRenderer.on("window:show-requested", () => listener()),
});
