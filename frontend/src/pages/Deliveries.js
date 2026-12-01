import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Truck, Loader2, Plus, PackageCheck } from 'lucide-react';
import { useApp } from '@/context/AppContext';
import { api, apiError } from '@/lib/api';
import { fmtG, fmtRs, fmtDateTime } from '@/lib/format';
import { toast } from 'sonner';
import { PageHeader } from '@/components/common/PageHeader';
import { EmptyState } from '@/components/common/EmptyState';
import { StatusBadge } from '@/components/common/StatusBadge';
import { BilingualLabel } from '@/components/common/BilingualLabel';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogTrigger } from '@/components/ui/dialog';

export default function Deliveries() {
  const { t, L, metal, workspace } = useApp();
  const [list, setList] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try { const { data } = await api.get('/deliveries', { params: { workspace, metal } }); setList(data || []); }
    catch (e) { toast.error(apiError(e)); } finally { setLoading(false); }
  }, [workspace, metal]);
  useEffect(() => { load(); }, [load]);

  const receive = async (id) => {
    try { await api.post(`/deliveries/${id}/receive`); toast.success(L('शोरूम में प्राप्त दर्ज हुआ', 'Marked received')); load(); }
    catch (e) { toast.error(apiError(e)); }
  };

  const inTransit = list.filter((d) => d.status === 'in_transit');
  const received = list.filter((d) => d.status === 'received');

  return (
    <div className="space-y-6" data-testid="deliveries-page">
      <PageHeader title={t('deliveries')} subtitle={`${t(metal)} · ${t(workspace)}`}
        actions={<NewDeliveryDialog onDone={load} />} />

      {loading ? <Loader2 className="mx-auto my-10 h-7 w-7 animate-spin text-primary" /> : list.length === 0 ? (
        <EmptyState icon={Truck} title={L('कोई डिलीवरी नहीं', 'No deliveries yet')} subtitle={L('QC पास पीस शोरूम भेजें।', 'Dispatch QC-passed pieces to the showroom.')} />
      ) : (
        <div className="space-y-6">
          <section data-testid="in-transit-section">
            <p className="mb-2 text-sm font-semibold text-muted-foreground">{L('रास्ते में', 'In transit')} ({inTransit.length})</p>
            {inTransit.length === 0 ? <p className="text-sm text-muted-foreground">{L('कुछ भी रास्ते में नहीं', 'Nothing in transit')}</p> : (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {inTransit.map((d) => <DeliveryCard key={d.id} d={d} onReceive={receive} />)}
              </div>
            )}
          </section>
          {received.length > 0 ? (
            <section data-testid="received-section">
              <p className="mb-2 text-sm font-semibold text-muted-foreground">{L('प्राप्त', 'Received')} ({received.length})</p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {received.map((d) => <DeliveryCard key={d.id} d={d} onReceive={receive} />)}
              </div>
            </section>
          ) : null}
        </div>
      )}
    </div>
  );
}

