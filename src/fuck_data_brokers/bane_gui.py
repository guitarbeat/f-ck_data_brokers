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

from . import brokerbane, scam
from .shapes import State

CSS = """
*{box-sizing:border-box}html{-webkit-font-smoothing:antialiased}
body{font-family:ui-rounded,"Nunito",system-ui,sans-serif;background:#f6f1e7;color:#211d18;margin:0;padding:0 18px 84px;font-variant-numeric:tabular-nums}
main{max-width:980px;margin:auto}header{position:sticky;top:0;background:#f6f1e7;padding:18px 0 10px;border-bottom:3px double #211d18;z-index:5}
h1{font-family:Georgia,serif;font-size:38px;letter-spacing:-.02em;margin:0;text-wrap:balance}.tag{color:#6b6254;margin:4px 0}
nav{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}nav a{color:#211d18;text-decoration:none;padding:10px 12px;min-height:44px;border:1px solid #d8cfbc;border-radius:999px;background:#fffdf7;transition:transform .18s cubic-bezier(.23,1,.32,1),background .18s}
nav a:hover{background:#efe6d2}nav a[aria-current=page]{background:#211d18;color:#fffdf7;border-color:#211d18;font-weight:650}nav a:active{transform:scale(.98)}a:focus-visible,button:focus-visible,input:focus-visible{outline:3px solid #9f2318;outline-offset:2px}
section{background:#fffdf7;border:1px solid #d8cfbc;padding:18px;margin:16px 0;border-radius:18px}section:has(>details.texas){padding:6px 16px}details.texas{padding:0}details.texas summary{cursor:pointer;font-weight:650;min-height:36px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}details.texas summary span{font-weight:400;color:#6b6254}details.texas[open] summary{margin-bottom:8px}
h2{font-size:20px;margin:0 0 12px;text-wrap:balance}p,li{line-height:1.55;text-wrap:pretty}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #e3dac7;padding:10px 8px;text-align:left;font-size:14px;vertical-align:top}th{white-space:nowrap;color:#6b6254;font-size:12px;letter-spacing:.02em}td.ref,td.state,td.sent,td.due,td.appeal_due{white-space:nowrap}td.ref{font-family:ui-monospace,monospace;font-size:12.5px}td.company{min-width:180px}td.next{color:#6b6254;white-space:nowrap}
tr:hover td{background:#faf5ea}.counts{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));gap:10px}
.count{border:1px solid #d8cfbc;border-radius:14px;padding:12px;background:#fbf7ec}.count b{display:block;font-size:28px;line-height:1}.count .label{display:block;margin-top:6px;color:#6b6254;background:none;font-style:normal}.count.zero{opacity:.48;background:transparent;border-style:dashed}.count.zero b{font-size:20px;color:#6b6254}.count.hot{border-color:#9f2318}.note{color:#6b6254;background:none;font-style:normal}
.bar{display:flex;height:16px;border-radius:999px;overflow:hidden;border:1px solid #b9ad93;background:#e9e1cf;margin:12px 0}.bar span{display:block;height:100%;min-width:0}.legend{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px}.legend .pill{background:#fffdf7;font-style:normal}.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:1px}
.settled{background:#2b5a37}.attention{background:#9f2318}.waiting{background:#c9a227}.notasked{background:#d8cfbc}
.pill{display:inline-flex;align-items:center;padding:4px 10px;border-radius:999px;border:1px solid #d8cfbc;font-size:12px;background:none}.pill.zero{opacity:.5}
.warn{color:#9f2318}.ok{color:#2b5a37}input,button{font:inherit;min-height:44px;border-radius:12px;border:1px solid #b9ad93;padding:10px 12px}
button{background:#211d18;color:#fffdf7;cursor:pointer}pre{white-space:pre-wrap;font-family:ui-monospace,monospace;font-size:13px}
section.next{border-left:5px solid #9f2318}.skip{position:absolute;left:-9999px}.skip:focus{left:12px;top:12px;background:#fff;padding:10px;z-index:9}
@media(max-width:640px){body{padding:0 12px 92px}h1{font-size:32px}table,thead,tbody,tr,td,th{display:block}th{display:none}td{border:0;padding:4px 0}tr{border-bottom:1px solid #e3dac7;padding:10px 0}
nav{position:fixed;left:0;right:0;bottom:0;background:#fffdf7;border-top:1px solid #d8cfbc;padding:8px;justify-content:flex-start;overflow-x:auto;flex-wrap:nowrap;z-index:8}nav a{border:0;padding:10px 8px;font-size:13px;white-space:nowrap}}
@media(prefers-color-scheme:dark){body,header{background:#171410;color:#f0e8d8}section,nav a{background:#211d18;border-color:#4a4234;color:#f0e8d8}.tag{color:#b8ad99}td,th{border-color:#4a4234}tr:hover td{background:#29241d}.count{background:#29241d;border-color:#4a4234}.count.zero{background:transparent}details.texas summary span,.count .label,td.next,th{color:#b8ad99}nav a[aria-current=page]{background:#f0e8d8;color:#171410}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
"""


