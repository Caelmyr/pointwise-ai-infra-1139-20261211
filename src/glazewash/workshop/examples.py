"""Ordinary paired reads and small two-window paper layouts."""
FORM = 'celadon'
STOCK = [0,1,3,5]
TRIAL = [0,1,2,4]


def spec(form=FORM,old=None,new=None,bands=None,windows=None):
    old = STOCK if old is None else old
    new = TRIAL if new is None else new
    tolerances = {'left':1,'right':2} if windows is None else windows
    regions = [('narrow',1,2),('wide',4,5)] if bands is None else bands
    return {'id':form,'witnesses':[f'piece-{i}' for i in range(len(old))],
            'bands':[{'id':name,'lo':lo,'hi':hi} for name,lo,hi in regions],
            'windows':[{'id':name,'ceiling':value,'shims':{'flat':0,'raised':3},
                        'standard':list(old),'trial':list(new)} for name,value in tolerances.items()]}


def item(index,which,read,revision=1):
    return {'piece':f'piece-{index}','head':which,'strip':f'{which}-{index}',
            'revision':revision,'read':read,'visible':True}


def pages(old=None,new=None):
    old = STOCK if old is None else old
    new = TRIAL if new is None else new
    rows = [item(i,head,value) for head,series in [('standard',old),('trial',new)] for i,value in enumerate(series)]
    masked = {'piece':None,'head':None,'strip':None,'revision':None,'read':None,'visible':False}
    return [{'delivery':'east','readings':rows[::2]},{'delivery':'west','readings':rows[1::2]+[masked]}]


def mount(windows=None,form=FORM):
    names = ('left','right') if windows is None else windows
    return {'form':form,'shims':{name:'flat' for name in names}}


def press(ref,windows,joined=False,form=FORM):
    return {'form':form,'ref':ref,'windows':windows,'joined':joined}


def shim(ref,window,value,form=FORM):
    return {'form':form,'ref':ref,'window':window,'shim':value}
