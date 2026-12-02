"""Iteration 6: mixed-packet split origins + dispatch item validation (DEMO gold, TEST_ data)."""
import sys, uuid, requests, json

BASE = open('/app/frontend/.env').read().split('REACT_APP_BACKEND_URL=')[1].split()[0] + '/api'
WS = 'demo'
R = {'pass': 0, 'fail': 0}


def check(name, cond, detail=''):
    R['pass' if cond else 'fail'] += 1
    print('PASS' if cond else 'FAIL', name, '' if cond else detail)


tok = requests.post(f'{BASE}/auth/login', json={'email': 'admin@gmail.com', 'password': '1803'}).json()['token']
H = {'Authorization': f'Bearer {tok}'}


def call(m, p, metal='gold', **kw):
    params = kw.pop('params', {})
    params['workspace'] = WS
    if metal:
        params['metal'] = metal
    return requests.request(m, BASE + p, headers=H, params=params, timeout=60, **kw)


def near(a, b, t=1e-3):
    return abs(float(a) - float(b)) < t


def newbag(design, g):
    r = call('POST', '/bags', json={'metal': 'gold', 'purity': '22K', 'design_name': design, 'issued_metal_g': g})
    assert r.status_code == 200, r.text
    return r.json()


def ipacket(bag):
    ps = call('GET', '/packets', params={'bag_id': bag['id'], 'status': 'all'}).json()
    return ps[0]


rates = call('GET', '/settings', metal=None).json().get('labour_rates')
print('rates', rates)
if not rates or float(rates.get('gold', 0)) != 700:
    print('NOTE: gold rate not 700; setting')
    r = call('PUT', '/settings', metal=None, json={'labour_rates': {'gold': 700, 'silver': (rates or {}).get('silver', 0)}})
    print(r.status_code)

sfx = uuid.uuid4().hex[:4]


def scenario(tag):
    bA = newbag(f'TEST_A_{tag}_{sfx}', 20)
    bB = newbag(f'TEST_B_{tag}_{sfx}', 20)
    pA, pB = ipacket(bA), ipacket(bB)
    r = call('POST', f"/packets/{pA['id']}/repack", json={'stone_count': 2, 'stone_weight_g': 4, 'pieces': 1})
    check(f'{tag} repack A', r.status_code == 200, r.text)
    r = call('POST', f"/packets/{pB['id']}/repack", json={'pieces': 1})
    check(f'{tag} repack B', r.status_code == 200, r.text)
    r = call('POST', '/packets/merge', json={'packet_ids': [pA['id'], pB['id']]})
    check(f'{tag} merge', r.status_code == 200, r.text)
    return bA, bB, r.json()


def orig(b, m, sc, sw, pc):
    return {'bag_id': b['id'], 'design_name': b['design_name'], 'metal_g': m, 'stone_count': sc, 'stone_weight_g': sw, 'pieces': pc}


created_note = []

# ============ Scenario 1: split w/ origins + dispatch separately ============
bA, bB, mp = scenario('S1')
comp = {c['bag_id']: c for c in mp['composition']}
check('merged comp A 20/2/4/1', near(comp[bA['id']]['metal_g'], 20) and comp[bA['id']]['stone_count'] == 2 and near(comp[bA['id']]['stone_weight_g'], 4) and comp[bA['id']]['pieces'] == 1, str(comp))
check('merged comp B 20/0/0/1', near(comp[bB['id']]['metal_g'], 20) and comp[bB['id']]['stone_count'] == 0 and comp[bB['id']]['pieces'] == 1, str(comp))
steps = call('GET', '/steps', metal=None).json()

