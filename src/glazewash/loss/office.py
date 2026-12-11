"""Explain material use against fixed tolerances without consuming paper."""
from fractions import Fraction
from glazewash.form import Book
from glazewash.register import Inbox
from glazewash.store import Rejected,sequence,width
from .tail import assess,changes,loads,pair_delta,paired_at,picture,rank_stats


class LossDesk:
    def __init__(self,room):
        self.book = Book(room)
        self.inbox = Inbox(room)

    def audit(self,form):
        spec = self.book.read(form)
        verified = self.inbox.evidence(form)
        if not verified['complete']:
            return {'form':form,'status':'pending','witness':verified['seal'],
                    'pending':verified['pending'],'bands':[]}
        old,new = loads(verified)
        scopes = [assess(band,old,new) for band in spec['bands']]
        return {'form':form,'status':'ready','witness':verified['seal'],'specimens':len(verified['pairs']),
                'bands':scopes,'standard':old.describe(),'trial':new.describe()}

    def at(self,form,tolerance):
        active = self.inbox.evidence(form)
        old,new = loads(active)
        return {'form':form,'witness':active['seal'],**picture(old,new,width(tolerance))}

    def vector(self,form,raw):
        readings = [width(x) for x in sequence(raw)]
        proof = self.inbox.evidence(form)
        old,new = loads(proof)
        return {'form':form,'witness':proof['seal'],'window':[picture(old,new,x) for x in readings]}

    def ranks(self,form):
        proof = self.inbox.evidence(form)
        old,new = loads(proof)
        return {'form':form,'witness':proof['seal'],'standard':rank_stats(old),'trial':rank_stats(new)}

    def paired(self,form):
        state = self.inbox.evidence(form)
        if not state['complete']:
            raise Rejected('pair comparison cannot use incomplete witnesses')
        return {'form':form,'witness':state['seal'],**pair_delta(state['pairs'])}

    def compare_runs(self,first,second,tolerance):
        u,v = (self.at(form,tolerance) for form in (first,second))
        return {'forms':[first,second],'selected_width':u['tolerance'],'difference_change':str(
                  Fraction(v['difference'])-Fraction(u['difference'])),'proofs':[u['witness'],v['witness']]}

    def endpoint(self,form,band):
        spec = self.book.read(form)
        scheme = next((row for row in spec['bands'] if row['id']==band),None)
        if scheme is None:
            raise Rejected('band not registered')
        return self.vector(form,[scheme['lo'],scheme['hi']])

    def specimen(self,form,tolerance):
        state = self.inbox.evidence(form)
        if not state['complete']:
            raise Rejected('no matched specimen comparison before all heads arrive')
        tolerance = width(tolerance)
        rows = paired_at(state['pairs'],tolerance)
        mean = sum(Fraction(row['delta']) for row in rows)/len(rows)
        return {'form':form,'tolerance':str(tolerance),'pairs':rows,'mean_increment':str(mean)}

    def readout(self,form,raw):
        sampled = self.vector(form,raw)
        return {'form':form,'evidence':sampled['witness'],'by_outcome':changes(sampled['window']),
                'reference_count':len(sampled['window'])}

    def margin(self,form,band):
        result = self.audit(form)
        if result['status']!='ready':
            raise Rejected('no band margin while specimens are pending')
        for row in result['bands']:
            if row['id']==band:
                return {'form':form,'band':band,'threshold':row['worst_tolerance'],
                        'upper_compare':row['worst_difference'],'evidence':result['witness']}
        raise Rejected('band not registered')

    def capacity_view(self,form,tolerance):
        at = self.at(form,tolerance)
        return {'form':form,'allowance':at['tolerance'],'above_threshold':at['above'],
                'difference_count':at['above'][1]-at['above'][0],
                'difference_weight':at['difference'],'reference':at['witness']}

    def band_digest(self,form):
        report = self.audit(form)
        scopes = report['bands']
        return {'form':form,'source':report['witness'],'ready':report['status']=='ready',
                'safe':[row['id'] for row in scopes if row['eligible']],
                'unsafe':[row['id'] for row in scopes if not row['eligible']],
                'remaining_specimens':report.get('pending',[])}
