"""Iteration 5 backend tests (public endpoint, DEMO workspace, TEST_ prefixed data). No demo reset."""
import sys, uuid, os, asyncio, concurrent.futures as cf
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


def login():
    return requests.post(f"{BASE}/auth/login", json={"email": "admin@gmail.com", "password": "1803"}).json()["token"]


def call(method, path, tok, metal=None, **kw):
    params = kw.pop("params", {})
    params["workspace"] = WS
    if metal:
        params["metal"] = metal
    return requests.request(method, f"{BASE}{path}", headers=H(tok), params=params, timeout=60, **kw)


def code_token(issuer, role, name):
    r = requests.post(f"{BASE}/codes", headers=H(issuer), json={"name": name, "role": role})
    c = r.json()["code"]
    return requests.post(f"{BASE}/auth/code-login", json={"code": c}).json()["token"]


def new_bag(tok, metal, grams, design, stones_c=0, stones_w=0, token=None, purity=None):
    body = {"metal": metal, "purity": purity or ("92.5" if metal == "silver" else "22K"), "design_name": design,
            "issued_metal_g": grams, "issued_stones_count": stones_c, "issued_stones_weight_g": stones_w}
    if token:
        body["client_token"] = token
    return call("POST", "/bags", tok, json=body)


def pk(tok, metal, bag_id, status="all"):
    return call("GET", "/packets", tok, metal, params={"bag_id": bag_id, "status": status}).json()


def bag(tok, bid):
    return call("GET", f"/bags/{bid}", tok).json()


def near(a, b, t=1e-6):
    return abs(float(a) - float(b)) < t