children_ok = [
    {'metal_g': 20, 'stone_count': 2, 'stone_weight_g': 4, 'pieces': 1, 'label': 'A', 'origins': [orig(bA, 20, 2, 4, 1)]},
    {'metal_g': 20, 'stone_count': 0, 'stone_weight_g': 0, 'pieces': 1, 'label': 'B', 'origins': [orig(bB, 20, 0, 0, 1)]},
]
# ambiguity guard
r = call('POST', f"/packets/{mp['id']}/split", json={'children': [{'metal_g': 20, 'stone_count': 2, 'stone_weight_g': 4, 'pieces': 1, 'label': 'A'}, {'metal_g': 20, 'pieces': 1, 'label': 'B'}]})
check('mixed split w/o origins -> 400', r.status_code == 400, f'{r.status_code} {r.text}')
print('  msg:', r.text[:200])
# over-allocation: 30g to A
bad = [{'metal_g': 30, 'stone_count': 2, 'stone_weight_g': 4, 'pieces': 1, 'label': 'A', 'origins': [orig(bA, 30, 2, 4, 1)]}]
r = call('POST', f"/packets/{mp['id']}/split", json={'children': bad})
check('over-allocation 30g to A -> 400', r.status_code == 400, f'{r.status_code} {r.text}')
# child origin sum mismatch
bad2 = [{'metal_g': 20, 'stone_count': 2, 'stone_weight_g': 4, 'pieces': 1, 'label': 'A', 'origins': [orig(bA, 15, 2, 4, 1)]}]
r = call('POST', f"/packets/{mp['id']}/split", json={'children': bad2})
check('origin sum != child metal -> 400', r.status_code == 400, f'{r.status_code} {r.text}')
bad3 = [{'metal_g': 20, 'stone_count': 2, 'stone_weight_g': 4, 'pieces': 2, 'label': 'A', 'origins': [orig(bA, 20, 2, 4, 1)]}]
r = call('POST', f"/packets/{mp['id']}/split", json={'children': bad3})
check('origin pieces != child pieces -> 400', r.status_code == 400, f'{r.status_code} {r.text}')
# foreign bag
r = call('POST', f"/packets/{mp['id']}/split", json={'children': [{'metal_g': 5, 'pieces': 0, 'label': 'X', 'origins': [{'bag_id': 'nonexistent', 'metal_g': 5}]}]})
check('foreign bag origin -> 400', r.status_code == 400, f'{r.status_code} {r.text}')
# parent still active after rejections
r = call('GET', f"/packets/{mp['id']}", metal=None).json()
check('parent still active after 400s', r['packet']['status'] == 'active', r['packet']['status'])

r = call('POST', f"/packets/{mp['id']}/split", json={'children': children_ok})
check('split with origins 200', r.status_code == 200, r.text)
j = r.json()
kids = j['children']
check('2 children, no remainder', len(kids) == 2 and j['remainder'] is None, json.dumps(j)[:300])
cA = next(k for k in kids if k['label'] == 'A')
cB = next(k for k in kids if k['label'] == 'B')
check('child A single origin = bagA', len(cA['composition']) == 1 and cA['composition'][0]['bag_id'] == bA['id'], str(cA['composition']))
o = cA['composition'][0]
check('child A 20/2/4/1', near(o['metal_g'], 20) and o['stone_count'] == 2 and near(o['stone_weight_g'], 4) and o['pieces'] == 1, str(o))
check('child A not mixed', cA.get('is_mixed') is False)
check('child B single origin = bagB 20/0/0/1', len(cB['composition']) == 1 and cB['composition'][0]['bag_id'] == bB['id'] and near(cB['composition'][0]['metal_g'], 20) and cB['composition'][0]['stone_count'] == 0 and cB['composition'][0]['pieces'] == 1, str(cB['composition']))
# GET child -> traceability
g = call('GET', f"/packets/{cA['id']}", metal=None).json()
check('GET child A traceability single bag 20g', len(g['traceability']) == 1 and g['traceability'][0]['bag_id'] == bA['id'] and near(g['traceability'][0]['metal_g'], 20), str(g['traceability']))
g = call('GET', f"/packets/{cB['id']}", metal=None).json()
check('GET child B traceability single bag 20g', len(g['traceability']) == 1 and g['traceability'][0]['bag_id'] == bB['id'] and near(g['traceability'][0]['metal_g'], 20), str(g['traceability']))
# parent status split
g = call('GET', f"/packets/{mp['id']}", metal=None).json()
check('parent split', g['packet']['status'] == 'split')
# duplicate split -> idempotent no new records
r = call('POST', f"/packets/{mp['id']}/split", json={'children': children_ok})
allp = call('GET', '/packets', params={'status': 'all', 'bag_id': bA['id']}).json()
kidsA = [p for p in allp if mp['id'] in p.get('parent_ids', [])]
check('duplicate split no extra children', len(kidsA) == 1, f'{r.status_code} {len(kidsA)}')

