"""F*ck The Data Brokers: the agent-run layer over the deletion records.

Texas-first data broker deletion desk, run by your agent, approved by you.
Ideas adapted, read-only, from gary23w's other work (see docs/agent-layer.md):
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

NAME = 'F*ck The Data Brokers'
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
                    'if it is not here, f-ck_data_brokers did not record it going out.'}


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


# --- Reply recording, form queue, AG packet, digest -------------------------

REPLY_OUTCOMES = {
    'confirmed': 'done', 'deleted': 'done', 'done': 'done',
    'no_record': 'no_record', 'no-record': 'no_record', 'hold_nothing': 'no_record',
    'suppressed': 'suppressed', 'opted_out': 'suppressed',
    'form': 'form', 'form_needed': 'form', 'authorization': 'form_blocked',
    'authorization_needed': 'form_blocked', 'refused': 'refused',
    'acknowledged': 'acknowledged', 'id_wall': 'id_wall', 'bounced': 'bounced',
}


def record_reply(state: State, ref: str, outcome: str, evidence: str,
                 their_ref: str = '', day: str = '') -> dict[str, Any]:
    """Record a broker reply read somewhere else (for example a confirmation
    that arrived by email and never entered state, like a confirmed deletion
    with no answers recorded). Evidence is required: the broker's own words,
    shortened. Confirmed means the broker said so, never inferred."""
    request = state.get('requests', {}).get(ref)
    if not request:
        raise errors.Oops('No request with reference ' + ref + '.')
    key = REPLY_OUTCOMES.get(str(outcome).strip().lower().replace(' ', '_'))
    if not key:
        raise errors.Oops('Outcome is one of: ' + ', '.join(sorted(set(REPLY_OUTCOMES))) + '.')
    evidence = ' '.join(str(evidence).split())
    if len(evidence) < 8:
        raise errors.Oops('Evidence required: quote the broker words that prove this outcome.')
    when = day or clock.day(clock.now())
    request['state'] = key
    if key in SETTLED:
        request['settled_at'] = clock.now()
        request.pop('relisted', None)
    if their_ref:
        request['their_ref'] = their_ref
    request.setdefault('answers', []).append(
        {'kind': key, 'day': when, 'evidence': evidence[:500], 'source': 'recorded_by_hand'})
    request.setdefault('log', []).append(
        when + ' Reply recorded by hand: ' + tracker.STATE_WORDS.get(key, key) + '. ' + evidence[:240])
    add_fact(state, _company(state, request) + ' ' + ref + ': '
             + tracker.STATE_WORDS.get(key, key) + ' on ' + when + '. ' + evidence[:200],
             ref=ref, kind='reply')
    return {'ref': ref, 'company': _company(state, request), 'state': key,
            'shown': tracker.STATE_WORDS.get(key, key), 'day': when,
            'next': _next_step(request)}


def form_queue(state: State, limit: int = 50) -> dict[str, Any]:
    """Brokers that need a web form: form-state requests first, then
    not-asked brokers with a page but no email. Allowed fields and hard
    stops travel with every row, so an agent never improvises identifiers."""
    rows = []
    asked = set()
    for request in state.get('requests', {}).values():
        asked.add(request['broker'])
        if request.get('state') in ('form', 'form_blocked', 'id_wall'):
            broker = state.get('brokers', {}).get(request['broker']) or {}
            rows.append({'company': _company(state, request), 'ref': request['ref'],
                         'state': tracker.STATE_WORDS.get(request['state'], request['state']),
                         'page': broker.get('page') or broker.get('website', ''),
                         'next': _next_step(request)})
    for key, broker in state.get('brokers', {}).items():
        if key not in asked and not (broker or {}).get('email') and (broker or {}).get('page'):
            rows.append({'company': (broker or {}).get('name', key), 'ref': '',
                         'state': 'not asked, form only', 'page': broker.get('page', ''),
                         'next': 'Submit their privacy form as the assistant, or appeal by email.'})
    rows.sort(key=lambda row: (bool(row['ref']) is False, row['company'].lower()))
    return {'count': len(rows), 'rows': rows[:max(0, limit)],
            'allowed_fields': ['full legal name', 'lookup email', 'agent email',
                               'phone, street, ZIP only when the form requires them and the person approved'],
            'hard_stops': ['birth date', 'identity document', 'payment', 'account creation',
                           'agreement', 'signing the person name under penalty of perjury'],
            'note': 'A submitted form is not a deletion. Record the confirmation, then wait for the broker to confirm.'}


def ag_packet(state: State, ref: str) -> dict[str, Any]:
    """Texas Attorney General complaint packet for one request: dossier,
    readiness checks, and filing steps. Sends and files nothing."""
    request = state.get('requests', {}).get(ref)
    if not request:
        raise errors.Oops('No request with reference ' + ref + '.')
    now = clock.now()
    appeal_due = request.get('appeal_at', 0) + APPEAL_DAYS * clock.DAY if request.get('appeal_at') else 0
    checks = [
        {'check': 'request sent under tx_541', 'ok': request.get('law') == 'tx_541' and bool(request.get('sent_at'))},
        {'check': '45-day answer clock passed or refusal on record',
         'ok': bool(request.get('due_at') and request['due_at'] < now) or request.get('state') == 'refused'},
        {'check': 'appeal sent (541.053)', 'ok': bool(request.get('appeal_at'))},
        {'check': '60-day appeal decision window passed',
         'ok': bool(appeal_due and appeal_due < now)},
        {'check': 'broker gave AG complaint mechanism (541.053(d)) or failed to',
         'ok': True},
    ]
    ready = all(item['ok'] for item in checks[:4])
    return {'ref': ref, 'company': _company(state, request), 'ready': ready,
            'checks': checks, 'dossier': report.complaint_dossier(state, ref),
            'file_at': 'https://www.texasattorneygeneral.gov/consumer-protection/file-consumer-complaint',
            'steps': ['Choose the privacy complaint form.',
                      'Attach the request letter, every reply, the appeal, and any form confirmation.',
                      'State dates plainly: sent, answer due, appeal sent, decision due.',
                      'Ask for enforcement under chapter 541; there is no private right of action.'],
            'note': 'Packet only. Nothing is filed until the person files it.'}


def daily_digest(state: State, per_day: int = 10) -> dict[str, Any]:
    """One plain digest for the morning: counts, clocks, queues, next batch.
    Counts and company names only from local records; sends nothing."""
    over = overview(state)
    board = pipeline(state)
    due = report.deadlines(state)
    forms = form_queue(state)
    lines = ['F*ck The Data Brokers daily digest, ' + clock.day(clock.now()),
             'Pipeline: ' + ', '.join(name.replace('_', ' ') + ' ' + str(count)
                                      for name, count in board['counts'].items() if count) + '.',
             'Overdue: ' + str(len(due['overdue'])) + '. Due soon: ' + str(len(due['due_soon']))
             + '. Form queue: ' + str(forms['count']) + '. Rechecks due: '
             + str(over['rechecks_due']) + '. Listing checks due: ' + str(over['listings_due']) + '.',
             'Egress chain ' + ('ok' if over['egress']['chain_ok'] else 'BROKEN') + ': '
             + str(over['egress']['by_kind'] or 'nothing recorded yet') + '.']
    for card in board['columns']['overdue'][:5]:
        lines.append('OVERDUE ' + card['company'] + ' ' + card['ref'] + ', due ' + card['due'] + '.')
    for card in board['columns']['ag_complaint_ready'][:5]:
        lines.append('AG packet ready: ' + card['company'] + ' ' + card['ref'] + '.')
    nxt = board['columns']['not_asked'][:per_day]
    if nxt:
        lines.append('Next batch candidates: ' + ', '.join(c['company'] for c in nxt) + '.')
    lines.append('A sent letter is not a deletion. Confirmed means the broker said so.')
    return {'day': clock.day(clock.now()), 'text': '\n'.join(lines),
            'pipeline_counts': board['counts'], 'overdue': len(due['overdue']),
            'form_queue': forms['count'], 'rechecks_due': over['rechecks_due'],
            'next_batch': [card['company'] for card in nxt]}


# --- Backup, restore, sync, SSH, mailbox wizard ------------------------------

def backup_bundle(state: State) -> dict[str, Any]:
    """Portable backup of the whole state with a content hash, for moving
    between the VM and a Mac mini. Contains records: treat like the state."""
    body = json.dumps(state, sort_keys=True)
    return {'format': 'f-ck_data_brokers-backup', 'version': 1, 'day': clock.day(clock.now()),
            'sha256': hashlib.sha256(body.encode()).hexdigest(),
            'counts': {'requests': len(state.get('requests', {})),
                       'brokers': len(state.get('brokers', {})),
                       'case_memory': len(state.get('case_memory', [])),
                       'egress_entries': len(state.get('egress_ledger', []))},
            'state': state}


def restore_preview(bundle: Mapping[str, Any], current: State | None = None) -> dict[str, Any]:
    """Verify a backup and preview what restoring it would change. Applies
    nothing; the person approves the swap after seeing counts and hashes."""
    if bundle.get('format') not in ('f-ck_data_brokers-backup', 'brokerbane-backup') or not isinstance(bundle.get('state'), dict):
        raise errors.Oops('Not an f-ck_data_brokers backup bundle.')
    state = bundle['state']
    digest = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
    if bundle.get('sha256') and bundle['sha256'] != digest:
        raise errors.Oops('Backup hash does not match its contents. Do not restore it.')
    preview = {'ok': True, 'sha256': digest, 'day': bundle.get('day', ''),
               'counts': {'requests': len(state.get('requests', {})),
                          'brokers': len(state.get('brokers', {}))},
               'place': (state.get('profile') or {}).get('place', ''),
               'texas': texas_gui_status(state)}
    if current is not None:
        preview['current_counts'] = {'requests': len(current.get('requests', {})),
                                     'brokers': len(current.get('brokers', {}))}
        preview['request_delta'] = preview['counts']['requests'] - preview['current_counts']['requests']
    preview['next'] = 'Back up current state first, then swap state.json, then run overview and pipeline to verify counts.'
    return preview


def sync_plan(host: str = 'mac-mini', remote_home: str = '~/Projects/cosmo-grok-queue') -> dict[str, Any]:
    """Mac mini sync recipe: one writer at a time, hash before and after.
    Commands are printed for the person/agent to run; nothing runs here."""
    return {'host': host, 'rule': 'One writer at a time. The GUI is a view; state.json is the record.',
            'push': ['python fuck_data_brokers.py backup > f-ck_data_brokers-backup.json',
                     'scp f-ck_data_brokers-backup.json ' + host + ':' + remote_home + '/',
                     'ssh ' + host + ' "cd ' + remote_home + ' && python3 -m fuck_data_brokers restore f-ck_data_brokers-backup.json"'],
            'pull': ['ssh ' + host + ' "cd ' + remote_home + ' && python3 -m fuck_data_brokers backup" > f-ck_data_brokers-backup.json',
                     'python fuck_data_brokers.py restore f-ck_data_brokers-backup.json'],
            'verify': ['Compare sha256 in the bundle before and after.',
                       'Run overview on both sides; pipeline counts must match.',
                       'Never edit state.json by hand on either side.']}


def ssh_helper(host: str = 'mac-mini', user: str = '', key_comment: str = 'hatch') -> dict[str, Any]:
    """SSH setup and permission-denied diagnosis, as printed steps. The usual
    cause after a key is added: ~/.ssh or authorized_keys permissions, a
    quarantined key file, or Remote Login limited to other users."""
    target = (user + '@' if user else '') + host
    return {'target': target,
            'setup': ['On the Mac: System Settings, General, Sharing, Remote Login on, allow only your user.',
                      'mkdir -p ~/.ssh && chmod 700 ~/.ssh',
                      'cat cosmo.pub >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys',
                      'xattr -d com.apple.quarantine ~/.ssh/authorized_keys 2>/dev/null; true',
                      'ssh ' + target + ' hostname'],
            'diagnose_permission_denied': [
                'ls -ld ~ ~/.ssh ~/.ssh/authorized_keys   # home not group-writable, .ssh 700, file 600',
                'ssh-keygen -lf ~/.ssh/authorized_keys   # fingerprint must match the client key',
                'grep ' + key_comment + ' ~/.ssh/authorized_keys   # the exact public key line is present',
                'sudo log show --predicate \'process == "sshd"\' --last 10m   # server-side reason',
                'Client verbose: ssh -v ' + target + ' hostname   # which key was offered'],
            'tailscale': ['tailscale serve --bg --https=8080 http://127.0.0.1:8080   # GUI, tailnet only',
                          'tailscale serve --https=8080 off   # remove it',
                          'Never tailscale funnel for records.'],
            'revoke': 'Remove the line ending in ' + key_comment + ' from ~/.ssh/authorized_keys.'}


def mailbox_wizard(main_address: str = '', lookup_address: str = '') -> dict[str, Any]:
    """Dedicated mailbox setup as steps, matching docs/dedicated-mailbox.md.
    The person creates the account and verifies it; passwords never enter
    this tool's files, only the environment or a terminal prompt."""
    return {'main': main_address or 'the dedicated sending mailbox',
            'lookup': lookup_address or 'the address brokers already hold',
            'steps': [
                '1. Person creates the dedicated mailbox and finishes phone/identity verification.',
                '2. Turn on 2-Step Verification, make an app password. Account password never goes here.',
                '3. setup: email = dedicated, other email = lookup, reply-only = y, place = texas.',
                '4. setup --mail smtp (or bridge for Proton Mail Bridge on the same computer).',
                '5. mailboxes add <lookup> --provider gmail   # read-only, catches confirmation links',
                '6. mailboxes test   # signs in and checks folders, sends nothing',
                '7. FDB_SMTP_PASS=... daily   # main + read-only, deduped, counts-only summary',
                '8. agent-send --limit 10   # dry-run card first; approve exact scope to send'],
            'rules': ['App passwords from environment or prompt, never saved, never in chat.',
                      'Dedicated mailbox sends at provider pace; that is the 10-a-day bypass.',
                      'Confirmation links land in the lookup mailbox; daily read catches them.',
                      'Outlook/Hotmail/Live cannot be read over IMAP here.'],
            'docs': 'docs/dedicated-mailbox.md'}


