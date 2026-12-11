"""Acceptance regressions for whole-band calibration and same-plate joins."""
from glazewash.authorization import Permits
from glazewash.delivery import Shop
from glazewash.http import server
from glazewash.loss import LossDesk
from glazewash.press import Table
from glazewash.press.meter import loss_meter
from glazewash.store import read
from support import Case, press, shim


class TestWearDefinition(Case):
    def test_worked_example_thickness_12_tolerance_9(self):
        observed = loss_meter([12], 9)
        self.assertEqual(observed['station_removed'], ['3'])
        self.assertEqual(observed['removed'], '3')
        self.assertEqual(observed['wear'], '9')
        # Thickness at or below tolerance erases nothing and contributes zero wear.
        self.assertEqual(loss_meter([9, 0], 9)['station_removed'], ['0', '0'])
        self.assertEqual(loss_meter([9, 0], 9)['wear'], '0')


F1_OLD = [1, 1, 1, 1, 1, 6]
F1_NEW = [0, 0, 0, 0, 4, 5]
F2_OLD = [0, 0, 4, 4, 5]
F2_NEW = [2, 2, 2, 3, 6]


def band_form(form, old, new, bands, windows):
    return {
        'id': form,
        'witnesses': [f'p{i}' for i in range(len(old))],
        'bands': [{'id': name, 'lo': lo, 'hi': hi} for name, lo, hi in bands],
        'windows': [{'id': wid, 'ceiling': ceiling, 'shims': shims,
                     'standard': list(old), 'trial': list(new)}
                    for wid, ceiling, shims in windows],
    }


def proof_fixture(case, form, old, new, spec):
    run = case.runbook
    run.book.add(spec)
    rows = []
    for i, (before, after) in enumerate(zip(old, new)):
        rows.append({'piece': f'p{i}', 'head': 'standard', 'strip': f's-{i}',
                     'revision': 1, 'read': before, 'visible': True})
        rows.append({'piece': f'p{i}', 'head': 'trial', 'strip': f't-{i}',
                     'revision': 1, 'read': after, 'visible': True})
    run.inbox.receive(form, {'delivery': 'east', 'readings': rows[::2]})
    run.inbox.receive(form, {'delivery': 'west', 'readings': rows[1::2]})


class TestWholeBandCalibration(Case):
    def test_endpoint_tie_hides_midband_regression(self):
        spec = band_form('f1-band', F1_OLD, F1_NEW, [('band01', 0, 1)],
                         [('win34', '3/4', {'flat': 0})])
        proof_fixture(self, 'f1-band', F1_OLD, F1_NEW, spec)
        report = LossDesk(self.runbook.first).audit('f1-band')
        band = report['bands'][0]
        self.assertEqual(band['rule'], 'whole-closed-band')
        self.assertFalse(band['eligible'])
        self.assertEqual(band['lo_difference'], '0')
        self.assertEqual(band['hi_difference'], '0')
        self.assertEqual(band['worst_tolerance'], '1/2')
        self.assertEqual(band['worst_difference'], '1/6')
        self.assertEqual([(p['tolerance'], p['difference']) for p in band['points']],
                         [('0', '0'), ('1/2', '1/6'), ('1', '0')])
        # The signed separate permit therefore carries no approved band and
        # the press falls back to the old plate at tolerance 3/4.
        permit = self.runbook.desk.issue('f1-band', 'separate')
        self.assertEqual(permit['approved'], [])
        self.runbook.desk.export('f1-band', self.runbook.file)
        self.runbook.press_desk.install(read(self.runbook.file))
        self.runbook.table.mount({'form': 'f1-band', 'shims': {'win34': 'flat'}})
        receipt = self.runbook.shop.execute('print', press('press-3-4', ['win34'], form='f1-band'))
        sheet = receipt['sheets'][0]
        self.assertEqual(receipt['state'], 'printed')
        self.assertEqual(sheet['backing'], 'standard')
        self.assertEqual(sheet['limit'], '3/4')
        self.assertEqual(sheet['station_removed'],
                         ['1/4', '1/4', '1/4', '1/4', '1/4', '21/4'])
        self.assertEqual(sheet['removed'], '13/2')
        self.assertEqual(sheet['wear'], '223/8')

    def test_two_band_fixture_splits_verdicts(self):
        spec = band_form('f2-mix', F2_OLD, F2_NEW, [('b1', 1, 2), ('b2', 4, 5)],
                         [('low', 2, {'flat': 0}), ('high', 4, {'flat': 0})])
        proof_fixture(self, 'f2-mix', F2_OLD, F2_NEW, spec)
        bands = {row['id']: row for row in LossDesk(self.runbook.first).audit('f2-mix')['bands']}
        self.assertTrue(bands['b1']['eligible'])
        self.assertEqual(bands['b1']['worst_difference'], '0')
        self.assertEqual(bands['b1']['worst_tolerance'], '2')
        self.assertFalse(bands['b2']['eligible'])
        self.assertEqual(bands['b2']['worst_tolerance'], '4')
        self.assertEqual(bands['b2']['worst_difference'], '3/5')
        self.assertEqual(self.runbook.desk.issue('f2-mix', 'separate')['approved'], ['b1'])


