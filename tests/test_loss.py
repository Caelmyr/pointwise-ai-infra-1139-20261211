from fractions import Fraction as F
from glazewash.loss import LossDesk
from glazewash.loss.tail import Load
from glazewash.store import Rejected
from support import Case, FORM, pages, spec


class TestLoss(Case):
    def test_cleared_stations_stay_in_denominator(self):
        batch = Load([0,'3/2','5/2'])
        self.assertEqual(batch.wear(1), F(5,2))
        self.assertEqual(batch.mean(1), F(5,6))
        self.assertEqual(batch.above(1), 2)
        self.assertEqual(batch.mean(F(5,2)), 0)
        self.assertEqual(batch.above(F(5,2)), 0)
        self.assertEqual(batch.describe()['n'], 3)

    def test_measurement_can_be_sampled_at_fractional_tolerance(self):
        self.runbook.proof()
        desk = LossDesk(self.runbook.first)
        report = desk.at(FORM,'3/2')
        self.assertEqual(report['tolerance'], '3/2')
        self.assertEqual(report['standard'], '29/8')
        self.assertEqual(report['trial'], '13/8')
        self.assertEqual(report['difference'], '-2')
        self.assertEqual(report['above'], [2,2])

    def test_sample_and_piece_aggregate_agree(self):
        self.runbook.proof()
        desk = LossDesk(self.runbook.first)
        source = desk.at(FORM,2)
        inspected = desk.specimen(FORM,2)
        self.assertEqual(inspected['mean_increment'], source['difference'])
        self.assertEqual([row['delta'] for row in inspected['pairs']], ['0','0','-1','-5'])
        self.assertEqual([row['piece'] for row in inspected['pairs']], [f'piece-{i}' for i in range(4)])
        self.assertEqual(desk.capacity_view(FORM,2)['above_threshold'], [2,1])

    def test_safe_ordinary_bands_remain_available(self):
        self.runbook.proof()
        desk = LossDesk(self.runbook.first)
        overview = desk.audit(FORM)
        self.assertEqual(overview['status'], 'ready')
        self.assertEqual(overview['specimens'], 4)
        self.assertEqual(desk.band_digest(FORM)['safe'], ['narrow','wide'])
        self.assertEqual(desk.band_digest(FORM)['unsafe'], [])
        self.assertEqual(desk.margin(FORM,'narrow')['evidence'], overview['witness'])

    def test_pending_evidence_has_no_artificial_mean(self):
        self.runbook.book.add(spec())
        self.runbook.inbox.receive(FORM,pages()[0])
        desk = LossDesk(self.runbook.first)
        report = desk.audit(FORM)
        self.assertEqual(report['status'], 'pending')
        self.assertEqual(report['bands'], [])
        self.assertTrue(report['pending'])
        with self.assertRaises(Rejected):
            desk.specimen(FORM,0)
        with self.assertRaises(Rejected):
            desk.at(FORM,0)

    def test_identical_stock_and_trial_are_eligible(self):
        equal = [0,1,3,5]
        self.runbook.proof(spec(old=equal,new=equal), old=equal, new=equal)
        desk = LossDesk(self.runbook.first)
        trace = desk.readout(FORM,[0,'1/3','7/4',5,6])
        self.assertEqual(trace['reference_count'], 5)
        self.assertEqual(trace['by_outcome'], {'better':[],'worse':[],'unchanged':['0','1/3','7/4','5','6']})
        bands = desk.audit(FORM)['bands']
        self.assertTrue(all(row['eligible'] and row['worst_difference']=='0' for row in bands))

    def test_obvious_wear_regression_is_rejected(self):
        stock,trial = [0,1,3,5],[0,2,4,6]
        self.runbook.proof(spec(old=stock,new=trial), old=stock, new=trial)
        desk = LossDesk(self.runbook.first)
        overview = desk.audit(FORM)
        self.assertEqual(overview['specimens'], 4)
        self.assertEqual(desk.band_digest(FORM)['safe'], [])
        self.assertEqual(desk.band_digest(FORM)['unsafe'], ['narrow','wide'])
        largest = max(F(row['difference']) for row in overview['bands'][0]['points'])
        self.assertGreater(largest, 0)
