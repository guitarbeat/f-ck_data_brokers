"""BrokerBane: the agent-run layer over the deletion records.

Texas-first data broker deletion desk, run by your agent, approved by you.
Ideas adapted, read-only, from gary23w's other work (see docs/brokerbane.md):
case memory (neuron-db), explain-why approvals (sentinels), an egress ledger
(Hodometer), a pipeline board (his CRM), listing verification hooks
(metasearch), suppression rechecks (dns-blocklist / Agent Garrett rechecks),
and a tamper-evident agent timeline (Agent Garrett).

Everything here is local and deterministic. Nothing is sent, no site is
visited, no name is handed to a search engine, and no letter body, password,
or identifier beyond what a record already holds is copied into a ledger.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable, Mapping

from . import clock, errors, laws, report, tracker
from .shapes import State

NAME = 'BrokerBane'
TAGLINE = 'Texas-first data broker deletion desk, run by your agent, approved by you.'
RECHECK_DAYS = 30
APPEAL_DAYS = 60  # Texas 541.053(c) written appeal decision window
COLUMNS = ('not_asked', 'draft', 'sent_waiting', 'replied', 'form_needed',
           'authorization_needed', 'confirmed', 'no_record', 'overdue',
           'ag_complaint_ready')
SETTLED = ('done', 'no_record', 'suppressed')
_WORD = re.compile(r'[a-z0-9]+')


def _company(state: State, request: Mapping[str, Any]) -> str:
    return (state.get('brokers', {}).get(request.get('broker')) or {}).get(
        'name', str(request.get('broker') or ''))


def _tokens(text: str) -> set[str]:
    return set(_WORD.findall(str(text).lower()))


# --- Case memory: plain-language facts, recalled by meaning -----------------

def add_fact(state: State, text: str, ref: str = '', kind: str = 'fact') -> dict[str, Any]:
    """Store one plain-language case fact. Facts, failures with exact paths,
    and scores share one store, as in neuron-db. No schema to fill in."""
    text = ' '.join(str(text).split())
    if not text:
        raise errors.Oops('Say the fact in plain words.')
    if ref and ref not in state.get('requests', {}):
        raise errors.Oops('No request with reference ' + ref + '.')
    fact = {'id': hashlib.sha256((text + '|' + ref).encode()).hexdigest()[:12],
            'text': text, 'ref': ref, 'kind': kind or 'fact',
            'day': clock.day(clock.now())}
    memory = state.setdefault('case_memory', [])
    if fact['id'] not in {item.get('id') for item in memory}:
        memory.append(fact)
    return fact


def _derived_facts(state: State) -> list[dict[str, Any]]:
    """Facts the records already prove, so memory works before anyone writes
    a note: who was asked, what they answered, what is still owed."""
    facts = []
    for request in state.get('requests', {}).values():
        company = _company(state, request)
        shown = tracker.STATE_WORDS.get(request.get('state'), request.get('state', ''))
        facts.append({'id': 'req-' + request['ref'], 'ref': request['ref'], 'kind': 'record',
                      'day': clock.day(request['sent_at']) if request.get('sent_at') else '',
                      'text': company + ' ' + request['ref'] + ': ' + str(shown)
                      + ('. Answer due ' + clock.day(request['due_at']) + '.' if request.get('due_at') else '.')})
        for entry in request.get('log', []):
            words = str(entry.get('text', entry)) if isinstance(entry, dict) else str(entry)
            if words:
                facts.append({'id': '', 'ref': request['ref'], 'kind': 'log', 'day': '',
                              'text': company + ' ' + request['ref'] + ': ' + words})
    return facts


def search_memory(state: State, query: str = '', limit: int = 20) -> dict[str, Any]:
    """Recall by meaning, approximated locally: shared words rank first,
    exact company or reference matches rank highest. No model, no network."""
    wanted = _tokens(query)
    rows = []
    for fact in list(state.get('case_memory', [])) + _derived_facts(state):
        score = len(wanted & _tokens(fact['text'] + ' ' + fact.get('ref', '')))
        if query and query.strip().lower() in fact['text'].lower():
            score += 3
        if not wanted or score:
            rows.append(dict(fact, score=score))
    rows.sort(key=lambda row: (-row['score'], row['text'].lower()))
    return {'query': query, 'facts': rows[:max(1, limit)],
            'stored': len(state.get('case_memory', [])),
            'note': 'Plain-language case memory. Add one with: memory --add "Peoplefinders refused email, form submitted" --ref REF'}


# --- Explain-why approvals: approve, pause, or decide later ----------------

def approval_card(scope: Mapping[str, Any], why: str = '',
                  evidence: Iterable[str] = ()) -> dict[str, Any]:
    """A sentinels-style card for any agent action that leaves the machine:
    what, why, evidence, and three honest choices. Approving is one run."""
    count = int(scope.get('count') or 0)
    return {'action': 'send', 'count': count, 'from': scope.get('from', ''),
            'to': list(scope.get('to') or []), 'refs': list(scope.get('refs') or []),
            'fingerprint': scope.get('fingerprint', ''),
            'why': why or 'These brokers are next in the queue and have not been asked yet.',
            'evidence': list(evidence) or ['Exact recipients and text fingerprint are shown; edited text needs fresh approval.'],
            'what_leaves': str(count) + ' letter(s) from ' + str(scope.get('from') or 'your mailbox')
            + '. No identity document, payment, account, or agreement.',
            'choices': [{'mode': 'approve', 'means': 'Send this exact scope, this run only.'},
                        {'mode': 'pause', 'means': 'Send nothing. The queue stays as it is.'},
                        {'mode': 'decide_later', 'means': 'Send nothing now; keep the card for the person.'}],
            'default': 'pause'}


# --- Egress ledger: exactly what left, hash-chained -------------------------

def record_egress(state: State, kind: str, to: str = '', host: str = '',
                  size: int = 0, ref: str = '', why: str = '') -> dict[str, Any]:
    """Append one tamper-evident ledger entry. Kinds: letter, form,
    mailbox_read, registry_refresh, notification, listing_check.
    Bodies and credentials are never recorded, only where it went and why."""
    ledger = state.setdefault('egress_ledger', [])
    entry = {'day': clock.day(clock.now()), 'kind': kind, 'to': to, 'host': host,
             'bytes': int(size or 0), 'ref': ref, 'why': why,
             'prev': ledger[-1]['hash'] if ledger else ''}
    entry['hash'] = hashlib.sha256(
        json.dumps(entry, sort_keys=True).encode()).hexdigest()[:16]
    ledger.append(entry)
    return entry


def verify_ledger(state: State) -> bool:
    prev = ''
    for entry in state.get('egress_ledger', []):
        body = {key: entry.get(key) for key in
                ('day', 'kind', 'to', 'host', 'bytes', 'ref', 'why', 'prev')}
        if entry.get('prev') != prev:
            return False
        if hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16] != entry.get('hash'):
            return False
        prev = entry['hash']
    return True


def egress(state: State) -> dict[str, Any]:
    ledger = list(state.get('egress_ledger', []))
    by_kind: dict[str, int] = {}
    for entry in ledger:
        by_kind[entry['kind']] = by_kind.get(entry['kind'], 0) + 1
    return {'entries': ledger, 'by_kind': dict(sorted(by_kind.items())),
            'total_bytes': sum(int(e.get('bytes') or 0) for e in ledger),
            'chain_ok': verify_ledger(state),
            'note': 'Everything recorded as leaving this machine. No silent sends: '
                    'if it is not here, BrokerBane did not record it going out.'}


def broker_list_diff(old: Mapping[str, Any], new: Mapping[str, Any]) -> dict[str, Any]:
    """Preview a broker-list refresh before it applies, so changed contact
    addresses for brokers already written to are visible first."""
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = [{'key': key, 'name': (new[key] or {}).get('name', key),
                'was': (old[key] or {}).get('email', ''), 'now': (new[key] or {}).get('email', '')}
               for key in sorted(set(old) & set(new))
               if (old[key] or {}).get('email', '') != (new[key] or {}).get('email', '')]
    return {'added': added, 'removed': removed, 'email_changed': changed,
            'counts': {'added': len(added), 'removed': len(removed), 'email_changed': len(changed)}}


# --- Pipeline board: brokers as jobs, clocks on every card ------------------

def _column(state: State, request: Mapping[str, Any], now: int) -> str:
    shown = request.get('state', '')
    if request.get('relisted'):
        return 'replied'
    if shown == 'done':
        return 'confirmed'
    if shown == 'no_record':
        return 'no_record'
    if shown in ('form', 'form_blocked', 'id_wall'):
        return 'form_needed'
    if shown == 'refused':
        return 'ag_complaint_ready'
    if shown == 'draft':
        return 'draft'
    if shown in ('acknowledged', 'answered', 'answer_waiting', 'suppressed'):
        return 'replied'
    if tracker.waiting_for_reply(dict(request)) and request.get('due_at') and request['due_at'] < now:
        return 'overdue'
    return 'sent_waiting'


def pipeline(state: State, not_asked_limit: int = 25) -> dict[str, Any]:
    """Kanban data for a GUI or agent: every request in one column, with the
    Texas 45-day answer clock and 60-day appeal clock where they apply."""
    now = clock.now()
    board: dict[str, list[dict[str, Any]]] = {name: [] for name in COLUMNS}
    asked = set()
    for request in state.get('requests', {}).values():
        asked.add(request['broker'])
        card = {'ref': request['ref'], 'company': _company(state, request),
                'state': tracker.STATE_WORDS.get(request.get('state'), request.get('state', '')),
                'law': request.get('law', ''),
                'sent': clock.day(request['sent_at']) if request.get('sent_at') else '',
                'due': clock.day(request['due_at']) if request.get('due_at') else '',
                'days_left': int((request['due_at'] - now) // clock.DAY) if request.get('due_at') else None,
                'appeal_due': clock.day(request['appeal_at'] + APPEAL_DAYS * clock.DAY)
                if request.get('appeal_at') else '',
                'next': _next_step(request)}
        board[_column(state, request, now)].append(card)
    waiting = [key for key in state.get('brokers', {}) if key not in asked]
    board['not_asked'] = [{'company': (state['brokers'][key] or {}).get('name', key),
                           'email': (state['brokers'][key] or {}).get('email', '')}
                          for key in waiting[:max(0, not_asked_limit)]]
    for cards in board.values():
        cards.sort(key=lambda card: (card.get('days_left') is None,
                                     card.get('days_left') or 0, card['company'].lower()))
    return {'columns': board,
            'counts': {name: (len(waiting) if name == 'not_asked' else len(board[name]))
                       for name in COLUMNS},
            'note': 'A sent letter is not a deletion. Confirmed means the broker said so.'}


def _next_step(request: Mapping[str, Any]) -> str:
    if request.get('relisted'):
        return 'Found again after settling: chase, then complain if ignored.'
    return {'draft': 'Approve and send, or hold.', 'sent': 'Wait for the answer clock.',
            'acknowledged': 'Wait; receipt is not deletion.', 'answered': 'Send the written answer.',
            'answer_waiting': 'Approve and send the answer.', 'form': 'Fill their form, or appeal.',
            'form_blocked': 'Person decides: form, appeal, or complaint.',
            'id_wall': 'Refuse the ID demand; appeal or complain.',
            'refused': 'Attorney General complaint dossier is ready.',
            'bounced': 'Find a working privacy address.', 'done': 'Recheck on schedule.',
            'no_record': 'Recheck on schedule.', 'suppressed': 'Deletion unconfirmed; recheck.'}.get(
                str(request.get('state')), 'Look at the record.')


# --- Listing verification hooks and suppression rechecks --------------------

def verification_plan(state: State) -> dict[str, Any]:
    """People-search checks to run by hand or by an approved agent hook.
    The hook contract: check, return found or gone with evidence, never
    submit anything, never search the person's name from this tool."""
    plan = report.listing_checklist(state)
    for row in plan['sites']:
        row['hook'] = 'manual_or_agent: report found|gone plus evidence; submit nothing'
        row['due'] = row['last_seen'] == 'not checked'
    plan['due'] = sum(1 for row in plan['sites'] if row['due'])
    return plan


