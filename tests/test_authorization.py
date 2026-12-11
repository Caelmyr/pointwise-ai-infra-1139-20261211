from glazewash.form import Book
from glazewash.store import Rejected, read
from support import Case, FORM, item, spec


class TestAuthorization(Case):
    def test_file_is_portable_without_proof_pages(self):
        run = self.runbook
        proof = run.proof()
        ticket = run.desk.issue(FORM,'separate')
        run.desk.export(FORM,run.file)
        self.assertFalse(run.press_desk.ledger.file.exists())
        placed = run.press_desk.install(read(run.file))
        self.assertEqual(ticket, placed)
        self.assertEqual(run.press_desk.opened(FORM)['witness'], proof['seal'])
        self.assertTrue(run.press_desk.compare(FORM,run.file)['matching'])

    def test_install_replays_same_material_in_distinct_room(self):
        run = self.runbook
        placed,_ = run.ready()
        remote = run.press_desk.install(read(run.file))
        self.assertEqual(remote['state'], 'replayed')
        self.assertEqual(remote['permit'], placed['permit'])
        self.assertEqual(len(run.press_desk.active()), 1)
        self.assertEqual(run.press_desk.scope(FORM)['source'], placed['source'])

    def test_altered_band_list_does_not_install(self):
        run = self.runbook
        run.proof()
        run.desk.issue(FORM,'separate')
        original = run.desk.opened(FORM)
        tampered = {**original,'approved':['narrow']}
        with self.assertRaisesRegex(Rejected, 'fingerprint'):
            run.press_desk.install(tampered)
        self.assertEqual(run.press_desk.active(), [])
        self.assertEqual(run.press_desk.install(original)['state'], 'installed')

    def test_install_rejects_different_fixed_dimensions(self):
        run = self.runbook
        run.proof()
        run.desk.issue(FORM,'separate')
        other = spec(windows={'left':'3/2','right':2})
        book = Book(run.second)
        book.add(other)
        saved = book.read(FORM)
        with self.assertRaisesRegex(Rejected, 'different work order'):
            run.press_desk.install(run.desk.opened(FORM))
        self.assertEqual(book.read(FORM), saved)
        self.assertEqual(run.press_desk.active(), [])

    def test_export_never_overwrites_other_evidence(self):
        run = self.runbook
        run.proof()
        run.desk.issue(FORM,'separate')
        run.file.write_text('{"existing":1}',encoding='utf-8')
        with self.assertRaisesRegex(Rejected, 'destination'):
            run.desk.export(FORM,run.file)
        self.assertEqual(read(run.file), {'existing':1})
        target = self.root/'nested'/'permit.json'
        self.assertEqual(run.desk.export(FORM,target),run.desk.export(FORM,target))
        self.assertEqual(read(target),run.desk.opened(FORM))

    def test_new_valid_witness_keeps_original_installed_file(self):
        run = self.runbook
        placed,_ = run.ready()
        original = read(run.file)
        self.receive('followup',item(0,'trial',0,2))
        compare = run.desk.comparison(FORM)
        self.assertFalse(compare['usable_now'])
        self.assertNotEqual(compare['current_evidence'], placed['source'])
        with self.assertRaisesRegex(Rejected, 'different permit'):
            run.desk.issue(FORM,'separate')
        self.assertEqual(run.press_desk.opened(FORM), original)
        self.assertEqual(read(run.file), original)

    def test_pending_specimens_block_signed_scope(self):
        run = self.runbook
        run.book.add(spec())
        self.receive('one',item(0,'trial',0))
        with self.assertRaisesRegex(Rejected, 'unresolved'):
            run.desk.issue(FORM,'uniform')
        self.assertEqual(run.desk.pending()['unissued'], [{'form':FORM,'reason':'pending'}])
        self.assertEqual(run.desk.active(), [])
        run.proof()
        self.assertEqual(run.desk.issue(FORM,'uniform')['approved'], ['narrow','wide'])

    def test_closed_approved_windows_can_have_uncertified_gap(self):
        run = self.runbook
        run.ready()
        scope = run.press_desk.scope(FORM)
        self.assertEqual(scope['approved_extent'], [['1','2'],['4','5']])
        self.assertEqual(run.press_desk.backing(FORM,2)['backing'], 'trial')
        self.assertEqual(run.press_desk.backing(FORM,'5/2')['backing'], 'standard')
        settings = run.press_desk.window_sheet(FORM,'right')
        self.assertEqual(settings['choices'], [
            {'shim':'flat','threshold':'2','backing':'trial'},
            {'shim':'raised','threshold':'5','backing':'trial'},
        ])