# --- AES GUI views, combined: read-only desks over the same records ---------
# People, settings, overview, letters, forms, replies, requests, chase,
# agent, exposure, scam and evidence, adapted from the AES web GUI's view
# list. The GUI keeps them read-only: no second state copy, no password
# fields, no sends from the page, Texas law from this fork's table.

def _card(state: State, request: Mapping[str, Any]) -> dict[str, Any]:
    broker = state.get('brokers', {}).get(request.get('broker')) or {}
    return {'ref': request.get('ref', ''), 'company': _company(state, request),
            'state': tracker.STATE_WORDS.get(request.get('state'), request.get('state', '')),
            'law': request.get('law', ''), 'to': broker.get('email', ''),
            'page': broker.get('page') or broker.get('rights_url') or broker.get('website', ''),
            'subject': request.get('subject', ''),
            'sent': clock.day(request['sent_at']) if request.get('sent_at') else '',
            'due': clock.day(request['due_at']) if request.get('due_at') else '',
            'days_left': int((request['due_at'] - clock.now()) // clock.DAY)
            if request.get('due_at') else None,
            'appeal_due': clock.day(request['appeal_at'] + APPEAL_DAYS * clock.DAY)
            if request.get('appeal_at') else '',
            'their_ref': request.get('their_ref', ''),
            'answers': len(request.get('answers') or []),
            'next': _next_step(request)}


def people_view(state: State) -> dict[str, Any]:
    profile = state.get('profile') or {}
    board = pipeline(state)
    return {'people': [{'name': profile.get('name', ''), 'place': profile.get('place', ''),
                        'city': profile.get('city', ''), 'region': profile.get('region', ''),
                        'country': profile.get('country', ''),
                        'reply_address': profile.get('email', ''),
                        'lookup_address': profile.get('email2', ''),
                        'reply_only': bool(profile.get('reply_only')),
                        'requests': len(state.get('requests', {})),
                        'waiting': board['counts'].get('sent_waiting', 0),
                        'confirmed': board['counts'].get('confirmed', 0)}],
            'note': 'One person per state file. Household copies are separate state folders, '
                    'never merged records. Add a person by starting a second state folder.'}


def settings_view(state: State) -> dict[str, Any]:
    profile = state.get('profile') or {}
    texas = texas_gui_status(state)
    return {'profile': {key: profile.get(key, '') for key in
                        ('name', 'email', 'email2', 'city', 'region', 'country',
                         'place', 'reply_only')},
            'texas': texas,
            'mailboxes': {'main': profile.get('email', ''),
                          'lookup_read_only': profile.get('email2', ''),
                          'daily_read': 'CLI/MCP daily command; counts only',
                          'passwords': 'environment or prompt only, never in this page or state'},
            'safety': ['Read-only GUI. POST is refused.',
                       'Loopback by default; phone access is Tailscale Serve, tailnet only, no Funnel.',
                       'Optional FDB_GUI_TOKEN (legacy FDB_BANE_TOKEN also works) gates every page.',
                       'Never save details with an unknown place; Texas shows as Texas.',
                       'Sends need exact-scope approval in the CLI/MCP flow.'],
            'counts': {'brokers_known': len(state.get('brokers', {})),
                       'requests': len(state.get('requests', {})),
                       'case_memory': len(state.get('case_memory', [])),
                       'egress_entries': len(state.get('egress_ledger', []))}}


def letters_view(state: State, limit: int = 100) -> dict[str, Any]:
    rows = [_card(state, r) for r in state.get('requests', {}).values()]
    rows.sort(key=lambda row: (row['sent'], row['company'].lower()), reverse=True)
    drafts = [row for row in rows if 'not sent' in row['state']]
    return {'count': len(rows), 'drafts': drafts, 'rows': rows[:limit],
            'note': 'Letters as written and sent. Subjects and bodies are historical records; '
                    'editing one needs fresh approval. Nothing sends from this page.'}


def replies_view(state: State, limit: int = 100) -> dict[str, Any]:
    rows = []
    for request in state.get('requests', {}).values():
        for answer in request.get('answers') or []:
            if isinstance(answer, dict):
                rows.append({'company': _company(state, request), 'ref': request['ref'],
                             'kind': answer.get('kind', ''), 'day': answer.get('day', ''),
                             'evidence': str(answer.get('evidence', ''))[:300]})
            else:
                rows.append({'company': _company(state, request), 'ref': request['ref'],
                             'kind': str(answer), 'day': '', 'evidence': ''})
    rows.sort(key=lambda row: row['day'], reverse=True)
    waiting = [_card(state, r) for r in state.get('requests', {}).values()
               if tracker.waiting_for_reply(dict(r))]
    return {'count': len(rows), 'rows': rows[:limit], 'waiting': len(waiting),
            'queued_mail': len(state.get('mail') or []),
            'note': 'Receipt is not deletion. Confirmed means the broker said so, with evidence quoted.'}


def requests_view(state: State, query: str = '', limit: int = 200) -> dict[str, Any]:
    rows = [_card(state, r) for r in state.get('requests', {}).values()]
    if query:
        wanted = query.lower()
        rows = [row for row in rows if wanted in
                (row['company'] + ' ' + row['ref'] + ' ' + row['state']).lower()]
    rows.sort(key=lambda row: (row['days_left'] is None, row['days_left'] or 0,
                               row['company'].lower()))
    return {'count': len(rows), 'query': query, 'rows': rows[:limit],
            'note': 'Every request, soonest clock first. A sent letter is not a deletion.'}


def chase_view(state: State) -> dict[str, Any]:
    """Read-only chase desk. tracker.chase() writes reminders, so it is
    never called from a page view; this only shows who is owed what."""
    due = report.deadlines(state)
    board = pipeline(state)
    return {'overdue': due['overdue'], 'due_soon': due['due_soon'],
            'waiting': due['waiting'], 'next_due': due['next_due'],
            'ag_ready': board['columns']['ag_complaint_ready'],
            'rechecks_due': recheck_queue(state)['due_now'],
            'note': 'Reminders and appeals go through the approval flow. '
                    'Texas: answer 45 days, appeal decision 60 days, then Attorney General packet.'}


def agent_view(state: State) -> dict[str, Any]:
    tasks = list(state.get('agent_tasks', []))
    return {'tasks': tasks,
            'open': sum(1 for t in tasks if t.get('state') == 'open'),
            'approval': approval_card({'count': 0, 'from': (state.get('profile') or {}).get('email', '')}),
            'egress': {key: egress(state)[key] for key in ('by_kind', 'total_bytes', 'chain_ok')},
            'memory_facts': len(state.get('case_memory', [])),
            'contract': ['Task, scope, do-not-do, report format, success check.',
                         'Evidence, not just done. A task cannot close on a bare claim.',
                         'Approve, pause, or decide later. Default is pause.',
                         'Exact recipients and text fingerprint; edited text needs fresh approval.'],
            'note': 'Cosmo plans and verifies, Grok Bot does Mac work, GUI shows the record.'}


def exposure_view(state: State) -> dict[str, Any]:
    plan = verification_plan(state)
    rechecks = recheck_queue(state)
    board = pipeline(state)
    return {'listings': plan, 'rechecks': rechecks,
            'confirmed': board['counts'].get('confirmed', 0),
            'no_record': board['counts'].get('no_record', 0),
            'waiting': board['counts'].get('sent_waiting', 0),
            'not_asked': board['counts'].get('not_asked', 0),
            'note': 'Listing checks are by hand or approved hook. This tool never visits '
                    'people-search sites or searches the person name.'}


def evidence_view(state: State, ref: str = '') -> dict[str, Any]:
    if ref and ref not in state.get('requests', {}):
        return {'ref': ref, 'found': False, 'record': '',
                'note': 'No request with that reference.'}
    return {'ref': ref, 'found': True,
            'record': report.record_text(state, ref) if ref else
            'Pick a reference to print its record, or use the CLI record command for all.',
            'refs': sorted(state.get('requests', {})),
            'note': 'Printable evidence: request, clocks, log, answers. Files nothing.'}
