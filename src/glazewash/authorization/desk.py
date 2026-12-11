"""Issue and transfer evidence-limited plate permits between workrooms."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from glazewash.form import window_for, working_tolerance
from glazewash.loss import LossDesk
from glazewash.store import Ledger,Rejected,read,stored,wire,width
from .stamp import approve,backing_for,check,eligible_span,summary


class Permits:
    def __init__(self,room):
        self.ledger = Ledger(room)
        self.desk = LossDesk(room)

    def issue(self,form,style):
        return self.install(approve(self.desk.book.read(form),self.desk.audit(form),style))

    def install(self,raw):
        ticket = check(raw)
        form = ticket['design']['id']
        spec = ticket['design']
        with self.ledger.transaction(write=True) as db:
            db.execute('INSERT OR IGNORE INTO forms VALUES (?,?)',(form,wire(spec)))
            if stored(db,'forms',form)!=spec:
                raise Rejected('receiver registered a different work order')
            new = db.execute('INSERT OR IGNORE INTO orders VALUES (?,?)',(form,wire(ticket)))
            if not new.rowcount and stored(db,'orders',form)!=ticket:
                raise Rejected('work order already has a different permit')
        return {**summary(ticket),'state':'installed' if new.rowcount else 'replayed'}

    def opened(self,form):
        with self.ledger.transaction() as db:
            return stored(db,'orders',form)

    def export(self,form,filename):
        permit = self.opened(form)
        path = Path(filename)
        path.parent.mkdir(parents=True,exist_ok=True)
        with NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent) as temp:
            temp.write(wire(permit)+'\n')
            temp.flush()
            os.fsync(temp.fileno())
            try:
                os.link(temp.name,path)
            except FileExistsError:
                if read(path)!=permit:
                    raise Rejected('destination has a different permit')
        return summary(permit)

    def compare(self,form,filename):
        old,new = self.opened(form),check(read(filename))
        return {'form':form,'matching':old['permit']==new['permit'],'outside':new['permit'],
                'changed':sorted(key for key in old if key!='permit' and old[key]!=new[key])}

    def scope(self,form):
        permit = self.opened(form)
        approved = set(permit['approved'])
        return {**summary(permit),'approved_extent':eligible_span(permit),'bands':[{**band,'approved':band['id'] in approved} for band in permit['design']['bands']]}

    def backing(self,form,raw):
        permit = self.opened(form)
        reading = width(raw)
        return {**summary(permit),'reported_tolerance':str(reading),'backing':backing_for(permit,reading)}

    def active(self):
        with self.ledger.transaction() as db:
            return [summary(json.loads(row[0])) for row in db.execute('SELECT body FROM orders ORDER BY form')]

    def comparison(self,form):
        permit = self.opened(form)
        audit = self.desk.audit(form)
        return {**summary(permit),'usable_now':audit['status']=='ready' and audit['witness']==permit['witness'],
                'current_evidence':audit['witness'],'report':audit['status']}

    def window_sheet(self,form,window):
        permit = self.opened(form)
        panel = window_for(permit['design'],window)
        table = []
        for shim in sorted(panel['shims']):
            threshold = working_tolerance(panel,shim)
            table.append({'shim':shim,'threshold':str(threshold),'backing':backing_for(permit,threshold)})
        return {**summary(permit),'panel':window,'choices':table}

    def pending(self):
        with self.ledger.transaction() as db:
            forms = [row[0] for row in db.execute('SELECT id FROM forms WHERE id NOT IN (SELECT form FROM orders) ORDER BY id')]
        return {'unissued':[{'form':name,'reason':self.desk.audit(name)['status']} for name in forms]}

    def compare_local(self,form,other):
        first,second = (self.opened(x) for x in (form,other))
        a,b = (set(x['approved']) for x in (first,second))
        return {'forms':[form,other],'same_style':first['style']==second['style'],
                'only_first':sorted(a-b),'only_second':sorted(b-a),'shared':sorted(a&b),
                'same_proof':first['witness']==second['witness']}

    def inspect_external(self,filename):
        ticket = check(read(filename))
        return {**summary(ticket),'certified_extent':eligible_span(ticket),
                'window_count':len(ticket['design']['windows'])}
