importScripts("/pulse.js");
pulse("worker").then(()=>postMessage("ready"));
