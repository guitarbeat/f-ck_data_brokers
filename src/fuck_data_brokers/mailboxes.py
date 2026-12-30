"""More than one mailbox, for the command line and for an agent working beside the person.

Adapted from the AES256Afro fork's web mailboxes (src/fdb_web/mailboxes.py), without the web
interface. The main mailbox is the profile address letters go out from, configured as before
with "setup --mail". Up to three more mailboxes are only read: when letters go from a new
dedicated address, brokers still write to the address they hold, and some send their
confirmation links there. Reading all of them each day is what lets a dedicated sending
mailbox replace a rate-limited one without losing replies.

App passwords are never saved. Each mailbox takes its password from its own environment
variable for the run, or from a prompt. The config file holds servers and folders only.
"""

from __future__ import annotations

import contextlib
import imaplib
import json
import os
import re
import secrets
import smtplib
import socket
import ssl
from collections.abc import Iterator, Mapping
from typing import Any, Callable

from . import addresses, errors, inbound, mailsettings, outbound, person, prompts, storage
from .shapes import Profile, State

MOST = 3  # read-only mailboxes beside the main one
WAIT = 20  # seconds a connection test waits for a server
GOOGLE = {'gmail.com', 'googlemail.com'}
PROTON = {'proton.me', 'protonmail.com', 'protonmail.ch', 'pm.me'}
EMAIL = re.compile(r'[^@\s]+@[^@\s]+\.[^@\s]+')
HOST = re.compile(r'(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*')

# Provider presets: servers and folders filled in, and the steps to an app password.
# "fill" keys match the saved mailbox record. A field left empty takes the preset's value.
PROVIDERS: dict[str, dict[str, Any]] = {
    'gmail': {
        'label': 'Gmail',
        'fill': {'smtp_host': 'smtp.gmail.com', 'smtp_port': '587', 'imap_host': 'imap.gmail.com',
                 'imap_port': '993', 'folders': 'INBOX, [Gmail]/Spam'},
        'steps': [
            'Turn on 2-Step Verification: https://myaccount.google.com/security',
            'Make an app password at https://myaccount.google.com/apppasswords and name it for this tool. '
            'Google shows 16 letters once; that is the password this tool asks for, never your Google password.',
            'IMAP is on for personal accounts. A work or school administrator may have turned app passwords off.',
            'Spam is read too, since Gmail files some brokers\' replies there.',
        ],
    },
    'proton': {
        'label': 'Proton Mail, through Proton Mail Bridge',
        'fill': {'smtp_host': '127.0.0.1', 'smtp_port': '1025', 'imap_host': '127.0.0.1',
                 'imap_port': '1143', 'folders': 'INBOX, Spam'},
        'steps': [
            'Proton Mail has no IMAP or SMTP server of its own. Proton Mail Bridge provides them, '
            'on the computer it runs on, and comes only with a paid plan: https://proton.me/mail/bridge',
            'Use the servers, ports, username and password Bridge shows (1025 and 1143 unless changed). '
            'The password is the one Bridge made for the mailbox, never your Proton password.',
            'Bridge makes its own TLS certificate. Export it (Settings, Advanced settings, Export TLS '
            'certificates) and set FDB_MAIL_CA_FILE to the exported file, or choose it in setup --mail bridge.',
        ],
    },
    'other': {
        'label': 'Another provider',
        'fill': {},
        'steps': [
            'Make an app password in your provider\'s security settings. Most ask for two-step sign-in first.',
            'Find its sending (SMTP) and reading (IMAP) servers in its help pages, often under "mail apps". '
            'Sending is usually port 587, or 465 encrypted from the first byte; reading is port 993.',
            'Outlook.com, Hotmail and Live take only Microsoft\'s own sign-in: use setup --mail graph for those.',
        ],
    },
}


def guess(address: str) -> str:
    domain = addresses.email_domain(address or '')
    return 'gmail' if domain in GOOGLE else 'proton' if domain in PROTON else ''


def tidy(password: str, provider: str) -> str:
    """Google shows an app password as four groups of four letters; it is the letters that count."""
    return ''.join(password.split()) if provider == 'gmail' else password


def env_name(box_id: str) -> str:
    """The environment variable that carries one mailbox's app password for a run."""
    return 'FDB_MAILBOX_' + re.sub(r'[^A-Z0-9]', '_', box_id.upper()) + '_PASS'


