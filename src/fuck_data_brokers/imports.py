"""Brokers from a file the person brings: a registry download, or a list of their own.

Adapted from the AES256Afro fork's web import (src/fdb_web/imports.py), for the command line.
Every row is checked before it is added, and none is trusted: an imported broker is marked
unchecked (the tool's `unseen`), so its letters are written but never sent automatically
until the person has looked at the company and approved it with "import approve".
CSV and .xlsx are read with the standard library only. No network check is made: a domain
that takes no mail is found by the bounce, and approval is the person's look, not a lookup.
"""

from __future__ import annotations

import csv
import io
import re
import secrets
import zipfile
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any

from . import addresses, clock, errors, mailsettings, registry
from .shapes import State

MOST_ROWS = 1000
MOST_BYTES = 4 * 1024 * 1024
UNPACKED = 40 * 1024 * 1024  # what one sheet of an .xlsx may grow to once unzipped

TEMPLATE = ('name,email,website,rights_url,evidence\r\n'
            'Example Data Co,privacy@example.com,https://example.com,https://example.com/privacy-request,'
            'https://example.com/privacy-policy\r\n')

# Addresses anyone can open in a minute. A broker's privacy mailbox is on its own domain; one of
# these in a list is a typo at best and someone collecting requests at worst.
FREE_MAIL = set(mailsettings.FREE_MAIL) | registry.SHARED_DOMAINS | {
    'aol.com', 'ymail.com', 'rocketmail.com', 'msn.com', 'gmx.com', 'gmx.net', 'mail.com', 'zoho.com',
    'yandex.com', 'fastmail.com', 'hey.com', 'qq.com', '163.com', 'mailinator.com', 'guerrillamail.com',
    'proton.me', 'protonmail.com', 'pm.me'}
INACTIVE = re.compile(r'expired|inactive|withdrawn|revoked|cancel+ed|terminated|dissolved|suspended')


def heading(text: object) -> str:
    text = re.sub(r'\[[^\]]*\]|\([^)]*\)', ' ', str(text).lower())
    return ' '.join(re.sub(r"[_\-:*]", ' ', text).split())


# Each field, and the tests that find its column, best first. Registries name them differently:
# California's "Data broker primary contact email address:", Texas's "Data Broker Email Address".
COLUMNS: dict[str, list[Any]] = {
    'name': [lambda h: h in ('name', 'company', 'company name', 'broker', 'broker name', 'data broker',
                              'data broker name', 'full legal name', 'legal name', 'business name',
                              'organization', 'organization name', 'entity name', 'registrant name'),
             lambda h: h.startswith('data broker name') or h.startswith('legal name'),
             lambda h: 'name' in h and not re.search(r'dba|doing business|contact|person|owner|agent|officer|file|user|first|last', h)],
    'email': [lambda h: 'email' in h and re.search(r'opt out|privacy|request|consumer', h),
              lambda h: 'email' in h and re.search(r'primary|broker|contact', h),
              lambda h: h in ('email', 'e mail', 'email address', 'e mail address', 'mail')],
    'website': [lambda h: h in ('website', 'web site', 'url', 'site', 'homepage', 'home page', 'domain',
                                 'web address', 'website url'),
                lambda h: 'website' in h and not re.search(r'opt out|rights|exercise|privacy|request', h)],
    'rights_url': [lambda h: h in ('rights url', 'rights page', 'privacy page', 'request page', 'privacy url',
                                    'opt out url', 'opt out link', 'opt out page'),
                   lambda h: 'exercise' in h or 'rights link' in h or 'consumer rights' in h,
                   lambda h: 'opt out' in h and re.search(r'website|url|link|page', h)],
    'evidence': [lambda h: h in ('evidence', 'source', 'source url', 'proof')],
    'status': [lambda h: h in ('status', 'record status', 'registration status', 'license status')],
}


def columns_of(header: list[str]) -> dict[str, int | None]:
    names, found = [heading(h) for h in header], {}
    for field, tests in COLUMNS.items():
        found[field] = next((index for test in tests for index, title in enumerate(names)
                             if title and test(title) and index not in found.values()), None)
    return found


def decode(data: bytes) -> str:
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:  # a spreadsheet saved as CSV on Windows
        return data.decode('cp1252', 'replace')


SHEET = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


def column_number(ref: str) -> int:
    letters, number = re.match(r'[A-Z]*', ref.upper()).group(0), 0  # type: ignore[union-attr]
    for letter in letters:
        number = number * 26 + ord(letter) - 64
    return number - 1


def xml_of(book: zipfile.ZipFile, name: str) -> ElementTree.Element:
    if book.getinfo(name).file_size > UNPACKED:
        raise errors.Oops('That spreadsheet is too big once unpacked.')
    text = book.read(name)
    # ElementTree expands entities defined in the file itself; a sheet never needs them, and
    # refusing them stops a few hundred bytes from growing into gigabytes.
    if b'<!DOCTYPE' in text or b'<!ENTITY' in text or b'\0' in text[:400] or text[:2] in (b'\xff\xfe', b'\xfe\xff'):
        raise errors.Oops('That spreadsheet has parts this import does not read.')
    return ElementTree.fromstring(text)


