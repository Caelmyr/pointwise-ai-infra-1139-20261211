#!/usr/bin/env python3
"""GlazeWash GSB acceptance driver.

Runs the whole duty scenario from the task statement against the real CLI,
the real SQLite ledgers and a real HTTP press service that is stopped and
restarted mid-scenario:

  Stage 1  F1 calibration [1,1,1,1,1,6] vs [0,0,0,0,4,5] on closed band
           [0,1]: endpoint tie at 0 but interior worst delta 1/6 at 1/2,
           so the candidate is withheld; a single window at tolerance 3/4
           is actually pressed and the machine readback is asserted.
  Stage 2  F2 fixture [0,0,4,4,5] vs [2,2,2,3,6], bands [1,2] (approved)
           and [4,5] (rejected, worst 3/5 at 4); two windows at tol 2/4.
           The per-band duty mode uses split deliveries; the mixed-plate
           joined request gets a readable pending receipt and replays.
  Stage 3  The conservative same-plate alternative (uniform old backing) is
           run on a separate real press to compare impressions and material.
  Stage 4  Another per-band permit paper with initial tolerances 1/2: left
           printed, right gets a legal +3 shim (2 -> 5), the HTTP service is
           exited and restarted, right is printed against the live tolerance,
           original receipts and cumulative passes are read back and the
           original right request number is resent.

Rerun:  python3 -B scripts/verify_gsb.py
(or:    ./scripts/verify.sh  -> unit tests plus this driver)
"""
import json
import os
import shutil
import signal
import socket
import subprocess
import time
import traceback
from fractions import Fraction
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPO = Path(__file__).resolve().parents[1]
RUN = REPO / 'run'
ROOT = REPO / 'work' / 'gsb-verify'
PAY = ROOT / 'payloads'

F1_OLD = [1, 1, 1, 1, 1, 6]
F1_NEW = [0, 0, 0, 0, 4, 5]
F2_OLD = [0, 0, 4, 4, 5]
F2_NEW = [2, 2, 2, 3, 6]

checks = []
report = {'stages': {}, 'checks': []}


def check(stage, name, condition, detail=''):
    ok = bool(condition)
    checks.append({'stage': stage, 'name': name, 'ok': ok, 'detail': detail})
    report['checks'].append(checks[-1])
    mark = 'PASS' if ok else 'FAIL'
    print(f'  [{mark}] {stage}: {name}' + (f' -- {detail}' if detail and not ok else ''))
    if not ok:
        raise AssertionError(f'{stage} :: {name} {detail}')


def banner(title):
    print('\n' + '=' * 78)
    print(title)
    print('=' * 78)


def write_json(stage, name, obj):
    path = PAY / stage / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return path


