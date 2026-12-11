"""Resolve plate selection and commit irreversible physical impressions."""
from fractions import Fraction as F
import json
from glazewash.authorization import backing_for
from glazewash.press import current,live_card,press_request,press_window,remount_shim,shim_request,update
from glazewash.store import Ledger,Rejected,stored
from .events import classifications,earlier,found,history,remember,window


def choice(permit,state,name):
    # The plate is chosen against the tolerance the machine is actually set
    # to right now; a legal shim exchange on an unprinted window moves it.
    basis = live_card(permit,state['shims'],name)
    return backing_for(permit,basis['limit'])


def job(permit,state,event):
    names = event['windows']
    if any(code not in state['shims'] for code in names):
        raise Rejected('window is not present on this paper')
    if any(code in state['printed'] for code in names):
        return {'state':'already-printed'},state
    selected = [choice(permit,state,code) for code in names]
    measured = [press_window(permit,state['shims'],code,backing) for code,backing in zip(names,selected)]
    if event['joined'] and len({row['backing'] for row in measured})>1:
        # One joined impression physically carries one plate.  A per-band
        # permit may correctly route windows to different plates; that join
        # cannot be run as a single pass.  Suspend it as a readable receipt,
        # consume nothing, and leave every window available for split delivery.
        pending = {'state':'pending','reason':'mixed-backing-join','joined':True,
                   'windows':list(names),'backings':sorted({row['backing'] for row in measured}),
                   'plan':measured,'planned_impressions':len(names),
                   'instruction':'deliver the windows with separate print requests'}
        return pending,state
    passed = 1 if event['joined'] else len(names)
    contents = {**state['printed'],**{row['window']:row for row in measured}}
    used = {**state,'printed':contents,'passes':state['passes']+passed}
    return {'state':'printed','passes_used':passed,'sheets':measured},used


class Shop:
    def __init__(self,room):
        self.ledger = Ledger(room)

    def execute(self,action,raw):
        if action not in ('print','shim'):
            raise Rejected('unknown press action')
        event = (press_request if action=='print' else shim_request)(raw)
        form,ref = event['form'],event['ref']
        command = {'action':action,**event}
        with self.ledger.transaction(write=True) as db:
            permit = stored(db,'orders',form)
            previous = earlier(db,form,ref,command)
            if previous is not None:
                return previous
            before = current(db,form)
            outcome,after = (job(permit,before,event) if action=='print' else
                             remount_shim(permit,before,event['window'],event['shim']))
            if before!=after:
                update(db,form,after)
            record = {**command,**outcome,'permit':permit['permit'],
                      'before':snapshot(before),'after':snapshot(after)}
            remember(db,form,ref,command,record)
            return record

    def receipt(self,form,ref):
        with self.ledger.transaction() as db:
            row = found(db,form,ref)
        if row is None:
            raise Rejected('no recorded press action')
        return json.loads(row[1])

    def events(self,form):
        with self.ledger.transaction() as db:
            permit = stored(db,'orders',form)
            return {'form':form,'permit':permit['permit'],'events':history(db,form)}

    def usage(self,form):
        hits = self.events(form)['events']
        all_sheets = [sheet for row in hits if row['state']=='printed' for sheet in row['sheets']]
        totals = {code:sum(F(s['removed']) for s in all_sheets if s['backing']==code)
                  for code in ('standard','trial')}
        return {'form':form,'by_backing':{k:str(v) for k,v in totals.items()},
                'spent':len(all_sheets),'impressions':sum(row.get('passes_used',0) for row in hits)}

    def page(self,form,after,length):
        if type(after) is not int or after<0 or not 1<=length<=500:
            raise Rejected('receipt window is out of range')
        with self.ledger.transaction() as db:
            stored(db,'orders',form)
            sequence = window(db,form,after,length)
        return {'form':form,'receipts':[{'sequence':index,'receipt':entry} for index,entry in sequence],
                'next':sequence[-1][0] if sequence else after}

    def review(self,form):
        data = self.events(form)['events']
        changes = [row for row in data if row['action']=='shim']
        return {'form':form,'references':len(data),'movements':[{'window':r['window'],'ref':r['ref'],
                 'from':r['before_tolerance'],'to':r['after_tolerance']} for r in changes],
                'held':[r['ref'] for r in data if r['action']=='print' and r['state']!='printed']}


    def counts(self,form):
        trace = self.events(form)['events']
        return {'form':form,'actions':len(trace),'results':classifications(trace)}

    def window_history(self,form,window_name):
        trace = self.events(form)['events']
        by_window = [row for row in trace if row.get('window')==window_name or window_name in row.get('windows',[])]
        return {'form':form,'window':window_name,'references':[{'ref':row['ref'],'action':row['action'],
                'state':row['state'],'counted_passes':row.get('passes_used',0)} for row in by_window]}

    def continuity(self,form):
        with self.ledger.transaction() as db:
            live = snapshot(current(db,form))
            trace = history(db,form)
        for first,second in zip(trace,trace[1:]):
            if first['after']!=second['before']:
                return {'form':form,'sound':False,'gap':second['ref']}
        return {'form':form,'sound':not trace or trace[-1]['after']==live,'refs':len(trace),'state':live}

    def compare_receipts(self,form,first,second):
        a,b = (self.receipt(form,ref) for ref in (first,second))
        left,right = a['after'],b['after']
        changes = set(right['printed'])-set(left['printed'])
        return {'form':form,'refs':[first,second],'new_windows':sorted(changes),
                'additional_passes':right['passes']-left['passes'],
                'changed_shims':sorted(key for key,x in left['shims'].items() if x!=right['shims'][key]),
                'same_permit':a['permit']==b['permit']}


    def impressions(self,form):
        events = self.events(form)['events']
        results = []
        first = 0
        for event in events:
            if event['state']!='printed':
                continue
            size = event['passes_used']
            final = first+size
            results.append({'ref':event['ref'],'window_ids':event['windows'],'first':first,'after':final,
                            'plates':sorted({row['backing'] for row in event['sheets']})})
            first = final
        return {'form':form,'passes':first,'entries':results,
                'distinct_windows':len({code for row in results for code in row['window_ids']})}


def snapshot(state):
    return {'shims':state['shims'],'printed':sorted(state['printed']),'passes':state['passes']}
