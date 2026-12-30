"""Reports an agent or person can act on, adapted from fork ideas.

AES fork: deadlines and progress, printable request records, listing checks.
SmadjaPaul fork: a complaint dossier assembled from the record, and the rule
that a partial erasure does not close a request (already in tracker states:
suppressed is not done). Everything here reads local records only. Nothing
is sent, no site is visited, and no name is handed to a search engine.
"""

from __future__ import annotations

import html
from typing import Any

from . import clock, errors, tracker
from .shapes import State

# People-search sites from the AES fork's exposure check, trimmed to the
# well-known ones. A checklist to look at by hand, never fetched by us.
PEOPLE_SEARCH = (
    'whitepages.com', 'spokeo.com', 'beenverified.com', 'truepeoplesearch.com',
    'fastpeoplesearch.com', 'radaris.com', 'mylife.com', 'peoplefinders.com',
    'intelius.com', 'instantcheckmate.com', 'truthfinder.com', 'usphonebook.com',
    'thatsthem.com', 'nuwber.com', 'familytreenow.com', 'peekyou.com',
    'checkpeople.com', 'peoplelooker.com', 'zabasearch.com', 'ussearch.com',
)
SETTLED = ('done', 'no_record')


def _company(state: State, request: dict[str, Any]) -> str:
    return (state['brokers'].get(request['broker']) or {}).get('name', request['broker'])


