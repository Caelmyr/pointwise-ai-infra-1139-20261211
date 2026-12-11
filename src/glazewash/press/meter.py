"""Physical window settings and measured output of the two backing plates."""
from fractions import Fraction as F
from glazewash.form import window_for,working_tolerance
from glazewash.store import Rejected,key,sequence,verify_fields


def attachment(permit,raw):
    verify_fields(raw,'form','shims')
    design = permit['design']
    if raw['form']!=design['id'] or not isinstance(raw['shims'],dict):
        raise Rejected('paper mount must name the installed work order and its shims')
    selected = {key(name):key(value) for name,value in raw['shims'].items()}
    if set(selected)!={item['id'] for item in design['windows']}:
        raise Rejected('mount must cover each physical window')
    for window,shim in selected.items():
        working_tolerance(window_for(design,window),shim)
    return selected


def live_card(permit, shims, window):
    paper = window_for(permit['design'],window)
    shim = shims[window]
    return {'window':window,'shim':shim,'limit':str(working_tolerance(paper,shim)),
            'stations':len(paper['standard'])}


def loss_meter(thickness,allowance):
    allowed = F(allowance)
    erased = [max(F(0),F(raw)-allowed) for raw in thickness]
    return {'station_removed':list(map(str,erased)),'removed':str(sum(erased)),
            'wear':str(sum(q**2 for q in erased)),'stations_reworked':sum(q>0 for q in erased),'clean_stations':sum(q==0 for q in erased)}


def press_window(permit,current,window,backing):
    if backing not in ('standard','trial'):
        raise Rejected('no such physical plate')
    fed = live_card(permit,current,window)
    plan = window_for(permit['design'],window)
    return {**fed,'backing':backing,**loss_meter(plan[backing],fed['limit'])}


def press_request(raw):
    verify_fields(raw,'form','ref','windows','joined')
    order = [key(k) for k in sequence(raw['windows'],500)]
    if not order or len(set(order))!=len(order) or type(raw['joined']) is not bool:
        raise Rejected('print requires distinct windows and a boolean join flag')
    return {'form':key(raw['form']),'ref':key(raw['ref']),'windows':order,'joined':raw['joined']}


def shim_request(raw):
    verify_fields(raw,'form','ref','window','shim')
    return {field:key(raw[field]) for field in ('form','ref','window','shim')}



def tally(sheets):
    counts = {'standard':{'windows':0,'removed':F(0)},'trial':{'windows':0,'removed':F(0)}}
    for sheet in sheets:
        row = counts[sheet['backing']]
        row['windows'] += 1
        row['removed'] += F(sheet['removed'])
    return {head:{'windows':row['windows'],'removed':str(row['removed'])} for head,row in counts.items()}