# Dispatch: QC pass A, 0 items
r = call('POST', f"/packets/{cA['id']}/qc", json={'result': 'pass'})
check('QC A', r.status_code == 200, r.text)
dl0 = call('GET', '/deliveries').json()
r = call('POST', '/deliveries', json={'lines': [{'packet_id': cA['id'], 'bag_id': bA['id'], 'gross_weight_g': 24, 'items_count': 0}], 'showroom': 'TEST_show', 'client_token': 'TEST_' + uuid.uuid4().hex})
check('dispatch 0 items -> 400', r.status_code == 400, f'{r.status_code} {r.text}')
print('  msg:', r.text[:250])
check('400 names packet', cA['packet_no'] in r.text, r.text)
dl1 = call('GET', '/deliveries').json()
check('no delivery created', len(dl1) == len(dl0))
g = call('GET', f"/packets/{cA['id']}", metal=None).json()
check('child A still active (not in_transit)', g['packet']['status'] == 'active', g['packet']['status'])
el = call('GET', '/deliveries/eligible').json()
check('child A still eligible', any(p['id'] == cA['id'] for p in el))
# bag-less line with 0 items too
r = call('POST', '/deliveries', json={'lines': [{'packet_id': cA['id'], 'gross_weight_g': 24, 'items_count': 0}], 'showroom': 'TEST_show'})
check('dispatch bag-less line 0 items -> 400', r.status_code == 400, f'{r.status_code} {r.text}')
g = call('GET', f"/packets/{cA['id']}", metal=None).json()
check('child A still active after 2nd', g['packet']['status'] == 'active', g['packet']['status'])

# Good dispatch A
r = call('POST', '/deliveries', json={'lines': [{'packet_id': cA['id'], 'bag_id': bA['id'], 'gross_weight_g': 24, 'items_count': 1}], 'showroom': 'TEST_show', 'client_token': 'TEST_' + uuid.uuid4().hex})
check('dispatch A 200', r.status_code == 200, r.text)
dA = r.json()
al = dA['allocations']
check('A: 1 allocation = bagA', len(al) == 1 and al[0]['bag_id'] == bA['id'], str(al))
check('A alloc 24g/1/16.80/stone4', near(al[0]['gross_weight_g'], 24) and al[0]['items_count'] == 1 and near(al[0]['labour_amount'], 16.8, 1e-6) and near(al[0]['stone_weight_g'], 4) and near(al[0]['metal_g'], 20), str(al))
check('A totals 24/16.80/1', near(dA['gross_weight_g'], 24) and near(dA['labour_amount'], 16.8, 1e-6) and dA['items_count'] == 1, str({k: dA[k] for k in ('gross_weight_g', 'labour_amount', 'items_count')}))
dl = [d for d in call('GET', '/deliveries').json() if d['id'] == dA['id']]
check('A persists on reload', len(dl) == 1 and near(dl[0]['gross_weight_g'], 24) and dl[0]['items_count'] == 1 and near(dl[0]['labour_amount'], 16.8, 1e-6))
# B still active
g = call('GET', f"/packets/{cB['id']}", metal=None).json()
check('child B still active', g['packet']['status'] == 'active', g['packet']['status'])
# bag B must still be open
bb = call('GET', f"/bags/{bB['id']}", metal=None).json()
check('bag B open', bb['bag']['status'] == 'open', bb['bag']['status'])

# Dispatch B (default lines -> packet_ids simple mode too)
call('POST', f"/packets/{cB['id']}/qc", json={'result': 'pass'})
r = call('POST', '/deliveries', json={'lines': [{'packet_id': cB['id'], 'bag_id': bB['id'], 'gross_weight_g': 20, 'items_count': 1}], 'showroom': 'TEST_show', 'client_token': 'TEST_' + uuid.uuid4().hex})
check('dispatch B 200', r.status_code == 200, r.text)
dB = r.json()
al = dB['allocations']
check('B alloc 20g/1/14.00/stone0', len(al) == 1 and al[0]['bag_id'] == bB['id'] and near(al[0]['gross_weight_g'], 20) and al[0]['items_count'] == 1 and near(al[0]['labour_amount'], 14, 1e-6) and near(al[0]['stone_weight_g'], 0), str(al))
check('totals across both: 2 items/44g/30.80', dA['items_count'] + dB['items_count'] == 2 and near(dA['gross_weight_g'] + dB['gross_weight_g'], 44) and near(dA['labour_amount'] + dB['labour_amount'], 30.8, 1e-6))

# receive both
for d in (dA, dB):
    call('POST', f"/deliveries/{d['id']}/receive", metal=None)
bA_d = call('GET', f"/bags/{bA['id']}", metal=None).json()
bB_d = call('GET', f"/bags/{bB['id']}", metal=None).json()
print('bag A/B costing', json.dumps(bA_d['costing'])[:300], json.dumps(bB_d['costing'])[:300])
print('bag statuses', bA_d['bag']['status'], bB_d['bag']['status'])

