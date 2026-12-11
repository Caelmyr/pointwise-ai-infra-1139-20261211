"""Move a signed permit across workrooms and run physical print drills."""
from fractions import Fraction
from pathlib import Path
from statistics import median,quantiles
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc
from glazewash.authorization import Permits
from glazewash.delivery import Shop
from glazewash.form import Book
from glazewash.press import Table
from glazewash.register import Inbox
from glazewash.store import Rejected,read
from .examples import FORM,mount,pages,press,shim,spec


class Runbook:
    def __init__(self,where):
        root = Path(where)
        self.first = root/'proof'
        self.second = root/'print'
        self.file = root/'ticket.json'
        self.book = Book(self.first)
        self.inbox = Inbox(self.first)
        self.desk = Permits(self.first)
        self.press_desk = Permits(self.second)
        self.table = Table(self.second)
        self.shop = Shop(self.second)

    def proof(self,design=None,old=None,new=None,reverse=False):
        paper = spec() if design is None else design
        self.book.add(paper)
        records = pages(old,new)
        for leaf in reversed(records) if reverse else records:
            self.inbox.receive(paper['id'],leaf)
        return self.inbox.evidence(paper['id'])

    def ready(self,design=None,style='separate',old=None,new=None):
        paper = spec() if design is None else design
        self.proof(paper,old,new)
        form = paper['id']
        issued = self.desk.issue(form,style)
        self.desk.export(form,self.file)
        placed = self.press_desk.install(read(self.file))
        if issued['permit']!=placed['permit']:
            raise Rejected('different permits across the workrooms')
        stand = self.table.mount(mount([row['id'] for row in paper['windows']],form))
        return placed,stand

    def demo(self):
        permit,stand = self.ready()
        run = self.shop.execute('print',press('normal',['left','right'],True))
        return {'permit':permit,'mounted':stand,'delivery':run,'material':self.table.material(FORM)}

    def fault(self):
        self.ready()
        taken = self.shop.execute('print',press('first',['left']))
        refused = self.shop.execute('print',press('refused',['right','left'],True))
        cold = Shop(self.second)
        accepted = cold.execute('print',press('remaining',['right']))
        old = cold.execute('print',press('refused',['right','left'],True))
        return {'taken':taken,'held':refused,'remaining':accepted,'same_hold':old==refused,
                'usage':cold.usage(FORM)}

    def reorder(self):
        initial = self.proof()
        with TemporaryDirectory(prefix='glaze-shards-') as temp:
            reversed_proof = Runbook(temp).proof(reverse=True)
        return {'same':initial==reversed_proof,'proof':initial['seal'],'witnesses':len(initial['pairs'])}

    def transfer(self):
        self.proof()
        issued = self.desk.issue(FORM,'uniform')
        self.desk.export(FORM,self.file)
        external = self.press_desk.install(read(self.file))
        return {'issued':issued,'external':external,'compare':self.press_desk.compare(FORM,self.file),
                'separate_rooms':self.desk.ledger.file!=self.press_desk.ledger.file}

    def shim_demo(self):
        self.ready()
        first = self.shop.execute('print',press('left',['left']))
        changed = self.shop.execute('shim',shim('change','right','raised'))
        next_reading = self.table.actual(FORM,'right')
        return {'first':first,'change':changed,'meter':next_reading,'pending':self.table.openings(FORM),
                'same_replay':Shop(self.second).receipt(FORM,'change')==changed}

    def compare_material(self):
        self.ready()
        predictions = [self.table.preview(FORM,'left',backing) for backing in ('standard','trial')]
        shift = Fraction(predictions[1]['removed'])-Fraction(predictions[0]['removed'])
        impression = self.shop.execute('print',press('used',['left']))
        return {'prospective':predictions,'delta':str(shift),'actual':impression,'closed':self.table.openings(FORM)}

    def bench(self,count):
        if not 5<=count<=400:
            raise Rejected('bench accepts 5 to 400 windows')
        design = spec(windows={f'w-{i}':1+i%2 for i in range(count)})
        self.ready(design=design)
        elapsed = []
        page = (count+7)//8
        names = [row['id'] for row in design['windows']]
        tracemalloc.start()
        started = perf_counter()
        try:
            for index in range(0,count,page):
                before = perf_counter()
                result = self.shop.execute('print',press(f'page-{index}',names[index:index+page],True))
                if result['state']!='printed':
                    raise Rejected('meter could not print a normal window group')
                elapsed.append(perf_counter()-before)
            duration = perf_counter()-started
            _,peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        return {'windows':count,'seconds':duration,'batches':len(elapsed),'rate':count/duration,
                'p50_ms':median(elapsed)*1000,'p95_ms':quantiles(elapsed,n=20,method='inclusive')[18]*1000,
                'peak_bytes':peak,'installed':self.table.material(FORM)}

    def ledger_demo(self):
        self.ready()
        opening = self.shop.execute('print',press('one',['left']))
        second = self.shop.execute('print',press('two',['right']))
        new = Shop(self.second)
        page = new.page(FORM,0,1)
        following = new.page(FORM,page['next'],1)
        return {'opening_preserved':page['receipts'][0]['receipt']==opening,
                'next_preserved':following['receipts'][0]['receipt']==second,
                'continuity':new.continuity(FORM),'meter':self.table.backing_use(FORM)}