function DeliveryCard({ d, onReceive }) {
  const { L } = useApp();
  const isTransit = d.status === 'in_transit';
  return (
    <Card className="p-4" data-testid={`delivery-${d.bag_no}`}>
      <div className="flex items-start justify-between">
        <div className="leading-tight"><p className="font-semibold">{d.is_mixed ? L('मिश्रित शिपमेंट', 'Mixed shipment') : d.bag_no}</p><p className="text-xs text-muted-foreground">{d.design_name || (d.is_mixed ? `${(d.allocations || []).length} ${L('बैग', 'bags')}` : '')}</p></div>
        <StatusBadge status={d.status} />
      </div>
      <div className="mt-3 grid grid-cols-2 gap-2 text-center text-sm">
        <div className="rounded-lg bg-muted px-2 py-2"><p className="text-[11px] text-muted-foreground">{L('आइटम', 'Items')}</p><p className="font-num font-semibold">{d.items_count}</p></div>
        <div className="rounded-lg bg-muted px-2 py-2"><p className="text-[11px] text-muted-foreground">{L('ग्रॉस', 'Gross')}</p><p className="font-num font-semibold">{fmtG(d.gross_weight_g)}</p></div>
      </div>
      <div className="mt-2 space-y-1" data-testid="delivery-allocations">
        {(d.allocations || []).map((a) => (
          <div key={a.bag_id} className="flex items-center justify-between rounded-md bg-accent/40 px-2 py-1 text-xs">
            <span>{a.bag_no} · {fmtG(a.gross_weight_g)}{a.stone_weight_g > 0 ? ` · ${L('नग', 'st')} ${fmtG(a.stone_weight_g)}` : ''}</span>
            <span className="font-num font-semibold">{fmtRs(a.labour_amount)}</span>
          </div>
        ))}
      </div>
      <div className="mt-2 flex items-center justify-between text-sm">
        <span className="text-muted-foreground">{d.showroom || '-'}</span>
        <span className="font-num font-semibold">{fmtRs(d.labour_amount)}</span>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">{L('भेजा', 'Dispatched')}: {fmtDateTime(d.dispatched_at || d.created_at)} · {L('दर', 'rate')} {fmtRs(d.labour_rate_per_kg)}/kg</p>
      {d.received_at ? <p className="text-xs text-[hsl(var(--success))]">{L('प्राप्त', 'Received')}: {fmtDateTime(d.received_at)}{d.received_by_name ? ` · ${d.received_by_name}` : ''}</p> : null}
      {isTransit ? <Button className="mt-3 h-10 w-full bg-[hsl(var(--success))] text-white hover:opacity-90" onClick={() => onReceive(d.id)} data-testid={`receive-${d.id}`}><PackageCheck className="mr-2 h-4 w-4" />{L('प्राप्त दर्ज करें', 'Acknowledge receipt')}</Button> : null}
    </Card>
  );
}

