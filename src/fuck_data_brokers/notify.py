"""Notifications after a scheduled run, to ntfy, Gotify or a webhook the person set.

Adapted from the AES256Afro fork's web notifications. They carry counts only: no company,
address, name or letter, since a notification service may be run by someone else. The address
and token come from the environment for the run and are never saved by this tool:
FDB_NOTIFY_URL, FDB_NOTIFY_KIND (ntfy, gotify or webhook), FDB_NOTIFY_TOKEN.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any

TIMEOUT = 10
TITLE = 'Data broker requests'


def configured(env: Mapping[str, str] | None = None) -> bool:
    return bool((env or os.environ).get('FDB_NOTIFY_URL'))


def send(message: str, title: str = TITLE, env: Mapping[str, str] | None = None,
         opener: Any = None) -> str:
    """Send one counts-only notification. Returns '' when it went, or what went wrong.
    A failed notification never stops a run, and the message is the caller's counts summary:
    build it with digest() or mailboxes.summary(), never from reply text."""
    env = os.environ if env is None else env
    url, kind, token = env.get('FDB_NOTIFY_URL', ''), env.get('FDB_NOTIFY_KIND', 'ntfy'), env.get('FDB_NOTIFY_TOKEN', '')
    if not url:
        return 'No notification address is set (FDB_NOTIFY_URL).'
    if urllib.parse.urlsplit(url).scheme not in ('https', 'http'):
        return 'The notification address must be an https or http URL.'
    if kind not in ('ntfy', 'gotify', 'webhook'):
        return 'FDB_NOTIFY_KIND must be ntfy, gotify or webhook.'
    headers = {'User-Agent': 'fuck-data-brokers'}
    if kind == 'gotify':
        url, body = url.rstrip('/') + '/message', json.dumps(
            {'title': title, 'message': message, 'priority': 5}).encode()
        headers.update({'Content-Type': 'application/json', **({'X-Gotify-Key': token} if token else {})})
    elif kind == 'webhook':
        body = json.dumps({'title': title, 'message': message}).encode()
        headers.update({'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + token} if token else {})})
    else:  # ntfy takes the title in a header, and headers carry Latin-1 only
        body = message.encode()
        headers.update({'Title': title.encode('latin-1', 'replace').decode('latin-1'), 'Tags': 'email',
                        **({'Authorization': 'Bearer ' + token} if token else {})})
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(urllib.request.Request(url, data=body, headers=headers, method='POST'),
                      timeout=TIMEOUT) as answer:
            answer.read(1000)
        return ''
    except urllib.error.HTTPError as problem:
        return 'The notification service answered ' + str(problem.code) + '.'
    except (urllib.error.URLError, OSError, ValueError):
        return 'The notification service could not be reached.'


def digest(done: Mapping[str, Any], status: Mapping[str, Any]) -> str:
    """The scheduled run's message: what the run did, and where the requests stand. Counts only."""
    lines = []
    if done.get('letters_written') is not None or done.get('reminders_written') is not None:
        lines.append(str(done.get('letters_written', 0)) + ' letters and '
                     + str(done.get('reminders_written', 0)) + ' reminders written.')
    if done.get('replies_read') is not None:
        lines.append(str(done['replies_read']) + ' replies read from the mailboxes.')
    if done.get('sent_count') is not None:
        lines.append(str(done['sent_count']) + ' emails sent.')
    if done.get('waiting_to_send'):
        lines.append(str(done['waiting_to_send']) + ' emails wait to be sent.')
    if done.get('held_imports'):
        lines.append(str(done['held_imports']) + ' imported brokers wait for approval.')
    by_state = status.get('by_state') or {}
    if status.get('requests') is not None:
        lines.append(str(status['requests']) + ' requests in all, '
                     + str(by_state.get('sent, waiting', 0)) + ' sent and waiting.')
    if status.get('overdue'):
        lines.append(str(status['overdue']) + ' past the deadline.')
    if done.get('complaints_ready'):
        lines.append(str(done['complaints_ready']) + ' complaints ready to file.')
    return '\n'.join(lines) or 'Nothing new.'
