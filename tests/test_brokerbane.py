"""BrokerBane: case memory, explain-why approvals, egress ledger, pipeline
board, listing verification hooks, suppression rechecks, Texas GUI contract."""

import unittest

from fuck_data_brokers import brokerbane, clock, errors


def state():
    now = clock.now()
    return {'profile': {'name': 'Test Person', 'email': 'test@example.com',
                        'place': 'texas', 'city': 'Austin', 'region': 'Texas'},
            'brokers': {'spokeo': {'name': 'Spokeo', 'email': 'privacy@spokeo.example'},
                        'late': {'name': 'Late Co', 'email': 'privacy@late.example'},
                        'fresh': {'name': 'Fresh Co', 'email': 'privacy@fresh.example'},
                        'unasked': {'name': 'Unasked Co', 'email': 'privacy@unasked.example'}},
            'requests': {
                'req-1': {'ref': 'req-1', 'broker': 'spokeo', 'law': 'tx_541', 'state': 'done',
                          'sent_at': now - 90 * clock.DAY, 'due_at': now - 45 * clock.DAY,
                          'answers': [], 'log': ['sent', 'they confirmed deletion']},
                'req-2': {'ref': 'req-2', 'broker': 'late', 'law': 'tx_541', 'state': 'sent',
                          'sent_at': now - 60 * clock.DAY, 'due_at': now - 15 * clock.DAY,
                          'appeal_at': now - 10 * clock.DAY, 'answers': [], 'log': ['sent']},
                'req-3': {'ref': 'req-3', 'broker': 'fresh', 'law': 'tx_541', 'state': 'form',
                          'sent_at': now - 10 * clock.DAY, 'due_at': now + 35 * clock.DAY,
                          'answers': [], 'log': ['they want their form']}}}


class BrokerBane(unittest.TestCase):
    def test_case_memory_plain_words_and_derived(self):
        st = state()
        brokerbane.add_fact(st, 'Spokeo confirmed deletion, suppression list added.', 'req-1')
        brokerbane.add_fact(st, 'Spokeo confirmed deletion, suppression list added.', 'req-1')
        assert len(st['case_memory']) == 1  # same fact stored once
        found = brokerbane.search_memory(st, 'spokeo deletion')
        assert 'suppression' in found['facts'][0]['text']
        derived = brokerbane.search_memory(st, 'Late Co overdue due')
        assert any('req-2' in fact['text'] for fact in derived['facts'])
        with self.assertRaises(errors.Oops):
            brokerbane.add_fact(st, 'orphan fact', 'req-nope')

    def test_approval_card_explains_why_and_defaults_pause(self):
        card = brokerbane.approval_card(
            {'count': 2, 'from': 'me@example.com', 'to': ['a@example.com'],
             'refs': ['req-1'], 'fingerprint': 'abc123'})
        assert card['default'] == 'pause'
        assert [choice['mode'] for choice in card['choices']] == ['approve', 'pause', 'decide_later']
        assert 'No identity document' in card['what_leaves'] and card['why']

    def test_egress_ledger_hash_chain_and_tamper(self):
        st = state()
        brokerbane.record_egress(st, 'letter', to='privacy@spokeo.example', ref='req-1', why='approved send')
        brokerbane.record_egress(st, 'registry_refresh', host='registry.example', size=1234)
        done = brokerbane.egress(st)
        assert done['chain_ok'] and done['by_kind'] == {'letter': 1, 'registry_refresh': 1}
        assert done['total_bytes'] == 1234
        st['egress_ledger'][0]['to'] = 'someone-else@example.com'
        assert not brokerbane.verify_ledger(st)

    def test_broker_list_diff_previews_email_changes(self):
        diff = brokerbane.broker_list_diff(
            {'a': {'name': 'A Co', 'email': 'old@example.com'}, 'gone': {'name': 'Gone', 'email': ''}},
            {'a': {'name': 'A Co', 'email': 'new@example.com'}, 'b': {'name': 'B Co', 'email': ''}})
        assert diff['counts'] == {'added': 1, 'removed': 1, 'email_changed': 1}
        assert diff['email_changed'][0]['was'] == 'old@example.com'

    def test_pipeline_columns_and_clocks(self):
        board = brokerbane.pipeline(state())
        assert board['counts']['confirmed'] == 1
        assert board['counts']['overdue'] == 1
        assert board['counts']['form_needed'] == 1
        assert board['counts']['not_asked'] == 1
        late = board['columns']['overdue'][0]
        assert late['company'] == 'Late Co' and late['days_left'] < 0 and late['appeal_due']

    def test_listing_verification_hook_contract(self):
        st = state()
        plan = brokerbane.verification_plan(st)
        assert plan['due'] == len(plan['sites'])
        assert all('submit nothing' in row['hook'] for row in plan['sites'])
        brokerbane.note_verification(st, 'spokeo.com', 'gone', evidence='checked by hand')
        assert brokerbane.verification_plan(st)['due'] == len(plan['sites']) - 1
        assert st['egress_ledger'][-1]['kind'] == 'listing_check'

    def test_suppression_recheck_due_and_relisted(self):
        st = state()
        queue = brokerbane.recheck_queue(st)
        assert [row['ref'] for row in queue['due_now']] == ['req-1']
        done = brokerbane.mark_recheck(st, 'req-1', 'found')
        assert done['relisted'] and st['requests']['req-1']['relisted']
        assert brokerbane.pipeline(st)['counts']['replied'] == 1
        gone = brokerbane.mark_recheck(st, 'req-1', 'gone')
        assert not gone['relisted']
        assert brokerbane.recheck_queue(st)['due_now'] == []

    def test_footprint_and_agent_task_evidence(self):
        st = state()
        done = brokerbane.footprint_proposals(
            st, ['news@spokeo.example', 'a@newservice.example', 'b@newservice.example'])
        assert done['proposals'][0] == {'domain': 'newservice.example', 'messages': 2}
        task = brokerbane.add_agent_task(st, 'Check listings', scope='read only')
        with self.assertRaises(errors.Oops):
            brokerbane.close_agent_task(st, task['id'], '')
        closed = brokerbane.close_agent_task(st, task['id'], 'checked 3 sites, all gone')
        assert closed['state'] == 'done'

    def test_texas_gui_contract(self):
        texas = brokerbane.texas_gui_status(state())
        assert texas['place_known'] and texas['law'] == 'tx_541'
        assert texas['texas_supported'] and texas['answer_days'] == 45
        assert texas['appeal_days'] == 60 and 'Attorney General' in texas['regulator']
        overview = brokerbane.overview(state())
        assert overview['name'] == 'BrokerBane' and overview['rechecks_due'] == 1


if __name__ == '__main__':
    unittest.main()
