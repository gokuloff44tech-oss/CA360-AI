import { Download, Printer, FileSpreadsheet, Scale } from 'lucide-react';
import { PageHeader } from '@/components/AppLayout';
import { Badge } from '@/components/ui';
import { draftKey, useStore } from '@/store/useStore';
import { fmtRupees, fmtRupeesShort } from '@/lib/recon';
import { toBackendPeriod } from '@/lib/backendSync';
import { apiCall, apiDownloadBlob, downloadCsv, exportRows, printPage } from '@/lib/service';

export default function Reports() {
  const s = useStore();
  const client = s.clients.find(c => c.id === s.selectedClientId) ?? null;
  const recon = s.reconResults[draftKey(s.selectedClientId, toBackendPeriod(s.taxMonth, s.financialYear))] ?? null;
  const docs = s.documents.filter(d => d.clientId === s.selectedClientId);
  const tasks = s.tasks.filter(t => t.clientId === s.selectedClientId);

  const exportSummary = () => {
    if (!recon) return;
    const t = recon.totals;
    const rows = [
      ['Metric', 'Value'],
      ['Client', client?.name ?? ''],
      ['Period', recon.period],
      ['Purchase invoices', String(t.matched + t.mismatches + t.missingIn2b + t.duplicates)],
      ['Matched', String(t.matched)],
      ['Value mismatches', String(t.mismatches)],
      ['Missing in GSTR-2B', String(t.missingIn2b)],
      ['Missing in purchase register', String(t.missingInBooks)],
      ['Books total (INR)', (t.booksTotal / 100).toFixed(2)],
      ['GSTR-2B total (INR)', (t.gstr2bTotal / 100).toFixed(2)],
      ['Difference (INR)', ((t.booksTotal - t.gstr2bTotal) / 100).toFixed(2)],
    ];
    downloadCsv(`gst_report_${client?.name ?? 'client'}.csv`, exportRows(rows));
  };

  const downloadBackendPdf = async () => {
    if (!s.backendOnline) { printPage(); return; }
    try {
      const gen = await apiCall<{ download_url?: string }>('/api/reports/generate', {
        method: 'POST',
        body: JSON.stringify({
          client_id: s.selectedClientId,
          report_type: 'GST_RECONCILIATION',
          format: 'PDF',
          period: toBackendPeriod(s.taxMonth, s.financialYear),
        }),
      });
      if (gen?.download_url) {
        const blob = await apiDownloadBlob(gen.download_url);
        if (blob) {
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = `ca360_report_${s.selectedClientId}.pdf`;
          a.click();
          URL.revokeObjectURL(url);
          return;
        }
      }
      throw new Error('No PDF returned.');
    } catch (error) {
      window.alert('Report download failed. ' + (error as Error).message);
    }
  };

  return (
    <div className="animate-fade-in">
      <div className="no-print"><PageHeader
        title="Reports"
        subtitle={`Printable working-paper report for ${client?.name ?? 'the selected client'} — FY ${s.financialYear}.`}
        actions={
          <>
            <button className="btn-secondary" onClick={exportSummary} disabled={!recon}><FileSpreadsheet size={15} /> Export Summary (CSV)</button>
            {s.backendOnline && <button className="btn-secondary" onClick={downloadBackendPdf}><Download size={15} /> Download PDF Report</button>}
            <button className="btn-primary" onClick={printPage}><Printer size={15} /> Print / Save PDF</button>
          </>
        }
      /></div>

      <div className="card p-6 lg:p-8 print:shadow-none">
        <div className="flex items-start justify-between border-b border-ink-200 dark:border-navy-600 pb-4">
          <div>
            <h2 className="text-[18px] font-bold text-navy-900 dark:text-white">GST Reconciliation Working Paper</h2>
            <p className="text-[12.5px] text-ink-500 mt-0.5">
              {client?.name} • {recon?.period ?? `FY ${s.financialYear}`} • prepared {new Date().toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })}
            </p>
          </div>
          <Badge tone="amber">Demo — synthetic data</Badge>
        </div>

        {recon && recon.totals ? (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-5">
              {[
                ['Matched', recon.totals.matched],
                ['Value mismatches', recon.totals.mismatches],
                ['Missing in GSTR-2B', recon.totals.missingIn2b],
                ['Missing in books', recon.totals.missingInBooks],
              ].map(([label, v]) => (
                <div key={String(label)} className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
                  <div className="text-[10.5px] font-semibold uppercase text-ink-500">{label}</div>
                  <div className="text-[20px] font-bold tabular text-ink-900 dark:text-white">{v}</div>
                </div>
              ))}
            </div>

            <table className="w-full mt-5">
              <thead><tr className="border-b border-ink-200 dark:border-navy-600">
                <th className="th">Invoice</th><th className="th">Supplier</th>
                <th className="th text-right">Books</th><th className="th text-right">GSTR-2B</th>
                <th className="th text-right">Difference</th><th className="th">Status</th>
              </tr></thead>
              <tbody className="divide-y divide-ink-100 dark:divide-navy-700">
                {recon.rows.map(r => (
                  <tr key={r.id}>
                    <td className="td tabular font-medium">{r.invoiceId}</td>
                    <td className="td">{r.supplier}</td>
                    <td className="td tabular text-right">{r.booksValue !== null ? fmtRupees(r.booksValue) : '—'}</td>
                    <td className="td tabular text-right">{r.gstr2bValue !== null ? fmtRupees(r.gstr2bValue) : 'Missing'}</td>
                    <td className="td tabular text-right">{r.difference ? fmtRupees(r.difference) : 'Nil'}</td>
                    <td className="td">{r.status}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t-2 border-ink-200 dark:border-navy-600 font-semibold">
                  <td className="td" colSpan={2}>Totals</td>
                  <td className="td tabular text-right">{fmtRupeesShort(recon.totals.booksTotal)}</td>
                  <td className="td tabular text-right">{fmtRupeesShort(recon.totals.gstr2bTotal)}</td>
                  <td className="td tabular text-right">{fmtRupeesShort(recon.totals.booksTotal - recon.totals.gstr2bTotal)}</td>
                  <td className="td" />
                </tr>
              </tfoot>
            </table>

            <div className="mt-6 rounded-[10px] bg-ink-100 dark:bg-navy-700 p-4 text-[11.5px] text-ink-600 dark:text-ink-300 leading-relaxed">
              <p><strong>Reviewer declaration.</strong> The above comparison was generated from records supplied by the client and reconciled
              using deterministic rules. Exceptions listed above reflect differences between records only; they are not determinations of
              tax payment default, tax loss, or input tax credit eligibility. All findings are subject to professional review before any
              filing decision.</p>
              <p className="mt-2">Reviewed by: ______________________    Date: ____________</p>
            </div>
          </>
        ) : (
          <div className="py-10 text-center">
            <Scale size={26} className="mx-auto text-ink-300" />
            <p className="mt-2 text-[13px] text-ink-500">No reconciliation has been run for this client and period yet.</p>
          </div>
        )}

        <div className="mt-8 grid md:grid-cols-2 gap-6">
          <div>
            <h3 className="text-[13px] font-semibold text-ink-900 dark:text-white">Client documents on file (all periods)</h3>
            <ul className="mt-2 space-y-1 text-[12.5px] text-ink-600 dark:text-ink-300">
              {docs.map(d => <li key={d.id}>• {d.fileName} — {d.category} ({d.status})</li>)}
              {!docs.length && <li>• None</li>}
            </ul>
          </div>
          <div>
            <h3 className="text-[13px] font-semibold text-ink-900 dark:text-white">Open client tasks (all periods)</h3>
            <ul className="mt-2 space-y-1 text-[12.5px] text-ink-600 dark:text-ink-300">
              {tasks.filter(t => t.status !== 'Completed').map(t => <li key={t.id}>• {t.title} ({t.status}, due {t.dueDate})</li>)}
              {!tasks.filter(t => t.status !== 'Completed').length && <li>• None</li>}
            </ul>
          </div>
        </div>
      </div>

      <p className="mt-3 text-[11.5px] text-ink-400 flex items-center gap-1.5 no-print">
        <Download size={13} /> Use your browser's print dialog and choose "Save as PDF" and disable browser headers and footers.
      </p>
    </div>
  );
}