# Config: servers and folders only, never a password ---------------------------------------------------------------

def _host(value: object) -> str:
    value = str(value or '').strip().lower().rstrip('.')
    if value and not HOST.fullmatch(value):
        raise errors.Oops('That does not look like a server name, such as imap.example.com.')
    return value


def _port(value: object, what: str) -> str:
    value = str(value or '').strip()
    if value and not (value.isdigit() and 1 <= int(value) <= 65535):
        raise errors.Oops('The ' + what + ' must be a number between 1 and 65535.')
    return value


def _folders(value: object) -> str:
    value = ','.join(name.strip() for name in str(value or '').split(',') if name.strip())
    if len(value) > 500 or not value.isprintable():
        raise errors.Oops('Give folder names separated by commas.')
    return value


def clean_box(args: Mapping[str, Any], main_address: str, others: list[dict[str, str]], which: str = '') -> dict[str, str]:
    """One read-only mailbox, checked. Its reading server is the one given, else its provider's,
    else the one that goes with a free provider's address."""
    address = str(args.get('address') or '').strip()
    if len(address) > 200 or not EMAIL.fullmatch(address):
        raise errors.Oops('That does not look like an email address.')
    if address.lower() == str(main_address or '').lower() or any(
            b['address'].lower() == address.lower() and b['id'] != which for b in others):
        raise errors.Oops('That mailbox is connected already.')
    known = mailsettings.FREE_MAIL.get(addresses.email_domain(address), '')
    if known == mailsettings.FREE_MAIL['outlook.com']:
        raise errors.Oops('Outlook.com, Hotmail and Live take only Microsoft\'s own sign-in, so this tool '
                          'cannot read them over IMAP. Paste their replies with "reply".')
    provider = str(args.get('provider') or '')
    if provider and provider not in PROVIDERS:
        raise errors.Oops('Choose a provider: gmail, proton or other.')
    provider = provider or guess(address)
    fill = PROVIDERS.get(provider, {}).get('fill', {})
    reading = _host(args.get('imap_host')) or fill.get('imap_host', '') or (
        inbound.reading_server(known) if known else '')
    if not reading:
        raise errors.Oops('Give the reading server (IMAP) for ' + address + '. Its provider\'s help pages list it.')
    user = str(args.get('user') or '').strip()
    if len(user) > 200 or not user.isprintable() or ' ' in user:
        raise errors.Oops('The sign-in name cannot contain spaces.')
    return {'id': which or 'm-' + secrets.token_hex(4), 'address': address, 'provider': provider,
            'imap_host': reading, 'imap_port': _port(args.get('imap_port'), 'reading port') or fill.get('imap_port', ''),
            'user': user, 'folders': _folders(args.get('folders')) or fill.get('folders', ''),
            'ssl': '1' if str(args.get('ssl') or '').lower() in ('1', 'true', 'on') else ''}


def listing() -> list[dict[str, str]]:
    path = storage.record_file('mailboxes.json')
    if not path.exists():
        return []
    try:
        saved = json.loads(path.read_text(encoding='utf-8'))
        boxes = saved['mailboxes'] if isinstance(saved, dict) else None
        if not isinstance(boxes, list) or len(boxes) > MOST:
            raise ValueError()
        keys = ('id', 'address', 'provider', 'imap_host', 'imap_port', 'user', 'folders', 'ssl')
        out = [{key: str(item.get(key) or '') for key in keys} for item in boxes if isinstance(item, dict)]
        if len(out) != len(boxes) or any(not box['id'] or not box['address'] for box in out):
            raise ValueError()
        return out
    except (ValueError, KeyError, RecursionError):
        raise errors.Oops('The saved mailbox list is unreadable. Check mailboxes.json before continuing.') from None


def _save(boxes: list[dict[str, str]]) -> None:
    path = storage.record_file('mailboxes.json')
    if not boxes:
        path.unlink(missing_ok=True)
        return
    with storage.private_output(path) as out:
        out.write(json.dumps({'mailboxes': boxes}, indent=2).encode())