class TestMixedPlateJoinPending(Case):
    def setUp(self):
        super().setUp()
        self.form = 'f2-mix'
        self.spec = band_form(self.form, F2_OLD, F2_NEW, [('b1', 1, 2), ('b2', 4, 5)],
                             [('low', 2, {'flat': 0}), ('high', 4, {'flat': 0})])
        proof_fixture(self, self.form, F2_OLD, F2_NEW, self.spec)
        self.runbook.desk.issue(self.form, 'separate')
        self.runbook.desk.export(self.form, self.runbook.file)
        self.runbook.press_desk.install(read(self.runbook.file))
        self.runbook.table.mount({'form': self.form, 'shims': {'low': 'flat', 'high': 'flat'}})

    def test_mixed_join_is_suspended_and_split_delivery_completes(self):
        joined = press('join-mixed', ['low', 'high'], True, form=self.form)
        held = self.runbook.shop.execute('print', joined)
        self.assertEqual(held['state'], 'pending')
        self.assertEqual(held['reason'], 'mixed-backing-join')
        self.assertEqual(held['backings'], ['standard', 'trial'])
        self.assertEqual([(row['window'], row['backing'], row['limit']) for row in held['plan']],
                         [('low', 'trial', '2'), ('high', 'standard', '4')])
        # Nothing physical was consumed.
        view = self.runbook.table.view(self.form)
        self.assertEqual(view['passes'], 0)
        self.assertEqual(view['printed'], {})
        # The suspended receipt is readable from a reopened ledger and the
        # original request number replays the same receipt.
        cold = Shop(self.runbook.second)
        self.assertEqual(cold.receipt(self.form, 'join-mixed'), held)
        self.assertEqual(cold.execute('print', joined), held)
        self.assertIn('join-mixed', self.runbook.shop.review(self.form)['held'])
        # Later per-window requests deliver with the band-correct plates.
        low = self.runbook.shop.execute('print', press('low-go', ['low'], form=self.form))
        self.assertEqual(low['sheets'][0]['backing'], 'trial')
        self.assertEqual(low['sheets'][0]['station_removed'], ['0', '0', '0', '1', '4'])
        self.assertEqual(low['sheets'][0]['removed'], '5')
        self.assertEqual(low['sheets'][0]['wear'], '17')
        high = self.runbook.shop.execute('print', press('high-go', ['high'], form=self.form))
        self.assertEqual(high['sheets'][0]['backing'], 'standard')
        self.assertEqual(high['sheets'][0]['station_removed'], ['0', '0', '0', '0', '1'])
        self.assertEqual(high['sheets'][0]['removed'], '1')
        self.assertEqual(high['sheets'][0]['wear'], '1')
        usage = cold.usage(self.form)
        self.assertEqual(usage['impressions'], 2)
        self.assertEqual(usage['spent'], 2)
        self.assertEqual(usage['by_backing'], {'standard': '1', 'trial': '5'})
        # The pending join still replays and never became an impression.
        self.assertEqual(cold.execute('print', joined), held)
        self.assertEqual(cold.usage(self.form)['impressions'], 2)

    def test_uniform_old_join_runs_one_impression(self):
        # Isolated conservative policy: a second work order with a uniform
        # permit whose bands are not all certified keeps one old plate for
        # the whole joined sheet, delivered into its own press ledger.
        form = 'f2-join'
        spec = band_form(form, F2_OLD, F2_NEW, [('b1', 1, 2), ('b2', 4, 5)],
                         [('low', 2, {'flat': 0}), ('high', 4, {'flat': 0})])
        proof_fixture(self, form, F2_OLD, F2_NEW, spec)
        desk = Permits(self.runbook.first)
        ticket = desk.issue(form, 'uniform')
        self.assertEqual(ticket['approved'], [])
        path = self.root / 'uniform.json'
        desk.export(form, path)
        press_room = self.root / 'join-press'
        Permits(press_room).install(read(path))
        Table(press_room).mount({'form': form, 'shims': {'low': 'flat', 'high': 'flat'}})
        done = Shop(press_room).execute('print', press('join-old', ['low', 'high'], True, form=form))
        self.assertEqual(done['state'], 'printed')
        self.assertEqual(done['passes_used'], 1)
        self.assertEqual([row['backing'] for row in done['sheets']], ['standard', 'standard'])
        self.assertEqual([row['removed'] for row in done['sheets']], ['7', '1'])
        material = Table(press_room).material(form)
        self.assertEqual(material['passes'], 1)
        self.assertEqual(material['removed'], '8')
        self.assertEqual(material['trial_windows'], 0)