# ============ Scenario 2: simple (default) dispatch of child without lines ============
bA2, bB2, mp2 = scenario('S2')
r = call('POST', f"/packets/{mp2['id']}/split", json={'children': [
    {'metal_g': 20, 'stone_count': 2, 'stone_weight_g': 4, 'pieces': 1, 'label': 'A', 'origins': [orig(bA2, 20, 2, 4, 1)]}]})
check('S2 partial split w/ remainder 200', r.status_code == 200, r.text)
j = r.json()
check('S2 remainder = bagB 20/1pc', j['remainder'] is not None and len(j['remainder']['composition']) == 1 and j['remainder']['composition'][0]['bag_id'] == bB2['id'] and near(j['remainder']['metal_weight_g'], 20) and j['remainder']['pieces'] == 1, str(j['remainder']))
c2 = j['children'][0]
call('POST', f"/packets/{c2['id']}/qc", json={'result': 'pass'})
r = call('POST', '/deliveries', json={'packet_ids': [c2['id']], 'showroom': 'TEST_show'})
check('S2 default dispatch (no lines) 200 24g/1 item', r.status_code == 200 and near(r.json()['gross_weight_g'], 24) and r.json()['items_count'] == 1, r.text[:300])

# ============ Scenario 3: multi-origin child (split 10+10 from each) ============
bA3, bB3, mp3 = scenario('S3')
r = call('POST', f"/packets/{mp3['id']}/split", json={'children': [
    {'metal_g': 20, 'stone_count': 1, 'stone_weight_g': 2, 'pieces': 1, 'label': 'M', 'origins': [orig(bA3, 10, 1, 2, 1), orig(bB3, 10, 0, 0, 0)]}]})
check('S3 multi-origin child 200', r.status_code == 200, r.text)
if r.status_code == 200:
    j = r.json()
    check('S3 child mixed w/ 2 origins', len(j['children'][0]['composition']) == 2 and j['children'][0].get('is_mixed') is True)
    check('S3 remainder 2 origins (10/1/2/0 & 10/0/0/1)', j['remainder'] and len(j['remainder']['composition']) == 2, str(j['remainder']))

# ============ Scenario 4: single-origin initial packet split w/o origins ============
b4 = newbag(f'TEST_SINGLE_{sfx}', 30)
p4 = ipacket(b4)
r = call('POST', f"/packets/{p4['id']}/split", json={'children': [{'metal_g': 10, 'label': 'x'}, {'metal_g': 20, 'label': 'y'}]})
check('single-origin split w/o origins 200', r.status_code == 200, r.text)
if r.status_code == 200:
    ch = r.json()['children']
    check('single split children single origin', all(len(c['composition']) == 1 and c['composition'][0]['bag_id'] == b4['id'] for c in ch))
    # also single origin w/ origins explicit and over allocation
b5 = newbag(f'TEST_SINGLE2_{sfx}', 30)
p5 = ipacket(b5)
r = call('POST', f"/packets/{p5['id']}/split", json={'children': [{'metal_g': 40, 'label': 'x'}]})
check('single over metal -> 400', r.status_code == 400)

# ============ Scenario 5: regression direct merge->QC->dispatch ============
bA6, bB6, mp6 = scenario('S6')
call('POST', f"/packets/{mp6['id']}/qc", json={'result': 'pass'})
r = call('POST', '/deliveries', json={'packet_ids': [mp6['id']], 'showroom': 'TEST_show'})
check('direct mixed dispatch 200', r.status_code == 200, r.text)
if r.status_code == 200:
    d = r.json()
    am = {a['bag_id']: a for a in d['allocations']}
    check('direct A 24/16.80/1', near(am[bA6['id']]['gross_weight_g'], 24) and near(am[bA6['id']]['labour_amount'], 16.8, 1e-6) and am[bA6['id']]['items_count'] == 1, str(am))
    check('direct B 20/14.00/1', near(am[bB6['id']]['gross_weight_g'], 20) and near(am[bB6['id']]['labour_amount'], 14, 1e-6) and am[bB6['id']]['items_count'] == 1, str(am))
    check('direct totals 44/30.80/2', near(d['gross_weight_g'], 44) and near(d['labour_amount'], 30.8, 1e-6) and d['items_count'] == 2)
    # parallel duplicate dispatch with same token on another merged packet