def add_box(args: Mapping[str, Any], main_address: str) -> dict[str, str]:
    boxes = listing()
    if len(boxes) >= MOST:
        raise errors.Oops('Up to ' + str(MOST) + ' other mailboxes can be read. Remove one first.')
    box = clean_box(args, main_address, boxes)
    _save(boxes + [box])
    return box


def remove_box(which: str) -> dict[str, str]:
    boxes = listing()
    box = next((b for b in boxes if b['id'] == which or b['address'].lower() == which.lower()), None)
    if box is None:
        raise errors.Oops('No such mailbox. Run "mailboxes list" to see them.')
    _save([b for b in boxes if b['id'] != box['id']])
    return box


def main_box(profile: Profile) -> dict[str, str]:
    """The main sending mailbox, as a record like the read-only ones. Its servers come from
    setup --mail or the provider preset for its address."""
    provider = guess(profile['email'])
    fill = PROVIDERS.get(provider, {}).get('fill', {})
    try:
        smtp = mailsettings.endpoint(profile, 'SMTP')
        imap = mailsettings.endpoint(profile, 'IMAP')
    except errors.Oops:
        smtp, imap = {}, {}
    return {'id': 'main', 'address': profile['email'], 'provider': provider,
            'smtp_host': str(smtp.get('host') or fill.get('smtp_host', '')),
            'smtp_port': str(smtp.get('port') or fill.get('smtp_port', '')),
            'imap_host': str(imap.get('host') or fill.get('imap_host', '')),
            'imap_port': str(imap.get('port') or fill.get('imap_port', '')),
            'user': str(imap.get('user') or profile['email']),
            'folders': os.environ.get('FDB_IMAP_FOLDERS') or fill.get('folders', ''), 'ssl': ''}


def described(profile: Profile) -> list[dict[str, str]]:
    """Every mailbox, main first, with where its password comes from. No password is shown."""
    out = [dict(main_box(profile), role='main, sends and is read',
                password_from='FDB_SMTP_PASS / FDB_IMAP_PASS, the system password manager, or a prompt')]
    for box in listing():
        out.append(dict(box, role='read only', password_from=env_name(box['id']) + ' or a prompt'))
    return out


# Passwords: environment or prompt, never saved --------------------------------------------------------------------

def password_for(box: Mapping[str, str], env: Mapping[str, str] | None = None, prompt: bool = True) -> str:
    env = os.environ if env is None else env
    value = env.get(env_name(box['id']), '')
    if not value and prompt and prompts.can_ask():
        value = prompts.read_prompt('App password for ' + box['address'] + ' (not saved): ', secret=True)
    return tidy(value.strip(), box.get('provider', '')) if value else ''


# Connections ------------------------------------------------------------------------------------------------------

def connector(number: int, implicit: bool, timeout: int | None = None,
              context: ssl.SSLContext | None = None) -> Callable[..., imaplib.IMAP4]:
    """A connect function for the mailbox reader: this port, SSL from the first byte or STARTTLS."""
    trust = context or ssl.create_default_context()

    def opened(name: str) -> imaplib.IMAP4:
        if implicit:
            return imaplib.IMAP4_SSL(name, number, ssl_context=trust)
        box = imaplib.IMAP4(name, number)
        try:
            if box.starttls(ssl_context=trust)[0] != 'OK':
                raise errors.Oops('The mailbox refused STARTTLS. No password was sent.')
        except BaseException:
            with contextlib.suppress(Exception):
                box.shutdown()
            raise
        return box

    def connect(name: str, ssl_context: ssl.SSLContext | None = None) -> imaplib.IMAP4:
        if timeout is None:
            return opened(name)
        before = socket.getdefaulttimeout()
        socket.setdefaulttimeout(timeout)
        try:
            return opened(name)
        finally:
            socket.setdefaulttimeout(before)

    return connect


def reading_port(box: Mapping[str, str]) -> tuple[int, bool]:
    number = int(box.get('imap_port') or 993)
    return number, number == 993 or bool(box.get('ssl'))


def sending_port(box: Mapping[str, str]) -> tuple[int, bool]:
    number = int(box.get('smtp_port') or 587)
    return number, number == 465 or bool(box.get('ssl'))


