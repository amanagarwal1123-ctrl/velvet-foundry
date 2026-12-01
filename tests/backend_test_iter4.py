"""Iteration 4 backend tests (public endpoint, demo workspace). Run: python /app/tests/backend_test_iter4.py"""
import sys, uuid, concurrent.futures as cf
import requests

BASE = "https://velvet-foundry--74m4978m.preview.emergentagent.com/api"
WS = "demo"
R = {"pass": 0, "fail": 0, "fails": []}


def check(name, cond, detail=""):
    if cond:
        R["pass"] += 1
        print("PASS", name)
    else:
        R["fail"] += 1
        R["fails"].append(f"{name}: {detail}")
        print("FAIL", name, detail)


def H(t):
    return {"Authorization": f"Bearer {t}"}


def login(email="admin@gmail.com", pw="1803"):
    r = requests.post(f"{BASE}/auth/login", json={"email": email, "password": pw})
    return r.json()["token"]


def call(method, path, tok, metal=None, **kw):
    params = kw.pop("params", {})
    params["workspace"] = WS
    if metal:
        params["metal"] = metal
    return requests.request(method, f"{BASE}{path}", headers=H(tok), params=params, timeout=60, **kw)


def code_token(issuer_tok, role, name):
    r = requests.post(f"{BASE}/codes", headers=H(issuer_tok), json={"name": name, "role": role})
    assert r.status_code == 200, r.text
    c = r.json()["code"]
    r2 = requests.post(f"{BASE}/auth/code-login", json={"code": c})
    assert r2.status_code == 200, r2.text
    return r2.json()["token"], c


def new_bag(tok, metal, grams, design="TEST_bag", stones_c=0, stones_w=0, kar=None, token=None, purity=None):
    body = {"metal": metal, "purity": purity or ("92.5" if metal == "silver" else "22K"), "design_name": design,
            "issued_metal_g": grams, "issued_stones_count": stones_c, "issued_stones_weight_g": stones_w,
            "karigar_id": kar}
    if token:
        body["client_token"] = token
    return call("POST", "/bags", tok, params={}, json=body)


def bag_packets(tok, metal, bag_id):
    return call("GET", "/packets", tok, metal, params={"bag_id": bag_id, "status": "all"}).json()