def note_verification(state: State, site: str, result: str, evidence: str = '') -> dict[str, Any]:
    done = report.note_listing(state, site, result)
    if evidence:
        state['listing_checks'][done['site']]['evidence'] = evidence
    record_egress(state, 'listing_check', to=done['site'], why='listing verification: ' + result)
    add_fact(state, done['site'] + ' listing ' + result + ' on ' + done['day'] + '.', kind='listing')
    return done


def recheck_queue(state: State, every_days: int = RECHECK_DAYS) -> dict[str, Any]:
    """Settled is not forever: confirmed, no-record, and suppressed brokers
    come due for a recheck, because brokers collect people again."""
    now = clock.now()
    rows = []
    for request in state.get('requests', {}).values():
        if request.get('state') not in SETTLED:
            continue
        last = request.get('rechecked_at') or request.get('settled_at') or request.get('sent_at') or now
        due_at = last + every_days * clock.DAY
        rows.append({'ref': request['ref'], 'company': _company(state, request),
                     'state': tracker.STATE_WORDS.get(request['state'], request['state']),
                     'last_checked': clock.day(last), 'recheck_due': clock.day(due_at),
                     'due': due_at <= now, 'relisted': bool(request.get('relisted'))})
    rows.sort(key=lambda row: row['recheck_due'])
    return {'every_days': every_days, 'rows': rows,
            'due_now': [row for row in rows if row['due']],
            'note': 'Recheck by hand or approved hook. Found again reopens the case as relisted.'}