@contextlib.contextmanager
def standing_in(box: Mapping[str, str]) -> Iterator[None]:
    """The reader reads the one mailbox its environment names. For a read-only mailbox, that
    mailbox's server and sign-in name stand in for the main one's while it is read. The sending
    server is named as well: the reader asks for it only to know which domains the provider's
    own notices come from."""
    names = ('FDB_SMTP_HOST', 'FDB_IMAP_HOST', 'FDB_SMTP_USER', 'FDB_IMAP_USER', 'FDB_IMAP_FOLDERS',
             'FDB_SMTP_PORT', 'FDB_IMAP_PORT', 'FDB_SMTP_SSL', 'FDB_IMAP_SSL', 'FDB_SMTP_PASS', 'FDB_IMAP_PASS')
    before = {name: os.environ.get(name) for name in names}
    try:
        for name in names:
            os.environ.pop(name, None)
        os.environ.update(FDB_SMTP_HOST=box['imap_host'], FDB_IMAP_HOST=box['imap_host'],
                          FDB_SMTP_USER=box.get('user') or box['address'],
                          FDB_IMAP_USER=box.get('user') or box['address'])
        if box.get('folders'):
            os.environ['FDB_IMAP_FOLDERS'] = box['folders']
        yield
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def trouble(problem: BaseException, where: str) -> str:
    """A failed connection in words, with what to change. Never carries a password."""
    if isinstance(problem, ssl.SSLCertVerificationError):
        return 'The certificate of ' + where + ' was not accepted. For Proton Mail Bridge, export its ' \
               'certificate and set FDB_MAIL_CA_FILE to the exported file.'
    if isinstance(problem, ssl.SSLError):
        return 'The encrypted connection to ' + where + ' failed. Check the port, and whether the server ' \
               'wants SSL from the first byte.'
    if isinstance(problem, (smtplib.SMTPAuthenticationError, imaplib.IMAP4.error)):
        return 'The mail server refused the sign-in name or password. It wants an app password ' \
               '(for Proton Mail Bridge, the password Bridge shows), never your normal one.'
    if isinstance(problem, errors.Oops):
        return str(problem)
    if isinstance(problem, (socket.timeout, TimeoutError)):
        return 'No answer from ' + where + ' within ' + str(WAIT) + ' seconds.'
    if isinstance(problem, socket.gaierror):
        return 'No server is known by the name in ' + where + '.'
    if isinstance(problem, ConnectionRefusedError):
        return where + ' refused the connection: nothing answers on that port.'
    if isinstance(problem, OSError):
        return 'Could not reach ' + where + '.'
    return type(problem).__name__


FAILURES = (OSError, smtplib.SMTPException, imaplib.IMAP4.error, errors.Oops, ValueError)


def folders_of(value: str) -> list[str]:
    return [name.strip() for name in str(value or 'INBOX').split(',') if name.strip()] or ['INBOX']


def test_box(box: Mapping[str, str], password: str) -> dict[str, Any]:
    """Sign in to a read-only mailbox and check its folders. Nothing is changed there."""
    number, implicit = reading_port(box)
    where = box['imap_host'] + ':' + str(number)
    try:
        conn = connector(number, implicit, WAIT)(box['imap_host'])
        try:
            conn.login(box.get('user') or box['address'], mailsettings.sendable(password))
            missing = [f for f in folders_of(box.get('folders', ''))
                       if conn.select(inbound.imap_folder(f), readonly=True)[0] != 'OK']
        finally:
            with contextlib.suppress(Exception):
                conn.logout()
    except FAILURES as problem:
        return {'what': 'Reading, ' + where, 'ok': False, 'said': trouble(problem, where)}
    if missing:
        return {'what': 'Reading, ' + where, 'ok': False,
                'said': 'Signed in, but there is no folder named ' + ', '.join(missing) + '.'}
    return {'what': 'Reading, ' + where, 'ok': True,
            'said': 'Signed in. Folders found: ' + ', '.join(folders_of(box.get('folders', ''))) + '. Nothing was changed.'}


