"""Declare proof pieces, service bands and independently metered paper windows."""
from fractions import Fraction
from glazewash.store import Rejected,key,sequence,verify_fields,width


def band(raw):
    verify_fields(raw,'id','lo','hi')
    lo,hi = map(width,(raw['lo'],raw['hi']))
    if lo>hi:
        raise Rejected('band lower edge exceeds upper edge')
    return {'id':key(raw['id']),'lo':str(lo),'hi':str(hi)}


def inside(band, turn):
    return Fraction(band['lo'])<=turn<=Fraction(band['hi'])


def meter(raw):
    verify_fields(raw,'id','ceiling','shims','standard','trial')
    ceiling = width(raw['ceiling'])
    if not isinstance(raw['shims'],dict) or not raw['shims'] or len(raw['shims'])>24:
        raise Rejected('window must declare its physical shims')
    shims = {key(k):str(width(v)) for k,v in raw['shims'].items()}
    heads = {name:[str(width(t)) for t in sequence(raw[name],1000)] for name in ('standard','trial')}
    if not all(heads.values()) or len(heads['standard'])!=len(heads['trial']):
        raise Rejected('physical meter heads must span the same stations')
    if any(Fraction(v)+ceiling>100000 for v in shims.values()):
        raise Rejected('shim creates an excessive working tolerance')
    return {'id':key(raw['id']),'ceiling':str(ceiling),'shims':shims,**heads}


def indexed(rows,validate,name):
    payload = [validate(row) for row in sequence(rows,500)]
    used = {value['id']:value for value in payload}
    if len(used)!=len(payload) or not used:
        raise Rejected(f'{name} names must be unique and present')
    return used


def document(raw):
    verify_fields(raw,'id','witnesses','bands','windows')
    pieces = [key(x) for x in sequence(raw['witnesses'],1000)]
    if not pieces or len(set(pieces))!=len(pieces):
        raise Rejected('witness identities must be distinct and present')
    bands = indexed(raw['bands'],band,'band')
    windows = indexed(raw['windows'],meter,'window')
    return {'id':key(raw['id']),'witnesses':sorted(pieces),'bands':list(bands.values()),'windows':list(windows.values())}


def window_for(spec, window):
    item = next((row for row in spec['windows'] if row['id']==key(window)),None)
    if item is None:
        raise Rejected('window does not belong to this paper')
    return item


def working_tolerance(panel, shim):
    code = key(shim)
    if code not in panel['shims']:
        raise Rejected('shim not certified for this window')
    return Fraction(panel['ceiling'])+Fraction(panel['shims'][code])



def band_names(spec):
    return [band['id'] for band in spec['bands']]