def sheet_rows(data: bytes) -> list[list[str]]:
    """The first sheet of an .xlsx file as rows of text, read with the standard library."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as book:
            names = book.namelist()
            shared = [''.join(t.text or '' for t in item.iter(SHEET + 't'))
                      for item in xml_of(book, 'xl/sharedStrings.xml').iter(SHEET + 'si')] \
                if 'xl/sharedStrings.xml' in names else []
            sheets = sorted((n for n in names if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', n)),
                            key=lambda n: int(re.search(r'\d+', n.rsplit('/', 1)[1]).group(0)))  # type: ignore[union-attr]
            if not sheets:
                raise errors.Oops('That spreadsheet has no sheet in it.')
            rows = []
            for row in xml_of(book, sheets[0]).iter(SHEET + 'row'):
                cells: dict[int, str] = {}
                for at, cell in enumerate(row.iter(SHEET + 'c')):
                    kind, value = cell.get('t'), cell.find(SHEET + 'v')
                    if kind == 'inlineStr':
                        text = ''.join(t.text or '' for t in cell.iter(SHEET + 't'))
                    elif kind == 's' and value is not None and (value.text or '').isdigit() \
                            and int(value.text) < len(shared):  # type: ignore[arg-type]
                        text = shared[int(value.text)]  # type: ignore[arg-type]
                    else:
                        text = value.text or '' if value is not None else ''
                    cells[column_number(cell.get('r')) if cell.get('r') else at] = text  # type: ignore[arg-type]
                    if len(cells) > 500:
                        break
                rows.append([cells.get(index, '') for index in range(max(cells) + 1)] if cells else [])
                if len(rows) > MOST_ROWS + 20:
                    break
            return rows
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, ValueError):
        raise errors.Oops('That file is not a spreadsheet this import can read. Save it as CSV and try again.') from None


def read_rows(data: bytes) -> tuple[list[dict[str, str]], dict[str, str]]:
    """Rows from a CSV or .xlsx file: each a dict of the fields found, and which heading each came from."""
    if len(data) > MOST_BYTES:
        raise errors.Oops('That file is too big. Import up to ' + str(MOST_ROWS) + ' companies at a time.')
    try:
        rows = sheet_rows(data) if data[:2] == b'PK' else list(csv.reader(io.StringIO(decode(data).replace('\0', ''))))
    except csv.Error as problem:
        raise errors.Oops('That CSV file could not be read: ' + str(problem)[:120]) from None
    start = next((i for i, row in enumerate(rows[:10]) if columns_of(row)['name'] is not None), None)
    if start is None:
        raise errors.Oops('No column of company names was found. The first row should hold headings such as '
                          'name, email and website.')
    header, columns = rows[start], columns_of(rows[start])
    if columns['email'] is None and columns['website'] is None and columns['rights_url'] is None:
        raise errors.Oops('The file has company names but no column of email addresses, websites or privacy pages.')
    body = [row for row in rows[start + 1:] if any(cell.strip() for cell in row)]
    if len(body) > MOST_ROWS:
        raise errors.Oops('That file has more than ' + str(MOST_ROWS) + ' companies. Split it and import '
                          'up to ' + str(MOST_ROWS) + ' at a time.')
    out = [{field: (row[index].strip() if index is not None and index < len(row) else '')
            for field, index in columns.items()} for row in body]
    return out, {field: header[index].strip()[:80] for field, index in columns.items() if index is not None}


def clean_name(value: object) -> str:
    # A name starting with = + - or @ is a formula when the list is opened in a spreadsheet.
    return ' '.join(addresses.printable(value).split()).lstrip('=+-@ ')[:200]


def checked(state: State, rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Each row with what happens to it: an entry to add held, or {'row', 'name', 'why'} left out."""
    dead = {a.lower() for a in registry.corrections().get('dead', {})}
    names: dict[str, list[str]] = {}
    mails: dict[str, str] = {}
    sites: dict[str, str] = {}
    for key, broker in state['brokers'].items():
        names.setdefault(registry.name_key(broker['name']), []).append(key)
        if broker.get('email'):
            mails.setdefault(broker['email'].lower(), key)
        for domain in registry.domains(broker):
            sites.setdefault(domain, key)
    seen_names: dict[str, int] = {}
    seen_mails: dict[str, int] = {}
    out = []
    for number, row in enumerate(rows, 1):
        name, email = clean_name(row.get('name')), addresses.clean_email(row.get('email'))
        website = addresses.web_address(row.get('website'))[:300]
        page = addresses.web_address(row.get('rights_url'))[:300]
        domain = addresses.email_domain(email)
        entry = {'name': name, 'email': email, 'website': website, 'rights_url': page}
        why, warnings = '', []
        if not registry.name_key(name):
            why = 'it has no company name'
        elif INACTIVE.search(str(row.get('status', '')).lower()):
            why = 'its registration is ' + ' '.join(str(row['status']).split()).lower()[:40]
        elif not email and not website and not page:
            why = 'it has no email address, website or privacy page'
        elif domain in FREE_MAIL:
            why = email + ' is a free mailbox anyone can open, not the company\'s own address'
        elif email in dead:
            why = email + ' is known not to receive mail'
        else:
            same = next((key for key in names.get(registry.name_key(name), [])
                         if registry.one_company(state['brokers'][key], entry)), None)
            if same or (email and email in mails):
                why = 'already on your list as ' + state['brokers'][same or mails[email]]['name']
            elif registry.name_key(name) in seen_names or (email and email in seen_mails):
                why = 'it is in this file twice (row ' + str(
                    seen_names.get(registry.name_key(name)) or seen_mails.get(email)) + ')'
        if why:
            out.append({'row': number, 'name': name or '(no name)', 'why': why})
            continue
        seen_names.setdefault(registry.name_key(name), number)
        if email:
            seen_mails.setdefault(email, number)
        theirs = registry.domains({'website': website, 'rights_url': page})
        if email and not theirs:
            warnings.append('no website to compare the address with')
        elif email and not registry.domains({'email': email}) & theirs:
            warnings.append('the address is at ' + domain + ', the website at ' + ', '.join(sorted(theirs)))
        other = next((sites[d] for d in sorted(registry.domains(entry)) if d in sites), None)
        if other:
            warnings.append('shares a domain with ' + state['brokers'][other]['name'] + ', already on your list')
        if not email:
            warnings.append('no email address: requests go through its page')
        out.append(dict(entry, row=number, warnings=warnings))
    return out