def test_main(profile: Profile, password: str) -> list[dict[str, Any]]:
    """Sign in to the main mailbox's sending and reading servers, and stop there. Nothing is sent."""
    box, checks = main_box(profile), []
    password = tidy(password, box['provider'])
    user = box['user'] or profile['email']
    if box['smtp_host']:
        number, implicit = sending_port(box)
        where = box['smtp_host'] + ':' + str(number)
        try:
            server = (smtplib.SMTP_SSL(box['smtp_host'], number, local_hostname='localhost', timeout=WAIT)
                      if implicit else smtplib.SMTP(box['smtp_host'], number, local_hostname='localhost', timeout=WAIT))
            try:
                if not implicit:
                    server.starttls()
                server.login(user, mailsettings.sendable(password))
            finally:
                with contextlib.suppress(Exception):
                    server.quit()
            checks.append({'what': 'Sending, ' + where, 'ok': True, 'said': 'Signed in. Nothing was sent.'})
        except FAILURES as problem:
            checks.append({'what': 'Sending, ' + where, 'ok': False, 'said': trouble(problem, where)})
    else:
        checks.append({'what': 'Sending', 'ok': False,
                       'said': 'No sending server is known for this address. Run setup --mail, or set FDB_SMTP_HOST.'})
    checks.append(test_box(box, password) if box['imap_host'] else
                  {'what': 'Reading', 'ok': False,
                   'said': 'No reading server is known for this address. Run setup --mail, or set FDB_IMAP_HOST.'})
    return checks


# Daily read -------------------------------------------------------------------------------------------------------

def read_all(state: State, main_password: str | None = None, env: Mapping[str, str] | None = None,
             prompt: bool = True, reader: Callable[..., list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """Read every mailbox that has a password for this run, main first, then the read-only ones.

    Replies feed the existing inbound classification. The same message in two mailboxes is read
    once: the reader records message IDs in the state, and identical findings are dropped here.
    One mailbox failing is noted and the others are still read; when every one fails, the first
    failure is raised. Returns replies, per-mailbox results and a counts-only summary."""
    profile = person.need_profile(state)
    read = reader or inbound.inbox
    runs: list[tuple[dict[str, str], str, Any]] = []
    if main_password:
        runs.append((main_box(profile), tidy(main_password, guess(profile['email'])), contextlib.nullcontext()))
    for box in listing():
        password = password_for(box, env, prompt)
        if password:
            runs.append((box, password, standing_in(box)))
    if not runs:
        raise errors.Oops('No mailbox password for this run. Set FDB_SMTP_PASS for the main mailbox or '
                          + ' or '.join(env_name(b['id']) for b in listing()) + ', or run at a terminal to be asked. '
                          'Passwords are used for this run and never saved.')
    out: dict[str, Any] = {'replies': [], 'missing_folders': [], 'mailboxes': []}
    seen_findings: set[tuple[str, str, str]] = set()
    for box, password, place in runs:
        missing: list[str] = []
        try:
            with place:
                if box['id'] == 'main':
                    found = read(state, password, missing=missing)
                else:
                    number, implicit = reading_port(box)
                    found = read(state, password, connect=connector(number, implicit), missing=missing)
        except FAILURES as problem:
            out['mailboxes'].append({'address': box['address'], 'read': None,
                                     'problem': trouble(problem, 'the reading server for ' + box['address'])})
            continue
        fresh = []
        for item in found:
            key = (str(item.get('ref')), str(item.get('kind')), str(item.get('meaning')))
            if key not in seen_findings:
                seen_findings.add(key)
                fresh.append(item)
        out['replies'] += fresh
        out['missing_folders'] += [(box['address'] + ': ' if len(runs) > 1 else '') + name for name in missing]
        out['mailboxes'].append({'address': box['address'], 'read': len(fresh), 'problem': ''})
    if all(m['problem'] for m in out['mailboxes']):
        raise errors.Oops(out['mailboxes'][0]['problem'] if len(runs) == 1 else
                          ' '.join(m['address'] + ': ' + m['problem'] for m in out['mailboxes']))
    out['summary'] = summary(out)
    return out


def summary(done: Mapping[str, Any]) -> str:
    """Counts only, for a notification or a scheduled run's log: no company, address or letter."""
    boxes = done.get('mailboxes') or []
    read = len([m for m in boxes if not m.get('problem')])
    failed = len(boxes) - read
    replies = len(done.get('replies') or [])
    words = 'Read ' + str(read) + ' mailbox' + ('es' if read != 1 else '') + ': ' + str(replies) + \
            ' new repl' + ('y' if replies == 1 else 'ies') + '.'
    if failed:
        words += ' ' + str(failed) + ' mailbox' + ('es' if failed != 1 else '') + ' could not be read.'
    return words
