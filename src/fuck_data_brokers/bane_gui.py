"""BrokerBane GUI: a read-only local view over the same records.

Stdlib only. Binds loopback by default, renders pipeline, egress, memory,
form queue, digest and the Texas law status from brokerbane.py. It holds no
second copy of records, takes no password fields for mailboxes, and writes
nothing: actions stay in the CLI/MCP approval flow. For phone access put it
behind Tailscale Serve (tailnet only), never a public hostname. An optional
shared token (FDB_BANE_TOKEN) gates every page when set.
"""

from __future__ import annotations

import html
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from . import brokerbane
from .shapes import State

CSS = """
body{font-family:Georgia,serif;background:#f2eee4;color:#1b1814;margin:0;padding:20px}
main{max-width:1100px;margin:auto}h1{font-size:34px;margin:0}.tag{color:#625a4d}
nav a{margin-right:14px;color:#1f3a5f}section{background:#fbf9f3;border:1px solid #d5cdbb;
padding:16px;margin:16px 0;border-radius:6px}table{border-collapse:collapse;width:100%}
td,th{border-bottom:1px solid #d5cdbb;padding:6px;text-align:left;font-size:14px}
.counts{display:flex;flex-wrap:wrap;gap:10px}.count{border:1px solid #d5cdbb;padding:10px;min-width:110px}
.count b{display:block;font-size:24px}.warn{color:#9f2318}.ok{color:#2b5a37}
@media(prefers-color-scheme:dark){body{background:#13110e;color:#eee7d8}
section{background:#1d1a15;border-color:#453d30}td,th{border-color:#453d30}}
"""


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ''))


def _table(rows: list[dict[str, Any]], keys: list[str]) -> str:
    if not rows:
        return '<p>Nothing here.</p>'
    head = ''.join('<th>' + _esc(k.replace('_', ' ')) + '</th>' for k in keys)
    body = ''.join('<tr>' + ''.join('<td>' + _esc(row.get(k, '')) + '</td>' for k in keys) + '</tr>'
                   for row in rows)
    return '<table><tr>' + head + '</tr>' + body + '</table>'


def render(state: State, view: str = 'home', query: str = '') -> str:
    """One page, server-rendered. Texas place shows as Texas, never Choose,
    because the law table in this fork knows texas -> tx_541."""
    over = brokerbane.overview(state)
    texas = over['texas']
    parts = ['<!doctype html><html><head><meta charset=utf-8>'
             '<meta name=viewport content="width=device-width,initial-scale=1">'
             '<title>BrokerBane</title><style>' + CSS + '</style></head><body><main>',
             '<h1>BrokerBane</h1><p class=tag>' + _esc(brokerbane.TAGLINE) + '</p>',
             '<nav><a href="/">Pipeline</a><a href="/?view=forms">Form queue</a>'
             '<a href="/?view=egress">Egress</a><a href="/?view=memory">Memory</a>'
             '<a href="/?view=digest">Digest</a><a href="/api/overview">JSON</a></nav>',
             '<section><h2>Texas law</h2><p>Place: <b>' + _esc(texas['place'].title() or 'not set')
             + '</b>. Law: <b>' + _esc(texas['law'] or 'none') + '</b> (Texas Business and '
             'Commerce Code chapter 541). Answer in ' + _esc(texas['answer_days'])
             + ' days, appeal decision in ' + _esc(texas['appeal_days']) + ' days, regulator '
             + _esc(texas['regulator']) + '.</p><ul>'
             + ''.join('<li>' + _esc(rule) + '</li>' for rule in texas['gui_rules']) + '</ul></section>']
    if view == 'forms':
        queue = brokerbane.form_queue(state)
        parts.append('<section><h2>Form queue (' + str(queue['count']) + ')</h2>'
                     + _table(queue['rows'], ['company', 'ref', 'state', 'page', 'next'])
                     + '<p>' + _esc(queue['note']) + '</p></section>')
    elif view == 'egress':
        ledger = brokerbane.egress(state)
        parts.append('<section><h2>Egress ledger</h2><p class='
                     + ('ok' if ledger['chain_ok'] else 'warn') + '>Chain '
                     + ('ok' if ledger['chain_ok'] else 'BROKEN') + '. '
                     + _esc(ledger['by_kind']) + '</p>'
                     + _table(ledger['entries'][-100:], ['day', 'kind', 'to', 'host', 'ref', 'why'])
                     + '<p>' + _esc(ledger['note']) + '</p></section>')
    elif view == 'memory':
        found = brokerbane.search_memory(state, query, limit=50)
        parts.append('<section><h2>Case memory</h2>'
                     '<form method=get><input type=hidden name=view value=memory>'
                     '<input name=q value="' + _esc(query) + '" placeholder="company or words">'
                     '<button>Recall</button></form><ul>'
                     + ''.join('<li>' + _esc(fact['text']) + '</li>' for fact in found['facts'])
                     + '</ul></section>')
    elif view == 'digest':
        digest = brokerbane.daily_digest(state)
        parts.append('<section><h2>Daily digest</h2><pre>' + _esc(digest['text']) + '</pre></section>')
    else:
        board = brokerbane.pipeline(state)
        counts = ''.join('<div class=count><b>' + str(board['counts'][name]) + '</b>'
                         + _esc(name.replace('_', ' ')) + '</div>' for name in brokerbane.COLUMNS)
        parts.append('<section><h2>Pipeline</h2><div class=counts>' + counts + '</div><p>'
                     + _esc(board['note']) + '</p></section>')
        for name in brokerbane.COLUMNS:
            if board['columns'][name] and name != 'not_asked':
                parts.append('<section><h2>' + _esc(name.replace('_', ' ')) + ' ('
                             + str(board['counts'][name]) + ')</h2>'
                             + _table(board['columns'][name][:50],
                                      ['company', 'ref', 'state', 'sent', 'due', 'appeal_due', 'next'])
                             + '</section>')
    parts.append('<p class=tag>Read-only view. Sends, forms and approvals stay in the '
                 'CLI/MCP flow with exact-scope approval. No mailbox password fields here.</p>'
                 '</main></body></html>')
    return ''.join(parts)