def preview(state: State, data: bytes) -> dict[str, Any]:
    """What an import would do, changing nothing. This is the agent's dry run."""
    rows, headings = read_rows(data)
    items = checked(state, rows)
    return {'headings': headings,
            'held': [item for item in items if 'why' not in item],
            'left_out': [item for item in items if 'why' in item]}


def take(state: State, data: bytes, label: str) -> dict[str, Any]:
    """Add every row that passed, held unchecked until approved. Returns counts and what was left out."""
    label = ' '.join(addresses.printable(label).split())[:80] or 'a file'
    return take_rows(state, data, label)


def take_rows(state: State, data: bytes, label: str, stamp: str | None = None) -> dict[str, Any]:
    stamp = stamp or 'imp-' + secrets.token_hex(4)
    result = preview(state, data)
    added, warned = [], 0
    for item in result['held']:
        key = 'me-' + secrets.token_hex(4)
        state['brokers'][key] = {'name': item['name'], 'email': item['email'], 'website': item['website'],
                                 'rights_url': item['rights_url'], 'source': 'imported from ' + label,
                                 'unseen': True,
                                 'imported': {'id': stamp, 'from': label, 'day': clock.day(clock.now())},
                                 **({'warnings': item['warnings']} if item['warnings'] else {})}
        warned += bool(item['warnings'])
        added.append(item['name'])
    return {'id': stamp if added else '', 'added': len(added), 'names': added, 'warned': warned,
            'left_out': result['left_out'][:300], 'left_out_count': len(result['left_out'])}


def import_file(state: State, path: str, dry_run: bool = False) -> dict[str, Any]:
    file = Path(path).expanduser()
    try:
        data = file.read_bytes()
    except OSError:
        raise errors.Oops('That file could not be read: ' + str(file)) from None
    if dry_run:
        result = preview(state, data)
        return {'dry_run': True, 'would_hold': len(result['held']), 'names': [i['name'] for i in result['held']],
                'left_out': result['left_out'], 'left_out_count': len(result['left_out']),
                'headings': result['headings']}
    return take_rows(state, data, file.name)


def held(state: State) -> list[dict[str, Any]]:
    """Imported or assistant-added brokers still waiting for the person's approval."""
    return [{'key': key, 'name': broker['name'], 'email': broker.get('email', ''),
             'website': broker.get('website', ''), 'source': broker.get('source', ''),
             'warnings': broker.get('warnings', [])}
            for key, broker in sorted(state['brokers'].items(), key=lambda kv: kv[1]['name'].lower())
            if broker.get('unseen')]


def approve(state: State, which: list[str]) -> dict[str, Any]:
    """The person looked at these companies: their letters may be sent like any other.
    Each entry is a broker key, an import id, a company name, or "all"."""
    keys: list[str] = []
    for item in which:
        if item == 'all':
            keys += [entry['key'] for entry in held(state)]
        elif item in state['brokers']:
            keys.append(item)
        else:
            keys += [key for key, broker in state['brokers'].items()
                     if (broker.get('imported') or {}).get('id') == item
                     or broker['name'].lower() == item.lower()]
    done = []
    for key in dict.fromkeys(keys):
        broker = state['brokers'].get(key)
        if broker and broker.get('unseen'):
            del broker['unseen']
            broker['checked'] = clock.day(clock.now())
            done.append(broker['name'])
    if which and not done:
        raise errors.Oops('Nothing held matched that. Run "import held" to see what waits.')
    return {'approved': done}