def main():
    adm = login()
    st = call("GET", "/steps", adm).json()
    sv = [s for s in st if not s.get("is_qc")]
    step_a, step_b = sv[1], sv[2]
    orig_settings = call("GET", "/settings", adm).json()
    orig_rates = orig_settings.get("labour_rates", {})
    print("orig rates", orig_rates, "limit", orig_settings.get("adjustment_limit_g"))
    r = call("PUT", "/settings", adm, json={"labour_rates": {"gold": 700, "silver": orig_rates.get("silver", 0)}})
    check("set gold rate 700", r.status_code == 200, r.text)

    # ================= FIX1a: separate packets dispatched together =================
    ga = new_bag(adm, "gold", 20, "TEST_F1a_stone").json()
    gb = new_bag(adm, "gold", 20, "TEST_F1a_plain").json()
    pa = pk(adm, "gold", ga["id"])[0]
    pb = pk(adm, "gold", gb["id"])[0]
    r = call("POST", f"/packets/{pa['id']}/repack", adm, json={"stone_count": 2, "stone_weight_g": 4, "pieces": 1})
    check("1a repack stone pkt", r.status_code == 200, r.text)
    r = call("POST", f"/packets/{pb['id']}/repack", adm, json={"pieces": 1})
    check("1a repack plain pkt", r.status_code == 200, r.text)
    for p in (pa, pb):
        call("POST", f"/packets/{p['id']}/qc", adm, json={"result": "pass"})
    r = call("POST", "/deliveries", adm, "gold", json={"lines": [
        {"packet_id": pa["id"], "bag_id": ga["id"], "gross_weight_g": 24, "items_count": 1},
        {"packet_id": pb["id"], "bag_id": gb["id"], "gross_weight_g": 20, "items_count": 1}], "showroom": "TEST_show"})
    check("1a dispatch 200", r.status_code == 200, r.text)
    d1 = r.json()
    al = {a["bag_id"]: a for a in d1.get("allocations", [])}
    check("1a stone bag 24g/16.80/1 item", ga["id"] in al and near(al[ga["id"]]["gross_weight_g"], 24) and near(al[ga["id"]]["labour_amount"], 16.8) and al[ga["id"]]["items_count"] == 1, str(al.get(ga["id"])))
    check("1a plain 20g/14.00/1", gb["id"] in al and near(al[gb["id"]]["gross_weight_g"], 20) and near(al[gb["id"]]["labour_amount"], 14.0) and al[gb["id"]]["items_count"] == 1, str(al.get(gb["id"])))
    check("1a total 44g/30.80", near(d1["gross_weight_g"], 44) and near(d1["labour_amount"], 30.8) and d1["items_count"] == 2, f"{d1['gross_weight_g']} {d1['labour_amount']} {d1['items_count']}")
    check("1a in_transit", d1["status"] == "in_transit")
    # receive + persistence
    r = call("POST", f"/deliveries/{d1['id']}/receive", adm)
    check("1a receive", r.status_code == 200, r.text)
    for bgd, g, l in ((ga, 24, 16.8), (gb, 20, 14.0)):
        bd = bag(adm, bgd["id"])
        c = bd["costing"]
        check(f"1a costing {bd['bag']['bag_no']} gross {g} labour {l} items 1", near(c["gross_finished_g"], g) and near(c["labour_amount"], l) and c["items_delivered"] == 1, str(c))
        check(f"1a bag {bd['bag']['bag_no']} delivered", bd["bag"]["status"] == "delivered", bd["bag"]["status"])
    dl = [d for d in call("GET", "/deliveries", adm, "gold").json() if d["id"] == d1["id"]][0]
    check("1a persisted delivery received & alloc", dl["status"] == "received" and len(dl["allocations"]) == 2)

    # ================= FIX1b: merge BEFORE QC then dispatch =================
    ga2 = new_bag(adm, "gold", 20, "TEST_F1b_stone").json()
    gb2 = new_bag(adm, "gold", 20, "TEST_F1b_plain").json()
    pa2 = pk(adm, "gold", ga2["id"])[0]
    pb2 = pk(adm, "gold", gb2["id"])[0]
    call("POST", f"/packets/{pa2['id']}/repack", adm, json={"stone_count": 2, "stone_weight_g": 4, "pieces": 1})
    call("POST", f"/packets/{pb2['id']}/repack", adm, json={"pieces": 1})
    r = call("POST", "/packets/merge", adm, "gold", json={"packet_ids": [pa2["id"], pb2["id"]], "to_step_id": step_a["id"]})
    check("1b merge 200", r.status_code == 200, r.text)
    mp = r.json()
    comp = {c["bag_id"]: c for c in mp["composition"]}
    s_ = comp.get(ga2["id"], {})
    p_ = comp.get(gb2["id"], {})
    check("1b merged comp stone origin 20g/2 stones/4g/1pc", near(s_.get("metal_g", -1), 20) and near(s_.get("stone_count", -1), 2) and near(s_.get("stone_weight_g", -1), 4) and near(s_.get("pieces", -1), 1), str(s_))
    check("1b merged comp plain origin 20g/0/0/1pc", near(p_.get("metal_g", -1), 20) and near(p_.get("stone_count", -1), 0) and near(p_.get("stone_weight_g", -1), 0) and near(p_.get("pieces", -1), 1), str(p_))
    check("1b merged is MIX packet, 40g, pieces 2, stones 4g", mp["packet_no"].startswith("MIX") and near(mp["metal_weight_g"], 40) and mp["pieces"] == 2 and near(mp["stone_weight_g"], 4), str({k: mp[k] for k in ("packet_no", "metal_weight_g", "pieces", "stone_weight_g")}))
    # idempotent merge retry
    r2 = call("POST", "/packets/merge", adm, "gold", json={"packet_ids": [pa2["id"], pb2["id"]], "to_step_id": step_a["id"]})
    check("1b merge retry -> 400 (parents merged) or same packet", (r2.status_code == 400) or (r2.status_code == 200 and r2.json()["id"] == mp["id"]), f"{r2.status_code} {r2.text[:200]}")
    # eligibility: not QC passed -> dispatch refused
    r = call("POST", "/deliveries", adm, "gold", json={"packet_ids": [mp["id"]]})
    check("1b dispatch before QC 400", r.status_code == 400, str(r.status_code))
    call("POST", f"/packets/{mp['id']}/qc", adm, json={"result": "pass"})
    # default (no explicit lines)
    r = call("POST", "/deliveries", adm, "gold", json={"packet_ids": [mp["id"]], "showroom": "TEST_show"})
    check("1b dispatch 200", r.status_code == 200, r.text)
    d2 = r.json()
    al = {a["bag_id"]: a for a in d2.get("allocations", [])}
    sa, pa_ = al.get(ga2["id"], {}), al.get(gb2["id"], {})
    check("1b stone origin 24g/16.80/1", near(sa.get("gross_weight_g", -1), 24) and near(sa.get("labour_amount", -1), 16.8) and sa.get("items_count") == 1, str(sa))
    check("1b plain origin 20g/14.00/1", near(pa_.get("gross_weight_g", -1), 20) and near(pa_.get("labour_amount", -1), 14.0) and pa_.get("items_count") == 1, str(pa_))
    check("1b total 44g/30.80, items 2, mixed, no needs_review", near(d2["gross_weight_g"], 44) and near(d2["labour_amount"], 30.8) and d2["items_count"] == 2 and d2["is_mixed"] and not d2["needs_review"], f"{d2['gross_weight_g']} {d2['labour_amount']} {d2['items_count']} {d2['needs_review']}")
    check("1b stone alloc stone_weight 4 stone_count 2 (not 2g/2g split)", near(sa.get("stone_weight_g", -1), 4) and near(sa.get("stone_count", -1), 2) and near(pa_.get("stone_weight_g", -1), 0), f"{sa.get('stone_weight_g')} {pa_.get('stone_weight_g')}")
    for b_ in (ga2, gb2):
        check(f"1b bag {b_['bag_no']} open in transit", bag(adm, b_["id"])["bag"]["status"] == "open")
    call("POST", f"/deliveries/{d2['id']}/receive", adm)
    for bgd, g, l in ((ga2, 24, 16.8), (gb2, 20, 14.0)):
        bd = bag(adm, bgd["id"])
        c = bd["costing"]
        check(f"1c costing {bd['bag']['bag_no']} gross {g} labour {l} items 1", near(c["gross_finished_g"], g) and near(c["labour_amount"], l) and c["items_delivered"] == 1, str(c))
        check(f"1c bag {bd['bag']['bag_no']} delivered", bd["bag"]["status"] == "delivered")
    # 1b with explicit operator-entered lines
    ga3 = new_bag(adm, "gold", 20, "TEST_F1b2_stone").json()
    gb3 = new_bag(adm, "gold", 20, "TEST_F1b2_plain").json()
    pa3 = pk(adm, "gold", ga3["id"])[0]
    pb3 = pk(adm, "gold", gb3["id"])[0]
    call("POST", f"/packets/{pa3['id']}/repack", adm, json={"stone_count": 2, "stone_weight_g": 4, "pieces": 1})
    call("POST", f"/packets/{pb3['id']}/repack", adm, json={"pieces": 1})
    mp3 = call("POST", "/packets/merge", adm, "gold", json={"packet_ids": [pa3["id"], pb3["id"]]}).json()
    call("POST", f"/packets/{mp3['id']}/qc", adm, json={"result": "pass"})
    r = call("POST", "/deliveries", adm, "gold", json={"lines": [
        {"packet_id": mp3["id"], "bag_id": ga3["id"], "gross_weight_g": 23.9, "items_count": 1},
        {"packet_id": mp3["id"], "bag_id": gb3["id"], "gross_weight_g": 19.9, "items_count": 1}]})
    check("1b explicit per-origin lines honoured", r.status_code == 200 and near(r.json()["gross_weight_g"], 43.8) and near(r.json()["labour_amount"], 30.66), r.text[:300])
    # merge after move (metal loss) keeps stones
    gs = new_bag(adm, "gold", 20, "TEST_F1m_stone").json()
    gp = new_bag(adm, "gold", 20, "TEST_F1m_plain").json()
    ps_ = pk(adm, "gold", gs["id"])[0]
    pp_ = pk(adm, "gold", gp["id"])[0]
    call("POST", f"/packets/{ps_['id']}/repack", adm, json={"stone_count": 2, "stone_weight_g": 4, "pieces": 1})
    call("POST", f"/packets/{pp_['id']}/repack", adm, json={"pieces": 1})
    call("POST", f"/packets/{ps_['id']}/move", adm, json={"to_step_id": step_a["id"], "receipt_weight_g": 20, "output_weight_g": 19.5})
    mp4 = call("POST", "/packets/merge", adm, "gold", json={"packet_ids": [ps_["id"], pp_["id"]]}).json()
    cm = {c["bag_id"]: c for c in mp4["composition"]}
    check("1b merge after move keeps stone origin stones 2/4g/1pc", near(cm[gs["id"]]["metal_g"], 19.5) and near(cm[gs["id"]]["stone_weight_g"], 4) and near(cm[gs["id"]]["pieces"], 1) and near(cm[gp["id"]]["stone_weight_g"], 0), str(cm))
    # move merged packet (scale) keeps per-origin stones
    r = call("POST", f"/packets/{mp4['id']}/move", adm, json={"to_step_id": step_b["id"], "receipt_weight_g": 39.5, "output_weight_g": 39.0})
    mm = r.json()
    cm = {c["bag_id"]: c for c in mm["composition"]} if r.status_code == 200 and "composition" in mm else {}
    check("1b move of merged keeps per-origin stones/pieces", cm and near(cm[gs["id"]]["stone_weight_g"], 4) and near(cm[gp["id"]]["stone_weight_g"], 0) and near(cm[gs["id"]]["pieces"], 1) and near(cm[gp["id"]]["pieces"], 1), r.text[:300])
    # split of merged packet carries per-origin composition
    r = call("POST", f"/packets/{mp4['id']}/split", adm, json={"children": [{"metal_g": 20, "stone_count": 2, "stone_weight_g": 4, "pieces": 1}]})
    check("1b split merged 200", r.status_code == 200, r.text[:300])

    # ================= FIX2: recovery scoped =================
    PUR = "TEST_P" + uuid.uuid4().hex[:4]
    s1 = new_bag(adm, "silver", 100, "TEST_F2_ctl", purity=PUR).json()
    s2 = new_bag(adm, "silver", 100, "TEST_F2_a", purity=PUR).json()
    s3 = new_bag(adm, "silver", 100, "TEST_F2_b", purity=PUR).json()
    p1, p2, p3 = (pk(adm, "silver", x["id"])[0] for x in (s1, s2, s3))
    r = call("POST", f"/packets/{p1['id']}/move", adm, json={"to_step_id": step_a["id"], "receipt_weight_g": 100, "output_weight_g": 92})
    check("2 ctl move", r.status_code == 200, r.text)
    # S-0002 analogue: approved 0.020 receiving shortage + 1.000 process loss
    r = call("POST", f"/packets/{p2['id']}/move", adm, json={"to_step_id": step_a["id"], "receipt_weight_g": 99.98, "output_weight_g": 98.98})
    check("2 a plain confirm requires explicit approval", r.status_code == 200 and r.json().get("requires_explicit_approval") is True, r.text[:200])
    r = call("POST", f"/packets/{p2['id']}/move", adm, json={"to_step_id": step_a["id"], "receipt_weight_g": 99.98, "output_weight_g": 98.98, "approve_adjustment": True})
    check("2 a approved move", r.status_code == 200, r.text[:200])
    call("POST", f"/packets/{p3['id']}/move", adm, json={"to_step_id": step_a["id"], "receipt_weight_g": 100, "output_weight_g": 99.02})
    o1, o2, o3 = (bag(adm, x["id"])["accounting"]["outstanding_loss_g"] for x in (s1, s2, s3))
    check("2 outstanding 8.000/1.020/0.980", near(o1, 8.0) and near(o2, 1.02) and near(o3, 0.98), f"{o1} {o2} {o3}")
    el = call("GET", "/recovery/eligible", adm, "silver", params={"purity": PUR}).json()
    check("2 eligible lists all 3 bags", len(el["eligible"]) == 3 and near(el["total_outstanding_g"], 10.0), str(el)[:300])
    r = call("POST", "/recovery", adm, "silver", json={"recovered_g": 0.5, "purity": PUR, "source": "TEST", "bag_ids": [s2["id"], s3["id"]]})
    check("2 recovery 200", r.status_code == 200, r.text)
    rec = r.json()
    am = {a["bag_id"]: a for a in rec["allocations"]}
    gk = lambda a: a.get("amount_g")
    check("2 S-b 0.255/S-c 0.245, ctl absent, leftover 0", s1["id"] not in am and near(gk(am[s2["id"]]), 0.255) and near(gk(am[s3["id"]]), 0.245) and near(rec["unallocated_g"], 0), str(rec["allocations"]) + str(rec["unallocated_g"]))
    check("2 saved recovery reconciles 0.500", near(sum(gk(a) for a in rec["allocations"]) + rec["unallocated_g"], 0.5), "")
    n1, n2, n3 = (bag(adm, x["id"])["accounting"]["outstanding_loss_g"] for x in (s1, s2, s3))
    check("2 remaining 8.000/0.765/0.735", near(n1, 8.0) and near(n2, 0.765) and near(n3, 0.735), f"{n1} {n2} {n3}")
    lst = call("GET", "/recovery", adm, "silver").json()
    check("2 recovery listed persisted", any(x["id"] == rec["id"] for x in lst))
    # selected bag with no outstanding -> 400
    r = call("POST", "/recovery", adm, "silver", json={"recovered_g": 0.1, "purity": PUR, "bag_ids": [gs["id"]]})
    check("2 bag_ids with no eligible -> 400", r.status_code == 400, str(r.status_code))

    # ================= FIX3-bag =================
    tok = "TEST_" + uuid.uuid4().hex
    b1 = new_bag(adm, "silver", 12, "TEST_F3bag", token=tok).json()
    b2 = new_bag(adm, "silver", 12, "TEST_F3bag", token=tok).json()
    check("3bag same id on retry", b1["id"] == b2["id"] and b1["bag_no"] == b2["bag_no"])
    ps = pk(adm, "silver", b1["id"])
    check("3bag exactly one initial packet bag_no-P1", len(ps) == 1 and ps[0]["packet_no"] == f"{b1['bag_no']}-P1", str([p['packet_no'] for p in ps]))
    bl = [b for b in call("GET", "/bags", adm, "silver", params={"search": "TEST_F3bag"}).json()]
    check("3bag exactly one bag in list", len(bl) == 1, str(len(bl)))
    # interrupted: delete initial packet (test-created, by id), retry self-heals
    import pymongo
    envp = "/app/backend/.env"
    env = dict(l.strip().split("=", 1) for l in open(envp) if "=" in l and not l.startswith("#"))
    cli = pymongo.MongoClient(env["MONGO_URL"].strip('"'))
    mdb = cli[env["DB_NAME"].strip('"')]
    res = mdb.packets.delete_one({"id": ps[0]["id"]})
    check("3bag simulated interruption (packet removed)", res.deleted_count == 1)
    check("3bag now zero packets", len(pk(adm, "silver", b1["id"])) == 0)
    b3 = new_bag(adm, "silver", 12, "TEST_F3bag", token=tok).json()
    ps2 = pk(adm, "silver", b1["id"])
    check("3bag retry self-heals: same bag id + one initial packet", b3["id"] == b1["id"] and len(ps2) == 1 and ps2[0]["packet_no"] == f"{b1['bag_no']}-P1" and near(ps2[0]["metal_weight_g"], 12), str(ps2)[:300])
    # parallel same token
    tok2 = "TEST_" + uuid.uuid4().hex
    with cf.ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(lambda _: new_bag(adm, "silver", 13, "TEST_F3par", token=tok2), range(6)))
    ids = {x.json().get("id") for x in rs if x.status_code == 200}
    check("3bag 6 parallel same token -> one bag all 200", len(ids) == 1 and all(x.status_code == 200 for x in rs), str([x.status_code for x in rs]))
    check("3bag parallel -> exactly one packet", len(pk(adm, "silver", list(ids)[0])) == 1)
    # no token twice => two bags (sanity)
    # unique index existence
    idx = mdb.packets.index_information()
    check("3 unique index packets (workspace,packet_no)", any(v.get("unique") and [k for k, _ in v["key"]] == ["workspace", "packet_no"] for v in idx.values()), str(idx))
    idx = mdb.deliveries.index_information()
    check("3 unique partial index deliveries client_token", any(v.get("unique") and "client_token" in [k for k, _ in v["key"]] for v in idx.values()), str(idx))
    idx = mdb.bags.index_information()
    check("3 unique partial index bags client_token", any(v.get("unique") and "client_token" in [k for k, _ in v["key"]] for v in idx.values()), str(idx))

    # ================= FIX3-split =================
    sb = new_bag(adm, "silver", 100, "TEST_F3split", stones_c=10, stones_w=5).json()
    sp = pk(adm, "silver", sb["id"])[0]
    body = {"children": [{"metal_g": 30, "label": "A", "stone_count": 2, "stone_weight_g": 1}, {"metal_g": 20, "label": "B"}]}
    with cf.ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(lambda _: call("POST", f"/packets/{sp['id']}/split", adm, json=body), range(6)))
    codes = sorted(x.status_code for x in rs)
    print("split codes", codes, [x.json().get("already_done") for x in rs if x.status_code == 200])
    check("3split 6 parallel: all return 200 or 400 (no 5xx)", all(c in (200, 400, 409) for c in codes), str(codes))
    check("3split at least one 200", 200 in codes, str(codes))
    allp = pk(adm, "silver", sb["id"])
    kids = [p for p in allp if p["id"] != sp["id"]]
    check("3split exactly 3 children (A,B,remainder)", len(kids) == 3, str([p["packet_no"] for p in kids]))
    parent = [p for p in allp if p["id"] == sp["id"]][0]
    check("3split parent retired once", parent["status"] == "split" and sum(1 for h in parent["history"] if h.get("action") == "split" or h.get("type") == "split") <= 1, str(parent["history"])[-300:])
    a_ = bag(adm, sb["id"])["accounting"]
    check("3split production weight 100 & loss 0", near(a_["metal_in_production_g"], 100) and near(a_["metal_loss_g"], 0), str(a_))
    k = {p["label"]: p for p in kids}
    check("3split children carry per-origin composition", all(len(p["composition"]) == 1 and p["composition"][0]["bag_id"] == sb["id"] for p in kids) and near(k["A"]["composition"][0]["stone_weight_g"], 1) and near(k["A"]["composition"][0]["stone_count"], 2), str(k["A"]["composition"]))
    rem = [p for p in kids if p["label"].startswith("Remainder")][0]
    check("3split remainder 50g stones 8/4", near(rem["metal_weight_g"], 50) and near(rem["stone_count"], 8) and near(rem["stone_weight_g"], 4), str(rem["metal_weight_g"]))
    r = call("POST", f"/packets/{sp['id']}/split", adm, json=body)
    if r.status_code == 200:
        check("3split repeat returns already_done true same children, no duplicates", r.json().get("already_done") is True and len(pk(adm, "silver", sb["id"])) == 4, str(r.json().get("already_done")))
    else:
        check("3split repeat after success: 200 already_done expected (spec) — got " + str(r.status_code), False, r.text[:200])
    # interrupted split: children exist but parent still active => retry completes
    sb2 = new_bag(adm, "silver", 60, "TEST_F3split2").json()
    sp2 = pk(adm, "silver", sb2["id"])[0]
    body2 = {"children": [{"metal_g": 25, "label": "A"}]}
    r = call("POST", f"/packets/{sp2['id']}/split", adm, json=body2)
    check("3split2 ok", r.status_code == 200)
    mdb.packets.update_one({"id": sp2["id"]}, {"$set": {"status": "active"}})  # simulate crash before retire
    r = call("POST", f"/packets/{sp2['id']}/split", adm, json=body2)
    ap = pk(adm, "silver", sb2["id"])
    check("3split2 resume: parent retired, exactly 2 children, 200", r.status_code == 200 and len(ap) == 3 and [p for p in ap if p["id"] == sp2["id"]][0]["status"] == "split", f"{r.status_code} {len(ap)}")

    # ================= FIX3-dispatch =================
    db1 = new_bag(adm, "silver", 80, "TEST_F3disp").json()
    dp = pk(adm, "silver", db1["id"])[0]
    call("POST", f"/packets/{dp['id']}/qc", adm, json={"result": "pass"})
    dbody = {"packet_ids": [dp["id"]], "showroom": "TEST_show"}
    with cf.ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(lambda _: call("POST", "/deliveries", adm, "silver", json=dbody), range(6)))
    codes = sorted(x.status_code for x in rs)
    check("3disp 6 parallel: exactly one 200", codes.count(200) == 1, str(codes))
    dl = [d for d in call("GET", "/deliveries", adm, "silver").json() if dp["id"] in d.get("packet_ids", [])]
    check("3disp exactly one shipment", len(dl) == 1, str(len(dl)))
    check("3disp packet in_transit", pk(adm, "silver", db1["id"])[0]["status"] == "in_transit")
    check("3disp gross 80 not multiplied", near(dl[0]["gross_weight_g"], 80))
    # token
    db2 = new_bag(adm, "silver", 70, "TEST_F3disp_tok").json()
    dp2 = pk(adm, "silver", db2["id"])[0]
    call("POST", f"/packets/{dp2['id']}/qc", adm, json={"result": "pass"})
    dtok = "TEST_" + uuid.uuid4().hex
    tb = {"packet_ids": [dp2["id"]], "client_token": dtok}
    r1 = call("POST", "/deliveries", adm, "silver", json=tb)
    r2 = call("POST", "/deliveries", adm, "silver", json=tb)
    check("3disp token twice -> same delivery", r1.status_code == 200 and r2.status_code == 200 and r1.json()["id"] == r2.json()["id"], f"{r1.status_code} {r2.status_code}")
    dl = [d for d in call("GET", "/deliveries", adm, "silver").json() if dp2["id"] in d.get("packet_ids", [])]
    check("3disp token: one shipment", len(dl) == 1)
    # interrupted: packets claimed with token but delivery missing
    db3 = new_bag(adm, "silver", 70, "TEST_F3disp_int").json()
    dp3 = pk(adm, "silver", db3["id"])[0]
    call("POST", f"/packets/{dp3['id']}/qc", adm, json={"result": "pass"})
    itok = "TEST_" + uuid.uuid4().hex
    mdb.packets.update_one({"id": dp3["id"]}, {"$set": {"status": "in_transit", "dispatch_token": itok}})
    r = call("POST", "/deliveries", adm, "silver", json={"packet_ids": [dp3["id"]], "client_token": itok})
    dl = [d for d in call("GET", "/deliveries", adm, "silver").json() if dp3["id"] in d.get("packet_ids", [])]
    check("3disp interrupted claim: retry same token resolves to exactly one delivery", r.status_code == 200 and len(dl) == 1, f"{r.status_code} {r.text[:200]}")
    # a different token cannot steal in-transit packet
    r = call("POST", "/deliveries", adm, "silver", json={"packet_ids": [dp3["id"]], "client_token": "TEST_" + uuid.uuid4().hex})
    check("3disp other token cannot re-dispatch", r.status_code == 400, str(r.status_code))
    # parallel same token
    db4 = new_bag(adm, "silver", 70, "TEST_F3disp_par").json()
    dp4 = pk(adm, "silver", db4["id"])[0]
    call("POST", f"/packets/{dp4['id']}/qc", adm, json={"result": "pass"})
    ptok = "TEST_" + uuid.uuid4().hex
    with cf.ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(lambda _: call("POST", "/deliveries", adm, "silver", json={"packet_ids": [dp4["id"]], "client_token": ptok}), range(6)))
    ids = {x.json().get("id") for x in rs if x.status_code == 200}
    dl = [d for d in call("GET", "/deliveries", adm, "silver").json() if dp4["id"] in d.get("packet_ids", [])]
    check("3disp 6 parallel same token -> one delivery", len(dl) == 1 and len(ids) == 1, f"{[x.status_code for x in rs]} {len(dl)} {len(ids)}")

    # ================= FIX3-approval =================
    mgr = code_token(adm, "manager", "TEST_Mgr5")
    asst = code_token(mgr, "assistant", "TEST_Asst5")
    ab = new_bag(adm, "silver", 100, "TEST_F3appr").json()
    ap_ = pk(adm, "silver", ab["id"])[0]
    r = call("POST", f"/packets/{ap_['id']}/move", asst, json={"to_step_id": step_a["id"], "receipt_weight_g": 99.9, "output_weight_g": 99.0})
    j = r.json()
    check("3appr assistant -> pending_approval", j.get("pending_approval") is True, r.text)
    mid = j["movement_id"]
    check("3appr packet unchanged while pending", near(call("GET", f"/packets/{ap_['id']}", adm).json()["packet"]["metal_weight_g"], 100))
    r = call("POST", f"/movements/{mid}/approve", mgr)
    check("3appr approve 200", r.status_code == 200 and not r.json().get("already_applied"), r.text)
    pkt = call("GET", f"/packets/{ap_['id']}", adm).json()["packet"]
    n_moved = sum(1 for h in pkt["history"] if h.get("action") == "moved" or h.get("type") == "moved")
    check("3appr packet updated 99.0", near(pkt["metal_weight_g"], 99.0))
    r = call("POST", f"/movements/{mid}/approve", mgr)
    check("3appr approve again -> already_applied true", r.status_code == 200 and r.json().get("already_applied") is True, f"{r.status_code} {r.text}")
    pkt2 = call("GET", f"/packets/{ap_['id']}", adm).json()["packet"]
    n_moved2 = sum(1 for h in pkt2["history"] if h.get("action") == "moved" or h.get("type") == "moved")
    check("3appr not double-applied (weight 99, history unchanged)", near(pkt2["metal_weight_g"], 99.0) and n_moved == n_moved2, f"{n_moved} {n_moved2}")
    acc = bag(adm, ab["id"])["accounting"]
    check("3appr bag loss 1.000 total", near(acc["metal_loss_g"], 1.0), str(acc))
    # resumable: movement posted but packet not updated
    ab2 = new_bag(adm, "silver", 100, "TEST_F3appr2").json()
    ap2 = pk(adm, "silver", ab2["id"])[0]
    j = call("POST", f"/packets/{ap2['id']}/move", asst, json={"to_step_id": step_a["id"], "receipt_weight_g": 99.9, "output_weight_g": 99.0}).json()
    mdb.movements.update_one({"id": j["movement_id"]}, {"$set": {"status": "posted"}})   # simulated crash after marking posted
    r = call("POST", f"/movements/{j['movement_id']}/approve", mgr)
    p_ = call("GET", f"/packets/{ap2['id']}", adm).json()["packet"]
    check("3appr resumable: posted-but-not-applied completes once", r.status_code == 200 and near(p_["metal_weight_g"], 99.0), f"{r.status_code} {r.text} {p_['metal_weight_g']}")
    # stale
    ab3 = new_bag(adm, "silver", 100, "TEST_F3appr3").json()
    ap3 = pk(adm, "silver", ab3["id"])[0]
    j = call("POST", f"/packets/{ap3['id']}/move", asst, json={"to_step_id": step_a["id"], "receipt_weight_g": 99.9, "output_weight_g": 99.0}).json()
    r = call("POST", f"/packets/{ap3['id']}/move", adm, json={"to_step_id": step_b["id"], "receipt_weight_g": 100, "output_weight_g": 99.5})
    check("3appr intervening move ok", r.status_code == 200, r.text[:200])
    r = call("POST", f"/movements/{j['movement_id']}/approve", mgr)
    check("3appr stale -> 409", r.status_code == 409, f"{r.status_code} {r.text}")
    call("POST", f"/movements/{j['movement_id']}/reject", mgr)
    # parallel approve
    ab4 = new_bag(adm, "silver", 100, "TEST_F3appr4").json()
    ap4 = pk(adm, "silver", ab4["id"])[0]
    j = call("POST", f"/packets/{ap4['id']}/move", asst, json={"to_step_id": step_a["id"], "receipt_weight_g": 99.9, "output_weight_g": 99.0}).json()
    with cf.ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(lambda _: call("POST", f"/movements/{j['movement_id']}/approve", mgr), range(6)))
    print("parallel approve codes", sorted(x.status_code for x in rs), [x.json().get("already_applied") for x in rs if x.status_code == 200])
    p_ = call("GET", f"/packets/{ap4['id']}", adm).json()["packet"]
    nm = sum(1 for h in p_["history"] if h.get("action") == "moved" or h.get("type") == "moved")
    check("3appr 6 parallel approve: applied exactly once", near(p_["metal_weight_g"], 99.0) and nm == 1 and all(x.status_code in (200, 404, 409) for x in rs), f"{p_['metal_weight_g']} moved={nm}")

    # ================= REGRESSION: core approval =================
    for lim_case, rc in ((0.5, 100.5), (0.51, 100.51)):
        rb = new_bag(adm, "silver", 100, "TEST_REG_thr").json()
        rp = pk(adm, "silver", rb["id"])[0]
        r = call("POST", f"/packets/{rp['id']}/move", adm, json={"to_step_id": step_a["id"], "receipt_weight_g": rc, "output_weight_g": 100})
        j = r.json()
        check(f"reg threshold {lim_case}: requires approval, exceeds_limit={lim_case > 0.5}", j.get("requires_explicit_approval") is True and j.get("exceeds_limit") is (lim_case > 0.5), str(j))
    r = call("PUT", "/settings", mgr, json={"adjustment_limit_g": 1.0})
    check("reg manager limit 403", r.status_code == 403)
    r = call("PUT", "/settings", adm, json={"adjustment_limit_g": orig_settings.get("adjustment_limit_g", 0.5)})
    check("reg admin limit 200", r.status_code == 200)
    # movement 100 -> 100.030 -> 100.020
    gb_ = new_bag(adm, "silver", 100, "TEST_REG_gain").json()
    gp_ = pk(adm, "silver", gb_["id"])[0]
    call("POST", f"/packets/{gp_['id']}/move", adm, json={"to_step_id": step_a["id"], "receipt_weight_g": 100.03, "output_weight_g": 100.02, "approve_adjustment": True})
    acc = bag(adm, gb_["id"])["accounting"]
    check("reg gain 0.020 (loss -0.020)", near(acc["metal_loss_g"], -0.02), str(acc))
    # 98.980 loss case
    lb = new_bag(adm, "silver", 100, "TEST_REG_loss").json()
    lp = pk(adm, "silver", lb["id"])[0]
    r = call("POST", f"/packets/{lp['id']}/move", adm, json={"to_step_id": step_a["id"], "receipt_weight_g": 99.98, "output_weight_g": 98.98, "approve_adjustment": True})
    acc = bag(adm, lb["id"])["accounting"]
    check("reg 100->99.98->98.98 loss 1.020", r.status_code == 200 and near(acc["metal_loss_g"], 1.02), str(acc))

    # ================= REGRESSION: transit ordering + QC fail =================
    tb_ = new_bag(adm, "silver", 100, "TEST_REG_transit").json()
    tp = pk(adm, "silver", tb_["id"])[0]
    r = call("POST", f"/packets/{tp['id']}/split", adm, json={"children": [{"metal_g": 40}, {"metal_g": 30}]})
    kids = r.json()["children"]
    remp = r.json()["remainder"]
    for kd in kids + [remp]:
        call("POST", f"/packets/{kd['id']}/qc", adm, json={"result": "pass" if kd is not remp else "fail", "rework_step_id": step_a["id"]})
    e = call("GET", "/deliveries/eligible", adm, "silver", params={"bag_id": tb_["id"]}).json()
    check("reg eligible = only the 2 QC-passed", len(e) == 2, str(len(e)))
    da = call("POST", "/deliveries", adm, "silver", json={"packet_ids": [kids[0]["id"]]}).json()
    dbb = call("POST", "/deliveries", adm, "silver", json={"packet_ids": [kids[1]["id"]]}).json()
    call("POST", f"/deliveries/{dbb['id']}/receive", adm)
    check("reg bag open after receiving second only", bag(adm, tb_["id"])["bag"]["status"] == "open")
    call("POST", f"/deliveries/{da['id']}/receive", adm)
    check("reg bag still open (rework packet active)", bag(adm, tb_["id"])["bag"]["status"] == "open")

    # ================= REGRESSION: labour rate retained =================
    rb = new_bag(adm, "gold", 61.2, "TEST_REG_rate").json()
    rp = pk(adm, "gold", rb["id"])[0]
    call("PUT", "/settings", adm, json={"labour_rates": {"gold": 1200, "silver": orig_rates.get("silver", 0)}})
    call("POST", f"/packets/{rp['id']}/qc", adm, json={"result": "pass"})
    rd = call("POST", "/deliveries", adm, "gold", json={"packet_ids": [rp["id"]]}).json()
    call("PUT", "/settings", adm, json={"labour_rates": {"gold": 1300, "silver": orig_rates.get("silver", 0)}})
    c = bag(adm, rb["id"])["costing"]
    check("reg rate retained 73.44 after edit to 1300", near(c["labour_amount"], 73.44, 0.005) and near(rd["labour_amount"], 73.44, 0.005), f"{c['labour_amount']} {rd['labour_amount']}")
    call("PUT", "/settings", adm, json={"labour_rates": {"gold": orig_rates.get("gold", 0), "silver": orig_rates.get("silver", 0)}})
    print("restored rates", call("GET", "/settings", adm).json().get("labour_rates"))

    print(f"\nRESULT pass={R['pass']} fail={R['fail']}")
    for f in R["fails"]:
        print(" -", f)
    return 0 if R["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
