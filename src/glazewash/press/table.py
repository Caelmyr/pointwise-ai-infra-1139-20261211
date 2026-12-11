"""Persist actual shims and finished windows independently of their permit."""
from fractions import Fraction as F
import json
from glazewash.form import window_for,working_tolerance
from glazewash.store import Ledger,Rejected,key,stored,wire
from .meter import attachment,live_card,press_window,tally


def current(db,form):
    row = db.execute('SELECT state FROM paper WHERE form=?',(key(form),)).fetchone()
    if row is None:
        raise Rejected('paper has not been mounted')
    return json.loads(row[0])


def update(db,form,data):
    db.execute('UPDATE paper SET state=? WHERE form=?',(wire(data),form))


def mount_paper(db,permit,raw):
    auth = attachment(permit,raw)
    form = permit['design']['id']
    values = {'initial':auth,'shims':auth,'printed':{},'passes':0}
    inserted = db.execute('INSERT OR IGNORE INTO paper VALUES (?,?)',(form,wire(values)))
    mounted = current(db,form)
    if mounted['initial']!=auth:
        raise Rejected('paper has a different opening mount')
    return {'state':'mounted' if inserted.rowcount else 'replayed',**mounted}


def remount_shim(permit,state,window,shim):
    if window in state['printed']:
        raise Rejected('cannot exchange a shim for a finished window')
    prior = live_card(permit,state['shims'],window)
    plan = window_for(permit['design'],window)
    result = str(working_tolerance(plan,shim))
    after = {**state['shims'],window:shim}
    return {'state':'shim-set','before_tolerance':prior['limit'],'after_tolerance':result},{**state,'shims':after}


class Table:
    def __init__(self,room):
        self.ledger = Ledger(room)

    def mount(self,raw):
        if not isinstance(raw,dict):
            raise Rejected('expected mounted paper and its shims')
        with self.ledger.transaction(write=True) as db:
            permit = stored(db,'orders',raw.get('form'))
            return {'form':raw['form'],'permit':permit['permit'],**mount_paper(db,permit,raw)}

    def view(self,form):
        with self.ledger.transaction() as db:
            permit = stored(db,'orders',form)
            data = current(db,form)
        return {'form':form,'permit':permit['permit'],**data}

    def actual(self,form,window):
        with self.ledger.transaction() as db:
            permit = stored(db,'orders',form)
            state = current(db,form)
        return {'form':form,'meter':live_card(permit,state['shims'],window),'taken':window in state['printed']}

    def material(self,form):
        state = self.view(form)
        used = state['printed'].values()
        return {'form':form,'passes':state['passes'],'printed':len(used),
                'removed':str(sum(F(row['removed']) for row in used)),
                'trial_windows':sum(row['backing']=='trial' for row in used)}

    def openings(self,form):
        state = self.view(form)
        with self.ledger.transaction() as db:
            permit = stored(db,'orders',form)
        free = sorted(set(state['shims'])-set(state['printed']))
        return {'form':form,'pending':[live_card(permit,state['shims'],code) for code in free],
                'spent':sorted(state['printed']),'permit':permit['permit']}

    def preview(self,form,window,backing):
        with self.ledger.transaction() as db:
            permit = stored(db,'orders',form)
            state = current(db,form)
        return {'form':form,'open':window not in state['printed'],
                **press_window(permit,state['shims'],window,backing)}

    def setup_changes(self,form):
        with self.ledger.transaction() as db:
            permit = stored(db,'orders',form)
            state = current(db,form)
        changes = []
        for name,shim in state['shims'].items():
            if shim!=state['initial'][name]:
                base,live = [live_card(permit,state[k],name) for k in ('initial','shims')]
                changes.append({'window':name,'initial':base,'current':live,'printed':name in state['printed']})
        return {'form':form,'changes':changes,'passes':state['passes']}

    def backing_use(self,form):
        status = self.view(form)
        return {'form':form,'passes':status['passes'],'totals':tally(status['printed'].values())}

    def station_check(self,form,window):
        current = self.view(form)
        if window not in current['printed']:
            raise Rejected('window left no physical print record')
        row = current['printed'][window]
        amounts = list(map(F,row['station_removed']))
        return {'form':form,'window':window,'backing':row['backing'],'stations':len(amounts),
                'sum_agrees':sum(amounts)==F(row['removed']),
                'working_clearance':row['limit'],'max_station_removed':str(max(amounts,default=0))}

    def meters(self,form):
        with self.ledger.transaction() as db:
            permit = stored(db,'orders',form)
            state = current(db,form)
        return {'form':form,'meters':[live_card(permit,state['shims'],name) for name in sorted(state['shims'])]}
