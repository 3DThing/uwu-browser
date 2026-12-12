"""Loopback fixture, only inside the isolated network namespace."""
import http.server
import os
import subprocess
import sys
import threading
from pathlib import Path

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        media = self.path == "/sample.mp4"
        data = Path("/fixture/sample.mp4").read_bytes() if media else b"""
        <!doctype html><body style="height:20000px">
        <iframe srcdoc="<p>ready</p>"></iframe>
        <video style="position:fixed;top:0" muted playsinline autoplay></video>
        <script>
        const scheme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
        const v = document.querySelector('video');
        const source = new MediaSource();
        v.src = URL.createObjectURL(source);
        source.addEventListener('sourceopen', async () => {
          const buffer = source.addSourceBuffer('video/mp4; codecs="avc1.42C00C, mp4a.40.2"');
          buffer.onupdateend = () => source.endOfStream();
          buffer.appendBuffer(await (await fetch('/sample.mp4')).arrayBuffer());
        }, {once:true});
        function step() {
          scrollBy(0, 60);
          document.title = [typeof MediaSource,v.currentTime,v.readyState,v.error?.code,scrollY].join('/');
          if (scrollY > 1500 && v.currentTime > .6 && v.videoWidth && v.getVideoPlaybackQuality().totalVideoFrames > 2 &&
              frames[0].document.body?.textContent === 'ready' &&
              MediaSource.isTypeSupported('video/mp4; codecs="avc1.42E01E"')) {
            document.title = scheme === "EXPECTED" ? "Media OK" : scheme;
          } else requestAnimationFrame(step);
        }
        step();
        </script>"""
        if not media:
            surface = os.getenv("UWU_PALETTE", "").split(" ")[0]
            expected = {"2f2030": "dark", "112439": "dark", "f6fbff": "light"}.get(surface)
            data = data.replace(b'"EXPECTED"', b'scheme' if not expected else f'"{expected}"'.encode())
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4" if media else "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

with http.server.ThreadingHTTPServer(("127.0.0.1", 8765), Handler) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sys.exit(subprocess.call(sys.argv[1:]))
