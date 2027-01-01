"""Agent layer: case memory, explain-why approvals, egress ledger, pipeline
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
        assert overview['name'] == 'F*ck The Data Brokers' and overview['rechecks_due'] == 1


if __name__ == '__main__':
    unittest.main()


class BrokerBaneMore(unittest.TestCase):
    def test_record_reply_confirmed_needs_evidence(self):
        from fuck_data_brokers import brokerbane as bb
        st = state()
        with self.assertRaises(errors.Oops):
            bb.record_reply(st, 'req-2', 'confirmed', 'ok')
        done = bb.record_reply(st, 'req-2', 'confirmed',
                               'deletion and opt-out successfully processed, suppression list added')
        assert done['state'] == 'done' and st['requests']['req-2']['settled_at']
        assert bb.pipeline(st)['counts']['confirmed'] == 2
        assert 'successfully processed' in bb.search_memory(st, 'Late Co processed')['facts'][0]['text']

    def test_form_queue_and_digest(self):
        from fuck_data_brokers import brokerbane as bb
        st = state()
        st['brokers']['formonly'] = {'name': 'Form Only Co', 'email': '', 'page': 'https://example.com/privacy'}
        queue = bb.form_queue(st)
        assert queue['count'] == 2 and queue['rows'][0]['ref'] == 'req-3'
        assert 'identity document' in queue['hard_stops']
        digest = bb.daily_digest(st)
        assert 'OVERDUE Late Co' in digest['text'] and digest['form_queue'] == 2

    def test_ag_packet_readiness(self):
        from fuck_data_brokers import brokerbane as bb
        st = state()
        packet = bb.ag_packet(st, 'req-2')
        assert packet['checks'][0]['ok'] and not packet['ready']  # appeal window still open
        assert 'texasattorneygeneral' in packet['file_at']

    def test_backup_restore_preview_and_tamper(self):
        from fuck_data_brokers import brokerbane as bb
        st = state()
        bundle = bb.backup_bundle(st)
        preview = bb.restore_preview(bundle, st)
        assert preview['ok'] and preview['counts']['requests'] == 3 and preview['request_delta'] == 0
        bundle['state']['requests'] = {}
        with self.assertRaises(errors.Oops):
            bb.restore_preview(bundle, st)

    def test_gui_renders_texas_pipeline_egress_memory(self):
        from fuck_data_brokers import bane_gui, brokerbane as bb
        st = state()
        bb.record_egress(st, 'letter', to='privacy@late.example', ref='req-2', why='approved')
        home = bane_gui.render(st)
        assert 'F*ck The Data Brokers' in home and 'BrokerBane' not in home and 'Texas' in home and 'tx_541' in home and 'Place: <b>Texas</b>' in home
        assert 'Egress ledger' in bane_gui.render(st, 'egress')
        assert 'Late Co' in bane_gui.render(st, 'memory', 'Late')
        assert bane_gui.api(st, '/api/digest')['pipeline_counts']['overdue'] == 1
        assert bane_gui.api(st, '/api/nope') is None

    def test_gui_server_token_and_read_only(self):
        import threading, urllib.request, urllib.error
        from fuck_data_brokers import bane_gui
        server = bane_gui.make_server(state, '127.0.0.1', 0, token='test-token')
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen('http://127.0.0.1:' + str(port) + '/', timeout=5)
            assert caught.exception.code == 401
            req = urllib.request.Request('http://127.0.0.1:' + str(port) + '/api/texas',
                                         headers={'X-BrokerBane-Token': 'test-token'})
            import json
            data = json.load(urllib.request.urlopen(req, timeout=5))
            assert data['law'] == 'tx_541' and data['texas_supported']
        finally:
            server.shutdown(); server.server_close()

    def test_ssh_sync_mailbox_helpers_print_only(self):
        from fuck_data_brokers import brokerbane as bb
        ssh = bb.ssh_helper('mac-mini', 'person')
        assert ssh['target'] == 'person@mac-mini'
        assert any('chmod 600' in line for line in ssh['setup'])
        assert any('funnel' in line.lower() for line in ssh['tailscale'])
        assert 'One writer' in bb.sync_plan()['rule']
        wizard = bb.mailbox_wizard()
        assert any('reply-only' in step for step in wizard['steps'])


class BrokerBaneCombinedGui(unittest.TestCase):
    def test_aes_views_combined_read_only(self):
        from fuck_data_brokers import bane_gui, brokerbane as bb
        st = state()
        st['requests']['req-1']['answers'] = [
            {'kind': 'done', 'day': '2026-12-29',
             'evidence': 'deletion successfully processed, suppression added'}]
        bb.add_agent_task(st, 'Deploy GUI', scope='Mac mini GUI')
        for view, needle in [('people', 'Test Person'), ('settings', 'never in this page'),
                             ('letters', 'Late Co'), ('replies', 'successfully processed'),
                             ('requests', 'Fresh Co'), ('chase', 'overdue'),
                             ('agent', 'Deploy GUI'), ('exposure', 'spokeo.com'),
                             ('evidence', 'Evidence'), ('home', 'Pipeline'),
                             ('forms', 'Form queue'), ('egress', 'Egress'),
                             ('memory', 'Case memory'), ('digest', 'Daily digest')]:
            page = bane_gui.render(st, view)
            assert needle in page, view
            assert 'Texas' in page and 'tx_541' in page, view
        scam_page = bane_gui.render(st, 'scam', 'URGENT paypal http://paypal-secure.xyz/login')
        assert 'Scam check' in scam_page and 'Nothing was visited' in scam_page
        for route in ('/api/people', '/api/settings', '/api/letters', '/api/replies',
                      '/api/requests', '/api/chase', '/api/agent', '/api/exposure',
                      '/api/evidence'):
            assert bane_gui.api(st, route) is not None, route
        assert bane_gui.api(st, '/api/scam', 'urgent gift card')['signs']
        assert bb.chase_view(st)['overdue'][0]['ref'] == 'req-2'
        assert bb.evidence_view(st, 'req-1')['found']
        assert not bb.evidence_view(st, 'req-nope')['found']


class BrokerBaneUnslop(unittest.TestCase):
    """Unslop pass: urgent first, five primary nav items, labeled tables."""

    def test_home_leads_with_needs_you_and_plain_counts(self):
        from fuck_data_brokers import bane_gui
        home = bane_gui.render(state())
        assert home.index('Needs you') < home.index('<h2>Pipeline</h2>')
        assert 'Late Co' in home.split('<h2>Pipeline</h2>')[0]
        assert 'class=dot' not in home and 'pill' not in home
        assert 'lang=en' in home and '<title>Overview' in home

    def test_nav_primary_five_more_disclosure(self):
        from fuck_data_brokers import bane_gui
        home = bane_gui.render(state())
        nav = home.split('<nav')[1].split('</nav>')[0]
        assert nav.count('<a href') == 16  # nothing removed, just grouped
        assert '<details class=more><summary>More</summary>' in nav
        assert nav.index('Chase') < nav.index('More')

    def test_tables_labeled_and_unknown_not_blank(self):
        from fuck_data_brokers import bane_gui
        page = bane_gui.render(state(), 'requests')
        assert 'data-label="Company"' in page and 'scope=col' in page
        assert '>Unknown<' in page
        assert '<label for=q>' in page and 'placeholder' not in page
