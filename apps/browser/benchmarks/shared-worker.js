importScripts("/pulse.js");
self.onconnect = async event => {
  const port = event.ports[0];
  try {
    await pulse("shared-worker");
    port.postMessage("ready");
  } catch {
    port.postMessage("error");
  }
};