def main():
    adm = login()
    r = requests.post(f"{BASE}/demo/reset", headers=H(adm))
    check("demo reset", r.status_code == 200, r.text)

    st = call("GET", "/steps", adm, params={}).json()
    qc_step = next((s for s in st if s.get("is_qc")), None)
    sv = [s for s in st if not s.get("is_qc")]
    step_a, step_b = sv[1], sv[2]

    # ---------- FIX 5c-split ----------
    b = new_bag(adm, "silver", 100, "TEST_split").json()
    pk = bag_packets(adm, "silver", b["id"])[0]
    body = {"children": [{"metal_g": 30, "label": "A"}, {"metal_g": 20, "label": "B"}]}
    with cf.ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda _: call("POST", f"/packets/{pk['id']}/split", adm, params={}, json=body), range(6)))
    codes = sorted(x.status_code for x in res)
    print("split codes", codes)
    check("split: exactly one 200", codes.count(200) == 1, str(codes))
    check("split: rest 400/409", all(c in (400, 409) for c in codes if c != 200), str(codes))
    acc = call("GET", f"/bags/{b['id']}", adm, params={}).json()["accounting"]
    check("split: metal_in_production == 100", abs(acc["metal_in_production_g"] - 100) < 1e-6, str(acc))
    check("split: loss == 0 (not negative)", abs(acc["metal_loss_g"]) < 1e-6, str(acc))
    allp = bag_packets(adm, "silver", b["id"])
    check("split: 4 packets (parent+2+remainder)", len(allp) == 4, str(len(allp)))
    r = call("POST", f"/packets/{pk['id']}/split", adm, params={}, json=body)
    check("split sequential retry 400/409", r.status_code in (400, 409), str(r.status_code))
    b2 = new_bag(adm, "silver", 50, "TEST_oversplit").json()
    pk2 = bag_packets(adm, "silver", b2["id"])[0]
    r = call("POST", f"/packets/{pk2['id']}/split", adm, params={}, json={"children": [{"metal_g": 60}]})
    check("oversplit 400", r.status_code == 400, r.text)
    p = call("GET", f"/packets/{pk2['id']}", adm, params={}).json()["packet"]
    check("oversplit reverts parent to active", p["status"] == "active", p["status"])

    # ---------- FIX 5c-dispatch ----------
    b3 = new_bag(adm, "silver", 80, "TEST_dispatch").json()
    pk3 = bag_packets(adm, "silver", b3["id"])[0]
    r = call("POST", f"/packets/{pk3['id']}/qc", adm, params={}, json={"result": "pass"})
    check("qc pass", r.status_code == 200, r.text)
    before = len(call("GET", "/deliveries", adm, "silver", params={}).json())
    dbody = {"packet_ids": [pk3["id"]], "showroom": "TEST_show"}
    with cf.ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda _: call("POST", "/deliveries", adm, "silver", params={}, json=dbody), range(6)))
    codes = sorted(x.status_code for x in res)
    print("dispatch codes", codes)
    check("dispatch: exactly one 200", codes.count(200) == 1, str(codes))
    check("dispatch: rest 400", all(c == 400 for c in codes if c != 200), str(codes))
    after = call("GET", "/deliveries", adm, "silver", params={}).json()
    check("dispatch: exactly one delivery added", len(after) - before == 1, f"{before}->{len(after)}")
    mine = [d for d in after if pk3["id"] in d.get("packet_ids", [])]
    check("dispatch: one delivery for packet", len(mine) == 1, str(len(mine)))
    d = mine[0]
    check("dispatch: status in_transit", d["status"] == "in_transit", d["status"])
    check("dispatch: gross 80 (not multiplied)", abs(d["gross_weight_g"] - 80) < 1e-6, str(d["gross_weight_g"]))
    bagd = call("GET", f"/bags/{b3['id']}", adm, params={}).json()
    check("bag open while in transit", bagd["bag"]["status"] == "open", bagd["bag"]["status"])
    a = bagd["accounting"]
    check("in_transit 80/delivered 80/received 0", a["in_transit_metal_g"] == 80 and a["delivered_metal_g"] == 80 and a["received_metal_g"] == 0, str(a))
    print("costing:", bagd["costing"])
    r = call("POST", "/deliveries", adm, "silver", params={}, json=dbody)
    check("redispatch in_transit 400", r.status_code == 400, str(r.status_code))
    r = call("POST", f"/deliveries/{d['id']}/receive", adm, params={})
    check("receive 200", r.status_code == 200, r.text)
    bagd = call("GET", f"/bags/{b3['id']}", adm, params={}).json()
    a = bagd["accounting"]
    check("bag delivered after receive", bagd["bag"]["status"] == "delivered", bagd["bag"]["status"])
    check("received 80, in_transit 0, in_production 0", a["received_metal_g"] == 80 and a["in_transit_metal_g"] == 0 and a["metal_in_production_g"] == 0, str(a))

    # ---------- FIX 1 mixed per-origin ----------
    s = call("PUT", "/settings", adm, params={}, json={"labour_rates": {"gold": 700, "silver": 700}})
    check("settings rate", s.status_code == 200, s.text)
    g4 = new_bag(adm, "gold", 20, "TEST_g4", stones_c=2, stones_w=4).json()
    g5 = new_bag(adm, "gold", 20, "TEST_g5").json()
    p4 = bag_packets(adm, "gold", g4["id"])[0]
    p5 = bag_packets(adm, "gold", g5["id"])[0]
    call("POST", f"/packets/{p4['id']}/qc", adm, params={}, json={"result": "pass"})
    call("POST", f"/packets/{p5['id']}/qc", adm, params={}, json={"result": "pass"})
    r = call("POST", "/deliveries", adm, "gold", params={}, json={"packet_ids": [p4["id"], p5["id"]]})
    check("mixed delivery 200", r.status_code == 200, r.text)
    if r.status_code == 200:
        dd = r.json()
        al = {a["bag_id"]: a for a in dd["allocations"]}
        check("stone bag 24g/16.80", abs(al[g4["id"]]["gross_weight_g"] - 24) < 1e-6 and abs(al[g4["id"]]["labour_amount"] - 16.8) < 1e-6, str(al[g4["id"]]))
        check("plain 20g/14.00", abs(al[g5["id"]]["gross_weight_g"] - 20) < 1e-6 and abs(al[g5["id"]]["labour_amount"] - 14.0) < 1e-6, str(al[g5["id"]]))
        check("total 44g/30.80", abs(dd["gross_weight_g"] - 44) < 1e-6 and abs(dd["labour_amount"] - 30.8) < 1e-6, f"{dd['gross_weight_g']}/{dd['labour_amount']}")
        check("is_mixed true", dd["is_mixed"] is True)
        ob = call("GET", f"/bags/{g4['id']}", adm, params={}).json()["bag"]["status"]
        check("gold bag open in transit", ob == "open", ob)
        call("POST", f"/deliveries/{dd['id']}/receive", adm, params={})
        ob = call("GET", f"/bags/{g4['id']}", adm, params={}).json()["bag"]["status"]
        check("gold bag delivered after receive", ob == "delivered", ob)

    # ---------- FIX 3 approvals / codes ----------
    mgr, mcode = code_token(adm, "manager", "TEST_Mgr")
    r = requests.post(f"{BASE}/auth/code-login", json={"code": mcode})
    check("code single-use (2nd redeem 401)", r.status_code == 401, str(r.status_code))
    asst, _ = code_token(mgr, "assistant", "TEST_Asst")
    stf = requests.get(f"{BASE}/codes/staff", headers=H(adm)).json()
    check("/codes/staff returns created_at", len(stf) > 0 and all("created_at" in x for x in stf), str(stf[:1]))
    cc = requests.post(f"{BASE}/codes", headers=H(adm), json={"name": "TEST_Par", "role": "manager"}).json()["code"]
    with cf.ThreadPoolExecutor(5) as ex:
        rr = list(ex.map(lambda _: requests.post(f"{BASE}/auth/code-login", json={"code": cc}).status_code, range(5)))
    check("code parallel redeem single use", rr.count(200) == 1, str(rr))

    ba = new_bag(adm, "silver", 100, "TEST_adj").json()
    pa = bag_packets(adm, "silver", ba["id"])[0]
    mv = {"to_step_id": step_a["id"], "receipt_weight_g": 100.3, "output_weight_g": 99.0}
    r = call("POST", f"/packets/{pa['id']}/move", adm, params={}, json=mv).json()
    check("admin adj => requires_explicit_approval", r.get("requires_explicit_approval") is True, str(r))
    r = call("POST", f"/packets/{pa['id']}/move", adm, params={}, json={**mv, "approve_adjustment": True})
    check("approve_adjustment posts", r.status_code == 200 and r.json()["metal_weight_g"] == 99.0, r.text)
    mv2 = {"to_step_id": step_b["id"], "receipt_weight_g": 98.9, "output_weight_g": 98.0}
    r = call("POST", f"/packets/{pa['id']}/move", asst, params={}, json=mv2)
    j = r.json()
    check("assistant adjustment => pending", j.get("pending_approval") is True, r.text)
    mid = j.get("movement_id")
    r = call("POST", f"/movements/{mid}/approve", mgr, params={})
    check("manager approve 200", r.status_code == 200, r.text)
    r = call("POST", f"/movements/{mid}/approve", mgr, params={})
    check("re-approve 404/409", r.status_code in (404, 409), str(r.status_code))
    pw = call("GET", f"/packets/{pa['id']}", adm, params={}).json()["packet"]["metal_weight_g"]
    check("approved posted weight 98.0", abs(pw - 98.0) < 1e-6, str(pw))
    mv3 = {"to_step_id": step_a["id"], "receipt_weight_g": 97.9, "output_weight_g": 97.0}
    j = call("POST", f"/packets/{pa['id']}/move", asst, params={}, json=mv3).json()
    mid2 = j.get("movement_id")
    r = call("POST", f"/packets/{pa['id']}/move", adm, params={}, json={"to_step_id": step_b["id"], "receipt_weight_g": 98.0, "output_weight_g": 97.5})
    check("exact-balance move ok", r.status_code == 200, r.text)
    r = call("POST", f"/movements/{mid2}/approve", mgr, params={})
    check("stale approve 409", r.status_code == 409, f"{r.status_code} {r.text}")
    call("POST", f"/movements/{mid2}/reject", mgr, params={})
    # parallel approvals of one pending movement
    bq = new_bag(adm, "silver", 100, "TEST_par_appr").json()
    pq = bag_packets(adm, "silver", bq["id"])[0]
    j = call("POST", f"/packets/{pq['id']}/move", asst, params={}, json={"to_step_id": step_a["id"], "receipt_weight_g": 99.0, "output_weight_g": 98.0}).json()
    with cf.ThreadPoolExecutor(5) as ex:
        rr = list(ex.map(lambda _: call("POST", f"/movements/{j['movement_id']}/approve", mgr, params={}).status_code, range(5)))
    check("parallel approve => exactly one 200", rr.count(200) == 1, str(rr))
    r = call("PUT", "/settings", mgr, params={}, json={"adjustment_limit_g": 1.0})
    check("manager limit 403", r.status_code == 403, str(r.status_code))
    r = call("PUT", "/settings", mgr, params={}, json={"labour_rates": {"silver": 700, "gold": 700}})
    check("manager rates 200", r.status_code == 200, str(r.status_code))
    r = call("PUT", "/settings", adm, params={}, json={"adjustment_limit_g": 0.5})
    check("admin limit 200", r.status_code == 200, str(r.status_code))
    bl = new_bag(adm, "silver", 100, "TEST_loss").json()
    pl = bag_packets(adm, "silver", bl["id"])[0]
    r = call("POST", f"/packets/{pl['id']}/move", adm, params={}, json={"to_step_id": step_a["id"], "receipt_weight_g": 100, "output_weight_g": 98.98})
    check("loss move", r.status_code == 200, r.text)
    acc = call("GET", f"/bags/{bl['id']}", adm, params={}).json()["accounting"]
    check("loss 1.020", abs(acc["metal_loss_g"] - 1.02) < 1e-6, str(acc))
    bg = new_bag(adm, "silver", 100, "TEST_gain").json()
    pg = bag_packets(adm, "silver", bg["id"])[0]
    call("POST", f"/packets/{pg['id']}/move", adm, params={}, json={"to_step_id": step_a["id"], "receipt_weight_g": 100.1, "output_weight_g": 100.02, "approve_adjustment": True})
    acc = call("GET", f"/bags/{bg['id']}", adm, params={}).json()["accounting"]
    check("gain -0.020", abs(acc["metal_loss_g"] + 0.02) < 1e-6, str(acc))

    # ---------- Recovery ----------
    bp1 = new_bag(adm, "silver", 100, "TEST_rp1", purity="TESTPUR").json()
    bp2 = new_bag(adm, "silver", 100, "TEST_rp2", purity="TESTPUR").json()
    pp = [bag_packets(adm, "silver", x["id"])[0] for x in (bp1, bp2)]
    call("POST", f"/packets/{pp[0]['id']}/move", adm, params={}, json={"to_step_id": step_a["id"], "receipt_weight_g": 100, "output_weight_g": 98.98})
    call("POST", f"/packets/{pp[1]['id']}/move", adm, params={}, json={"to_step_id": step_a["id"], "receipt_weight_g": 100, "output_weight_g": 99.02})
    a1 = call("GET", f"/bags/{bp1['id']}", adm, params={}).json()["accounting"]
    a2 = call("GET", f"/bags/{bp2['id']}", adm, params={}).json()["accounting"]
    check("outstanding 1.020 & 0.980", abs(a1["outstanding_loss_g"] - 1.02) < 1e-6 and abs(a2["outstanding_loss_g"] - 0.98) < 1e-6, f"{a1['outstanding_loss_g']} {a2['outstanding_loss_g']}")
    r = call("POST", "/recovery", adm, "silver", params={}, json={"recovered_g": 0.5, "purity": "TESTPUR", "source": "TEST"})
    check("recovery 200", r.status_code == 200, r.text)
    if r.status_code == 200:
        print([(x["bag_id"][:6], x.get("allocated_g", x)) for x in r.json()["allocations"]])
    a1 = call("GET", f"/bags/{bp1['id']}", adm, params={}).json()["accounting"]
    a2 = call("GET", f"/bags/{bp2['id']}", adm, params={}).json()["accounting"]
    check("recovery remaining 0.765/0.735", abs(a1["outstanding_loss_g"] - 0.765) < 1e-3 and abs(a2["outstanding_loss_g"] - 0.735) < 1e-3, f"{a1['outstanding_loss_g']} {a2['outstanding_loss_g']}")

    # ---------- Idempotency ----------
    tok = "TEST_" + uuid.uuid4().hex
    with cf.ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda _: new_bag(adm, "silver", 11, "TEST_idem", token=tok), range(6)))
    nos = {x.json().get("bag_no") for x in res if x.status_code == 200}
    ids = {x.json().get("id") for x in res if x.status_code == 200}
    check("idem 6 parallel => 1 bag", len(nos) == 1 and len(ids) == 1 and all(x.status_code == 200 for x in res), f"{[x.status_code for x in res]} {nos}")
    bags = call("GET", "/bags", adm, "silver", params={"search": "TEST_idem"}).json()
    check("idem: exactly 1 in list", len(bags) == 1, str(len(bags)))
    r1 = new_bag(adm, "silver", 11, "TEST_idem", token=tok)
    check("idem sequential same id", r1.json().get("id") in ids)

    # ---------- Payments / expenses ----------
    ks = call("GET", "/karigars", adm, "silver", params={}).json()
    pr = call("POST", "/payments", adm, "silver", params={}, json={"karigar_id": ks[0]["id"], "salary_amount": 1000, "commission_type": "per_piece", "commission_count": 10, "commission_rate": 5})
    check("payment create", pr.status_code == 200, pr.text)
    pg_ = call("GET", "/payments", adm, "gold", params={}).json()
    check("no cross-metal payment leak", all(p["id"] != pr.json().get("id") for p in pg_))
    r = call("POST", "/payments", adm, "gold", params={}, json={"karigar_id": ks[0]["id"], "salary_amount": 10})
    check("cross-metal karigar payment 400", r.status_code == 400, str(r.status_code))
    cs_s = call("GET", "/costing/summary", adm, "silver", params={}).json()
    cs_g = call("GET", "/costing/summary", adm, "gold", params={}).json()
    print("costing silver:", {k: v for k, v in cs_s.items() if not isinstance(v, (list, dict))})
    print("costing gold:", {k: v for k, v in cs_g.items() if not isinstance(v, (list, dict))})
    e1 = call("POST", "/expenses", adm, "silver", params={}, json={"category": "Rent", "amount": 777}).json()
    cs2 = call("GET", "/costing/summary", adm, "silver", params={}).json()
    print("after expense:", {k: v for k, v in cs2.items() if not isinstance(v, (list, dict))})
    call("DELETE", f"/expenses/{e1['id']}", adm, params={})
    cs3 = call("GET", "/costing/summary", adm, "silver", params={}).json()
    print("after void:", {k: v for k, v in cs3.items() if not isinstance(v, (list, dict))})

    # ---------- Silver split remainder ----------
    bs = new_bag(adm, "silver", 100, "TEST_ssplit", stones_c=40, stones_w=12).json()
    ps_ = bag_packets(adm, "silver", bs["id"])[0]
    r = call("POST", f"/packets/{ps_['id']}/split", adm, params={}, json={"children": [{"metal_g": 40, "stone_count": 10, "stone_weight_g": 3}]})
    check("silver split 200", r.status_code == 200, r.text)
    if r.status_code == 200:
        rem = r.json()["remainder"]
        check("remainder metal 60, stones 30/9", bool(rem) and rem["metal_weight_g"] == 60 and rem["stone_count"] == 30 and abs(rem["stone_weight_g"] - 9) < 1e-6, str(rem))

    print(f"\nRESULT pass={R['pass']} fail={R['fail']}")
    for f in R["fails"]:
        print(" -", f)
    return 0 if R["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
