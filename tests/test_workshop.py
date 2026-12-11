from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from glazewash.__main__ import run as command
from glazewash.http import server
from support import Case, FORM, mount, pages, press, spec


class TestWorkshop(Case):
    def test_demo_reports_completed_work_and_distinct_rooms(self):
        output = self.runbook.demo()
        self.assertEqual(output['delivery']['state'], 'printed')
        self.assertEqual(output['delivery']['passes_used'], 1)
        self.assertEqual(output['material']['printed'], 2)
        self.assertEqual(output['material']['removed'], '6')
        self.assertEqual(output['material']['trial_windows'], 2)
        self.assertNotEqual(self.runbook.desk.ledger.file, self.runbook.press_desk.ledger.file)
        self.assertEqual(output['mounted']['permit'], output['delivery']['permit'])

    def test_fault_replay_keeps_an_unused_window_available(self):
        report = self.runbook.fault()
        self.assertEqual(report['taken']['state'], 'printed')
        self.assertEqual(report['held']['state'], 'already-printed')
        self.assertEqual(report['held']['before'], report['held']['after'])
        self.assertEqual(report['remaining']['state'], 'printed')
        self.assertTrue(report['same_hold'])
        self.assertEqual(report['usage']['spent'], 2)
        self.assertEqual(report['usage']['impressions'], 2)

    def test_reverse_page_order_preserves_normal_proof(self):
        summary = self.runbook.reorder()
        self.assertTrue(summary['same'])
        self.assertEqual(summary['witnesses'], 4)
        self.assertEqual(len(summary['proof']), 64)
        rows = self.runbook.inbox.deliveries(FORM)['counts']
        self.assertCountEqual([row['delivery'] for row in rows], ['east','west'])
        self.assertEqual(sum(x['masked'] for x in rows), 1)

    def test_transfer_routes_can_inspect_signed_file(self):
        run = self.runbook
        book = run.transfer()
        self.assertTrue(book['separate_rooms'])
        self.assertTrue(book['compare']['matching'])
        self.assertEqual(book['issued'], book['external'])
        inspect = run.press_desk.inspect_external(run.file)
        self.assertEqual(inspect['permit'], book['issued']['permit'])
        self.assertEqual(inspect['style'], 'uniform')
        self.assertEqual(inspect['window_count'], 2)

    def test_shim_demo_has_real_reopened_ledger(self):
        data = self.runbook.shim_demo()
        self.assertEqual(data['first']['after']['printed'], ['left'])
        self.assertEqual(data['change']['before_tolerance'], '2')
        self.assertEqual(data['change']['after_tolerance'], '5')
        self.assertEqual(data['meter']['meter']['limit'], '5')
        self.assertEqual(data['pending']['spent'], ['left'])
        self.assertTrue(data['same_replay'])
        self.assertEqual(data['pending']['pending'][0]['window'], 'right')

    def test_bench_counts_issued_passes_and_actual_material(self):
        result = self.runbook.bench(8)
        self.assertEqual(result['windows'], 8)
        self.assertEqual(result['batches'], 8)
        self.assertEqual(result['installed']['printed'], 8)
        self.assertEqual(result['installed']['removed'], '24')
        self.assertGreater(result['rate'], 0)
        self.assertGreater(result['peak_bytes'], 0)
        self.assertGreaterEqual(result['p95_ms'], result['p50_ms'] / 2)

    def test_ledger_demo_reopens_both_paged_print_receipts(self):
        report = self.runbook.ledger_demo()
        self.assertTrue(report['opening_preserved'])
        self.assertTrue(report['next_preserved'])
        self.assertTrue(report['continuity']['sound'])
        self.assertEqual(report['continuity']['refs'], 2)
        self.assertEqual(report['meter']['passes'], 2)
        self.assertEqual(report['meter']['totals']['trial']['removed'], '6')

    def test_cli_exports_file_used_by_http_print_and_receipt(self):
        left,right = (str(x) for x in (self.runbook.first,self.runbook.second))
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(command(['--room',left,'form',self.payload('form.json',spec())]),0)
            for index,leaf in enumerate(pages()):
                self.assertEqual(command(['--room',left,'receive',FORM,self.payload(f'page-{index}.json',leaf)]),0)
            self.assertEqual(command(['--room',left,'issue',FORM,'separate']),0)
            self.assertEqual(command(['--room',left,'export',FORM,str(self.runbook.file)]),0)
            self.assertEqual(command(['--room',right,'install',str(self.runbook.file)]),0)
            self.assertEqual(command(['--room',right,'mount',self.payload('mount.json',mount())]),0)
        results = list(map(json.loads,out.getvalue().splitlines()))
        self.assertEqual(results[-1]['passes'], 0)
        with server(right,'127.0.0.1',0) as http:
            worker = Thread(target=http.serve_forever,kwargs={'poll_interval':.005})
            worker.start()
            def request(route, payload=None):
                base = f'http://127.0.0.1:{http.server_port}'
                data = json.dumps(payload).encode() if payload else None
                with urlopen(Request(base+route,data=data),timeout=3) as response:
                    return json.load(response)
            try:
                self.assertEqual(request('/healthz'), {'status':'ok'})
                joined = request('/print',press('from-http',['left','right'],True))
                self.assertEqual(joined['permit'], results[-1]['permit'])
                self.assertEqual(joined, request('/receipt/celadon/from-http'))
                with self.assertRaises(HTTPError) as rejected:
                    request('/print',press('missing',['third']))
                self.assertEqual(rejected.exception.code, 422)
                self.assertEqual(request('/paper/celadon')['passes'], 1)
            finally:
                http.shutdown()
                worker.join(timeout=2)
        with redirect_stderr(StringIO()) as issue:
            self.assertEqual(command(['--room',right,'receipt',FORM,'missing']),2)
            self.assertIn('no recorded',json.loads(issue.getvalue())['error'])
