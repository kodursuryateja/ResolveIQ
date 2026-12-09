import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  CreditCard,
  FileText,
  Info,
  ShieldCheck,
  Users,
} from "lucide-react";
import { PageHeader } from "../components/layout/AppShell";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  ErrorNotice,
  ProgressBar,
  Skeleton,
} from "../components/ui/primitives";
import { MetricCard } from "../components/domain";
import { api, ApiError } from "../lib/api";
import { formatDate } from "../lib/format";
import type { BillingSummary } from "../lib/types";

export function BillingPage() {
  const [summary, setSummary] = useState<BillingSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setSummary(await api<BillingSummary>("/billing/summary"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load billing information");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <div className="mx-auto max-w-5xl space-y-4">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        eyebrow="Plan & usage"
        title="Billing (demonstration)"
        description="Read-only plan information. This phase deliberately implements no payment gateway, checkout or live charge."
        actions={<Badge tone="warning">no live payments</Badge>}
      />
      {error ? <ErrorNotice message={error} onRetry={load} className="mb-4" /> : null}

      <div className="mb-4 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-[12px] leading-relaxed text-amber-900">
        <Info className="mt-0.5 h-4 w-4 shrink-0" />
        <p>{summary?.notice ?? "Billing is a read-only demonstration in this phase."}</p>
      </div>

      {summary ? (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="Plan" value={summary.plan_name} hint={summary.plan_code} icon={<CreditCard className="h-4 w-4" />} />
            <MetricCard label="Seats used" value={`${summary.seats_used}/${summary.included_seats}`} hint="Active members in this tenant" icon={<Users className="h-4 w-4" />} />
            <MetricCard label="Requests used" value={`${summary.requests_used}/${summary.included_requests}`} hint="All requests raised in this tenant" icon={<FileText className="h-4 w-4" />} />
            <MetricCard label="Billing status" value={summary.status} hint="Demonstration account" icon={<ShieldCheck className="h-4 w-4" />} tone="success" />
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader title="Organisation" subtitle="Tenant boundary" icon={<CheckCircle2 className="h-4 w-4" />} />
              <CardBody className="space-y-2 pt-4">
                <Row label="Name" value={summary.organization.name} />
                <Row label="Slug" value={summary.organization.slug} />
                <Row label="Plan" value={summary.plan_name} />
                <Row label="Payment processing" value={summary.payment_processing ? "enabled" : "disabled"} />
                <Row label="Organisation type" value={summary.organization.is_demo ? "demonstration tenant" : "live tenant"} />
              </CardBody>
            </Card>

            <Card>
              <CardHeader title="Included usage" subtitle="No overage is charged" icon={<CreditCard className="h-4 w-4" />} />
              <CardBody className="space-y-3 pt-4">
                <div>
                  <div className="mb-1 flex items-center justify-between text-[11.5px]">
                    <span className="text-slate-600">Seats</span>
                    <span className="mono text-storm">{summary.seats_used} / {summary.included_seats}</span>
                  </div>
                  <ProgressBar value={summary.included_seats ? Math.min(1, summary.seats_used / summary.included_seats) : 0} />
                </div>
                <div>
                  <div className="mb-1 flex items-center justify-between text-[11.5px]">
                    <span className="text-slate-600">Requests</span>
                    <span className="mono text-storm">{summary.requests_used} / {summary.included_requests}</span>
                  </div>
                  <ProgressBar value={summary.included_requests ? Math.min(1, summary.requests_used / summary.included_requests) : 0} />
                </div>
                <p className="text-[10.5px] leading-relaxed text-slate-400">
                  Usage is computed from persisted organisation records. No card is stored, no invoice carries a real
                  charge, and no paid notification service is enabled.
                </p>
              </CardBody>
            </Card>
          </div>

          <Card className="mt-4">
            <CardHeader title="Invoices" subtitle="Void demonstration records" icon={<FileText className="h-4 w-4" />} />
            {summary.invoices.length === 0 ? (
              <p className="px-5 py-6 text-center text-[12px] text-slate-500">No invoices recorded.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-left">
                  <thead>
                    <tr className="border-b border-border bg-ice/60 text-[10.5px] uppercase tracking-wide text-slate-500">
                      <th className="px-4 py-2.5 font-semibold">Number</th>
                      <th className="px-4 py-2.5 font-semibold">Period</th>
                      <th className="px-4 py-2.5 font-semibold">Amount</th>
                      <th className="px-4 py-2.5 font-semibold">Status</th>
                      <th className="px-4 py-2.5 font-semibold">Demo</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {summary.invoices.map((invoice) => (
                      <tr key={invoice.id}>
                        <td className="mono px-4 py-3 text-[11.5px] text-storm">{invoice.number}</td>
                        <td className="px-4 py-3 text-[11.5px] text-slate-600">
                          {formatDate(invoice.period_start)} → {formatDate(invoice.period_end)}
                        </td>
                        <td className="px-4 py-3 text-[11.5px] text-slate-600">
                          {(invoice.amount_cents / 100).toFixed(2)} {invoice.currency}
                        </td>
                        <td className="px-4 py-3"><Badge tone="neutral">{invoice.status.replace(/_/g, " ")}</Badge></td>
                        <td className="px-4 py-3">{invoice.is_demo ? <Badge tone="warning">demo</Badge> : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      ) : null}
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-2 border-b border-border py-1.5 last:border-0">
      <span className="text-[11.5px] text-slate-500">{label}</span>
      <span className="text-right text-[12px] text-storm">{value}</span>
    </div>
  );
}
