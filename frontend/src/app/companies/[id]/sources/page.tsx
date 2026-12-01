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
  Company,
  DiscoveryRunResponse,
  InternalUploadResponse,
  MonitorRunResponse,
  SnapshotSummary,
  SourceCategory,
  SourceItem,
  SourceListResponse,
} from "@/lib/api";

export default function SourceManagerPage() {
  const params = useParams<{ id: string }>();
  const companyId = params.id;

  const [company, setCompany] = useState<Company | null>(null);
  const [data, setData] = useState<SourceListResponse | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  const [discovering, setDiscovering] = useState(false);
  const [discoveryResult, setDiscoveryResult] = useState<DiscoveryRunResponse | null>(null);
  const [monitoring, setMonitoring] = useState(false);
  const [monitorResult, setMonitorResult] = useState<MonitorRunResponse | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<InternalUploadResponse | null>(null);
  const [historyFor, setHistoryFor] = useState<{
    source: SourceItem;
    items: SnapshotSummary[];
  } | null>(null);

  const [manualCategory, setManualCategory] = useState<SourceCategory>("competitors");
  const [manualUrl, setManualUrl] = useState("");
  const [manualTitle, setManualTitle] = useState("");
  const [manualReason, setManualReason] = useState("");
  const [manualCompetitor, setManualCompetitor] = useState("");

  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [profile, sources] = await Promise.all([
        api.getProfile(companyId),
        api.listSources(companyId, {
          category: categoryFilter === "all" ? undefined : categoryFilter,
          status: statusFilter === "all" ? undefined : statusFilter,
        }),
      ]);
      setCompany(profile.company);
      setData(sources);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load sources");
    }
  }, [companyId, categoryFilter, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleRunDiscovery() {
    setDiscovering(true);
    setError(null);
    setDiscoveryResult(null);
    try {
      const res = await api.discoverSources(companyId);
      setDiscoveryResult(res);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Source discovery failed");
    } finally {
      setDiscovering(false);
    }
  }

  async function handleRunMonitoring() {
    setMonitoring(true);
    setError(null);
    setMonitorResult(null);
    try {
      const res = await api.runMonitoring(companyId);
      setMonitorResult(res);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Monitoring run failed");
    } finally {
      setMonitoring(false);
    }
  }

  async function handleUploadInternal(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError(null);
    setUploadResult(null);
    try {
      const res = await api.uploadInternalFile(companyId, file);
      setUploadResult(res);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  }

  async function handleToggleApprove(src: SourceItem, approved: boolean) {
    setError(null);
    try {
      await api.setSourceApproval(companyId, src.id, approved);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update source");
    }
  }

  async function handleBulkApproveCandidates() {
    if (!data) return;
    const candidateIds = data.sources.filter((s) => !s.approved).map((s) => s.id);
    if (candidateIds.length === 0) return;
    setError(null);
    try {
      await api.bulkApproveSources(companyId, candidateIds);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Bulk approve failed");
    }
  }

  async function handleDelete(sourceId: string) {
    setError(null);
    try {
      await api.deleteSource(companyId, sourceId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  }

  async function handleViewHistory(src: SourceItem) {
    setError(null);
    try {
      const items = await api.getSourceHistory(companyId, src.id);
      setHistoryFor({ source: src, items });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch history");
    }
  }

  async function handleAddManual(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.addManualSource(companyId, {
        category: manualCategory,
        url: manualUrl,
        title: manualTitle,
        reason_for_inclusion: manualReason,
        competitor_name: manualCompetitor || undefined,
        approved: true,
      });
      setManualUrl("");
      setManualTitle("");
      setManualReason("");
      setManualCompetitor("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add source");
    }
  }

  return (
    <NavShell companyId={companyId} companyName={company?.name}>
      <div className="space-y-6">
        <PageHeader
          eyebrow="04 / Source Manager"
          title="Discovery, Verification & Ingestion"
          description="Discover candidate channels via search, inspect inclusion criteria (specificity, recency, credibility), upload internal logs, and crawl approved URLs."
          actions={
            <>
              <Button type="button" disabled={discovering} onClick={() => void handleRunDiscovery()}>
                {discovering ? "Discovering..." : "Run Source Discovery"}
              </Button>
              <Button
                type="button"
                variant="secondary"
                disabled={monitoring}
                onClick={() => void handleRunMonitoring()}
              >
                {monitoring ? "Monitoring..." : "Crawl & Monitor Approved"}
              </Button>
              {data && data.sources.some((s) => !s.approved) && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => void handleBulkApproveCandidates()}
                >
                  Approve Visible Candidates
                </Button>
              )}
            </>
          }
        />

        {error && <AlertBanner tone="danger">{error}</AlertBanner>}

        {discoveryResult && (
          <AlertBanner tone="positive">
            <div>
              <strong>Discovery complete:</strong> {discoveryResult.sources_saved} justified
              sources saved ({discoveryResult.sources_created} new,{" "}
              {discoveryResult.candidates_scanned} scanned).
            </div>
            <div className="mt-1 font-mono text-xs text-[#14532d]">
              Competitors ({discoveryResult.competitors_found.length}):{" "}
              {discoveryResult.competitors_found.join(", ") || "none"} | Restricted/limited:{" "}
              {discoveryResult.restricted_count}
            </div>
          </AlertBanner>
        )}

        {monitorResult && (
          <AlertBanner tone="info">
            <strong>Monitoring complete:</strong> checked {monitorResult.sources_checked} approved
            sources, stored {monitorResult.snapshots_created} new snapshots, skipped{" "}
            {monitorResult.duplicates_skipped} duplicates ({monitorResult.blocked_or_failed}{" "}
            blocked/failed).
          </AlertBanner>
        )}

        <section className="flex flex-wrap items-center justify-between gap-4 border border-[#ded9ce] bg-white px-5 py-4">
          <div>
            <div className="text-sm font-semibold text-[#141413]">
              Upload Internal Intelligence
            </div>
            <p className="text-xs text-[#57534e]">
              Ingest CSV, Excel (.xlsx), PDF, or plain-text sales call notes, objections, and
              lost-deal logs.
            </p>
          </div>
          <label className="cursor-pointer border border-[#c7c0b1] bg-[#f7f5f0] px-3.5 py-2 font-mono text-xs font-medium text-[#141413] hover:bg-[#efece5]">
            {uploading ? "Uploading..." : "Choose File"}
            <input
              type="file"
              accept=".csv,.xlsx,.xlsm,.pdf,.txt,.md"
              onChange={(e) => void handleUploadInternal(e)}
              disabled={uploading}
              className="hidden"
            />
          </label>
          {uploadResult && (
            <div className="w-full border-t border-[#efece5] pt-2.5 font-mono text-xs text-[#0f4c3a]">
              Uploaded {uploadResult.filename} ({uploadResult.chars_extracted} chars) —{" "}
              {uploadResult.snapshot_created
                ? "stored new internal snapshot."
                : `deduplicated (${uploadResult.dedup_stage}).`}
            </div>
          )}
        </section>

        {data && (
          <section className="flex flex-wrap items-center justify-between gap-4 border border-[#ded9ce] bg-[#efece5] px-4 py-3">
            <div className="flex flex-wrap gap-1.5">
              {["all", "customers", "competitors", "market", "internal"].map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setCategoryFilter(cat)}
                  className={`px-2.5 py-1 font-mono text-[11px] capitalize transition ${
                    categoryFilter === cat
                      ? "bg-[#0f4c3a] font-medium text-white"
                      : "border border-[#ded9ce] bg-white text-[#57534e] hover:text-[#141413]"
                  }`}
                >
                  {cat}{" "}
                  {cat !== "all" ? `(${data.category_counts[cat] ?? 0})` : `(${data.total})`}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {["all", "candidate", "approved", "rejected"].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStatusFilter(st)}
                  className={`px-2.5 py-1 font-mono text-[11px] capitalize transition ${
                    statusFilter === st
                      ? "bg-[#141413] font-medium text-white"
                      : "border border-[#ded9ce] bg-[#f7f5f0] text-[#57534e] hover:text-[#141413]"
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>
          </section>
        )}

        {historyFor && (
          <section className="border border-[#c7d6f5] border-l-4 border-l-[#1e40af] bg-white p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-serif text-lg font-medium text-[#141413]">
                Snapshot History: {historyFor.source.title}
              </h2>
              <button
                type="button"
                onClick={() => setHistoryFor(null)}
                className="font-mono text-xs text-[#57534e] hover:text-[#141413]"
              >
                Close
              </button>
            </div>
            {historyFor.items.length === 0 ? (
              <p className="mt-2 text-xs text-[#57534e]">
                No snapshots collected yet. Run &ldquo;Crawl & Monitor Approved&rdquo; above.
              </p>
            ) : (
              <div className="mt-3 divide-y divide-[#efece5] border-t border-[#efece5]">
                {historyFor.items.map((sn) => (
                  <div
                    key={sn.id}
                    className="flex flex-wrap gap-4 py-2 font-mono text-xs text-[#57534e]"
                  >
                    <span className="text-[#141413]">{sn.fetched_at}</span>
                    <span>hash={sn.content_hash.slice(0, 12)}</span>
                    <span>{sn.chars} chars</span>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        <section className="border border-[#ded9ce] bg-white">
          <div className="border-b border-[#ded9ce] bg-[#efece5] px-5 py-2.5 font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
            Source Registry ({data?.sources.length ?? 0})
          </div>

          {data?.sources.length === 0 ? (
            <div className="p-8 text-sm text-[#57534e]">
              No sources match this filter yet. Click &ldquo;Run Source Discovery&rdquo; or add a
              source manually below.
            </div>
          ) : (
            <div className="divide-y divide-[#ded9ce]">
              {data?.sources.map((s) => {
                const compName =
                  typeof s.metadata_json.competitor_name === "string"
                    ? s.metadata_json.competitor_name
                    : null;
                return (
                  <div key={s.id} className="p-5">
                    <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-start">
                      <div className="min-w-0 flex-1 space-y-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <StatusTag>{s.category}</StatusTag>
                          {compName && <StatusTag tone="link">Competitor: {compName}</StatusTag>}
                          <StatusTag
                            tone={
                              s.approved
                                ? "positive"
                                : s.status === "rejected"
                                  ? "danger"
                                  : "warning"
                            }
                          >
                            {s.status}
                          </StatusTag>
                          <span className="font-mono text-[11px] tabular-nums text-[#57534e]">
                            rel={(s.relevance_score * 100).toFixed(0)}% | health={s.health_status}
                          </span>
                          {s.duplicate_host_warning && (
                            <StatusTag tone="warning">Multiple URLs on host</StatusTag>
                          )}
                        </div>

                        <div>
                          <div className="text-sm font-semibold text-[#141413]">{s.title}</div>
                          <a
                            href={s.url}
                            target="_blank"
                            rel="noreferrer"
                            className="mt-0.5 block break-all font-mono text-xs text-[#1e40af] hover:underline"
                          >
                            {s.url}
                          </a>
                        </div>

                        <p className="text-sm leading-relaxed text-[#57534e]">
                          {s.reason_for_inclusion}
                        </p>

                        <div className="grid gap-3 border-t border-[#efece5] pt-2.5 text-xs text-[#57534e] sm:grid-cols-3">
                          <div>
                            <span className="font-mono text-[10px] uppercase tracking-wider text-[#847e74]">
                              Specific:{" "}
                            </span>
                            {s.specificity_note}
                          </div>
                          <div>
                            <span className="font-mono text-[10px] uppercase tracking-wider text-[#847e74]">
                              Recent:{" "}
                            </span>
                            {s.recency_note}
                          </div>
                          <div>
                            <span className="font-mono text-[10px] uppercase tracking-wider text-[#847e74]">
                              Credible:{" "}
                            </span>
                            {s.credibility_note}
                          </div>
                        </div>

                        {s.limitation_note && (
                          <div className="border border-[#edd6a4] bg-[#fef7e6] px-3 py-1.5 font-mono text-xs text-[#7c3d0b]">
                            Collection limitation: {s.limitation_note}
                          </div>
                        )}
                      </div>

                      <div className="flex shrink-0 flex-wrap gap-1.5 font-mono text-xs">
                        {!s.approved && (
                          <Button
                            type="button"
                            onClick={() => void handleToggleApprove(s, true)}
                          >
                            Approve
                          </Button>
                        )}
                        {s.approved && (
                          <Button
                            type="button"
                            variant="outline"
                            onClick={() => void handleToggleApprove(s, false)}
                          >
                            Reject
                          </Button>
                        )}
                        <Button
                          type="button"
                          variant="outline"
                          onClick={() => void handleViewHistory(s)}
                        >
                          History
                        </Button>
                        <Button
                          type="button"
                          variant="danger"
                          onClick={() => void handleDelete(s.id)}
                        >
                          Remove
                        </Button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section className="border border-[#ded9ce] bg-white p-6">
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
            Add Source Manually
          </h2>
          <form onSubmit={handleAddManual} className="mt-4 grid gap-3 sm:grid-cols-2">
            <select
              value={manualCategory}
              onChange={(e) => setManualCategory(e.target.value as SourceCategory)}
              className={SELECT_CLASS}
            >
              <option value="customers">customers</option>
              <option value="competitors">competitors</option>
              <option value="market">market</option>
              <option value="internal">internal</option>
            </select>
            <input
              value={manualUrl}
              onChange={(e) => setManualUrl(e.target.value)}
              placeholder="https://..."
              required
              className={INPUT_CLASS}
            />
            <input
              value={manualTitle}
              onChange={(e) => setManualTitle(e.target.value)}
              placeholder="Source title"
              required
              className={INPUT_CLASS}
            />
            <input
              value={manualCompetitor}
              onChange={(e) => setManualCompetitor(e.target.value)}
              placeholder="Competitor name (optional)"
              className={INPUT_CLASS}
            />
            <input
              value={manualReason}
              onChange={(e) => setManualReason(e.target.value)}
              placeholder="Reason for inclusion..."
              required
              className={`${INPUT_CLASS} sm:col-span-2`}
            />
            <div>
              <Button type="submit" variant="secondary">
                Add & Approve Source
              </Button>
            </div>
          </form>
        </section>
      </div>
    </NavShell>
  );
}
