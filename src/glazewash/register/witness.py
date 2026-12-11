"""Recover one unambiguous pair from independent source strips per specimen."""
from glazewash.store import Rejected,key,sequence,tag,verify_fields,width


def leaf(raw,spec):
    verify_fields(raw,'delivery','readings')
    rows,ignored = set(),0
    admitted = set(spec['witnesses'])
    for hit in sequence(raw['readings']):
        verify_fields(hit,'piece','head','strip','revision','read','visible')
        if type(hit['visible']) is not bool:
            raise Rejected('visibility must be boolean')
        if not hit['visible']:
            ignored += 1
            continue
        piece,strip = key(hit['piece']),key(hit['strip'])
        head = hit['head']
        if piece not in admitted or head not in ('trial','standard'):
            raise Rejected('reading is not one of the enrolled head/specimen pairs')
        rev = hit['revision']
        if type(rev) is not int or not 1<=rev<=1000000:
            raise Rejected('revision must be positive integer')
        rows.add((piece,head,rev,strip,str(width(hit['read']))))
    return {'delivery':key(raw['delivery']),'readings':sorted(map(list,rows)),'masked':ignored}


def form_pairs(spec, pages):
    best = {}
    for page in pages:
        for piece,head,revision,strip,depth in page['readings']:
            identity = (piece,head)
            state = best.get(identity)
            if state is None or revision>state[0]:
                best[identity] = (revision,{(strip,depth)})
            elif revision==state[0]:
                state[1].add((strip,depth))
    valid,pending = [],[]
    for piece in spec['witnesses']:
        heads = [best.get((piece,code)) for code in ('standard','trial')]
        if any(x is None for x in heads):
            pending.append({'piece':piece,'reason':'head-missing'})
        elif any(len(values)!=1 for _,values in heads):
            pending.append({'piece':piece,'reason':'revision-conflict'})
        else:
            a,b = [(rev,*next(iter(values))) for rev,values in heads]
            if a[1]==b[1]:
                pending.append({'piece':piece,'reason':'shared-strip'})
            else:
                valid.append({'piece':piece,'standard':a[2],'trial':b[2],'revisions':[a[0],b[0]],'strips':[a[1],b[1]]})
    details = {'pairs':valid,'pending':pending}
    return {**details,'seal':tag(details),'complete':not pending}


def sources(pages,piece):
    records = [{'delivery':page['delivery'],'head':head,'revision':revision,'strip':strip,'depth':depth}
               for page in pages for specimen,head,revision,strip,depth in page['readings'] if specimen==piece]
    return sorted(records,key=lambda t:(t['head'],-t['revision'],t['delivery'],t['strip']))
