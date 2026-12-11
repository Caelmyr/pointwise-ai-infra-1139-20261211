"""Summarize witness readings and historical endpoint comparisons."""
from bisect import bisect_right
from fractions import Fraction as F
from itertools import accumulate
from glazewash.store import Rejected


class Load:
    def __init__(self,stream):
        self.values = sorted(map(F,stream))
        self.prefix = list(accumulate(self.values,initial=F(0)))
        self.squares = list(accumulate((value**2 for value in self.values),initial=F(0)))
        if not self.values:
            raise Rejected('witness stream contains no paired readings')

    def wear(self,tolerance):
        at = F(tolerance)
        past = bisect_right(self.values,at)
        return (self.squares[-1]-self.squares[past]
                -2*at*(self.prefix[-1]-self.prefix[past])+at**2*(len(self.values)-past))

    def mean(self,tolerance):
        return self.wear(tolerance)/len(self.values)

    def above(self,tolerance):
        return len(self.values)-bisect_right(self.values,F(tolerance))

    def describe(self):
        n = len(self.values)
        return {'n':n,'lowest':str(self.values[0]),'highest':str(self.values[-1]),
                'mean':str(self.prefix[-1]/n),'dry':n-self.above(0)}


def loads(evidence):
    if not evidence['complete']:
        raise Rejected('every specimen requires current independent readings')
    return tuple(Load(pair[head] for pair in evidence['pairs']) for head in ('standard','trial'))


def picture(old,new,tolerance):
    old_mean,new_mean = [branch.mean(tolerance) for branch in (old,new)]
    return {'tolerance':str(F(tolerance)),'standard':str(old_mean),'trial':str(new_mean),
            'difference':str(new_mean-old_mean),'above':[old.above(tolerance),new.above(tolerance)]}


def assess(band,old,new):
    tested = sorted({F(band['lo']),F(band['hi'])})
    trace = [picture(old,new,reading) for reading in tested]
    worst = max(trace,key=lambda row:F(row['difference']))
    return {**band,'points':trace,'eligible':F(worst['difference'])<=0,
            'worst_tolerance':worst['tolerance'],'worst_difference':worst['difference']}


def rank_stats(load):
    n = len(load.values)
    return [{'name':name,'width':str(load.values[(n-1)*numerator//denom])}
            for name,numerator,denom in (('bottom',0,1),('lower-half',1,2),('upper-quarter',3,4),('top',1,1))]


def pair_delta(pairs):
    deltas = [F(row['trial'])-F(row['standard']) for row in pairs]
    return {'more':sum(d>0 for d in deltas),'less':sum(d<0 for d in deltas),'equal':sum(d==0 for d in deltas),
            'highest':str(max(deltas)),'lowest':str(min(deltas))}



def paired_at(pairs,tolerance):
    allowance = F(tolerance)
    groups = []
    for pair in pairs:
        before,after = [max(F(0),F(pair[head])-allowance)**2 for head in ('standard','trial')]
        groups.append({'piece':pair['piece'],'standard':str(before),'trial':str(after),
                       'delta':str(after-before)})
    return groups


def changes(points):
    by_kind = {'better':[],'worse':[],'unchanged':[]}
    for row in points:
        delta = F(row['difference'])
        label = 'better' if delta<0 else 'worse' if delta>0 else 'unchanged'
        by_kind[label].append(row['tolerance'])
    return by_kind