def deadlines(state: State, within_days: int = 14) -> dict[str, Any]:
    """Who owes an answer, soonest first, with overdue called out."""
    now = clock.now()
    rows = []
    for request in state['requests'].values():
        if not tracker.waiting_for_reply(request) or not request.get('due_at'):
            continue
        days = int((request['due_at'] - now) // clock.DAY)
        rows.append({'ref': request['ref'], 'company': _company(state, request),
                     'sent': clock.day(request['sent_at']) if request.get('sent_at') else '',
                     'due': clock.day(request['due_at']), 'days_left': days,
                     'overdue': days < 0, 'state': tracker.request_states(state)[request['ref']]})
    rows.sort(key=lambda row: row['days_left'])
    return {'overdue': [r for r in rows if r['overdue']],
            'due_soon': [r for r in rows if 0 <= r['days_left'] <= within_days],
            'waiting': len(rows), 'next_due': rows[0] if rows else None}


def progress(state: State, per_day: int = 10) -> dict[str, Any]:
    """One honest summary: settled only when the broker said so."""
    states = tracker.request_states(state)
    counts: dict[str, int] = {}
    for words in states.values():
        counts[words] = counts.get(words, 0) + 1
    requested = {r['broker'] for r in state['requests'].values()}
    known = len(state.get('brokers', {}))
    remaining = max(0, known - len(requested))
    due = deadlines(state)
    return {'brokers_known': known, 'requests': len(state['requests']),
            'confirmed_deleted': sum(1 for r in state['requests'].values() if r['state'] == 'done'),
            'no_record': sum(1 for r in state['requests'].values() if r['state'] == 'no_record'),
            'opted_out_unconfirmed': sum(1 for r in state['requests'].values() if r['state'] == 'suppressed'),
            'by_state': dict(sorted(counts.items())), 'not_yet_requested': remaining,
            'sending_days_left': -(-remaining // max(1, per_day)) if remaining else 0,
            'overdue': len(due['overdue']), 'due_soon': len(due['due_soon']),
            'next_due': due['next_due'],
            'note': 'A sent letter is not a deletion. Confirmed means the broker said so.'}


def record_text(state: State, ref: str = '', hide: bool = False) -> str:
    """A printable record of one request, or all of them, for a file or complaint."""
    chosen = [state['requests'][ref]] if ref else sorted(
        state['requests'].values(), key=lambda r: (_company(state, r).lower(), r['ref']))
    if ref and ref not in state['requests']:
        raise errors.Oops('No request with reference ' + ref + '. "list" shows them all.')
    shown = tracker.request_states(state)
    lines = ['Data broker deletion requests', 'Printed ' + clock.day(clock.now()),
             'A sent letter is not a deletion. Only a broker confirmation counts.', '']
    for request in chosen:
        lines += [('Company ' + request['ref']) if hide else _company(state, request),
                  '  Reference: ' + request['ref'] + ('' if hide or not request.get('their_ref')
                                                     else '  Their number: ' + str(request['their_ref'])),
                  '  Where it stands: ' + shown[request['ref']],
                  '  Sent: ' + (clock.day(request['sent_at']) if request.get('sent_at') else 'not sent')
                  + ('  Answer due: ' + clock.day(request['due_at']) if request.get('due_at') else '')]
        for entry in request.get('log', []):
            lines.append('  - ' + str(entry.get('text', entry)) if isinstance(entry, dict) else '  - ' + str(entry))
        lines.append('')
    return '\n'.join(lines)


def record_html(state: State, ref: str = '', hide: bool = False) -> str:
    """The same record as a printable page, docket style, no scripts, no outside files."""
    body = html.escape(record_text(state, ref, hide))
    return ('<!doctype html><meta charset="utf-8"><title>Deletion request record</title>'
            '<style>body{font:15px/1.55 Georgia,serif;background:#f2eee4;color:#1b1814;margin:2rem}'
            'main{background:#fbf9f3;border:1px solid #d5cdbb;border-top:4px double #1b1814;padding:1.5rem;max-width:52rem;margin:auto}'
            'pre{white-space:pre-wrap;font:13px/1.6 ui-monospace,monospace}@media print{body{background:#fff;margin:0}}</style>'
            '<main><pre>' + body + '</pre></main>')


def complaint_dossier(state: State, ref: str) -> str:
    """Everything a regulator complaint needs, assembled from the record. Sends nothing."""
    if ref not in state['requests']:
        raise errors.Oops('No request with reference ' + ref + '. "list" shows them all.')
    request = state['requests'][ref]
    from . import laws
    regulator, how = laws.REGULATOR.get(request.get('law', ''), ('', ''))
    due = deadlines(state)
    mine = next((r for r in due['overdue'] + due['due_soon'] if r['ref'] == ref), None)
    lines = ['Complaint dossier: ' + _company(state, request), '',
             record_text(state, ref),
             'Why this is ready to complain about:']
    if mine and mine['overdue']:
        lines.append('  The answer was due ' + mine['due'] + ', ' + str(-mine['days_left']) + ' day(s) ago.')
    elif request['state'] == 'refused':
        lines.append('  The broker refused twice.')
    elif request['state'] == 'id_wall':
        lines.append('  Their only form demands identity documents.')
    else:
        lines.append('  Not yet overdue or refused. A complaint may be early; the record above is still yours to keep.')
    if regulator:
        lines += ['', 'Complain to: ' + regulator, how,
                  'Include: your original request, anything the broker wrote back, and any reminder or appeal.']
    return '\n'.join(lines)


def listing_checklist(state: State) -> dict[str, Any]:
    """People-search sites to check by hand, matched to requests already sent.

    We never fetch these sites or search your name: that would hand it to
    them again. Note what you saw with `listing --note SITE found|gone`.
    """
    notes = state.get('listing_checks', {})
    rows = []
    for site in PEOPLE_SEARCH:
        match = next((_company(state, r) for r in state['requests'].values()
                      if site.split('.')[0] in _company(state, r).lower().replace(' ', '')), '')
        note = notes.get(site, {})
        rows.append({'site': site, 'request_sent_to': match,
                     'last_seen': note.get('result', 'not checked'), 'checked': note.get('day', '')})
    return {'sites': rows, 'note': 'Check by hand in your browser. This tool does not visit these sites or search your name.'}


def note_listing(state: State, site: str, result: str) -> dict[str, Any]:
    site = site.strip().lower().removeprefix('www.')
    if result not in ('found', 'gone'):
        raise errors.Oops('Say found or gone.')
    if site not in PEOPLE_SEARCH:
        raise errors.Oops(site + ' is not on the checklist. "listing" shows the sites.')
    state.setdefault('listing_checks', {})[site] = {'result': result, 'day': clock.day(clock.now())}
    return {'site': site, 'result': result, 'day': state['listing_checks'][site]['day']}