def mark_recheck(state: State, ref: str, result: str) -> dict[str, Any]:
    if ref not in state.get('requests', {}):
        raise errors.Oops('No request with reference ' + ref + '.')
    if result not in ('found', 'gone'):
        raise errors.Oops('Say found or gone.')
    request = state['requests'][ref]
    request['rechecked_at'] = clock.now()
    request['relisted'] = result == 'found'
    add_fact(state, _company(state, request) + ' recheck ' + result + ' on '
             + clock.day(clock.now()) + '.', ref=ref, kind='recheck')
    return {'ref': ref, 'company': _company(state, request), 'result': result,
            'relisted': request['relisted'],
            'next': 'Chase and prepare a complaint.' if result == 'found' else 'Still settled; next recheck in '
            + str(RECHECK_DAYS) + ' days.'}


# --- Inbox footprint, agent tasks, Texas GUI contract ------------------------

def footprint_proposals(state: State, senders: Iterable[str]) -> dict[str, Any]:
    """From mailbox sender domains the person already has, propose brokers
    or services not yet asked. Local counting only; nothing is contacted."""
    asked = {_company(state, r).lower() for r in state.get('requests', {}).values()}
    counts: dict[str, int] = {}
    for sender in senders:
        domain = str(sender).rsplit('@', 1)[-1].strip().lower().removeprefix('www.')
        if domain:
            counts[domain] = counts.get(domain, 0) + 1
    proposals = [{'domain': domain, 'messages': count}
                 for domain, count in sorted(counts.items(), key=lambda item: -item[1])
                 if not any(domain.split('.')[0] in name.replace(' ', '') for name in asked)]
    return {'proposals': proposals, 'note': 'Counts first. Ask the person before writing to any of these.'}


