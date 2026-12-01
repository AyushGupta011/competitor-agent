"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { NavShell } from "@/components/NavShell";
import {
  AlertBanner,
  Button,
  INPUT_CLASS,
  PageHeader,
  SELECT_CLASS,
  StatusTag,
} from "@/components/ui";
import {
  api,
  AuditReportItem,
  Company,
  CompanySettingsResponse,
  ContextChangeResponse,
  JobRunItem,
} from "@/lib/api";

export default function SettingsAndJobsPage() {
  const params = useParams<{ id: string }>();
  const companyId = params.id;

  const [company, setCompany] = useState<Company | null>(null);
  const [settingsData, setSettingsData] = useState<CompanySettingsResponse | null>(null);
  const [jobRuns, setJobRuns] = useState<JobRunItem[]>([]);
  const [audits, setAudits] = useState<AuditReportItem[]>([]);

  const [briefDay, setBriefDay] = useState("monday");
  const [briefTime, setBriefTime] = useState("08:00");
  const [timezone, setTimezone] = useState("UTC");
  const [monitoringFreq, setMonitoringFreq] = useState("daily");
  const [refreshFreq, setRefreshFreq] = useState("weekly");
  const [auditDay, setAuditDay] = useState(1);

  const [ctxIndustry, setCtxIndustry] = useState("");
  const [ctxSummary, setCtxSummary] = useState("");
  const [ctxDiff, setCtxDiff] = useState<ContextChangeResponse | null>(null);

  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [profile, sett, runs, auditList] = await Promise.all([
        api.getProfile(companyId),
        api.getSettings(companyId),
        api.listJobRuns(companyId),
        api.listAudits(companyId),
      ]);
      setCompany(profile.company);
      setCtxIndustry(profile.company.industry);
      setCtxSummary(profile.company.summary);
      setSettingsData(sett);
      setBriefDay(String(sett.settings.brief_day || "monday"));
      setBriefTime(String(sett.settings.brief_time || "08:00"));
      setTimezone(String(sett.settings.timezone || "UTC"));
      setMonitoringFreq(String(sett.settings.monitoring_frequency || "daily"));
      setRefreshFreq(String(sett.settings.source_refresh_frequency || "weekly"));
      setAuditDay(Number(sett.settings.monthly_audit_day || 1));
      setJobRuns(runs);
      setAudits(auditList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings and jobs");
    }
  }, [companyId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleSaveSettings(e: React.FormEvent) {
    e.preventDefault();
    setBusy("settings");
    setError(null);
    try {
      await api.updateSettings(companyId, {
        brief_day: briefDay,
        brief_time: briefTime,
        timezone,
        monitoring_frequency: monitoringFreq,
        source_refresh_frequency: refreshFreq,
        monthly_audit_day: auditDay,
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setBusy(null);
    }
  }

  async function handleRunJob(
    jobType: "weekly_brief" | "monthly_audit" | "monitor_sources",
    simulateFailure = false
  ) {
    setBusy(`${jobType}-${simulateFailure}`);
    setError(null);
    try {
      await api.runJobNow(companyId, jobType, simulateFailure);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Job trigger failed");
    } finally {
      setBusy(null);
    }
  }

  async function handleContextChange(e: React.FormEvent) {
    e.preventDefault();
    setBusy("context");
    setError(null);
    setCtxDiff(null);
    try {
      const diff = await api.triggerContextChange(companyId, {
        industry: ctxIndustry,
        summary: ctxSummary,
        discover_new: true,
      });
      setCtxDiff(diff);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Context-change re-score failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <NavShell companyId={companyId} companyName={company?.name}>
      <div className="space-y-8">
        <PageHeader
          eyebrow="07 / Operations & Governance"
          title="Settings, Jobs & Audits"
          description="Configure weekly brief and monthly audit schedules, trigger manual runs or test failure logging, inspect health audits, and re-score sources on strategic pivots."
        />

        {error && <AlertBanner tone="danger">{error}</AlertBanner>}

        <div className="grid gap-6 lg:grid-cols-2">
          <section className="border border-[#ded9ce] bg-white p-6">
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
              Schedule & Cadence Settings
            </h2>
            <form onSubmit={handleSaveSettings} className="mt-4 grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                  Briefing Day
                </label>
                <select
                  value={briefDay}
                  onChange={(e) => setBriefDay(e.target.value)}
                  className={`${SELECT_CLASS} w-full`}
                >
                  {["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"].map(
                    (d) => (
                      <option key={d} value={d}>
                        {d}
                      </option>
                    )
                  )}
                </select>
              </div>
              <div>
                <label className="mb-1 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                  Briefing Time (HH:MM)
                </label>
                <input
                  value={briefTime}
                  onChange={(e) => setBriefTime(e.target.value)}
                  pattern="\d{2}:\d{2}"
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label className="mb-1 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                  Timezone
                </label>
                <input
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label className="mb-1 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                  Monitoring Frequency
                </label>
                <select
                  value={monitoringFreq}
                  onChange={(e) => setMonitoringFreq(e.target.value)}
                  className={`${SELECT_CLASS} w-full`}
                >
                  <option value="hourly">hourly</option>
                  <option value="daily">daily</option>
                  <option value="weekly">weekly</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                  Source Refresh Frequency
                </label>
                <select
                  value={refreshFreq}
                  onChange={(e) => setRefreshFreq(e.target.value)}
                  className={`${SELECT_CLASS} w-full`}
                >
                  <option value="weekly">weekly</option>
                  <option value="biweekly">biweekly</option>
                  <option value="monthly">monthly</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                  Monthly Audit Day (1-28)
                </label>
                <input
                  type="number"
                  min={1}
                  max={28}
                  value={auditDay}
                  onChange={(e) => setAuditDay(Number(e.target.value))}
                  className={INPUT_CLASS}
                />
              </div>
              <div className="pt-1 sm:col-span-2">
                <Button type="submit" disabled={busy === "settings"}>
                  {busy === "settings" ? "Saving..." : "Save Schedule Settings"}
                </Button>
              </div>
            </form>

            {settingsData && (
              <div className="mt-5 space-y-1 border-t border-[#efece5] pt-4 font-mono text-[11px] text-[#57534e]">
                <div className="font-semibold uppercase tracking-wider text-[#847e74]">
                  Active DB Schedules
                </div>
                {settingsData.schedules.map((s) => (
                  <div key={s.id}>
                    {s.job_type}: cron=&quot;{s.cron_expression}&quot; ({s.timezone}) | next=
                    {s.next_run_at ? s.next_run_at.slice(0, 16) : "unset"}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="border border-[#ded9ce] bg-white p-6">
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
              Manual Job Triggers
            </h2>
            <p className="mt-1.5 text-sm leading-relaxed text-[#57534e]">
              Run the weekly brief generator or monthly source-health audit immediately, or log a
              controlled failure into <code className="font-mono text-xs">job_runs</code>.
            </p>
            <div className="mt-5 flex flex-wrap gap-2.5">
              <Button
                type="button"
                disabled={busy !== null}
                onClick={() => void handleRunJob("weekly_brief", false)}
              >
                {busy === "weekly_brief-false" ? "Running..." : "Run Weekly Brief Now"}
              </Button>
              <Button
                type="button"
                variant="secondary"
                disabled={busy !== null}
                onClick={() => void handleRunJob("monthly_audit", false)}
              >
                {busy === "monthly_audit-false" ? "Auditing..." : "Run Monthly Audit Now"}
              </Button>
              <Button
                type="button"
                variant="danger"
                disabled={busy !== null}
                onClick={() => void handleRunJob("weekly_brief", true)}
              >
                Simulate Job Failure
              </Button>
            </div>
          </section>
        </div>

        <section className="border border-[#ded9ce] bg-white">
          <div className="border-b border-[#ded9ce] bg-[#efece5] px-6 py-3 font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
            Job & Failure Log ({jobRuns.length})
          </div>
          {jobRuns.length === 0 ? (
            <p className="p-6 text-sm text-[#57534e]">No job runs recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#ded9ce] font-mono text-[11px] uppercase tracking-wider text-[#847e74]">
                  <tr>
                    <th className="px-6 py-2.5">Job</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5">Triggered By</th>
                    <th className="px-4 py-2.5">Started</th>
                    <th className="px-6 py-2.5">Error / Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#efece5]">
                  {jobRuns.map((run) => (
                    <tr key={run.id} className="align-top">
                      <td className="px-6 py-3 font-mono text-[#141413]">{run.job_type}</td>
                      <td className="px-4 py-3">
                        <StatusTag
                          tone={
                            run.status === "succeeded"
                              ? "positive"
                              : run.status === "failed"
                                ? "danger"
                                : "warning"
                          }
                        >
                          {run.status}
                        </StatusTag>
                      </td>
                      <td className="px-4 py-3 text-[#57534e]">{run.triggered_by}</td>
                      <td className="px-4 py-3 font-mono text-[#847e74]">
                        {run.started_at.slice(0, 19)}
                      </td>
                      <td className="px-6 py-3">
                        {run.error_message ? (
                          <span className="font-mono text-[#881337]">{run.error_message}</span>
                        ) : (
                          <span className="font-mono text-[#57534e]">
                            {JSON.stringify(run.details)}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="border border-[#ded9ce] bg-white p-6">
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
            Context-Change Re-Scoring & Signal Stack Diff
          </h2>
          <p className="mt-1.5 text-sm text-[#57534e]">
            Update strategic focus or ICP summary to re-score all existing sources, flag
            low-relevance URLs, search for replacements, and inspect the before/after diff.
          </p>
          <form onSubmit={handleContextChange} className="mt-4 space-y-3">
            <input
              value={ctxIndustry}
              onChange={(e) => setCtxIndustry(e.target.value)}
              placeholder="Updated industry / focus"
              className={INPUT_CLASS}
            />
            <textarea
              value={ctxSummary}
              onChange={(e) => setCtxSummary(e.target.value)}
              rows={3}
              placeholder="Updated company context / ICP / pivot..."
              className={INPUT_CLASS}
            />
            <Button type="submit" variant="secondary" disabled={busy === "context"}>
              {busy === "context"
                ? "Re-scoring Signal Stack..."
                : "Update Context & Re-score Sources"}
            </Button>
          </form>

          {ctxDiff && (
            <div className="mt-5 border border-[#edd6a4] border-l-4 border-l-[#b45309] bg-[#fef7e6]/50 p-4 text-xs">
              <div className="font-semibold text-[#7c3d0b]">
                Context v{ctxDiff.previous_context_version} -&gt; v{ctxDiff.new_context_version}:{" "}
                {ctxDiff.summary}
              </div>
              <div className="mt-1 font-mono text-[#57534e]">
                Flagged low relevance: {ctxDiff.flagged_count} | New sources recommended:{" "}
                {ctxDiff.new_sources_added}
              </div>
              <div className="mt-3 divide-y divide-[#edd6a4]/60 border-t border-[#edd6a4]/60">
                {ctxDiff.rescored_sources.map((d) => (
                  <div
                    key={d.source_id}
                    className="flex flex-wrap items-center justify-between gap-2 py-2"
                  >
                    <div>
                      <span className="font-medium text-[#141413]">{d.title}</span>{" "}
                      <span className="text-[#57534e]">({d.reason})</span>
                    </div>
                    <div className="font-mono tabular-nums">
                      {d.old_score.toFixed(2)} -&gt;{" "}
                      <span className={d.flagged ? "text-[#881337]" : "text-[#14532d]"}>
                        {d.new_score.toFixed(2)} ({d.new_status})
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        <section className="border border-[#ded9ce] bg-white">
          <div className="border-b border-[#ded9ce] bg-[#efece5] px-6 py-3 font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
            Monthly Source-Health Audit Reports ({audits.length})
          </div>
          {audits.length === 0 ? (
            <p className="p-6 text-sm text-[#57534e]">No audit reports run yet.</p>
          ) : (
            <div className="divide-y divide-[#efece5]">
              {audits.map((rep) => (
                <div key={rep.id} className="px-6 py-4 text-xs">
                  <div className="font-medium text-[#141413]">{rep.summary}</div>
                  <div className="mt-2 grid gap-2 font-mono text-[#57534e] sm:grid-cols-4">
                    <div>Dead URLs: {rep.dead_urls.length}</div>
                    <div>Duplicate Hosts: {rep.duplicate_sources.length}</div>
                    <div>Declining: {rep.declining_sources.length}</div>
                    <div>Additions: {rep.recommended_additions.length}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </NavShell>
  );
}
