from glazewash.form import Book
from glazewash.store import Rejected
from support import Case, FORM, spec


class TestForm(Case):
    def test_equivalent_rationals_register_once(self):
        first = spec(windows={'left':'2/4'})
        same = spec(windows={'left':'1/2'})
        a = self.runbook.book.add(first)
        b = Book(self.runbook.first).add(same)
        self.assertTrue(a['registered'])
        self.assertFalse(b['registered'])
        self.assertEqual(a['paper'], b['paper'])
        self.assertEqual(self.runbook.book.read(FORM)['windows'][0]['ceiling'], '1/2')

    def test_duplicate_and_inverted_inputs_are_atomic(self):
        first = spec()
        first['witnesses'].append(first['witnesses'][0])
        with self.assertRaises(Rejected):
            self.runbook.book.add(first)
        inverted = spec(bands=[('backwards',2,1)])
        with self.assertRaises(Rejected):
            self.runbook.book.add(inverted)
        self.assertEqual(self.runbook.book.list(), [])
        self.assertTrue(self.runbook.book.add(spec())['registered'])

    def test_mount_settings_show_closed_edges(self):
        self.runbook.book.add(spec())
        settings = self.runbook.book.requirements(FORM,'left')
        self.assertEqual(settings['window'], 'left')
        self.assertEqual(settings['stations'], 4)
        self.assertEqual(settings['settings'], [
            {'shim':'flat','tolerance':'1','bands':['narrow']},
            {'shim':'raised','tolerance':'4','bands':['wide']},
        ])
        self.assertEqual(self.runbook.book.uncovered(FORM)['outside'], [])

    def test_shim_moves_a_setting_between_bands(self):
        self.runbook.book.add(spec())
        change = self.runbook.book.change_settings(FORM,'right','flat','raised')
        self.assertEqual(change['difference'], '3')
        self.assertEqual(change['leaving'], ['narrow'])
        self.assertEqual(change['entering'], ['wide'])
        self.assertEqual(change['window'], 'right')
        current = self.runbook.book.range(FORM)
        self.assertEqual(current['extrema'], ['1','5'])

    def test_band_intersection_can_be_single_tolerance(self):
        self.runbook.book.add(spec(bands=[('a',1,2),('b',2,3),('c',4,5)]))
        report = self.runbook.book.intersections(FORM)
        self.assertEqual(report['intersections'], [{'bands':['a','b'],'common':['2','2'],'touch':True}])
        right = self.runbook.book.requirements(FORM,'right')
        self.assertEqual(right['settings'][0]['bands'], ['a','b'])
        self.assertEqual(right['settings'][1]['bands'], ['c'])
        self.assertEqual(self.runbook.book.read(FORM)['id'], FORM)

    def test_form_difference_keeps_witness_identity_and_windows(self):
        self.runbook.book.add(spec())
        self.runbook.book.add(spec(form='pearl',windows={'left':1,'right':3}))
        compared = self.runbook.book.compare(FORM,'pearl')
        self.assertEqual(compared['forms'], [FORM,'pearl'])
        self.assertEqual(compared['changed_bands'], [])
        self.assertEqual(compared['changed_windows'], ['right'])
        self.assertEqual(compared['shared_witnesses'], [f'piece-{i}' for i in range(4)])
        self.assertEqual(len(self.runbook.book.list()), 2)

    def test_registered_form_is_immutable(self):
        self.runbook.book.add(spec())
        stable = self.runbook.book.read(FORM)
        with self.assertRaisesRegex(Rejected, 'differently'):
            self.runbook.book.add(spec(windows={'right':3}))
        self.assertEqual(Book(self.runbook.first).read(FORM), stable)
        info = self.runbook.book.tooling(FORM,'left')
        self.assertEqual(info['meter_stations'], 4)
        self.assertEqual(info['base_clearance'], '1')
        self.assertEqual(info['shims'], ['flat','raised'])
