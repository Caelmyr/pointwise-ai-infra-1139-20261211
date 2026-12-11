"""Command line for a local proof desk and a separate print room."""
from argparse import ArgumentParser
from pathlib import Path
import sys
from glazewash.authorization import Permits
from glazewash.delivery import Shop
from glazewash.form import Book
from glazewash.http import serve
from glazewash.loss import LossDesk
from glazewash.press import Table
from glazewash.register import Inbox
from glazewash.store import Rejected,read,wire
from glazewash.workshop.runbook import Runbook


COMMANDS = {
    'form':(Book,'add','@file'),'forms':(Book,'list',''),'form-record':(Book,'read','form'),
    'ranges':(Book,'range','form'),'window-guide':(Book,'requirements','form window'),
    'windows':(Book,'window_map','form'),'form-compare':(Book,'compare','first second'),
    'receive':(Inbox,'receive','form @file'),'evidence':(Inbox,'evidence','form'),
    'lineage':(Inbox,'lineage','form piece'),'deliveries':(Inbox,'deliveries','form'),
    'preview-proof':(Inbox,'with_preview','form @file'),'gaps':(Inbox,'gaps','form'),
    'paired-coverage':(Inbox,'pair_coverage','form'),
    'audit':(LossDesk,'audit','form'),'at':(LossDesk,'at','form tolerance'),
    'sample-at':(LossDesk,'vector','form @file'),'ranks':(LossDesk,'ranks','form'),
    'paired':(LossDesk,'paired','form'),'compare-audits':(LossDesk,'compare_runs','first second tolerance'),
    'band-limits':(LossDesk,'endpoint','form band'),
    'issue':(Permits,'issue','form style'),'install':(Permits,'install','@file'),
    'export':(Permits,'export','form path'),'permit':(Permits,'opened','form'),
    'scope':(Permits,'scope','form'),'permit-compare':(Permits,'compare','form path'),
    'backing':(Permits,'backing','form tolerance'),'installed':(Permits,'active',''),
    'current-proof':(Permits,'comparison','form'),
    'mount':(Table,'mount','@file'),'paper':(Table,'view','form'),'meter':(Table,'actual','form window'),
    'material':(Table,'material','form'),'openings':(Table,'openings','form'),
    'preview':(Table,'preview','form window backing'),
    'receipt':(Shop,'receipt','form ref'),'events':(Shop,'events','form'),'usage':(Shop,'usage','form'),
    'receipt-page':(Shop,'page','form #after #length'),'run-review':(Shop,'review','form'),
    'demo':(Runbook,'demo',''),'fault-replay':(Runbook,'fault',''),'reorder-demo':(Runbook,'reorder',''),
    'transfer-demo':(Runbook,'transfer',''),'shim-demo':(Runbook,'shim_demo',''),
    'material-demo':(Runbook,'compare_material',''),
    'form-settings':(Book,'settings','form'),'uncovered':(Book,'uncovered','form'),
    'intersections':(Book,'intersections','form'),'tooling':(Book,'tooling','form window'),
    'delivery-overlap':(Inbox,'payload_compare','form first second'),'without-delivery':(Inbox,'without','form delivery'),
    'specimen-readout':(LossDesk,'specimen','form tolerance'),'readout':(LossDesk,'readout','form @file'),
    'margin':(LossDesk,'margin','form band'),'capacity-view':(LossDesk,'capacity_view','form tolerance'),
    'permit-window':(Permits,'window_sheet','form window'),'pending-permits':(Permits,'pending',''),
    'permit-delta':(Permits,'compare_local','form other'),'setup-changes':(Table,'setup_changes','form'),
    'backing-use':(Table,'backing_use','form'),'station-check':(Table,'station_check','form window'),
    'result-counts':(Shop,'counts','form'),'window-history':(Shop,'window_history','form window'),
    'continuity':(Shop,'continuity','form'),'receipt-compare':(Shop,'compare_receipts','form first second'),
    'ledger-demo':(Runbook,'ledger_demo',''),
    'setting-delta':(Book,'change_settings','form window first second'),'band-window':(Book,'band_window','form band'),
    'reused-strips':(Inbox,'reused_sources','form'),'band-digest':(LossDesk,'band_digest','form'),
    'external-permit':(Permits,'inspect_external','path'),'meters':(Table,'meters','form'),
    'impressions':(Shop,'impressions','form'),
}


def run(argv=None):
    parser = ArgumentParser(description='Glaze plate desk and paper wash meter')
    parser.add_argument('--room',type=Path,default=Path('work'))
    children = parser.add_subparsers(dest='command',required=True)
    for cmd,(_,_,spec) in COMMANDS.items():
        sub = children.add_parser(cmd)
        for part in spec.split():
            sub.add_argument(part.lstrip('@#'),type=int if part.startswith('#') else str)
    for action in ('print','shim'):
        children.add_parser(action).add_argument('file')
    bench = children.add_parser('bench')
    bench.add_argument('--count',type=int,default=20)
    service = children.add_parser('serve')
    service.add_argument('--listen',default='127.0.0.1')
    service.add_argument('--port',type=int,default=23252)
    args = parser.parse_args(argv)
    entry = args.command
    try:
        if entry=='serve':
            return serve(args.room,args.listen,args.port)
        if entry in ('print','shim'):
            output = Shop(args.room).execute(entry,read(args.file))
        elif entry=='bench':
            output = Runbook(args.room).bench(args.count)
        else:
            engine,method,contract = COMMANDS[entry]
            options = [getattr(args,token.lstrip('@#')) for token in contract.split()]
            values = [read(value) if token.startswith('@') else value for token,value in zip(contract.split(),options)]
            output = getattr(engine(args.room),method)(*values)
        print(wire(output))
        return 0
    except Rejected as fault:
        print(wire({'error':str(fault)}),file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(run())
