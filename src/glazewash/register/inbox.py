"""Ingest raw slips while preserving independent evidence and provenance."""
import json
from glazewash.store import Ledger,Rejected,key,stored,wire
from .witness import form_pairs,leaf,sources


def pages(db,form):
    return [json.loads(row[0]) for row in db.execute('SELECT body FROM logs WHERE form=? ORDER BY delivery',(form,))]


class Inbox:
    def __init__(self,room):
        self.ledger = Ledger(room)

    def receive(self,form,raw):
        with self.ledger.transaction(write=True) as db:
            normalized = leaf(raw,stored(db,'forms',form))
            identity = (form,normalized['delivery'])
            body = wire(normalized)
            old = db.execute('SELECT body FROM logs WHERE form=? AND delivery=?',identity).fetchone()
            if old and old[0]!=body:
                raise Rejected('delivery already binds different readings')
            if old is None:
                db.execute('INSERT INTO logs VALUES (?,?,?)',(*identity,body))
        return {'form':form,'delivery':normalized['delivery'],'replayed':old is not None,
                'visible':len(normalized['readings']),'masked':normalized['masked']}

    def evidence(self,form):
        with self.ledger.transaction() as db:
            result = form_pairs(stored(db,'forms',form),pages(db,form))
        return {'form':form,**result}

    def lineage(self,form,piece):
        with self.ledger.transaction() as db:
            if key(piece) not in stored(db,'forms',form)['witnesses']:
                raise Rejected('unknown specimen')
            return {'form':form,'piece':piece,'sources':sources(pages(db,form),piece)}

    def deliveries(self,form):
        with self.ledger.transaction() as db:
            spec = stored(db,'forms',form)
            records = pages(db,form)
        valid = form_pairs(spec,records)
        return {'form':form,'ready':valid['complete'],'counts':[{'delivery':row['delivery'],'masked':row['masked'],
                'rows':len(row['readings']),'pieces':sorted({r[0] for r in row['readings']})} for row in records]}

    def with_preview(self,form,raw):
        with self.ledger.transaction() as db:
            spec = stored(db,'forms',form)
            old = pages(db,form)
        updated = form_pairs(spec,[*old,leaf(raw,spec)])
        base = form_pairs(spec,old)
        return {'form':form,'before':base['seal'],'after':updated['seal'],
                'would_clear':sorted({x['piece'] for x in base['pending']}-{x['piece'] for x in updated['pending']}),
                'pending':updated['pending']}

    def gaps(self,form):
        result = self.evidence(form)
        return {'form':form,'unavailable':result['pending'],'paired':len(result['pairs']),
                'can_compare':result['complete']}

    def pair_coverage(self,form):
        with self.ledger.transaction() as db:
            spec = stored(db,'forms',form)
            rows = pages(db,form)
        compared = form_pairs(spec,rows)
        mappings = {r['piece']:r for r in compared['pairs']}
        missing = {r['piece']:r['reason'] for r in compared['pending']}
        stats = []
        for piece in spec['witnesses']:
            if piece in missing:
                stats.append({'piece':piece,'state':missing[piece]})
            else:
                row = mappings[piece]
                stats.append({'piece':piece,'state':'ready','independent':row['strips'][0]!=row['strips'][1],
                              'same_revision':row['revisions'][0]==row['revisions'][1]})
        return {'form':form,'stats':stats,'seal':compared['seal']}

    def payload_compare(self,form,first,second):
        with self.ledger.transaction() as db:
            stored(db,'forms',form)
            catalog = {row['delivery']:row for row in pages(db,form)}
        if key(first) not in catalog or key(second) not in catalog:
            raise Rejected('both deliveries must exist')
        a,b = [set(map(tuple,catalog[code]['readings'])) for code in (first,second)]
        return {'form':form,'deliveries':[first,second],'overlap':[list(t) for t in sorted(a&b)],
                'only_first':len(a-b),'only_second':len(b-a)}

    def without(self,form,delivery):
        with self.ledger.transaction() as db:
            spec = stored(db,'forms',form)
            selected = pages(db,form)
        subset = [row for row in selected if row['delivery']!=key(delivery)]
        if len(subset)==len(selected):
            raise Rejected('delivery not found')
        result = form_pairs(spec,subset)
        return {'form':form,'omitted':delivery,'ready':result['complete'],
                'paired':len(result['pairs']),'pending':result['pending'],'seal':result['seal']}

    def reused_sources(self,form):
        rows = self.evidence(form)['pairs']
        strips = {}
        for piece in rows:
            for source in piece['strips']:
                strips.setdefault(source,[]).append(piece['piece'])
        return {'form':form,'shared':[{'strip':key,'pieces':names} for key,names in sorted(strips.items()) if len(names)>1]}
