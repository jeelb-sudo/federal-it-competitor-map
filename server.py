#!/usr/bin/env python3
"""
server.py - Serve the Federal IT Competitor Map locally.

    python3 server.py            # http://localhost:8765  (opens your browser)
    python3 server.py --port 9000 --no-open

Serves index.html and the built data (data/data.json) from pull.py.
Standard library only.
"""
import argparse, gzip, http.server, importlib.util, os, socketserver, threading, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
# Trusted application module; loaded by absolute path so isolated Python works.
_spec = importlib.util.spec_from_file_location('agency_dashboard_patch', os.path.join(HERE, 'agency_dashboard_patch.py'))
_agency_patch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_agency_patch)
_filter_spec = importlib.util.spec_from_file_location('agency_filter_fix', os.path.join(HERE, 'agency_filter_fix.py'))
_filter_fix = importlib.util.module_from_spec(_filter_spec)
_filter_spec.loader.exec_module(_filter_fix)
_register_spec = importlib.util.spec_from_file_location('contract_register_patch', os.path.join(HERE, 'contract_register_patch.py'))
_register_patch = importlib.util.module_from_spec(_register_spec)
_register_spec.loader.exec_module(_register_patch)
DATA_FILE = os.path.join(HERE, 'data', 'data.json')
DATA_GZ = DATA_FILE + '.gz'          # a pre-compressed copy works too (what the GitHub repo ships with)
_cache = {'key': None, 'gz': None}

def data_gz():
    src = DATA_FILE if os.path.exists(DATA_FILE) else (DATA_GZ if os.path.exists(DATA_GZ) else None)
    if not src:
        return None
    m = (src, os.path.getmtime(src))
    if _cache['key'] != m:
        with open(src, 'rb') as f:
            raw = f.read()
        _cache['gz'] = raw if src.endswith('.gz') else gzip.compress(raw, compresslevel=6)
        _cache['key'] = m
    return _cache['gz']

class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=HERE, **k)
    def log_message(self, fmt, *args):
        if '/api/' in (args[0] if args else ''):
            super().log_message(fmt, *args)
    def do_GET(self):
        if self.path.split('?')[0] == '/api/data':
            gz = data_gz()
            if gz is None:
                self.send_response(404); self.send_header('Content-Type', 'text/plain'); self.end_headers()
                self.wfile.write(b'No data yet. Run: python3 pull.py'); return
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            if 'gzip' in self.headers.get('Accept-Encoding', ''):
                self.send_header('Content-Encoding', 'gzip'); body = gz
            else:
                body = gzip.decompress(gz)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers(); self.wfile.write(body); return
        if self.path.split('?')[0] in ('/', '', '/index.html'):
            with open(os.path.join(HERE, 'index.html'), encoding='utf-8') as f:
                html = f.read()
            try:
                body = _register_patch.enhance_contract_register(_filter_fix.fix_linked_filters(_agency_patch.integrate_agency_tab(html))).encode('utf-8')
            except ValueError as e:
                self.send_error(500, str(e)); return
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers(); self.wfile.write(body); return
        return super().do_GET()

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--no-open', action='store_true')
    a = ap.parse_args()
    url = 'http://localhost:%d/' % a.port
    with Server(('127.0.0.1', a.port), H) as s:
        print('Federal IT Competitor Map running at', url)
        if not os.path.exists(DATA_FILE) and not os.path.exists(DATA_GZ):
            print('  (no data yet - run `python3 pull.py` in another terminal, then reload the page)')
        if not a.no_open:
            threading.Timer(0.6, lambda: webbrowser.open(url)).start()
        try:
            s.serve_forever()
        except KeyboardInterrupt:
            print('\nStopped.')

if __name__ == '__main__':
    main()
