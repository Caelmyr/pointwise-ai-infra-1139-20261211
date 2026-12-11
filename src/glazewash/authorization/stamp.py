"""Bind a single authorization to a form, evidence report and operating policy."""
from fractions import Fraction
import re
from glazewash.form import document,inside
from glazewash.store import Rejected,tag,verify_fields


def approve(form,audit,style):
    if audit['status']!='ready':
        raise Rejected('unresolved witness readings')
    policy = authorized(style,audit['bands'])
    return bind(form,audit['witness'],policy,style)


def authorized(style,reports):
    if style not in ('separate','uniform'):
        raise Rejected('unknown plate policy')
    allowed = [row['id'] for row in reports if row['eligible']]
    if style=='uniform' and len(allowed)!=len(reports):
        return []
    return sorted(allowed)


def bind(raw,witness,allowed,style):
    form = document(raw)
    if style not in ('separate','uniform'):
        raise Rejected('unknown plate policy')
    names = {item['id'] for item in form['bands']}
    if not isinstance(allowed,list) or any(not isinstance(x,str) for x in allowed) or not set(allowed)<=names:
        raise Rejected('invalid authorized band set')
    prepared = sorted(set(allowed))
    if style=='uniform' and prepared and set(prepared)!=names:
        raise Rejected('uniform backing must use one release policy for the prepared ranges')
    if not isinstance(witness,str) or re.fullmatch('[0-9a-f]{64}',witness) is None:
        raise Rejected('invalid witness fingerprint')
    body = {'version':'glaze-1','design':form,'witness':witness,'approved':prepared,'style':style}
    return {**body,'permit':tag(body)}


def check(raw):
    verify_fields(raw,'version','design','witness','approved','style','permit')
    checked = bind(raw['design'],raw['witness'],raw['approved'],raw['style'])
    if raw!=checked:
        raise Rejected('permit content does not agree with its fingerprint')
    return checked


def backing_for(permit,tolerance):
    accepted = set(permit['approved'])
    any_match = any(item['id'] in accepted and inside(item,Fraction(tolerance)) for item in permit['design']['bands'])
    return 'trial' if any_match else 'standard'


def summary(permit):
    return {'form':permit['design']['id'],'permit':permit['permit'],'source':permit['witness'],
            'style':permit['style'],'approved':permit['approved']}



def eligible_span(permit):
    names = set(permit['approved'])
    bands = [band for band in permit['design']['bands'] if band['id'] in names]
    ordered = sorted((Fraction(band['lo']),Fraction(band['hi'])) for band in bands)
    runs = []
    for lo,hi in ordered:
        if runs and lo<=runs[-1][1]:
            runs[-1][1] = max(hi,runs[-1][1])
        else:
            runs.append([lo,hi])
    return [list(map(str,extent)) for extent in runs]