bA7, bB7, mp7 = scenario('S7')
call('POST', f"/packets/{mp7['id']}/qc", json={'result': 'pass'})
import concurrent.futures as cf
tk = 'TEST_' + uuid.uuid4().hex
body = {'packet_ids': [mp7['id']], 'showroom': 'TEST_show', 'client_token': tk}
with cf.ThreadPoolExecutor(5) as ex:
    rs = list(ex.map(lambda _: call('POST', '/deliveries', json=body), range(5)))
ids = {x.json().get('id') for x in rs if x.status_code == 200}
check('parallel dispatch same token => 1 delivery', len(ids) == 1 and all(x.status_code == 200 for x in rs), str([x.status_code for x in rs]))
# parallel w/o token
bA8, bB8, mp8 = scenario('S8')
call('POST', f"/packets/{mp8['id']}/qc", json={'result': 'pass'})
body = {'packet_ids': [mp8['id']], 'showroom': 'TEST_show'}
with cf.ThreadPoolExecutor(5) as ex:
    rs = list(ex.map(lambda _: call('POST', '/deliveries', json=body).status_code, range(5)))
check('parallel dispatch no token => one 200', rs.count(200) == 1, str(rs))
# parallel split
bA9, bB9, mp9 = scenario('S9')
body = {'children': [
    {'metal_g': 20, 'stone_count': 2, 'stone_weight_g': 4, 'pieces': 1, 'label': 'A', 'origins': [orig(bA9, 20, 2, 4, 1)]},
    {'metal_g': 20, 'pieces': 1, 'label': 'B', 'origins': [orig(bB9, 20, 0, 0, 1)]}]}
with cf.ThreadPoolExecutor(5) as ex:
    rs = list(ex.map(lambda _: call('POST', f"/packets/{mp9['id']}/split", json=body), range(5)))
allp = call('GET', '/packets', params={'status': 'all'}).json()
kids9 = [p for p in allp if mp9['id'] in p.get('parent_ids', [])]
check('parallel split => exactly 2 children', len(kids9) == 2, f"{[x.status_code for x in rs]} {len(kids9)}")

# ============ Silver recovery regression ============
sp = f'TP{sfx}'
def sbag(name, g):
    return call('POST', '/bags', metal='silver', json={'metal': 'silver', 'purity': sp, 'design_name': name, 'issued_metal_g': g}).json()
sa, sb, sc = sbag('TEST_sa', 100), sbag('TEST_sb', 100), sbag('TEST_sc', 8)
st = [s for s in call('GET', '/steps', metal=None).json() if not s.get('is_qc')]
def sp_of(b):
    return call('GET', '/packets', metal='silver', params={'bag_id': b['id'], 'status': 'all'}).json()[0]
call('POST', f"/packets/{sp_of(sa)['id']}/move", metal=None, json={'to_step_id': st[0]['id'], 'receipt_weight_g': 100, 'output_weight_g': 98.98})
call('POST', f"/packets/{sp_of(sb)['id']}/move", metal=None, json={'to_step_id': st[0]['id'], 'receipt_weight_g': 100, 'output_weight_g': 99.02})
call('POST', f"/packets/{sp_of(sc)['id']}/move", metal=None, json={'to_step_id': st[0]['id'], 'receipt_weight_g': 8, 'output_weight_g': 7.5, 'approve_adjustment': True})
r = call('POST', '/recovery', metal='silver', json={'recovered_g': 0.5, 'purity': sp, 'source': 'TEST', 'bag_ids': [sa['id'], sb['id']]})
check('selected recovery 200', r.status_code == 200, r.text)
if r.status_code == 200:
    al = {a['bag_id']: a for a in r.json()['allocations']}
    print('  alloc', {k[:6]: v.get('allocated_g') for k, v in al.items()})
    check('alloc only to selected bags', set(al) == {sa['id'], sb['id']})
aa = call('GET', f"/bags/{sa['id']}", metal=None).json()['accounting']
ab = call('GET', f"/bags/{sb['id']}", metal=None).json()['accounting']
ac = call('GET', f"/bags/{sc['id']}", metal=None).json()['accounting']
check('0.765/0.735 remaining', near(aa['outstanding_loss_g'], 0.765) and near(ab['outstanding_loss_g'], 0.735), f"{aa['outstanding_loss_g']} {ab['outstanding_loss_g']}")
print('  unrelated bag outstanding', ac['outstanding_loss_g'], ac['metal_loss_g'])

print(f"\nRESULT pass={R['pass']} fail={R['fail']}")
sys.exit(0 if R['fail'] == 0 else 1)
