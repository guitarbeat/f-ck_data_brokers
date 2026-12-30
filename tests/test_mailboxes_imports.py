"""Multi-mailbox config, daily read, held imports, counts-only notifications, agent gate."""

import io
import json
import os
import zipfile
from unittest import mock

from fuck_data_brokers import agentgate, errors, imports, mailboxes, notify, person, storage
from tests.support import FdbCase

PROFILE = {'name': 'Test Person', 'email': 'dedicated@example.com', 'email2': 'someone@gmail.com',
           'city': 'Austin', 'region': 'Texas', 'country': 'United States', 'place': 'texas',
           'reply_only': True}


def xlsx(rows):
    """A minimal .xlsx with inline strings, the way a registry Excel export arrives."""
    def cell(ref, text):
        return '<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, text)
    body = ''.join('<row r="%d">%s</row>' % (n, ''.join(
        cell(chr(65 + i) + str(n), value) for i, value in enumerate(row))) for n, row in enumerate(rows, 1))
    sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetData>' + body + '</sheetData></worksheet>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as book:
        book.writestr('xl/worksheets/sheet1.xml', sheet)
    return out.getvalue()


class Mailboxes(FdbCase):
    def setUp(self):
        super().setUp()
        self.state['profile'] = dict(PROFILE)

    def test_gmail_preset_fills_servers_and_spam(self):
        box = mailboxes.add_box({'address': 'someone@gmail.com'}, PROFILE['email'])
        self.assertEqual(box['provider'], 'gmail')
        self.assertEqual(box['imap_host'], 'imap.gmail.com')
        self.assertEqual(box['imap_port'], '993')
        self.assertIn('[Gmail]/Spam', box['folders'])

    def test_proton_preset_is_bridge(self):
        box = mailboxes.add_box({'address': 'avery@proton.example.com', 'provider': 'proton'}, PROFILE['email'])
        self.assertEqual(box['provider'], 'proton')
        self.assertEqual((box['imap_host'], box['imap_port']), ('127.0.0.1', '1143'))

    def test_at_most_three_and_no_duplicates_or_main(self):
        for n in range(3):
            mailboxes.add_box({'address': 'box%d@example.com' % n, 'imap_host': 'imap.example.com'}, PROFILE['email'])
        with self.assertRaises(errors.Oops):
            mailboxes.add_box({'address': 'box4@example.com', 'imap_host': 'imap.example.com'}, PROFILE['email'])
        mailboxes.remove_box('box0@example.com')
        with self.assertRaises(errors.Oops):  # the main address is not a read-only mailbox
            mailboxes.add_box({'address': PROFILE['email'], 'imap_host': 'imap.example.com'}, PROFILE['email'])
        with self.assertRaises(errors.Oops):  # nor one already connected
            mailboxes.add_box({'address': 'box1@example.com', 'imap_host': 'imap.example.com'}, PROFILE['email'])

    def test_config_holds_no_password(self):
        box = mailboxes.add_box({'address': 'someone@gmail.com'}, PROFILE['email'])
        saved = (storage.home() / 'mailboxes.json').read_text()
        self.assertNotIn('password', saved.lower())
        self.assertEqual(mailboxes.listing()[0]['id'], box['id'])
        described = mailboxes.described(PROFILE)
        self.assertEqual(described[0]['role'], 'main, sends and is read')
        self.assertIn(mailboxes.env_name(box['id']), described[1]['password_from'])

    def test_password_from_env_only_and_gmail_tidied(self):
        box = mailboxes.add_box({'address': 'someone@gmail.com'}, PROFILE['email'])
        env = {mailboxes.env_name(box['id']): 'abcd efgh ijkl mnop'}
        self.assertEqual(mailboxes.password_for(box, env, prompt=False), 'abcdefghijklmnop')
        self.assertEqual(mailboxes.password_for(box, {}, prompt=False), '')

    def test_daily_read_dedupes_and_summarizes_counts_only(self):
        box = mailboxes.add_box({'address': 'someone@gmail.com'}, PROFILE['email'])
        finding = {'ref': 'req-12345678', 'broker': 'Example Co', 'kind': 'done',
                   'meaning': 'Example Co says deleted.', 'answer': None}
        calls = []

        def reader(state, password, connect=None, missing=None):
            calls.append(password)
            return [dict(finding)]  # the same reply in both mailboxes

        env = {mailboxes.env_name(box['id']): 'app password here'}
        done = mailboxes.read_all(self.state, main_password='main pass', env=env, prompt=False, reader=reader)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(done['replies']), 1)
        self.assertEqual(done['summary'], 'Read 2 mailboxes: 1 new reply.')
        self.assertNotIn('Example', done['summary'])
        self.assertNotIn('gmail', done['summary'])

    def test_daily_read_one_failure_still_reads_the_other(self):
        box = mailboxes.add_box({'address': 'someone@gmail.com'}, PROFILE['email'])

        def reader(state, password, connect=None, missing=None):
            if connect is not None:
                raise OSError('no route')
            return []

        env = {mailboxes.env_name(box['id']): 'pass'}
        done = mailboxes.read_all(self.state, main_password='main', env=env, prompt=False, reader=reader)
        self.assertEqual(done['summary'], 'Read 1 mailbox: 0 new replies. 1 mailbox could not be read.')

    def test_daily_read_no_passwords_is_refused_in_words(self):
        mailboxes.add_box({'address': 'someone@gmail.com'}, PROFILE['email'])
        with self.assertRaises(errors.Oops) as caught:
            mailboxes.read_all(self.state, env={}, prompt=False, reader=lambda *a, **k: [])
        self.assertIn('never saved', str(caught.exception))

    def test_standing_in_swaps_and_restores_environment(self):
        box = {'imap_host': 'imap.gmail.com', 'user': '', 'address': 'someone@gmail.com',
               'folders': 'INBOX, [Gmail]/Spam'}
        with mock.patch.dict(os.environ, {'FDB_IMAP_HOST': 'imap.main.example', 'FDB_SMTP_PASS': 'secret'}):
            with mailboxes.standing_in(box):
                self.assertEqual(os.environ['FDB_IMAP_HOST'], 'imap.gmail.com')
                self.assertEqual(os.environ['FDB_IMAP_FOLDERS'], 'INBOX, [Gmail]/Spam')
                self.assertNotIn('FDB_SMTP_PASS', os.environ)
            self.assertEqual(os.environ['FDB_IMAP_HOST'], 'imap.main.example')
            self.assertEqual(os.environ['FDB_SMTP_PASS'], 'secret')


