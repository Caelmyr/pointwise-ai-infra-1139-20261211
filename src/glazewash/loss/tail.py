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


def band_candidates(band,old,new):
    """All tolerances that can host the exact maximum of D(T) on a closed band.

    Mean wear of a plate is piecewise quadratic in T: between two registered
    thickness readings the active stations are fixed, so the delta of the two
    mean-wear curves is a quadratic whose maximum on each closed segment is at
    an endpoint or at its rational vertex.  Endpoints alone miss interior
    regressions (the reported defect).
    """
    lo,hi = F(band['lo']),F(band['hi'])
    grid = sorted({lo,hi}|{value for load in (old,new) for value in load.values if lo<=value<=hi})
    candidates = set(grid)
    for left,right in zip(grid,grid[1:]):
        candidates.add(left)
        candidates.add(right)
        # On [left,right] no registered reading lies strictly inside, so the
        # active stations are exactly those thicker than left.  Each plate's
        # wear sum is Q(T) = s2 - 2*s1*T + k*T^2; D = (Q_new-Q_old)/n.
        coefficients = []
        for load in (old,new):
            past = bisect_right(load.values,left)
            coefficients.append((len(load.values)-past,
                                 load.prefix[-1]-load.prefix[past],
                                 load.squares[-1]-load.squares[past]))
        (k_old,s1_old,s2_old),(k_new,s1_new,s2_new) = coefficients
        dk = k_new-k_old
        d1 = s1_new-s1_old
        d2 = s2_new-s2_old
        if dk:
            vertex = d1/dk
            if left<=vertex<=right:
                candidates.add(vertex)
    return sorted(candidates)


def assess(band,old,new):
    # The verdict scans every critical tolerance of the whole closed band,
    # not just the two printed edges; all arithmetic stays rational.
    trace = [picture(old,new,reading) for reading in band_candidates(band,old,new)]
    by_tolerance = {row['tolerance']:row for row in trace}
    worst = trace[0]
    for row in trace[1:]:
        if F(row['difference'])>F(worst['difference']):
            worst = row
    return {**band,'points':trace,'rule':'whole-closed-band',
            'eligible':F(worst['difference'])<=0,
            'worst_tolerance':worst['tolerance'],'worst_difference':worst['difference'],
            'lo_difference':by_tolerance[str(F(band['lo']))]['difference'],
            'hi_difference':by_tolerance[str(F(band['hi']))]['difference']}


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
