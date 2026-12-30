"""Fork ideas round two: progress/deadlines, printable record, complaint
dossier, listing checklist, offline scam check, exact-text approval."""

import unittest

from fuck_data_brokers import agentgate, clock, report, scam


def state():
    now = clock.now()
    return {'profile': {'name': 'Test Person', 'email': 'test@example.com'},
            'brokers': {'spokeo': {'name': 'Spokeo', 'email': 'privacy@spokeo.example'},
                        'late': {'name': 'Late Co', 'email': 'privacy@late.example'},
                        'fresh': {'name': 'Fresh Co', 'email': 'privacy@fresh.example'}},
            'requests': {
                'req-1': {'ref': 'req-1', 'broker': 'spokeo', 'law': 'tx', 'state': 'done',
                          'sent_at': now - 50 * clock.DAY, 'due_at': now - 5 * clock.DAY,
                          'answers': [], 'log': ['sent', 'they confirmed deletion']},
                'req-2': {'ref': 'req-2', 'broker': 'late', 'law': 'tx', 'state': 'sent',
                          'sent_at': now - 60 * clock.DAY, 'due_at': now - 15 * clock.DAY,
                          'answers': [], 'log': ['sent']},
                'req-3': {'ref': 'req-3', 'broker': 'fresh', 'law': 'tx', 'state': 'suppressed',
                          'sent_at': now - 10 * clock.DAY, 'due_at': now + 35 * clock.DAY,
                          'answers': [], 'log': ['opted out']}}}


class ReportScam(unittest.TestCase):
    def test_progress_counts_honestly(self):
        done = report.progress(state(), per_day=10)
        assert done['confirmed_deleted'] == 1
        assert done['opted_out_unconfirmed'] == 1  # partial erasure does not close it
        assert done['overdue'] == 1 and done['not_yet_requested'] == 0


    def test_deadlines_overdue_first(self):
        due = report.deadlines(state())
        assert [row['ref'] for row in due['overdue']] == ['req-2']
        assert due['next_due']['ref'] == 'req-2'


    def test_record_text_and_hide(self):
        text = report.record_text(state(), 'req-1')
        assert 'Spokeo' in text and 'not a deletion' in text
        hidden = report.record_text(state(), hide=True)
        assert 'Spokeo' not in hidden and 'Late Co' not in hidden
        assert '<pre>' in report.record_html(state(), 'req-1')


    def test_complaint_dossier(self):
        text = report.complaint_dossier(state(), 'req-2')
        assert 'Late Co' in text and 'due' in text


    def test_listing_checklist_and_note(self):
        st = state()
        rows = report.listing_checklist(st)['sites']
        assert any(row['site'] == 'spokeo.com' and row['request_sent_to'] == 'Spokeo' for row in rows)
        report.note_listing(st, 'spokeo.com', 'gone')
        assert report.listing_checklist(st)['sites'][1]['last_seen'] == 'gone'


    def test_scam_offline_signs(self):
        done = scam.check('URGENT: your PayPal account suspended, verify your password at https://paypal-secure.xyz/login')
        assert len(done['signs']) >= 2 and 'scam' in done['verdict']
        clean = scam.check('See you at lunch, menu at https://example.com/menu')
        assert clean['signs'] == []


    def test_exact_text_fingerprint_approval(self):
        queue = [{'to': 'a@example.com', 'subject': 'Delete me', 'body': 'Please delete.', 'ref': 'req-1'}]
        scope = agentgate.send_scope(queue, 10, 'me@example.com')
        assert agentgate.approved(scope, {agentgate.APPROVED_ENV: scope['fingerprint']}, ask=False)
        edited = agentgate.send_scope([dict(queue[0], body='Please delete everything.')], 10, 'me@example.com')
        assert edited['fingerprint'] != scope['fingerprint']
        assert not agentgate.approved(edited, {agentgate.APPROVED_ENV: scope['fingerprint']}, ask=False)


if __name__ == '__main__':
    unittest.main()