VIEWS = [('home', '/', 'Overview'), ('people', '/?view=people', 'People'),
         ('letters', '/?view=letters', 'Letters'), ('forms', '/?view=forms', 'Forms'),
         ('replies', '/?view=replies', 'Replies'), ('requests', '/?view=requests', 'Requests'),
         ('chase', '/?view=chase', 'Chase'), ('agent', '/?view=agent', 'Agent'),
         ('exposure', '/?view=exposure', 'Exposure'), ('scam', '/?view=scam', 'Scam check'),
         ('evidence', '/?view=evidence', 'Evidence'), ('egress', '/?view=egress', 'Egress'),
         ('memory', '/?view=memory', 'Memory'), ('digest', '/?view=digest', 'Digest'),
         ('settings', '/?view=settings', 'Settings'), ('json', '/api/overview', 'JSON')]


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ''))


def _table(rows: list[dict[str, Any]], keys: list[str]) -> str:
    if not rows:
        return '<p>Nothing here.</p>'
    head = ''.join('<th>' + _esc(k.replace('_', ' ')) + '</th>' for k in keys)
    short = {'Wait for the answer clock.': 'Waiting', 'Approve and send, or hold.': 'Approve or hold'}
    body = ''.join('<tr>' + ''.join(
        '<td class=' + k + '>' + _esc(short.get(str(row.get(k, '')), row.get(k, ''))) + '</td>'
        for k in keys) + '</tr>' for row in rows)
    return '<table><tr>' + head + '</tr>' + body + '</table>'