def add_agent_task(state: State, title: str, scope: str = '') -> dict[str, Any]:
    """The Cosmo/Grok queue contract, in state: task, scope, evidence.
    A task cannot close on a bare claim of done."""
    task = {'id': hashlib.sha256((title + str(clock.now())).encode()).hexdigest()[:12],
            'title': title, 'scope': scope, 'state': 'open', 'evidence': ''}
    state.setdefault('agent_tasks', []).append(task)
    return task


def close_agent_task(state: State, task_id: str, evidence: str) -> dict[str, Any]:
    if not str(evidence).strip():
        raise errors.Oops('Evidence, not just done: say what was checked and what it showed.')
    for task in state.get('agent_tasks', []):
        if task['id'] == task_id:
            task.update(state='done', evidence=evidence)
            return task
    raise errors.Oops('No agent task ' + task_id + '.')


def texas_gui_status(state: State) -> dict[str, Any]:
    """What a GUI must know to run Texas state without breaking it. The AES
    GUI had no texas place or tx_541 law, showed Choose, and would fail or
    overwrite place on save. This fork's law table is the source of truth."""
    profile = state.get('profile') or {}
    place = profile.get('place', '')
    return {'name': NAME, 'tagline': TAGLINE, 'place': place,
            'place_known': place in laws.PLACES,
            'law': laws.PLACES.get(place, ('', ''))[1] if place in laws.PLACES else '',
            'texas_supported': 'texas' in laws.PLACES and 'tx_541' in laws.DEADLINE_DAYS,
            'answer_days': laws.DEADLINE_DAYS.get('tx_541'),
            'appeal_days': APPEAL_DAYS,
            'regulator': laws.REGULATOR.get('tx_541', ('', ''))[0],
            'gui_rules': ['Never save details with an unknown place; show Texas, not Choose.',
                          'New letters quote tx_541, not us_other.',
                          'Imported requests keep their law, subjects, and bodies as sent.',
                          'Preview broker-list refresh diffs before applying them.',
                          'Confirmed means the broker said so; sent is waiting.']}


def overview(state: State) -> dict[str, Any]:
    board = pipeline(state)
    return {'name': NAME, 'tagline': TAGLINE, 'texas': texas_gui_status(state),
            'progress': report.progress(state), 'pipeline_counts': board['counts'],
            'rechecks_due': len(recheck_queue(state)['due_now']),
            'listings_due': verification_plan(state)['due'],
            'egress': {key: egress(state)[key] for key in ('by_kind', 'total_bytes', 'chain_ok')},
            'memory_facts': len(state.get('case_memory', [])),
            'open_agent_tasks': sum(1 for t in state.get('agent_tasks', []) if t.get('state') == 'open')}
