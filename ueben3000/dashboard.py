"""Local, read-only rendering dashboard; never expose to a public listener."""
import argparse
import datetime
import html
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


CSS = '''<style>body{font:16px/1.5 system-ui,sans-serif;background:#14141b;color:#f6f1e7;max-width:1100px;margin:48px auto;padding:0 20px}h1{font-size:30px;font-weight:600;margin:0}p{color:#bcb9c9;margin-top:8px}.counts{display:flex;flex-wrap:wrap;gap:12px;margin:28px 0}.metric{border:1px solid #3b3948;border-radius:10px;padding:12px 20px;min-width:100px}.metric b{display:block;color:#ffca91;font-size:26px}table{border-collapse:collapse;width:100%;text-align:left}th,td{padding:12px 8px;border-bottom:1px solid #3b3948;vertical-align:top}th{color:#bcb9c9}small{color:#bcb9c9}a{color:#ffca91}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#23222c;padding:12px;border-radius:8px}.scroll{overflow-x:auto}</style>'''


def page(db_path):
    with sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute('SELECT id,title,state,attempt,updated,error,output,log FROM jobs ORDER BY created,id').fetchall()
    states = ('Queued', 'Rendering', 'Needs review', 'Approved', 'Failed')
    esc = lambda x: html.escape(str(x), quote=True)
    counts = ''.join(f'<div class="metric"><b>{sum(r["state"]==s for r in rows)}</b>{s}</div>' for s in states)
    body = []
    for r in rows:
        updated = datetime.datetime.fromtimestamp(r['updated'], datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
        details = ' · '.join(esc(x) for x in (r['output'], r['log']) if x)
        error = f'<pre>{esc(r["error"])}</pre>' if r['error'] else ''
        body.append(f'<tr><td>{esc(r["title"])}<br><small>{esc(r["id"][:12])}</small></td><td>{esc(r["state"])}</td><td>{r["attempt"]}</td><td>{updated}</td><td><small>{details}</small>{error}</td></tr>')
    if not body:
        body.append('<tr><td colspan="5">No jobs in this private queue yet.</td></tr>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="10"><title>Üben3000 render queue</title>' + CSS + '<main><h1>Üben3000 · Render queue</h1><p>Private local view · refreshes every 10 seconds · rendering only, never publishes</p>' + f'<div class="counts">{counts}</div><div class="scroll"><table><thead><tr><th>Piece</th><th>Status</th><th>Attempt</th><th>Updated</th><th>Output / log</th></tr></thead><tbody>' + ''.join(body) + '</tbody></table></div></main></html>')


def serve(db_path, port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != '/':
                self.send_error(404); return
            # No access via a public address, foreign Host or cross-origin embedding.
            if self.headers.get('Host') not in {f'127.0.0.1:{port}', f'localhost:{port}'}:
                self.send_error(403); return
            result = page(db_path).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(result)))
            self.end_headers(); self.wfile.write(result)
    print(f'Private dashboard at http://127.0.0.1:{port}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', required=True, type=Path)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    serve((args.data / 'queue.sqlite3').resolve(), args.port)
