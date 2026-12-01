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
  const [lines, setLines] = useState({}); // packet_id -> {gross, items}
  const [showroom, setShowroom] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setSelected([]); setLines({}); setShowroom('');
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

  const defaultLine = (p) => ({ gross: String(Math.round(((p.metal_weight_g || 0) + (p.stone_weight_g || 0)) * 1000) / 1000), items: String(p.pieces || 0) });

  const toggle = (p) => {
    setSelected((prev) => {
      if (prev.includes(p.id)) { const n = { ...lines }; delete n[p.id]; setLines(n); return prev.filter((x) => x !== p.id); }
      setLines((l) => ({ ...l, [p.id]: defaultLine(p) }));
      return [...prev, p.id];
    });
  };
  const setLine = (id, k, v) => setLines((l) => ({ ...l, [id]: { ...l[id], [k]: v } }));

  const selPackets = useMemo(() => packets.filter((p) => selected.includes(p.id)), [packets, selected]);

  // Per-origin preview carrying each source's actual metal, stones, gross and items.
  const allocations = useMemo(() => {
    const acc = {};
    const bump = (bid) => (acc[bid] = acc[bid] || { metal: 0, stone_w: 0, gross: 0, items: 0 });
    selPackets.forEach((p) => {
      const ln = lines[p.id] || defaultLine(p);
      const g = Number(ln.gross || 0); const it = Number(ln.items || 0);
      const comp = p.composition || [];
      const totalMetal = comp.reduce((s, c) => s + Number(c.metal_g || 0), 0) || 1;
      if (comp.length <= 1) {
        const a = bump(comp[0]?.bag_id);
        a.metal += Number(comp[0]?.metal_g || 0); a.stone_w += Number(p.stone_weight_g || 0); a.gross += g; a.items += it;
      } else {
        comp.forEach((c) => { const share = Number(c.metal_g || 0) / totalMetal; const a = bump(c.bag_id); a.metal += Number(c.metal_g || 0); a.stone_w += Number(p.stone_weight_g || 0) * share; a.gross += g * share; a.items += it * share; });
      }
    });
    return Object.entries(acc).map(([bid, a]) => ({ bag_id: bid, bag_no: bagMap[bid]?.bag_no || bid.slice(0, 6), metal: a.metal, stone_w: a.stone_w, gross: Math.round(a.gross * 10000) / 10000, items: Math.round(a.items), labour: Math.round((a.gross / 1000) * rate * 100) / 100 }));
  }, [selPackets, lines, rate, bagMap]);

  const isMixed = allocations.length > 1;
  const grossTotal = allocations.reduce((s, a) => s + a.gross, 0);
  const labourTotal = allocations.reduce((s, a) => s + a.labour, 0);

  const save = async () => {
    if (selected.length === 0) { toast.error(L('कम से कम एक पैकेट चुनें', 'Select at least one packet')); return; }
    setBusy(true);
    try {
      const payload = { lines: selected.map((id) => ({ packet_id: id, gross_weight_g: Number(lines[id]?.gross || 0), items_count: Number(lines[id]?.items || 0) })), showroom };
      await api.post('/deliveries', payload, { params: { workspace, metal } });
      toast.success(L('भेजा गया (रास्ते में)', 'Dispatched (in transit)')); setOpen(false); onDone();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button className="h-11" data-testid="new-delivery-btn"><Plus className="mr-2 h-4 w-4" />{t('deliver')}</Button></DialogTrigger>
      <DialogContent className="max-w-xl">
        <DialogHeader><DialogTitle>{t('deliver')}</DialogTitle></DialogHeader>
        <div className="space-y-4">
          <p className="text-xs text-muted-foreground">{L('सिर्फ़ QC पास किए सक्रिय पैकेट। हर पैकेट का असल ग्रॉस और आइटम दर्ज करें।', 'Only QC-passed active packets. Enter each packet\u2019s actual gross and item count.')}</p>
          <div>
            <p className="mb-2 text-sm font-medium">{L('भेजने योग्य पैकेट', 'Eligible packets')}</p>
            {packets.length === 0 ? <p className="text-sm text-muted-foreground">{L('कोई पात्र पैकेट नहीं (पहले QC पास करें)', 'No eligible packets (pass QC first)')}</p> : (
              <div className="max-h-56 space-y-2 overflow-y-auto pr-1">{packets.map((p) => {
                const sel = selected.includes(p.id);
                return (
                  <div key={p.id} className="rounded-lg border border-border p-2">
                    <label className="flex items-center gap-3">
                      <Checkbox checked={sel} onCheckedChange={() => toggle(p)} data-testid={`delivery-pkt-${p.packet_no}`} />
                      <span className="text-sm">{p.packet_no} · {fmtG(p.metal_weight_g)}{p.stone_weight_g > 0 ? ` + ${L('नग', 'st')} ${fmtG(p.stone_weight_g)}` : ''} · <span className="text-muted-foreground">{(p.composition || []).map((c) => bagMap[c.bag_id]?.bag_no).filter(Boolean).join(', ')}</span></span>
                    </label>
                    {sel ? (
                      <div className="mt-2 grid grid-cols-2 gap-2 pl-7">
                        <div className="space-y-1"><Label className="text-xs">{L('तैयार ग्रॉस (g)', 'Finished gross (g)')}</Label><Input type="number" step="any" value={lines[p.id]?.gross || ''} onChange={(e) => setLine(p.id, 'gross', e.target.value)} className="h-10" data-testid={`delivery-gross-${p.packet_no}`} /></div>
                        <div className="space-y-1"><Label className="text-xs">{L('आइटम', 'Items')}</Label><Input type="number" step="1" value={lines[p.id]?.items || ''} onChange={(e) => setLine(p.id, 'items', e.target.value)} className="h-10" data-testid={`delivery-items-${p.packet_no}`} /></div>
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
                <div key={a.bag_id} className="flex items-center justify-between py-0.5 font-num">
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
