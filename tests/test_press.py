from glazewash.press import Table
from glazewash.press.meter import loss_meter
from glazewash.store import Rejected, read
from support import Case, FORM, mount, press, shim, spec


class TestPress(Case):
    def test_mount_requires_every_physical_window(self):
        run = self.runbook
        run.proof()
        run.desk.issue(FORM,'separate')
        run.desk.export(FORM,run.file)
        run.press_desk.install(read(run.file))
        with self.assertRaisesRegex(Rejected, 'each physical'):
            run.table.mount(mount(['left']))
        with self.assertRaisesRegex(Rejected, 'not been mounted'):
            run.table.view(FORM)
        self.assertEqual(run.table.mount(mount())['passes'], 0)

    def test_mount_replay_preserves_live_shim_and_impression(self):
        run = self.runbook
        run.ready()
        left = run.shop.execute('print',press('left',['left']))
        changed = run.shop.execute('shim',shim('raise','right','raised'))
        replay = Table(run.second).mount(mount())
        self.assertEqual(replay['state'], 'replayed')
        self.assertEqual(replay['initial']['right'], 'flat')
        self.assertEqual(replay['shims']['right'], 'raised')
        self.assertEqual(replay['printed']['left'], left['sheets'][0])
        self.assertEqual(replay['passes'], changed['after']['passes'])

    def test_finished_window_rejects_new_shim_without_mutation(self):
        run = self.runbook
        run.ready()
        run.shop.execute('print',press('left',['left']))
        before = run.table.view(FORM)
        with self.assertRaisesRegex(Rejected, 'finished'):
            run.shop.execute('shim',shim('impossible','left','raised'))
        self.assertEqual(run.table.view(FORM), before)
        with self.assertRaisesRegex(Rejected, 'no recorded'):
            run.shop.receipt(FORM,'impossible')
        self.assertEqual(run.table.openings(FORM)['spent'], ['left'])

    def test_unknown_shim_does_not_advance_meter(self):
        run = self.runbook
        run.ready()
        expected = run.table.actual(FORM,'right')
        with self.assertRaises(Rejected):
            run.shop.execute('shim',shim('arrives','right','unknown'))
        self.assertEqual(run.table.actual(FORM,'right'), expected)
        confirmed = run.shop.execute('shim',shim('arrives','right','raised'))
        self.assertEqual(confirmed['after_tolerance'], '5')
        self.assertEqual(run.table.view(FORM)['passes'], 0)

    def test_production_meter_uses_independent_station_amounts(self):
        run = self.runbook
        design = spec(new=[0,1,2,9])
        _, _ = run.ready(design=design)
        trial = run.table.preview(FORM,'right','trial')
        self.assertTrue(trial['open'])
        self.assertEqual(trial['station_removed'], ['0','0','0','7'])
        printed = run.shop.execute('print',press('right',['right']))
        self.assertEqual(printed['sheets'][0]['removed'], '7')
        self.assertEqual(printed['sheets'][0]['wear'], '49')
        self.assertFalse(run.table.preview(FORM,'right','trial')['open'])

    def test_fractional_and_zero_station_readings(self):
        observed = loss_meter([0,'1/3','1/2',2],'1/2')
        self.assertEqual(observed['station_removed'], ['0','0','0','3/2'])
        self.assertEqual(observed['removed'], '3/2')
        self.assertEqual(observed['wear'], '9/4')
        self.assertEqual(observed['stations_reworked'], 1)
        self.assertEqual(observed['clean_stations'], 3)
        self.assertEqual(loss_meter([0,1],0)['wear'], '1')

    def test_waybill_recomputes_impression_from_station_log(self):
        run = self.runbook
        run.ready()
        run.shop.execute('print',press('left',['left']))
        signed = Table(run.second).station_check(FORM,'left')
        self.assertTrue(signed['sum_agrees'])
        self.assertEqual(signed['stations'], 4)
        self.assertEqual(signed['working_clearance'], '1')
        self.assertEqual(signed['max_station_removed'], '3')
        with self.assertRaisesRegex(Rejected, 'no physical'):
            run.table.station_check(FORM,'right')

    def test_material_accounting_tracks_two_distinct_widths(self):
        run = self.runbook
        run.ready()
        run.shop.execute('print',press('joined',['right','left'],True))
        usage = run.table.backing_use(FORM)
        self.assertEqual(usage['passes'], 1)
        self.assertEqual(usage['totals']['trial'], {'windows':2,'removed':'6'})
        self.assertEqual(usage['totals']['standard'], {'windows':0,'removed':'0'})
        self.assertEqual(run.table.material(FORM)['printed'], 2)
        self.assertEqual(run.table.openings(FORM)['pending'], [])
