"""Stable journal references and immutable workshop receipts."""
import json
from glazewash.store import Rejected,key,wire


def found(db,form,ref):
    return db.execute('SELECT action,result FROM ledger WHERE form=? AND ticket=?',(key(form),key(ref))).fetchone()


def earlier(db,form,ref,command):
    old = found(db,form,ref)
    if old is None:
        return None
    if old[0]!=wire(command):
        raise Rejected('reference already used for another machine action')
    return json.loads(old[1])


def remember(db,form,ref,command,result):
    db.execute('INSERT INTO ledger(form,ticket,action,result) VALUES (?,?,?,?)',(form,ref,wire(command),wire(result)))


def history(db,form):
    return [json.loads(row[0]) for row in db.execute('SELECT result FROM ledger WHERE form=? ORDER BY seq',(key(form),))]


def window(db,form,after,count):
    return [(seq,json.loads(row)) for seq,row in db.execute(
        'SELECT seq,result FROM ledger WHERE form=? AND seq>? ORDER BY seq LIMIT ?',(key(form),after,count))]



def classifications(data):
    groups = {}
    for row in data:
        ident = (row['action'],row['state'])
        groups[ident] = groups.get(ident,0)+1
    return [{'action':kind,'state':outcome,'number':n} for (kind,outcome),n in sorted(groups.items())]