function NewDeliveryDialog({ onDone }) {
  const { t, L, metal, workspace } = useApp();
  const [open, setOpen] = useState(false);
  const [packets, setPackets] = useState([]);
  const [bagMap, setBagMap] = useState({});
  const [rate, setRate] = useState(0);
  const [selected, setSelected] = useState([]);
  const [lines, setLines] = useState({}); // `${packet_id}|${bag_id}` -> {gross, items}
  const [showroom, setShowroom] = useState('');
  const [busy, setBusy] = useState(false);
  const [token, setToken] = useState('');

  useEffect(() => {
    if (!open) return;
    setSelected([]); setLines({}); setShowroom('');
    setToken((typeof crypto !== 'undefined' && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now() + Math.random()));
    Promise.all([
      api.get('/deliveries/eligible', { params: { workspace, metal } }),
      api.get('/bags', { params: { workspace, metal } }),
      api.get('/settings', { params: { workspace } }),
    ]).then(([pe, b, st]) => {
      setPackets(pe.data || []);
      setBagMap(Object.fromEntries((b.data || []).map((x) => [x.id, x])));
      setRate(Number(st.data?.labour_rates?.[metal] || 0));
    }).catch((e) => toast.error(apiError(e)));
  }, [open, workspace, metal]);

  // Each source origin of a packet carries its OWN metal, stones and pieces.
  const packetOrigins = useCallback((p) => {
    const comp = p.composition || [];
    const total = comp.reduce((s, c) => s + Number(c.metal_g || 0), 0) || 1;
    const hasFields = comp.some((c) => 'stone_weight_g' in c || 'stone_count' in c || 'pieces' in c);
    return comp.map((c) => {
      const mg = Number(c.metal_g || 0);
      if (hasFields) return { bag_id: c.bag_id, metal: mg, stone_w: Number(c.stone_weight_g || 0), stone_c: Number(c.stone_count || 0), pieces: Number(c.pieces || 0) };
      const share = mg / total;
      return { bag_id: c.bag_id, metal: mg, stone_w: Number(p.stone_weight_g || 0) * share, stone_c: Number(p.stone_count || 0) * share, pieces: Math.round(Number(p.pieces || 0) * share) };
    });
  }, []);

  const defaultLine = (o) => ({ gross: String(Math.round((o.metal + o.stone_w) * 1000) / 1000), items: String(o.pieces || 0) });
  const lineKey = (pid, bid) => `${pid}|${bid}`;

  const toggle = (p) => {
    setSelected((prev) => {
      const origins = packetOrigins(p);
      if (prev.includes(p.id)) {
        setLines((l) => { const n = { ...l }; origins.forEach((o) => delete n[lineKey(p.id, o.bag_id)]); return n; });
        return prev.filter((x) => x !== p.id);
      }
      setLines((l) => { const n = { ...l }; origins.forEach((o) => { n[lineKey(p.id, o.bag_id)] = defaultLine(o); }); return n; });
      return [...prev, p.id];
    });
  };
  const setLine = (pid, bid, k, v) => setLines((l) => ({ ...l, [lineKey(pid, bid)]: { ...l[lineKey(pid, bid)], [k]: v } }));

  const selPackets = useMemo(() => packets.filter((p) => selected.includes(p.id)), [packets, selected]);

  // Per-origin preview — each source's actual metal, stones, gross and items (no metal-share).
  const allocations = useMemo(() => {
    const acc = {};
    const bump = (bid) => (acc[bid] = acc[bid] || { metal: 0, stone_w: 0, gross: 0, items: 0 });
    selPackets.forEach((p) => {
      packetOrigins(p).forEach((o) => {
        const ln = lines[lineKey(p.id, o.bag_id)] || defaultLine(o);
        const a = bump(o.bag_id);
        a.metal += o.metal; a.stone_w += o.stone_w; a.gross += Number(ln.gross || 0); a.items += Number(ln.items || 0);
      });
    });
    return Object.entries(acc).map(([bid, a]) => ({ bag_id: bid, bag_no: bagMap[bid]?.bag_no || bid.slice(0, 6), metal: a.metal, stone_w: a.stone_w, gross: Math.round(a.gross * 10000) / 10000, items: Math.round(a.items), labour: Math.round((a.gross / 1000) * rate * 100) / 100 }));
  }, [selPackets, lines, rate, bagMap, packetOrigins]);

  const isMixed = allocations.length > 1;
  const grossTotal = allocations.reduce((s, a) => s + a.gross, 0);
  const labourTotal = allocations.reduce((s, a) => s + a.labour, 0);

  const save = async () => {
    if (selected.length === 0) { toast.error(L('कम से कम एक पैकेट चुनें', 'Select at least one packet')); return; }
    setBusy(true);
    try {
      const payloadLines = [];
      selPackets.forEach((p) => packetOrigins(p).forEach((o) => {
        const ln = lines[lineKey(p.id, o.bag_id)] || defaultLine(o);
        payloadLines.push({ packet_id: p.id, bag_id: o.bag_id, gross_weight_g: Number(ln.gross || 0), items_count: Number(ln.items || 0) });
      }));
      await api.post('/deliveries', { lines: payloadLines, showroom, client_token: token }, { params: { workspace, metal } });
      toast.success(L('भेजा गया (रास्ते में)', 'Dispatched (in transit)')); setOpen(false); onDone();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button className="h-11" data-testid="new-delivery-btn"><Plus className="mr-2 h-4 w-4" />{t('deliver')}</Button></DialogTrigger>
      <DialogContent className="max-w-xl">
        <DialogHeader><DialogTitle>{t('deliver')}</DialogTitle></DialogHeader>
        <div className="space-y-4">
          <p className="text-xs text-muted-foreground">{L('सिर्फ़ QC पास किए सक्रिय पैकेट। मिश्रित पैकेट के हर स्रोत बैग का असल ग्रॉस और आइटम दर्ज/पुष्टि करें।', 'Only QC-passed active packets. For a mixed packet, confirm each source bag\u2019s actual gross and item count.')}</p>
          <div>
            <p className="mb-2 text-sm font-medium">{L('भेजने योग्य पैकेट', 'Eligible packets')}</p>
            {packets.length === 0 ? <p className="text-sm text-muted-foreground">{L('कोई पात्र पैकेट नहीं (पहले QC पास करें)', 'No eligible packets (pass QC first)')}</p> : (
              <div className="max-h-56 space-y-2 overflow-y-auto pr-1">{packets.map((p) => {
                const sel = selected.includes(p.id);
                const origins = packetOrigins(p);
                const mixed = origins.length > 1;
                return (
                  <div key={p.id} className="rounded-lg border border-border p-2">
                    <label className="flex items-center gap-3">
                      <Checkbox checked={sel} onCheckedChange={() => toggle(p)} data-testid={`delivery-pkt-${p.packet_no}`} />
                      <span className="text-sm">{p.packet_no} · {fmtG(p.metal_weight_g)}{p.stone_weight_g > 0 ? ` + ${L('नग', 'st')} ${fmtG(p.stone_weight_g)}` : ''} · <span className="text-muted-foreground">{origins.map((o) => bagMap[o.bag_id]?.bag_no).filter(Boolean).join(', ')}</span></span>
                    </label>
                    {sel ? (
                      <div className="mt-2 space-y-2 pl-7">
                        {origins.map((o) => (
                          <div key={o.bag_id} className="rounded-md bg-accent/30 p-2" data-testid={`delivery-origin-${p.packet_no}-${bagMap[o.bag_id]?.bag_no || o.bag_id.slice(0, 6)}`}>
                            {mixed ? <p className="mb-1 text-xs font-medium">{bagMap[o.bag_id]?.bag_no || o.bag_id.slice(0, 6)} · {fmtG(o.metal)}{o.stone_w > 0 ? ` + ${L('नग', 'st')} ${fmtG(o.stone_w)}` : ''} · {o.pieces} {L('पीस', 'pc')}</p> : null}
                            <div className="grid grid-cols-2 gap-2">
                              <div className="space-y-1"><Label className="text-xs">{L('तैयार ग्रॉस (g)', 'Finished gross (g)')}</Label><Input type="number" step="any" value={lines[lineKey(p.id, o.bag_id)]?.gross || ''} onChange={(e) => setLine(p.id, o.bag_id, 'gross', e.target.value)} className="h-10" data-testid={`delivery-gross-${p.packet_no}-${bagMap[o.bag_id]?.bag_no || o.bag_id.slice(0, 6)}`} /></div>
                              <div className="space-y-1"><Label className="text-xs">{L('आइटम', 'Items')}</Label><Input type="number" step="1" value={lines[lineKey(p.id, o.bag_id)]?.items || ''} onChange={(e) => setLine(p.id, o.bag_id, 'items', e.target.value)} className="h-10" data-testid={`delivery-items-${p.packet_no}-${bagMap[o.bag_id]?.bag_no || o.bag_id.slice(0, 6)}`} /></div>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : null}
                  </div>
                );
              })}</div>
            )}
          </div>
          {selected.length > 0 ? (
            <div className="rounded-lg bg-accent/40 p-3 text-sm" data-testid="delivery-alloc-preview">
              <p className="mb-1 font-semibold">{isMixed ? L('स्रोत बैग के अनुसार', 'By source bag') : L('लेबर', 'Labour')} · {L('दर', 'rate')} {fmtRs(rate)}/kg</p>
              {allocations.map((a) => (
                <div key={a.bag_id} className="flex items-center justify-between py-0.5 font-num" data-testid={`delivery-alloc-${a.bag_no}`}>
                  <span>{a.bag_no} · {fmtG(a.gross)}{a.stone_w > 0 ? ` (${L('नग', 'st')} ${fmtG(a.stone_w)})` : ''} · {a.items} {L('पीस', 'pc')}</span><span className="font-semibold">{fmtRs(a.labour)}</span>
                </div>
              ))}
              <div className="mt-1 flex items-center justify-between border-t border-border pt-1 font-num font-semibold"><span>{L('कुल', 'Total')} · {fmtG(grossTotal)}</span><span>{fmtRs(labourTotal)}</span></div>
            </div>
          ) : null}
          <div className="space-y-2"><Label><BilingualLabel k="showroom" /></Label><Input value={showroom} onChange={(e) => setShowroom(e.target.value)} className="h-11" data-testid="delivery-showroom" /></div>
        </div>
        <DialogFooter><Button onClick={save} disabled={busy || selected.length === 0} data-testid="delivery-save">{busy ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}{L('भेजें', 'Dispatch')}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
