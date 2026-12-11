"""Retain fixed paper identities and tooling metadata."""
from fractions import Fraction
import json
from glazewash.store import Ledger,Rejected,stored,tag,wire
from .contracts import document,inside,window_for,working_tolerance


class Book:
    def __init__(self,room):
        self.ledger = Ledger(room)

    def add(self,raw):
        spec = document(raw)
        form = spec['id']
        with self.ledger.transaction(write=True) as db:
            insert = db.execute('INSERT OR IGNORE INTO forms VALUES (?,?)',(form,wire(spec)))
            if not insert.rowcount and stored(db,'forms',form)!=spec:
                raise Rejected('paper work order already registered differently')
        return {'form':form,'registered':bool(insert.rowcount),'paper':tag(spec)}

    def read(self,form):
        with self.ledger.transaction() as db:
            return stored(db,'forms',form)

    def list(self):
        with self.ledger.transaction() as db:
            return [{'form':val['id'],'windows':len(val['windows']),'witnesses':len(val['witnesses'])}
                    for val in map(lambda r:json.loads(r[0]),db.execute('SELECT body FROM forms ORDER BY id'))]

    def range(self,form):
        design = self.read(form)
        lows = [Fraction(x['lo']) for x in design['bands']]
        highs = [Fraction(x['hi']) for x in design['bands']]
        return {'form':form,'bands':design['bands'],'extrema':[str(min(lows)),str(max(highs))],
                'witnesses':design['witnesses']}

    def requirements(self,form,window):
        spec = self.read(form)
        panel = window_for(spec,window)
        possible = [{'shim':code,'tolerance':str(working_tolerance(panel,code))} for code in sorted(panel['shims'])]
        for level in possible:
            value = Fraction(level['tolerance'])
            level['bands'] = [row['id'] for row in spec['bands'] if inside(row,value)]
        return {'form':form,'window':panel['id'],'stations':len(panel['standard']),'settings':possible}

    def window_map(self,form):
        spec = self.read(form)
        return {'form':form,'by_window':[{'window':row['id'],'settings':len(row['shims']),
                                         'stations':len(row['standard'])} for row in spec['windows']]}

    def compare(self,first,second):
        a,b = (self.read(form) for form in (first,second))
        b1,b2 = ({row['id']:row for row in x['bands']} for x in (a,b))
        w1,w2 = ({row['id']:row for row in x['windows']} for x in (a,b))
        return {'forms':[first,second],'changed_bands':sorted(k for k in b1.keys()|b2.keys() if b1.get(k)!=b2.get(k)),
                'changed_windows':sorted(k for k in w1.keys()|w2.keys() if w1.get(k)!=w2.get(k)),
                'shared_witnesses':sorted(set(a['witnesses'])&set(b['witnesses']))}

    def settings(self,form):
        design = self.read(form)
        return {'form':form,'windows':[self.reading_map(design,panel) for panel in design['windows']]}

    @staticmethod
    def reading_map(design,panel):
        return {'window':panel['id'],'settings':[
            {'shim':shim,'tolerance':str(reading),'bands':[band['id'] for band in design['bands'] if inside(band,reading)]}
            for shim in sorted(panel['shims']) for reading in (working_tolerance(panel,shim),)]}

    def uncovered(self,form):
        details = self.settings(form)
        return {'form':form,'outside':[{'window':row['window'],'shim':setting['shim'],'tolerance':setting['tolerance']}
                                      for row in details['windows'] for setting in row['settings'] if not setting['bands']]}

    def intersections(self,form):
        design = self.read(form)
        bands = design['bands']
        rows = []
        for index,left in enumerate(bands):
            for right in bands[index+1:]:
                lower = max(Fraction(left['lo']),Fraction(right['lo']))
                upper = min(Fraction(left['hi']),Fraction(right['hi']))
                if lower<=upper:
                    rows.append({'bands':[left['id'],right['id']],'common':[str(lower),str(upper)],'touch':lower==upper})
        return {'form':form,'intersections':rows}

    def tooling(self,form,window):
        panel = window_for(self.read(form),window)
        stations = [{'index':i,'old_unwiped':int(Fraction(a)>0),'trial_unwiped':int(Fraction(b)>0)}
                    for i,(a,b) in enumerate(zip(panel['standard'],panel['trial']))]
        return {'form':form,'window':window,'meter_stations':len(stations),'stations':stations,
                'shims':sorted(panel['shims']),'base_clearance':panel['ceiling']}

    def change_settings(self,form,window,first,second):
        design = self.read(form)
        panel = window_for(design,window)
        a,b = (working_tolerance(panel,code) for code in (first,second))
        first_bands,second_bands = ({x['id'] for x in design['bands'] if inside(x,width)} for width in (a,b))
        return {'form':form,'window':window,'difference':str(b-a),'leaving':sorted(first_bands-second_bands),
                'entering':sorted(second_bands-first_bands),'unchanged':sorted(first_bands&second_bands)}

    def band_window(self,form,band):
        design = self.read(form)
        selected = next((row for row in design['bands'] if row['id']==band),None)
        if selected is None:
            raise Rejected('band not registered')
        annotated = (self.reading_map(design,panel) for panel in design['windows'])
        return {'form':form,'band':selected,'reachable':[{'window':panel['window'],'shim':r['shim']}
                 for panel in annotated for r in panel['settings'] if band in r['bands']]}
