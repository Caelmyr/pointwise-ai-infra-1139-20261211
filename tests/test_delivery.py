from concurrent.futures import ThreadPoolExecutor
import sqlite3
from glazewash.delivery import Shop
from glazewash.store import Rejected
from support import Case, FORM, press, shim


class TestDelivery(Case):
    def test_cold_replay_of_success_counts_once(self):
        run = self.runbook
        run.ready()
        payload = press('joined',['left','right'],True)
        result = run.shop.execute('print',payload)
        reopened = Shop(run.second)
        self.assertEqual(reopened.execute('print',payload), result)
        self.assertEqual(reopened.receipt(FORM,'joined'), result)
        self.assertEqual(reopened.usage(FORM)['impressions'], 1)
        self.assertEqual(len(reopened.events(FORM)['events']), 1)

    def test_ref_cannot_cross_action_types(self):
        run = self.runbook
        run.ready()
        old = run.shop.execute('shim',shim('unique','right','raised'))
        with self.assertRaisesRegex(Rejected, 'reference'):
            run.shop.execute('print',press('unique',['right']))
        self.assertEqual(run.shop.receipt(FORM,'unique'), old)
        self.assertEqual(run.table.view(FORM)['passes'], 0)
        self.assertEqual(run.table.view(FORM)['shims']['right'], 'raised')

    def test_already_printed_window_holds_full_request(self):
        run = self.runbook
        run.ready()
        run.shop.execute('print',press('used',['left']))
        blocked = press('blocked',['right','left'],True)
        held = run.shop.execute('print',blocked)
        self.assertEqual(held['state'], 'already-printed')
        self.assertEqual(held['after'], held['before'])
        self.assertEqual(held['after']['printed'], ['left'])
        admitted = run.shop.execute('print',press('remaining',['right']))
        self.assertEqual(admitted['state'], 'printed')
        self.assertEqual(run.shop.execute('print',blocked), held)

    def test_ledger_write_error_rolls_back_physical_update(self):
        run = self.runbook
        run.ready()
        before = run.table.view(FORM)
        with run.shop.ledger.transaction(write=True) as db:
            db.execute("CREATE TRIGGER blocked BEFORE INSERT ON ledger BEGIN SELECT RAISE(ABORT,'jam'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'jam'):
            run.shop.execute('print',press('reused',['left']))
        self.assertEqual(run.table.view(FORM), before)
        self.assertEqual(run.shop.events(FORM)['events'], [])
        with run.shop.ledger.transaction(write=True) as db:
            db.execute('DROP TRIGGER blocked')
        self.assertEqual(run.shop.execute('print',press('reused',['left']))['state'], 'printed')

    def test_simultaneous_windows_are_consumed_at_most_once(self):
        run = self.runbook
        run.ready()
        refs = ('first','second')
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda ref:Shop(run.second).execute('print',press(ref,['left'])),refs))
        self.assertCountEqual([r['state'] for r in outcomes], ['printed','already-printed'])
        self.assertEqual(run.table.view(FORM)['passes'], 1)
        self.assertEqual(run.shop.usage(FORM)['spent'], 1)
        self.assertTrue(run.shop.continuity(FORM)['sound'])

    def test_journal_cursor_recovers_every_machine_action(self):
        run = self.runbook
        run.ready()
        first = run.shop.execute('print',press('z',['left']))
        second = run.shop.execute('shim',shim('a','right','raised'))
        cold = Shop(run.second)
        page = cold.page(FORM,0,1)
        following = cold.page(FORM,page['next'],1)
        tail = cold.page(FORM,following['next'],3)
        self.assertEqual(page['receipts'][0]['receipt'], first)
        self.assertEqual(following['receipts'][0]['receipt'], second)
        self.assertEqual(tail['receipts'], [])
        self.assertEqual(tail['next'], following['next'])

    def test_receipt_comparison_keeps_shim_only_side_effect(self):
        run = self.runbook
        run.ready()
        run.shop.execute('print',press('early',['left']))
        run.shop.execute('shim',shim('middle','right','raised'))
        delta = run.shop.compare_receipts(FORM,'early','middle')
        self.assertTrue(delta['same_permit'])
        self.assertEqual(delta['additional_passes'], 0)
        self.assertEqual(delta['changed_shims'], ['right'])
        self.assertEqual(delta['new_windows'], [])
        self.assertTrue(run.shop.continuity(FORM)['sound'])

    def test_distinct_single_pass_requests_use_two_impressions(self):
        run = self.runbook
        run.ready()
        run.shop.execute('print',press('first',['left']))
        run.shop.execute('print',press('second',['right']))
        serial = run.shop.impressions(FORM)
        self.assertEqual(serial['passes'], 2)
        self.assertEqual(serial['distinct_windows'], 2)
        self.assertEqual([(x['first'],x['after']) for x in serial['entries']], [(0,1),(1,2)])
        for impression in serial['entries']:
            self.assertEqual(impression['plates'], ['trial'])