def cli(room, *args):
    proc = subprocess.run([str(RUN), '--room', str(room), *args], cwd=REPO,
                          text=True, capture_output=True, env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    if proc.returncode != 0:
        raise AssertionError(
            f'CLI failed: run --room {room} {" ".join(args)}\n'
            f'rc={proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}')
    lines = [line for line in proc.stdout.strip().splitlines() if line.strip()]
    return json.loads(lines[-1]) if lines else None


def form_spec(form, old, new, bands, windows):
    return {
        'id': form,
        'witnesses': [f'p{i}' for i in range(len(old))],
        'bands': [{'id': bid, 'lo': lo, 'hi': hi} for bid, lo, hi in bands],
        'windows': [{'id': wid, 'ceiling': ceiling, 'shims': shims,
                     'standard': list(old), 'trial': list(new)}
                    for wid, ceiling, shims in windows],
    }


def register_and_proof(stage, proof_room, spec, old, new):
    form = spec['id']
    cli(proof_room, 'form', str(write_json(stage, f'{form}.form.json', spec)))
    rows = []
    for i, (before, after) in enumerate(zip(old, new)):
        rows.append({'piece': f'p{i}', 'head': 'standard', 'strip': f's-{i}',
                     'revision': 1, 'read': before, 'visible': True})
        rows.append({'piece': f'p{i}', 'head': 'trial', 'strip': f't-{i}',
                     'revision': 1, 'read': after, 'visible': True})
    for delivery, readings in (('east', rows[::2]), ('west', rows[1::2])):
        leaf = {'delivery': delivery, 'readings': readings}
        cli(proof_room, 'receive', form, str(write_json(stage, f'{form}.{delivery}.json', leaf)))
    return cli(proof_room, 'audit', form)


def recut_recheck(stage, proof_room, form, old, new, seal):
    rows = []
    for i, (before, after) in enumerate(zip(old, new)):
        rows.append({'piece': f'p{i}', 'head': 'standard', 'strip': f's-{i}',
                     'revision': 1, 'read': before, 'visible': True})
        rows.append({'piece': f'p{i}', 'head': 'trial', 'strip': f't-{i}',
                     'revision': 1, 'read': after, 'visible': True})
    # Same physical evidence, re-cut into one page and rows reversed, new id.
    leaf = {'delivery': f'recut-{form}', 'readings': list(reversed(rows))}
    cli(proof_room, 'receive', form, str(write_json(stage, f'{form}.recut.json', leaf)))
    again = cli(proof_room, 'audit', form)
    check(stage, '同一批证据重排/重切/重送不改变证据封印与判定',
          again['witness'] == seal and again['status'] == 'ready',
          f"seal {seal[:12]} -> {again['witness'][:12]}")
    return again


def issue_install_mount(stage, proof_room, press_room, form, style, shims, tag):
    issued = cli(proof_room, 'issue', form, style)
    permit_path = ROOT / f'permit-{tag}.json'
    cli(proof_room, 'export', form, str(permit_path))
    installed = cli(press_room, 'install', str(permit_path))
    mount_path = write_json(stage, f'mount-{tag}.json', {'form': form, 'shims': shims})
    mounted = cli(press_room, 'mount', str(mount_path))
    return issued, installed, mounted, permit_path


def print_req(stage, room, form, ref, windows, joined):
    path = write_json(stage, f'print-{ref}.json',
                      {'form': form, 'ref': ref, 'windows': windows, 'joined': joined})
    return cli(room, 'print', str(path))


def shim_req(stage, room, form, ref, window, shim):
    path = write_json(stage, f'shim-{ref}.json',
                      {'form': form, 'ref': ref, 'window': window, 'shim': shim})
    return cli(room, 'shim', str(path))


def free_port():
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class HttpPress:
    def __init__(self, room, port, tag):
        self.room = room
        self.port = port
        self.tag = tag
        self.proc = None
        self.log = None

    def start(self):
        self.log = open(ROOT / f'http-{self.tag}.log', 'wb')
        self.proc = subprocess.Popen(
            [str(RUN), '--room', str(self.room), 'serve', '--listen', '127.0.0.1', '--port', str(self.port)],
            cwd=REPO, stdout=self.log, stderr=subprocess.STDOUT,
            env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        deadline = time.time() + 20
        last = ''
        while time.time() < deadline:
            if self.proc.poll() is not None:
                self.log.close()
                raise RuntimeError(f'HTTP server exited early; log:\n{(ROOT / f"http-{self.tag}.log").read_text()}')
            try:
                with urlopen(f'http://127.0.0.1:{self.port}/healthz', timeout=1) as response:
                    if response.status == 200:
                        return
            except Exception as exc:  # noqa: BLE001 - wait for boot
                last = str(exc)
                time.sleep(0.25)
        raise RuntimeError(f'HTTP server never became healthy: {last}')

    def stop(self):
        if self.proc is None:
            return
        self.proc.send_signal(signal.SIGINT)
        try:
            self.proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.log:
            self.log.close()

    def call(self, method, path, payload=None):
        data = json.dumps(payload).encode('utf-8') if payload is not None else None
        request = Request(f'http://127.0.0.1:{self.port}{path}', data=data, method=method,
                          headers={'Content-Type': 'application/json'} if data else {})
        try:
            with urlopen(request, timeout=8) as response:
                return response.status, json.loads(response.read().decode('utf-8'))
        except HTTPError as exc:
            return exc.code, json.loads(exc.read().decode('utf-8'))


def wear_total(receipts):
    return str(sum((Fraction(sheet['wear'])
                    for receipt in receipts for sheet in receipt.get('sheets', [])),
                   Fraction(0)))


def stage_one():
    banner('Stage 1  全闭容差带校准 + 单窗容差 3/4 实压 (fixture F1)')
    stage = 'stage1'
    form = 'f1-band'
    proof_room = ROOT / 'rooms' / 'f1-proof'
    press_room = ROOT / 'rooms' / 'f1-press'
    spec = form_spec(form, F1_OLD, F1_NEW, [('band01', 0, 1)],
                     [('win34', '3/4', {'flat': 0})])
    audit = register_and_proof(stage, proof_room, spec, F1_OLD, F1_NEW)
    band = audit['bands'][0]
    report['stages']['stage1_audit'] = band
    print('  audit band01:', json.dumps({k: band[k] for k in
          ('eligible', 'rule', 'lo_difference', 'worst_tolerance', 'worst_difference', 'hi_difference')},
          ensure_ascii=False, sort_keys=True))
    print('  critical points:', [(p['tolerance'], p['difference']) for p in band['points']])
    check(stage, '两端差均为 0', band['lo_difference'] == '0' and band['hi_difference'] == '0',
          f"lo={band['lo_difference']} hi={band['hi_difference']}")
    check(stage, '中间 1/2 处差值为 1/6（端点报告漏掉的回归）',
          band['worst_tolerance'] == '1/2' and band['worst_difference'] == '1/6'
          and band['eligible'] is False, json.dumps(band, ensure_ascii=False))
    recut = recut_recheck(stage, proof_room, form, F1_OLD, F1_NEW, audit['witness'])
    recut_band = recut['bands'][0]
    check(stage, '重切后全带判定仍是 1/2 @ +1/6 拒绝',
          recut_band['worst_tolerance'] == '1/2' and recut_band['worst_difference'] == '1/6'
          and recut_band['eligible'] is False)
    issued, _, _, _ = issue_install_mount(stage, proof_room, press_room, form, 'separate',
                                          {'win34': 'flat'}, 'f1')
    check(stage, '按带许可不批准 [0,1]（approved 为空，印台回落旧版）', issued['approved'] == [],
          str(issued.get('approved')))
    preview_old = cli(press_room, 'preview', form, 'win34', 'standard')
    preview_new = cli(press_room, 'preview', form, 'win34', 'trial')
    print('  preview standard@3/4 removed/wear:', preview_old['removed'], preview_old['wear'])
    print('  preview trial@3/4    removed/wear:', preview_new['removed'], preview_new['wear'])
    check(stage, '候选版在 3/4 的预测磨耗 229/8 高于旧版 223/8',
          preview_old['wear'] == '223/8' and preview_new['wear'] == '229/8')
    receipt = print_req(stage, press_room, form, 'press-3-4', ['win34'], False)
    readback = cli(press_room, 'receipt', form, 'press-3-4')
    meter = cli(press_room, 'meter', form, 'win34')
    material = cli(press_room, 'material', form)
    sheet = receipt['sheets'][0]
    report['stages']['stage1_receipt'] = readback
    print('  机台回读: backing=%s limit=%s' % (sheet['backing'], sheet['limit']))
    print('  各工位擦除量:', sheet['station_removed'])
    print('  擦除总量 removed=%s  磨耗 wear=%s' % (sheet['removed'], sheet['wear']))
    print('  meter 实读:', json.dumps(meter['meter'], ensure_ascii=False, sort_keys=True),
          ' taken=%s' % meter['taken'])
    print('  material:', json.dumps(material, ensure_ascii=False, sort_keys=True))
    check(stage, '真实压印状态 printed 且请求回执可回读', receipt['state'] == 'printed' and readback == receipt)
    check(stage, '机台采用旧版 standard', sheet['backing'] == 'standard', sheet['backing'])
    check(stage, '实测工作容差为有理数 3/4', sheet['limit'] == '3/4' and meter['meter']['limit'] == '3/4')
    check(stage, '擦除量与磨耗精确回读',
          sheet['station_removed'] == ['1/4'] * 5 + ['21/4']
          and sheet['removed'] == '13/2' and sheet['wear'] == '223/8',
          json.dumps(sheet, ensure_ascii=False))
    check(stage, '印台独立账记录 1 次压印、旧版材料 13/2',
          material['passes'] == 1 and material['removed'] == '13/2' and material['trial_windows'] == 0,
          json.dumps(material))


def stage_two():
    banner('Stage 2  F2 双带两窗 (tol 2/4)：按带分窗（值班实际方式 A）+ 混版合印挂起')
    stage = 'stage2'
    form = 'f2-mix'
    proof_room = ROOT / 'rooms' / 'f2-proof'
    press_room = ROOT / 'rooms' / 'f2-press'
    spec = form_spec(form, F2_OLD, F2_NEW, [('b1', 1, 2), ('b2', 4, 5)],
                     [('low', 2, {'flat': 0}), ('high', 4, {'flat': 0})])
    audit = register_and_proof(stage, proof_room, spec, F2_OLD, F2_NEW)
    bands = {row['id']: row for row in audit['bands']}
    report['stages']['stage2_audit'] = audit['bands']
    for bid, row in bands.items():
        print('  band', bid, json.dumps({k: row[k] for k in
              ('eligible', 'lo_difference', 'worst_tolerance', 'worst_difference', 'hi_difference')},
              ensure_ascii=False, sort_keys=True))
    check(stage, '带 [1,2] 全闭区间不增磨耗（最差差 0 @2）→ 获准',
          bands['b1']['eligible'] is True and bands['b1']['worst_tolerance'] == '2'
          and bands['b1']['worst_difference'] == '0')
    check(stage, '带 [4,5] 中段? 全带最大差 3/5 @4 → 不获准',
          bands['b2']['eligible'] is False and bands['b2']['worst_tolerance'] == '4'
          and bands['b2']['worst_difference'] == '3/5')
    issued, _, _, _ = issue_install_mount(stage, proof_room, press_room, form, 'separate',
                                          {'low': 'flat', 'high': 'flat'}, 'f2-separate')
    check(stage, '按带许可只批准 b1', issued['approved'] == ['b1'], str(issued['approved']))
    scope = cli(press_room, 'scope', form)
    check(stage, '印台账房独立验收许可范围', scope['approved'] == ['b1']
          and {b['id']: b['approved'] for b in scope['bands']} == {'b1': True, 'b2': False},
          json.dumps(scope, ensure_ascii=False))

    joined = print_req(stage, press_room, form, 'join-mixed', ['low', 'high'], True)
    print('  合印请求结果 state=%s reason=%s backings=%s' %
          (joined['state'], joined.get('reason'), joined.get('backings')))
    print('  挂起计划:', [(p['window'], p['backing'], p['limit'], p['removed'], p['wear'])
                        for p in joined.get('plan', [])])
    check(stage, '混底版合印返回业务挂起 pending（不是统计错误、不是 Rejected）',
          joined['state'] == 'pending' and joined['reason'] == 'mixed-backing-join'
          and joined['backings'] == ['standard', 'trial'])
    pending_readback = cli(press_room, 'receipt', form, 'join-mixed')
    replay = print_req(stage, press_room, form, 'join-mixed', ['low', 'high'], True)
    paper0 = cli(press_room, 'paper', form)
    review = cli(press_room, 'run-review', form)
    check(stage, '挂起回执可回读且原请求号重送得到同一回执',
          pending_readback == joined and replay == joined)
    check(stage, '挂起不消耗任何窗与压印次数',
          paper0['passes'] == 0 and paper0['printed'] == {}, json.dumps(paper0))
    check(stage, '挂起请求进入巡检 held 清单', 'join-mixed' in review['held'], str(review['held']))

    low = print_req(stage, press_room, form, 'low-approved', ['low'], False)
    high = print_req(stage, press_room, form, 'high-old', ['high'], False)
    print('  low(tol2→b1→trial):', json.dumps(
        {k: low['sheets'][0][k] for k in ('backing', 'limit', 'station_removed', 'removed', 'wear')},
        ensure_ascii=False))
    print('  high(tol4→b2拒→standard):', json.dumps(
        {k: high['sheets'][0][k] for k in ('backing', 'limit', 'station_removed', 'removed', 'wear')},
        ensure_ascii=False))
    check(stage, 'tol=2 左窗采用候选版 trial，料量 5 / 磨耗 17',
          low['sheets'][0]['backing'] == 'trial' and low['sheets'][0]['limit'] == '2'
          and low['sheets'][0]['station_removed'] == ['0', '0', '0', '1', '4']
          and low['sheets'][0]['removed'] == '5' and low['sheets'][0]['wear'] == '17')
    check(stage, 'tol=4 右窗沿用旧版 standard，料量 1 / 磨耗 1',
          high['sheets'][0]['backing'] == 'standard' and high['sheets'][0]['limit'] == '4'
          and high['sheets'][0]['station_removed'] == ['0', '0', '0', '0', '1']
          and high['sheets'][0]['removed'] == '1' and high['sheets'][0]['wear'] == '1')
    usage = cli(press_room, 'usage', form)
    material = cli(press_room, 'material', form)
    impressions = cli(press_room, 'impressions', form)
    check(stage, '方式 A 用掉 2 次压印、2 个窗，印台独立料量 6',
          usage['impressions'] == 2 and usage['spent'] == 2
          and usage['by_backing'] == {'standard': '1', 'trial': '5'}
          and material['removed'] == '6' and material['passes'] == 2
          and impressions['passes'] == 2, json.dumps({'usage': usage, 'material': material}, ensure_ascii=False))
    # The pending join still replays after split delivery.
    replay_again = print_req(stage, press_room, form, 'join-mixed', ['low', 'high'], True)
    check(stage, '分窗交付后原合印挂起仍可重送且不新增压印',
          replay_again == joined and cli(press_room, 'usage', form)['impressions'] == 2)
    report['stages']['mode_a'] = {
        'mode': 'per-band split delivery (chosen duty mode)',
        'impressions': usage['impressions'], 'windows': usage['spent'],
        'removed_total': material['removed'], 'wear_total': wear_total([low, high]),
        'by_backing': usage['by_backing'],
        'pending_ref': 'join-mixed',
    }
    print('  方式 A 汇总:', json.dumps(report['stages']['mode_a'], ensure_ascii=False, sort_keys=True))


def stage_three():
    banner('Stage 3  同纸样另一种方式：整张保守旧版一次合印（真实印台对照 B）')
    stage = 'stage3'
    form = 'f2-mix'  # identical paper design; fully separate proof/press ledgers
    proof_room = ROOT / 'rooms' / 'f2join-proof'
    press_room = ROOT / 'rooms' / 'f2join-press'
    spec = form_spec(form, F2_OLD, F2_NEW, [('b1', 1, 2), ('b2', 4, 5)],
                     [('low', 2, {'flat': 0}), ('high', 4, {'flat': 0})])
    register_and_proof(stage, proof_room, spec, F2_OLD, F2_NEW)
    issued, _, _, _ = issue_install_mount(stage, proof_room, press_room, form, 'uniform',
                                          {'low': 'flat', 'high': 'flat'}, 'f2-uniform')
    print('  uniform 许可:', json.dumps({k: issued[k] for k in ('style', 'approved')}, ensure_ascii=False))
    check(stage, 'uniform 策略在 b2 不获准后给空获准集 → 全纸保守旧版',
          issued['style'] == 'uniform' and issued['approved'] == [])
    joined = print_req(stage, press_room, form, 'join-old', ['low', 'high'], True)
    material = cli(press_room, 'material', form)
    backing_use = cli(press_room, 'backing-use', form)
    print('  合印回执:', joined['state'], 'passes_used=', joined.get('passes_used'))
    for sheet in joined['sheets']:
        print('   ', sheet['window'], sheet['backing'], 'limit=', sheet['limit'],
              'removed=', sheet['removed'], 'wear=', sheet['wear'], sheet['station_removed'])
    check(stage, '方式 B 一次合印 1 次压印，两窗均为 standard',
          joined['state'] == 'printed' and joined['passes_used'] == 1
          and [s['backing'] for s in joined['sheets']] == ['standard', 'standard']
          and [s['removed'] for s in joined['sheets']] == ['7', '1'])
    check(stage, '印台独立记录方式 B 料量 removed=8、旧版 2 窗',
          material['passes'] == 1 and material['removed'] == '8' and material['trial_windows'] == 0
          and backing_use['totals']['standard'] == {'windows': 2, 'removed': '8'},
          json.dumps({'material': material, 'backing_use': backing_use}, ensure_ascii=False))
    report['stages']['mode_b'] = {
        'mode': 'single joined impression, conservative old plate across the sheet',
        'impressions': 1, 'windows': 2, 'removed_total': material['removed'],
        'wear_total': wear_total([joined]), 'by_backing': backing_use['totals'],
    }
    print('  方式 B 汇总:', json.dumps(report['stages']['mode_b'], ensure_ascii=False, sort_keys=True))
    a, b = report['stages']['mode_a'], report['stages']['mode_b']
    comparison = {
        'same_paper': 'f2-mix windows low@2 / high@4, identical meter sequences and evidence',
        'chosen_duty_mode': 'A per-band approval + split delivery',
        'A_impressions': a['impressions'], 'B_impressions': b['impressions'],
        'A_removed': a['removed_total'], 'B_removed': b['removed_total'],
        'A_wear_sum': a['wear_total'], 'B_wear_sum': b['wear_total'],
        'tradeoff': ('B saves 1 impression but consumes 2 more erased-thickness units '
                    '(8 vs 6) and forces the old plate on the tol-2 window whose band '
                    '[1,2] certifies the candidate; A routes each window to its '
                    'band-authorized plate at the cost of one extra pass.'),
    }
    report['stages']['comparison'] = comparison
    print('  对照:', json.dumps(comparison, ensure_ascii=False, sort_keys=True, indent=2))
    check(stage, '两方式压印次数对照 2 vs 1', a['impressions'] == 2 and b['impressions'] == 1)
    check(stage, '两方式印台材料对照 6 vs 8', a['removed_total'] == '6' and b['removed_total'] == '8')


def stage_four():
    banner('Stage 4  初始容差 1/2 纸样：左窗完成 → 右窗 +3 垫片 → 重启 HTTP → 续印与原号重送')
    stage = 'stage4'
    form = 'f2-shim'
    proof_room = ROOT / 'rooms' / 'shim-proof'
    press_room = ROOT / 'rooms' / 'shim-press'
    port = free_port()
    spec = form_spec(form, F2_OLD, F2_NEW, [('b1', 1, 2), ('b2', 4, 5)],
                     [('left', 1, {'flat': 0}),
                      ('right', 2, {'flat': 0, 'raised': 3})])
    audit = register_and_proof(stage, proof_room, spec, F2_OLD, F2_NEW)
    check(stage, '同一按带证据的判定不变（b1 获准 / b2 拒绝）',
          {b['id']: b['eligible'] for b in audit['bands']} == {'b1': True, 'b2': False})
    issued, _, _, _ = issue_install_mount(stage, proof_room, press_room, form, 'separate',
                                          {'left': 'flat', 'right': 'flat'}, 'shim')
    check(stage, '许可仍只批准 b1', issued['approved'] == ['b1'])

    http = HttpPress(press_room, port, 'shim')
    http.start()
    report['stages']['stage4_port'] = port
    try:
        status, health = http.call('GET', '/healthz')
        check(stage, 'HTTP 印台服务启动 /healthz=ok', status == 200 and health == {'status': 'ok'}, str(health))
        status, scope = http.call('GET', f'/permit/{form}')
        check(stage, 'HTTP 读回按带许可范围', status == 200 and scope['approved'] == ['b1']
              and {b['id']: b['approved'] for b in scope['bands']} == {'b1': True, 'b2': False})
        left_body = {'form': form, 'ref': 'left-first', 'windows': ['left'], 'joined': False}
        status, left = http.call('POST', '/print', left_body)
        ls = left['sheets'][0]
        print('  左窗原成品:', json.dumps({k: ls[k] for k in
              ('backing', 'limit', 'station_removed', 'removed', 'wear')}, ensure_ascii=False))
        check(stage, '先完成左窗：实测容差 1 落在 [1,2] → trial，料量 10 / 磨耗 32',
              status == 200 and left['state'] == 'printed' and ls['backing'] == 'trial'
              and ls['limit'] == '1' and ls['station_removed'] == ['1', '1', '1', '2', '5']
              and ls['removed'] == '10' and ls['wear'] == '32' and left['after']['passes'] == 1)
        shim_body = {'form': form, 'ref': 'right-raise', 'window': 'right', 'shim': 'raised'}
        status, change = http.call('POST', '/shim', shim_body)
        print('  换垫片回执:', json.dumps({k: change.get(k) for k in
              ('state', 'before_tolerance', 'after_tolerance', 'ref')}, ensure_ascii=False))
        check(stage, '未印右窗合法换上补量 3 垫片：2 → 5',
              status == 200 and change['state'] == 'shim-set'
              and change['before_tolerance'] == '2' and change['after_tolerance'] == '5')
        status, meter = http.call('GET', f'/meter/{form}/right')
        check(stage, 'HTTP 实测右窗工作容差为 5', status == 200 and meter['meter']['limit'] == '5'
              and meter['meter']['shim'] == 'raised', json.dumps(meter, ensure_ascii=False))
        status, paper = http.call('GET', f'/paper/{form}')
        check(stage, '重启前纸态：左已印、右 raised、累计 1 压印',
              status == 200 and sorted(paper['printed']) == ['left']
              and paper['shims']['right'] == 'raised' and paper['passes'] == 1)

        print('  -- 退出并重新启动印台服务 (room=%s, port=%s) --' % (press_room, port))
        http.stop()
        http = HttpPress(press_room, port, 'shim-restart')
        http.start()
        status, paper = http.call('GET', f'/paper/{form}')
        check(stage, '重启后 SQLite 纸态完整保留',
              status == 200 and sorted(paper['printed']) == ['left']
              and paper['shims']['right'] == 'raised' and paper['passes'] == 1)
        status, meter = http.call('GET', f'/meter/{form}/right')
        check(stage, '重启后实测容差仍为 5', status == 200 and meter['meter']['limit'] == '5')

        right_body = {'form': form, 'ref': 'right-after-restart', 'windows': ['right'], 'joined': False}
        status, right = http.call('POST', '/print', right_body)
        rs = right['sheets'][0]
        print('  右窗续印实物回执:', json.dumps({k: rs[k] for k in
              ('backing', 'limit', 'station_removed', 'removed', 'wear')}, ensure_ascii=False))
        print('  回执 after 快照:', json.dumps(right['after'], ensure_ascii=False, sort_keys=True))
        check(stage, '实测容差 5 不在获准带 [1,2]（[4,5] 已被全带审计否决）→ 机台采用旧版 standard',
              status == 200 and right['state'] == 'printed' and rs['backing'] == 'standard'
              and rs['limit'] == '5', json.dumps(rs, ensure_ascii=False))
        check(stage, '旧版在容差 5 的实物料量为零（顶工位读数恰为 5），零磨耗窗照常交付',
              rs['station_removed'] == ['0', '0', '0', '0', '0'] and rs['removed'] == '0'
              and rs['wear'] == '0')
        check(stage, '累计压印次数 = 2，两窗均完成',
              right['after']['passes'] == 2 and right['after']['printed'] == ['left', 'right'])

        status, left_read = http.call('GET', f'/receipt/{form}/left-first')
        status2, shim_read = http.call('GET', f'/receipt/{form}/right-raise')
        status3, right_read = http.call('GET', f'/receipt/{form}/right-after-restart')
        check(stage, 'HTTP 回读左窗原成品与换垫片回执（与首次响应逐字一致）',
              status == 200 and left_read == left and status2 == 200 and shim_read == change)
        check(stage, 'HTTP 回读右窗续印回执', status3 == 200 and right_read == right)
        usage = cli(press_room, 'usage', form)
        events = cli(press_room, 'events', form)
        check(stage, 'CLI 独立账本累计压印 2、动作 3 条（左印/垫片/右印）',
              usage['impressions'] == 2 and usage['spent'] == 2 and len(events['events']) == 3,
              json.dumps({'usage': usage, 'events': len(events['events'])}, ensure_ascii=False))
        cli_left = cli(press_room, 'receipt', form, 'left-first')
        cli_shim = cli(press_room, 'receipt', form, 'right-raise')
        cli_right = cli(press_room, 'receipt', form, 'right-after-restart')
        check(stage, 'CLI 回读三类回执与 HTTP 一致',
              cli_left == left and cli_shim == change and cli_right == right)

        print('  -- 用原请求号 right-after-restart 重送 --')
        status, resend = http.call('POST', '/print', right_body)
        check(stage, '原请求号重送取得同一原回执（幂等，不新增压印）',
              status == 200 and resend == right, json.dumps(resend, ensure_ascii=False)[:400])
        status, paper_after = http.call('GET', f'/paper/{form}')
        status, right_read2 = http.call('GET', f'/receipt/{form}/right-after-restart')
        usage_after = cli(press_room, 'usage', form)
        check(stage, '重送后累计压印仍为 2，回执不变',
              paper_after['passes'] == 2 and right_read2 == right and usage_after['impressions'] == 2)
        report['stages']['stage4'] = {
            'left_receipt': left, 'shim_receipt': change, 'right_receipt': right,
            'resend_identical': resend == right, 'final_passes': paper_after['passes'],
        }
    finally:
        http.stop()


def main():
    if ROOT.exists():
        shutil.rmtree(ROOT)
    ROOT.mkdir(parents=True)
    print('GlazeWash GSB end-to-end verification')
    print('repo :', REPO)
    print('rooms:', ROOT / 'rooms')
    try:
        stage_one()
        stage_two()
        stage_three()
        stage_four()
    except Exception as exc:  # noqa: BLE001
        report['error'] = repr(exc)
        report['traceback'] = traceback.format_exc()
        (ROOT / 'verify-report.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')
        print('\nVERIFICATION FAILED:', exc)
        traceback.print_exc()
        print('report written to', ROOT / 'verify-report.json')
        return 1
    report['ok'] = True
    (ROOT / 'verify-report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')
    total = len(checks)
    passed = sum(1 for c in checks if c['ok'])
    print('\n' + '=' * 78)
    print(f'ALL SCENARIOS PASSED: {passed}/{total} checks')
    print('full report:', ROOT / 'verify-report.json')
    print('=' * 78)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