class TestShimRestartSelection(Case):
    def test_shim_moves_live_tolerance_and_cold_shop_continues(self):
        form = 'f2-shim'
        spec = band_form(form, F2_OLD, F2_NEW, [('b1', 1, 2), ('b2', 4, 5)],
                        [('left', 1, {'flat': 0}),
                         ('right', 2, {'flat': 0, 'raised': 3})])
        proof_fixture(self, form, F2_OLD, F2_NEW, spec)
        run = self.runbook
        run.desk.issue(form, 'separate')
        run.desk.export(form, run.file)
        run.press_desk.install(read(run.file))
        run.table.mount({'form': form, 'shims': {'left': 'flat', 'right': 'flat'}})
        left = run.shop.execute('print', press('left-first', ['left'], form=form))
        self.assertEqual(left['sheets'][0]['backing'], 'trial')
        self.assertEqual(left['sheets'][0]['limit'], '1')
        self.assertEqual(left['sheets'][0]['station_removed'], ['1', '1', '1', '2', '5'])
        change = run.shop.execute('shim', shim('right-raise', 'right', 'raised', form=form))
        self.assertEqual(change['before_tolerance'], '2')
        self.assertEqual(change['after_tolerance'], '5')
        # A brand-new shop/table instance (service restart) reads the persisted
        # shim state and selects against the measured working tolerance.
        cold_shop = Shop(run.second)
        cold_table = Table(run.second)
        meter = cold_table.actual(form, 'right')
        self.assertEqual(meter['meter']['limit'], '5')
        right = cold_shop.execute('print', press('right-after', ['right'], form=form))
        sheet = right['sheets'][0]
        self.assertEqual(right['state'], 'printed')
        self.assertEqual(sheet['backing'], 'standard')
        self.assertEqual(sheet['limit'], '5')
        self.assertEqual(sheet['station_removed'], ['0', '0', '0', '0', '0'])
        self.assertEqual(sheet['removed'], '0')
        self.assertEqual(sheet['wear'], '0')
        self.assertEqual(right['after']['passes'], 2)
        # Original product and shim receipt survive; original ref resend is a replay.
        self.assertEqual(cold_shop.receipt(form, 'left-first'), left)
        self.assertEqual(cold_shop.receipt(form, 'right-raise'), change)
        self.assertEqual(cold_shop.execute('print', press('right-after', ['right'], form=form)), right)
        self.assertEqual(cold_shop.usage(form)['impressions'], 2)


class TestHttpPendingReceipt(Case):
    def test_http_join_returns_pending_and_receipt_is_readable(self):
        import json
        from threading import Thread
        from urllib.request import Request, urlopen
        form = 'f2-mix-http'
        spec = band_form(form, F2_OLD, F2_NEW, [('b1', 1, 2), ('b2', 4, 5)],
                         [('low', 2, {'flat': 0}), ('high', 4, {'flat': 0})])
        proof_fixture(self, form, F2_OLD, F2_NEW, spec)
        run = self.runbook
        run.desk.issue(form, 'separate')
        run.desk.export(form, run.file)
        run.press_desk.install(read(run.file))
        run.table.mount({'form': form, 'shims': {'low': 'flat', 'high': 'flat'}})
        with server(run.second, '127.0.0.1', 0) as http:
            worker = Thread(target=http.serve_forever, kwargs={'poll_interval': .005})
            worker.start()
            try:
                base = f'http://127.0.0.1:{http.server_port}'
                body = json.dumps(press('join-http', ['low', 'high'], True, form=form)).encode()
                with urlopen(Request(base + '/print', data=body), timeout=3) as resp:
                    held = json.load(resp)
                self.assertEqual(held['state'], 'pending')
                with urlopen(f'{base}/receipt/{form}/join-http', timeout=3) as resp:
                    self.assertEqual(json.load(resp)['state'], 'pending')
                meter = json.load(urlopen(f'{base}/meter/{form}/high', timeout=3))
                self.assertEqual(meter['meter']['limit'], '4')
            finally:
                http.shutdown()
                worker.join(timeout=2)
        self.assertEqual(run.table.view(form)['passes'], 0)