def api(state: State, path: str, query: str = '') -> dict[str, Any] | None:
    routes: dict[str, Callable[[], dict[str, Any]]] = {
        '/api/overview': lambda: brokerbane.overview(state),
        '/api/pipeline': lambda: brokerbane.pipeline(state),
        '/api/egress': lambda: brokerbane.egress(state),
        '/api/memory': lambda: brokerbane.search_memory(state, query),
        '/api/forms': lambda: brokerbane.form_queue(state),
        '/api/digest': lambda: brokerbane.daily_digest(state),
        '/api/recheck': lambda: brokerbane.recheck_queue(state),
        '/api/texas': lambda: brokerbane.texas_gui_status(state),
    }
    return routes[path]() if path in routes else None


def make_server(state_loader: Callable[[], State], host: str = '127.0.0.1',
                port: int = 8080, token: str = '') -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:  # keep records out of logs
            pass

        def _send(self, body: bytes, kind: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            parsed = urlparse(self.path)
            params = parse_qs(parsed.query)
            given = (self.headers.get('X-BrokerBane-Token', '')
                     or params.get('token', [''])[0])
            if token and not secrets.compare_digest(given, token):
                self._send(b'BrokerBane token required.\n', 'text/plain', 401)
                return
            state = state_loader()
            if parsed.path.startswith('/api/'):
                data = api(state, parsed.path, params.get('q', [''])[0])
                if data is None:
                    self._send(b'{"error":"no such view"}\n', 'application/json', 404)
                else:
                    self._send((json.dumps(data, indent=2) + '\n').encode(), 'application/json')
                return
            if parsed.path not in ('/', '/index.html'):
                self._send(b'Not found.\n', 'text/plain', 404)
                return
            page = render(state, params.get('view', ['home'])[0], params.get('q', [''])[0])
            self._send(page.encode(), 'text/html; charset=utf-8')

        def do_POST(self) -> None:  # noqa: N802
            self._send(b'Read-only. Use the CLI/MCP approval flow.\n', 'text/plain', 405)

    return ThreadingHTTPServer((host, port), Handler)


def serve(state_loader: Callable[[], State], host: str = '127.0.0.1', port: int = 8080) -> None:
    token = os.environ.get('FDB_BANE_TOKEN', '')
    server = make_server(state_loader, host, port, token)
    print('BrokerBane GUI at http://' + host + ':' + str(port) + '/ (read-only'
          + (', token required' if token else '') + '). Ctrl-C stops it.')
    print('Phone: tailscale serve --bg --https=' + str(port) + ' http://127.0.0.1:'
          + str(port) + '  (tailnet only, no Funnel).')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