def render(state: State, view: str = 'home', query: str = '') -> str:
    """One page, server-rendered. Texas place shows as Texas, never Choose,
    because the law table in this fork knows texas -> tx_541."""
    over = brokerbane.overview(state)
    texas = over['texas']
    parts = ['<!doctype html><html><head><meta charset=utf-8>'
             '<meta name=viewport content="width=device-width,initial-scale=1">'
             '<title>BrokerBane</title><style>' + CSS + '</style></head><body><main>',
             '<a class=skip href="#main">Skip to content</a><header><h1>BrokerBane</h1><p class=tag>' + _esc(brokerbane.TAGLINE) + '</p>',
             '<nav aria-label="Views">'
             + ''.join('<a href="' + href + '"'
                       + (' aria-current=page' if key == view else '') + '>' + label + '</a>'
                       for key, href, label in VIEWS)
             + '</nav></header><div id=main>',
             '<section><details class=texas><summary>Texas law <span>'
             + _esc(texas['place'].title() or 'not set') + ' · ' + _esc(texas['law'] or 'none')
             + ' · answer ' + _esc(texas['answer_days']) + 'd · appeal '
             + _esc(texas['appeal_days']) + 'd</span></summary>'
             '<p>Place: <b>' + _esc(texas['place'].title() or 'not set')
             + '</b>. Law: <b>' + _esc(texas['law'] or 'none') + '</b> (Texas Business and '
             'Commerce Code chapter 541). Answer in ' + _esc(texas['answer_days'])
             + ' days, appeal decision in ' + _esc(texas['appeal_days']) + ' days, regulator '
             + _esc(texas['regulator']) + '.</p><ul>'
             + ''.join('<li>' + _esc(rule) + '</li>' for rule in texas['gui_rules'])
             + '</ul></details></section>']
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
    elif view == 'people':
        data = brokerbane.people_view(state)
        parts.append('<section><h2>People</h2>' + _table(data['people'],
                     ['name', 'city', 'region', 'place', 'reply_address', 'lookup_address',
                      'requests', 'waiting', 'confirmed'])
                     + '<p class=note>' + _esc(data['note']) + '</p></section>')
    elif view == 'settings':
        data = brokerbane.settings_view(state)
        rows = [{'setting': k, 'value': v} for k, v in data['profile'].items()]
        rows += [{'setting': 'mailbox ' + k, 'value': v} for k, v in data['mailboxes'].items()]
        rows += [{'setting': k, 'value': v} for k, v in data['counts'].items()]
        parts.append('<section><h2>Settings</h2>' + _table(rows, ['setting', 'value'])
                     + '<ul>' + ''.join('<li>' + _esc(x) + '</li>' for x in data['safety'])
                     + '</ul></section>')
    elif view == 'letters':
        data = brokerbane.letters_view(state)
        parts.append('<section><h2>Letters (' + str(data['count']) + ', '
                     + str(len(data['drafts'])) + ' drafts)</h2>'
                     + _table(data['rows'], ['company', 'ref', 'state', 'sent', 'due', 'subject'])
                     + '<p class=note>' + _esc(data['note']) + '</p></section>')
    elif view == 'replies':
        data = brokerbane.replies_view(state)
        parts.append('<section><h2>Replies (' + str(data['count']) + ' recorded, '
                     + str(data['waiting']) + ' waiting)</h2>'
                     + _table(data['rows'], ['company', 'ref', 'kind', 'day', 'evidence'])
                     + '<p class=note>' + _esc(data['note']) + '</p></section>')
    elif view == 'requests':
        data = brokerbane.requests_view(state, query)
        parts.append('<section><h2>Requests (' + str(data['count']) + ')</h2>'
                     '<form method=get><input type=hidden name=view value=requests>'
                     '<input name=q value="' + _esc(query) + '" placeholder="company, ref, state">'
                     '<button>Search</button></form>'
                     + _table(data['rows'], ['company', 'ref', 'state', 'sent', 'due',
                                             'appeal_due', 'answers', 'next'])
                     + '<p class=note>' + _esc(data['note']) + '</p></section>')
    elif view == 'chase':
        data = brokerbane.chase_view(state)
        parts.append('<section class=next><h2>Chase: overdue (' + str(len(data['overdue']))
                     + ')</h2>' + _table(data['overdue'],
                     ['company', 'ref', 'state', 'sent', 'due', 'days_left']) + '</section>'
                     '<section><h2>Due soon (' + str(len(data['due_soon'])) + ')</h2>'
                     + _table(data['due_soon'], ['company', 'ref', 'due', 'days_left'])
                     + '<p class=note>' + _esc(data['note']) + '</p></section>')
    elif view == 'agent':
        data = brokerbane.agent_view(state)
        parts.append('<section><h2>Agent (' + str(data['open']) + ' open tasks)</h2>'
                     + _table(data['tasks'], ['id', 'title', 'scope', 'state', 'evidence'])
                     + '<ul>' + ''.join('<li>' + _esc(x) + '</li>' for x in data['contract'])
                     + '</ul><p class=note>' + _esc(data['note']) + '</p></section>')
    elif view == 'exposure':
        data = brokerbane.exposure_view(state)
        parts.append('<section><h2>Exposure</h2><p>Confirmed ' + str(data['confirmed'])
                     + ' · no record ' + str(data['no_record']) + ' · waiting '
                     + str(data['waiting']) + ' · not asked ' + str(data['not_asked']) + '</p>'
                     + _table(data['listings']['sites'],
                              ['site', 'request_sent_to', 'last_seen', 'checked'])
                     + '<p class=note>' + _esc(data['note']) + '</p></section>')
    elif view == 'scam':
        result = scam.check(query) if query else None
        parts.append('<section><h2>Scam check</h2>'
                     '<form method=get><input type=hidden name=view value=scam>'
                     '<input name=q value="' + _esc(query) + '" placeholder="paste link or message" size=48>'
                     '<button>Check offline</button></form>'
                     + ('<p><b>' + _esc(result['verdict']) + '</b></p><ul>'
                        + ''.join('<li>' + _esc(x) + '</li>' for x in result['signs'])
                        + '</ul><p class=note>' + _esc(result['visited']) + '</p>' if result
                        else '<p class=note>Fixed signs, read offline. The link is never visited.</p>')
                     + '</section>')
    elif view == 'evidence':
        data = brokerbane.evidence_view(state, query.strip())
        parts.append('<section><h2>Evidence</h2>'
                     '<form method=get><input type=hidden name=view value=evidence>'
                     '<input name=q value="' + _esc(query) + '" placeholder="req-...">'
                     '<button>Print record</button></form><pre>' + _esc(data['record'])
                     + '</pre><p class=note>' + _esc(data['note']) + '</p></section>')
    elif view == 'digest':
        digest = brokerbane.daily_digest(state)
        parts.append('<section><h2>Daily digest</h2><pre>' + _esc(digest['text']) + '</pre></section>')
    else:
        board = brokerbane.pipeline(state)
        counts = ''.join(
            '<div class="count' + (' zero' if not board['counts'][name] else '')
            + (' hot' if name in ('form_needed', 'authorization_needed', 'overdue', 'ag_ready')
               and board['counts'][name] else '') + '"><b>' + str(board['counts'][name])
            + '</b><span class=label>' + _esc(name.replace('_', ' ')) + '</span></div>'
            for name in brokerbane.COLUMNS)
        total = max(1, sum(board['counts'].values()))
        settled = board['counts'].get('confirmed', 0) + board['counts'].get('no_record', 0)
        attn = sum(board['counts'].get(k, 0) for k in
                   ('form_needed', 'authorization_needed', 'overdue', 'ag_ready'))
        wait = board['counts'].get('sent_waiting', 0)
        not_asked = board['counts'].get('not_asked', 0)
        segments = [('settled', settled), ('attention', attn),
                    ('waiting', wait), ('notasked', not_asked)]
        bar = ''.join('<span class=' + cls + ' style="width:'
                      + format(100 * value / total, '.2f') + '%"></span>'
                      for cls, value in segments if value)
        legend = ''.join(
            '<span class="pill' + (' zero' if not value else '') + '"><span class="dot '
            + cls + '"></span>' + label + ' ' + str(value) + '</span>'
            for cls, label, value in [('settled', 'settled', settled),
                                      ('attention', 'attention', attn),
                                      ('waiting', 'waiting', wait),
                                      ('notasked', 'not asked', not_asked)])
        parts.append('<section class=next><h2>Pipeline</h2>'
                     '<div class=bar role=img aria-label="Pipeline status">' + bar + '</div>'
                     '<p class=legend>' + legend + '</p><div class=counts>' + counts
                     + '</div><p class=note>' + _esc(board['note']) + '</p></section>')
        for name in brokerbane.COLUMNS:
            if board['columns'][name] and name != 'not_asked':
                parts.append('<section><h2>' + _esc(name.replace('_', ' ')) + ' ('
                             + str(board['counts'][name]) + ')</h2>'
                             + _table(board['columns'][name][:50],
                                      ['company', 'ref', 'state', 'sent', 'due', 'appeal_due', 'next'])
                             + '</section>')
    parts.append('<p class=tag>Read-only view. Sends, forms and approvals stay in the '
                 'CLI/MCP flow with exact-scope approval. No mailbox password fields here.</p>'
                 '</div></main></body></html>')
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
        '/api/people': lambda: brokerbane.people_view(state),
        '/api/settings': lambda: brokerbane.settings_view(state),
        '/api/letters': lambda: brokerbane.letters_view(state),
        '/api/replies': lambda: brokerbane.replies_view(state),
        '/api/requests': lambda: brokerbane.requests_view(state, query),
        '/api/chase': lambda: brokerbane.chase_view(state),
        '/api/agent': lambda: brokerbane.agent_view(state),
        '/api/exposure': lambda: brokerbane.exposure_view(state),
        '/api/scam': lambda: scam.check(query),
        '/api/evidence': lambda: brokerbane.evidence_view(state, query.strip()),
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
