from glazewash.register import Inbox
from glazewash.store import Rejected
from support import Case, FORM, item, pages, spec


class TestRegister(Case):
    def test_masked_read_never_turns_into_a_zero(self):
        self.runbook.book.add(spec())
        masked = {**item(0,'trial',0), 'visible':False, 'read':None}
        self.receive('partial', item(0,'standard',0), masked)
        proof = self.runbook.inbox.evidence(FORM)
        self.assertFalse(proof['complete'])
        self.assertEqual(proof['pairs'], [])
        self.assertEqual(proof['pending'][0], {'piece':'piece-0','reason':'head-missing'})
        visible = {**masked, 'visible':True, 'read':0}
        self.receive('opened', visible)
        self.assertEqual(self.runbook.inbox.evidence(FORM)['pairs'][0]['trial'], '0')

    def test_replay_with_reversed_rows_is_idempotent(self):
        run = self.runbook
        run.book.add(spec())
        packet = pages()[0]
        first = run.inbox.receive(FORM,packet)
        replay = run.inbox.receive(FORM,{**packet,'readings':list(reversed(packet['readings']))})
        self.assertFalse(first['replayed'])
        self.assertTrue(replay['replayed'])
        coverage = run.inbox.deliveries(FORM)
        self.assertEqual(len(coverage['counts']), 1)
        with self.assertRaises(Rejected):
            run.inbox.receive(FORM,{**packet,'readings':[]})

    def test_repeat_physical_readings_do_not_change_proof(self):
        stable = self.runbook.proof()
        packet = pages()[0]
        self.receive('another-page', *packet['readings'], *packet['readings'])
        proof = self.runbook.inbox.evidence(FORM)
        self.assertEqual(proof, stable)
        self.assertEqual(len(proof['pairs']), 4)
        omission = self.runbook.inbox.without(FORM,'another-page')
        self.assertTrue(omission['ready'])
        self.assertEqual(proof['pairs'][0]['standard'], '0')

    def test_conflicting_highest_revision_requires_new_evidence(self):
        stable = self.runbook.proof()
        self.receive('two', item(0,'trial',1,2), item(0,'trial',2,2))
        broken = self.runbook.inbox.evidence(FORM)
        self.assertEqual(broken['pending'], [{'piece':'piece-0','reason':'revision-conflict'}])
        self.receive('older', item(0,'trial',0,1))
        self.assertEqual(self.runbook.inbox.evidence(FORM), broken)
        self.receive('three', item(0,'trial',0,3))
        fixed = self.runbook.inbox.evidence(FORM)
        self.assertTrue(fixed['complete'])
        self.assertNotEqual(fixed['seal'], stable['seal'])
        self.assertEqual(fixed['pairs'][0]['revisions'], [1,3])

    def test_shared_physical_strip_breaks_independence(self):
        self.runbook.proof()
        shared = {**item(0,'trial',0,2), 'strip':'standard-0'}
        self.receive('same-strip', shared)
        proof = self.runbook.inbox.evidence(FORM)
        self.assertEqual(proof['pending'], [{'piece':'piece-0','reason':'shared-strip'}])
        self.receive('fresh-strip', item(0,'trial',0,3))
        live = self.runbook.inbox.evidence(FORM)
        self.assertTrue(live['complete'])
        self.assertEqual(live['pairs'][0]['strips'], ['standard-0','trial-0'])

    def test_ineligible_reading_does_not_commit_any_of_page(self):
        run = self.runbook
        before = run.proof()
        valid = item(0,'trial',3,7)
        foreign = {**valid, 'piece':'alien'}
        with self.assertRaisesRegex(Rejected, 'enrolled'):
            self.receive('mixed', valid, foreign)
        cold = Inbox(run.first)
        self.assertEqual(cold.evidence(FORM), before)
        self.assertNotIn('mixed', [r['delivery'] for r in cold.deliveries(FORM)['counts']])
        self.assertNotIn('mixed', [r['delivery'] for r in cold.lineage(FORM,'piece-0')['sources']])

    def test_preview_reports_but_does_not_store_new_evidence(self):
        baseline = self.runbook.proof()
        proposed = {'delivery':'preview','readings':[item(0,'trial',3,8)]}
        view = self.runbook.inbox.with_preview(FORM,proposed)
        self.assertEqual(view['before'], baseline['seal'])
        self.assertNotEqual(view['after'], baseline['seal'])
        self.assertEqual(self.runbook.inbox.evidence(FORM), baseline)
        self.receive('preview', *proposed['readings'])
        self.assertEqual(self.runbook.inbox.evidence(FORM)['seal'], view['after'])