class Imports(FdbCase):
    CSV = (b'name,email,website,rights_url\n'
           b'New Broker LLC,privacy@newbroker.example.com,https://newbroker.example.com,https://newbroker.example.com/privacy\n'
           b'Free Mail Co,someone@gmail.com,https://freemail.example.com,\n'
           b'New Broker LLC,privacy@newbroker.example.com,https://newbroker.example.com,\n'
           b'Form Only Co,,https://formonly.example.com,https://formonly.example.com/optout\n')

    def setUp(self):
        super().setUp()
        self.state['profile'] = dict(PROFILE)

    def test_dry_run_adds_nothing(self):
        result = imports.preview(self.state, self.CSV)
        self.assertEqual([i['name'] for i in result['held']], ['New Broker LLC', 'Form Only Co'])
        self.assertEqual(len(result['left_out']), 2)  # free mail, duplicate
        self.assertEqual(self.state['brokers'], {})

    def test_import_is_held_until_approved(self):
        result = imports.take(self.state, self.CSV, 'brokers.csv')
        self.assertEqual(result['added'], 2)
        waiting = imports.held(self.state)
        self.assertEqual(len(waiting), 2)
        self.assertTrue(all(self.state['brokers'][e['key']].get('unseen') for e in waiting))
        done = imports.approve(self.state, [result['id']])
        self.assertEqual(len(done['approved']), 2)
        self.assertEqual(imports.held(self.state), [])

    def test_approve_by_name_and_unknown_refused(self):
        imports.take(self.state, self.CSV, 'brokers.csv')
        self.assertEqual(imports.approve(self.state, ['Form Only Co'])['approved'], ['Form Only Co'])
        with self.assertRaises(errors.Oops):
            imports.approve(self.state, ['No Such Co'])

    def test_xlsx_registry_export(self):
        data = xlsx([['Registration Number', 'Full Legal Name', 'Data Broker Email Address', 'Website'],
                     ['1', 'Texas Broker Inc', 'privacy@texasbroker.example.com', 'https://texasbroker.example.com']])
        result = imports.take(self.state, data, 'texas.xlsx')
        self.assertEqual(result['added'], 1)
        self.assertEqual(imports.held(self.state)[0]['email'], 'privacy@texasbroker.example.com')

    def test_no_name_column_refused(self):
        with self.assertRaises(errors.Oops):
            imports.preview(self.state, b'foo,bar\n1,2\n')


class NotifyAndGate(FdbCase):
    def test_digest_is_counts_only(self):
        message = notify.digest({'replies_read': 3, 'held_imports': 2},
                                {'requests': 69, 'by_state': {'sent, waiting': 60}, 'overdue': 1})
        self.assertIn('3 replies read', message)
        self.assertIn('69 requests in all, 60 sent and waiting.', message)
        self.assertNotIn('@', message)

    def test_notify_needs_url_and_known_kind(self):
        self.assertIn('FDB_NOTIFY_URL', notify.send('counts', env={}))
        self.assertIn('ntfy, gotify or webhook',
                      notify.send('counts', env={'FDB_NOTIFY_URL': 'https://example.com', 'FDB_NOTIFY_KIND': 'sms'}))

    def test_notify_webhook_shape(self):
        seen = {}

        class Answer:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, size):
                return b'ok'

        def opener(request, timeout=None):
            seen['url'] = request.full_url
            seen['body'] = json.loads(request.data)
            seen['auth'] = request.headers.get('Authorization')
            return Answer()

        env = {'FDB_NOTIFY_URL': 'https://example.com/hook', 'FDB_NOTIFY_KIND': 'webhook',
               'FDB_NOTIFY_TOKEN': 'token-for-the-run'}
        self.assertEqual(notify.send('3 replies read.', env=env, opener=opener), '')
        self.assertEqual(seen['body'], {'title': notify.TITLE, 'message': '3 replies read.'})
        self.assertEqual(seen['auth'], 'Bearer token-for-the-run')

    def test_agent_send_dry_run_by_default(self):
        scope = agentgate.send_scope([{'ref': 'req-1', 'to': 'privacy@example.com'}], 20, 'dedicated@example.com')
        gate = agentgate.require_approval(scope)
        self.assertTrue(gate['dry_run'])
        self.assertEqual(gate['sent'], 0)

    def test_agent_send_needs_approval_for_exact_count(self):
        scope = agentgate.send_scope([{'ref': 'req-1', 'to': 'privacy@example.com'}] * 3, 20, 'dedicated@example.com')
        with self.assertRaises(errors.Oops):
            agentgate.require_approval(scope, dry_run=False, env={})
        with self.assertRaises(errors.Oops):  # a stale approval for another count does not cover this batch
            agentgate.require_approval(scope, dry_run=False, env={agentgate.APPROVED_ENV: '20'})
        gate = agentgate.require_approval(scope, dry_run=False, env={agentgate.APPROVED_ENV: '3'})
        self.assertFalse(gate['dry_run'])
