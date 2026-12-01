import React, { useCallback, useEffect, useState } from 'react';
import { Recycle, Loader2 } from 'lucide-react';
import { useApp } from '@/context/AppContext';
import { api, apiError } from '@/lib/api';
import { fmtG, fmtDateTime } from '@/lib/format';
import { toast } from 'sonner';
import { PageHeader } from '@/components/common/PageHeader';
import { MetricTile } from '@/components/common/KpiTile';
import { BilingualLabel } from '@/components/common/BilingualLabel';
import { EmptyState } from '@/components/common/EmptyState';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogTrigger } from '@/components/ui/dialog';

export default function Recovery() {
  const { t, L, metal, workspace } = useApp();
  const [eligible, setEligible] = useState([]);
  const [total, setTotal] = useState(0);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [e, h] = await Promise.all([
        api.get('/recovery/eligible', { params: { workspace, metal } }),
        api.get('/recovery', { params: { workspace, metal } }),
      ]);
      setEligible(e.data.eligible || []);
      setTotal(e.data.total_outstanding_g || 0);
      setHistory(h.data || []);
    } catch (err) { toast.error(apiError(err)); } finally { setLoading(false); }
  }, [workspace, metal]);

  useEffect(() => { load(); }, [load]);

  return (
    <div className="space-y-6" data-testid="recovery-page">
      <PageHeader title={t('recovery')} subtitle={`${t(metal)} · ${t(workspace)}`}
        actions={<RecoveryDialog onDone={load} disabled={total <= 0} eligible={eligible} />} />

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <MetricTile k="outstanding_loss" labelEn="Total Outstanding" value={fmtG(total)} tone="danger" testId="recovery-total" />
        <MetricTile labelHi="पात्र बैग" labelEn="Eligible Bags" value={eligible.length} />
      </div>

      <Card className="p-4">
        <p className="mb-3 font-semibold">{L('बकाया नुकसान वाले बैग', 'Bags with outstanding loss')}</p>
        {loading ? <Loader2 className="mx-auto my-6 h-6 w-6 animate-spin text-primary" /> : eligible.length === 0 ? (
          <EmptyState icon={Recycle} title={L('कोई बकाया नहीं', 'No outstanding loss')} subtitle={L('अभी किसी बैग में बकाया नुकसान नहीं है।', 'No bags currently have outstanding loss.')} />
        ) : (
          <Table>
            <TableHeader><TableRow><TableHead>{L('बैग', 'Bag')}</TableHead><TableHead>{L('डिज़ाइन', 'Design')}</TableHead><TableHead>{L('शुद्धता', 'Purity')}</TableHead><TableHead className="text-right">{L('बकाया', 'Outstanding')}</TableHead></TableRow></TableHeader>
            <TableBody>
              {eligible.map((b) => (
                <TableRow key={b.bag_id} data-testid={`eligible-${b.bag_no}`}>
                  <TableCell className="font-medium">{b.bag_no}</TableCell>
                  <TableCell>{b.design_name}</TableCell>
                  <TableCell>{b.purity}</TableCell>
                  <TableCell className="font-num text-right text-[hsl(var(--danger))]">{fmtG(b.outstanding_loss_g)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>

      <Card className="p-4">
        <p className="mb-3 font-semibold">{L('पिछली रिकवरी', 'Past Recoveries')}</p>
        {history.length === 0 ? <p className="text-sm text-muted-foreground">{t('no_data')}</p> : (
          <ul className="space-y-3">
            {history.map((r) => (
              <li key={r.id} className="rounded-lg border border-border p-3" data-testid={`recovery-row-${r.id}`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-medium">{fmtG(r.recovered_g)} <span className="text-sm text-muted-foreground">· {r.source || 'recovery'}</span></p>
                  <span className="text-xs text-muted-foreground">{fmtDateTime(r.created_at)}</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-2 text-xs">
                  {r.allocations.map((a) => <span key={a.bag_id} className="rounded-full bg-accent px-2 py-1">{a.bag_no}: {fmtG(a.amount_g)}</span>)}
                  {r.unallocated_g > 0 ? <span className="rounded-full bg-muted px-2 py-1">{L('बिना आवंटित', 'Unallocated')}: {fmtG(r.unallocated_g)}</span> : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function RecoveryDialog({ onDone, disabled, eligible }) {
  const { t, L, metal, workspace } = useApp();
  const [open, setOpen] = useState(false);
  const [recovered, setRecovered] = useState('');
  const [source, setSource] = useState('');
  const [picked, setPicked] = useState([]); // bag_ids contributing to this collection
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) setPicked((eligible || []).map((b) => b.bag_id)); // default: all, operator narrows down
  }, [open, eligible]);

  const togglePick = (bid) => setPicked((p) => (p.includes(bid) ? p.filter((x) => x !== bid) : [...p, bid]));

  // Preview the proportional split within the chosen set (mirrors the backend).
  const preview = React.useMemo(() => {
    const amt = Number(recovered || 0);
    const chosen = (eligible || []).filter((b) => picked.includes(b.bag_id));
    const totalOut = chosen.reduce((s, b) => s + Number(b.outstanding_loss_g || 0), 0);
    if (amt <= 0 || totalOut <= 0) return { rows: [], leftover: amt };
    let remaining = amt;
    const rows = chosen.map((b) => {
      const share = amt * (Number(b.outstanding_loss_g || 0) / totalOut);
      const credit = Math.round(Math.min(share, Number(b.outstanding_loss_g || 0), remaining) * 10000) / 10000;
      remaining = Math.round((remaining - credit) * 10000) / 10000;
      return { bag_id: b.bag_id, bag_no: b.bag_no, credit, remaining_loss: Math.round((Number(b.outstanding_loss_g || 0) - credit) * 10000) / 10000 };
    });
    return { rows, leftover: Math.round(Math.max(remaining, 0) * 10000) / 10000 };
  }, [recovered, picked, eligible]);

  const save = async () => {
    if (!recovered) return;
    if (picked.length === 0) { toast.error(L('कम से कम एक बैग चुनें', 'Select at least one bag')); return; }
    setBusy(true);
    try {
      const { data } = await api.post('/recovery', { recovered_g: Number(recovered), source, bag_ids: picked }, { params: { workspace, metal } });
      toast.success(L(`${data.allocations.length} बैग में आवंटित`, `Allocated to ${data.allocations.length} bags`));
      setOpen(false); setRecovered(''); setSource(''); onDone();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button className="h-11" disabled={disabled} data-testid="record-recovery-btn"><Recycle className="mr-2 h-4 w-4" />{t('record_recovery')}</Button></DialogTrigger>
      <DialogContent>
        <DialogHeader><DialogTitle>{t('record_recovery')}</DialogTitle></DialogHeader>
        <div className="space-y-4">
          <p className="text-sm text-muted-foreground">{L('रिकवर हुई धातु सिर्फ़ इस संग्रह में योगदान देने वाले चुने बैगों में, उनके बकाया नुकसान के अनुपात में बाँटी जाती है।', 'Recovered metal is shared only across the selected contributing bags, in proportion to their outstanding loss.')}</p>
          <div className="space-y-2"><Label><BilingualLabel k="recovered" en="Recovered metal (g)" /></Label><Input type="number" step="any" value={recovered} onChange={(e) => setRecovered(e.target.value)} className="h-11" data-testid="recovery-weight" /></div>
          <div className="space-y-2"><Label><BilingualLabel k="source" /></Label><Input value={source} onChange={(e) => setSource(e.target.value)} className="h-11" placeholder={L('जैसे Dec01 पॉलिशिंग धूल S-0002 व S-0003 से', 'e.g. Dec01 polishing dust from S-0002 and S-0003')} data-testid="recovery-source" /></div>
          <div className="space-y-2">
            <Label>{L('योगदान देने वाले बैग', 'Contributing bags')}</Label>
            <div className="max-h-40 space-y-1 overflow-y-auto rounded-lg border border-border p-2" data-testid="recovery-bag-picker">
              {(eligible || []).map((b) => (
                <label key={b.bag_id} className="flex items-center justify-between gap-2 rounded-md px-2 py-1 text-sm hover:bg-accent/40">
                  <span className="flex items-center gap-2"><Checkbox checked={picked.includes(b.bag_id)} onCheckedChange={() => togglePick(b.bag_id)} data-testid={`recovery-pick-${b.bag_no}`} />{b.bag_no} · {b.design_name}</span>
                  <span className="font-num text-[hsl(var(--danger))]">{fmtG(b.outstanding_loss_g)}</span>
                </label>
              ))}
            </div>
          </div>
          {preview.rows.length > 0 ? (
            <div className="rounded-lg bg-accent/40 p-3 text-sm" data-testid="recovery-preview">
              <p className="mb-1 font-semibold">{L('आवंटन पूर्वावलोकन', 'Allocation preview')}</p>
              {preview.rows.map((r) => (
                <div key={r.bag_id} className="flex items-center justify-between py-0.5 font-num" data-testid={`recovery-preview-${r.bag_no}`}>
                  <span>{r.bag_no}</span><span>+{fmtG(r.credit)} · {L('शेष', 'left')} {fmtG(r.remaining_loss)}</span>
                </div>
              ))}
              {preview.leftover > 0 ? <p className="mt-1 text-xs text-muted-foreground">{L('बिना आवंटित', 'Unallocated')}: {fmtG(preview.leftover)}</p> : null}
            </div>
          ) : null}
        </div>
        <DialogFooter><Button onClick={save} disabled={busy || picked.length === 0} data-testid="recovery-save">{busy ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}{t('confirm')}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
