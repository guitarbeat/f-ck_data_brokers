"""The approval gate between an agent and anything that leaves this computer.

Adapted from the AES256Afro fork's agent rule: every change an agent proposes waits for the
person's approval. Here that is code, not just a promise:

- Sends are dry-run by default for an agent. A real send needs the person's approval of the
  exact scope: how many, to whom, from which mailbox. Approval is one run only and is never
  stored as standing permission by this tool.
- Imported and assistant-added brokers stay `unseen` (held) until the person approves them.
  Their letters are written but never sent automatically.
- Reading mailboxes changes only this tool's own records, so it needs no approval, and its
  summary carries counts only.
- Nothing here signs, pays, creates an account, or agrees to anything. A form that demands
  the person's own signature under penalty of perjury stops and goes back to the person.

An agent working beside the person follows docs/agent-approval.md. This module is the part
the tool can enforce itself.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping, Sequence
from typing import Any

from . import errors, prompts

# Set by the person, for one scheduled run, after approving the scope in their own words.
# An agent must never set this for itself to get past the gate.
APPROVED_ENV = 'FDB_AGENT_SEND_APPROVED'


def send_scope(queue: Sequence[Mapping[str, Any]], limit: int, from_address: str) -> dict[str, Any]:
    """Exactly what a send would do, for the person to approve: counts and recipients, no letter text."""
    chosen = list(queue)[:max(0, limit)]
    # SmadjaPaul fork's exact-text agreement: approval can name the fingerprint
    # of recipients, subjects and bodies, so edited text needs fresh approval.
    exact = '\n'.join(str(item.get('to') or '') + '\n' + str(item.get('subject') or '')
                      + '\n' + str(item.get('body') or '') for item in chosen)
    return {'count': len(chosen), 'limit': limit, 'from': from_address,
            'fingerprint': hashlib.sha256(exact.encode()).hexdigest()[:16],
            'to': sorted({str(item.get('to') or item.get('broker') or '') for item in chosen if item.get('to') or item.get('broker')}),
            'refs': [str(item.get('ref')) for item in chosen if item.get('ref')]}


def approved(scope: Mapping[str, Any], env: Mapping[str, str] | None = None, ask: bool = True) -> bool:
    """Whether this exact send may go. The environment approval counts only when it names the
    same count the person approved, so a stale approval cannot cover a bigger batch."""
    env = os.environ if env is None else env
    given = str(env.get(APPROVED_ENV) or '').strip()
    if given and given in (str(scope.get('count')), str(scope.get('fingerprint') or '')):
        return True
    if ask and prompts.can_ask():
        print('Send ' + str(scope.get('count')) + ' email(s) from ' + str(scope.get('from')) + ' to: '
              + ', '.join(scope.get('to') or [])[:500])
        return prompts.ask('Approve this exact send? (y/N)').strip().lower() in ('y', 'yes')
    return False


def require_approval(scope: Mapping[str, Any], dry_run: bool = True,
                     env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The gate itself. Dry-run is the default: report the scope and send nothing. A real send
    without approval for this exact scope is refused, in words an agent can relay."""
    if dry_run:
        return {'dry_run': True, 'sent': 0, 'scope': dict(scope),
                'said': 'Dry run: nothing was sent. Show the person this scope and get approval for the exact send.'}
    if not approved(scope, env):
        raise errors.Oops('Not sent: this send has no approval for its exact scope ('
                          + str(scope.get('count')) + ' email(s) from ' + str(scope.get('from'))
                          + '). Ask the person to approve it, then run again with '
                          + APPROVED_ENV + '=' + str(scope.get('count')) + ' for that one run.')
    return {'dry_run': False, 'sent': None, 'scope': dict(scope), 'said': 'Approved for this run only.'}
