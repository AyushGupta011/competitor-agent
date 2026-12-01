"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { NavShell } from "@/components/NavShell";
import {
  AlertBanner,
  Button,
  INPUT_CLASS,
  PageHeader,
  ScoreBar,
  SELECT_CLASS,
  StatusTag,
} from "@/components/ui";
import { AnalyzeRunResponse, api, Company, SignalItem } from "@/lib/api";

export default function IntelligenceFeedPage() {
  const params = useParams<{ id: string }>();
  const companyId = params.id;

  const [company, setCompany] = useState<Company | null>(null);
  const [signals, setSignals] = useState<SignalItem[]>([]);
  const [category, setCategory] = useState("all");
  const [impactType, setImpactType] = useState("all");
  const [verified, setVerified] = useState("all");
  const [minRelevance, setMinRelevance] = useState("");
  const [competitor, setCompetitor] = useState("");
  const [sinceDate, setSinceDate] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const [analyzing, setAnalyzing] = useState(false);
  const [analyzeResult, setAnalyzeResult] = useState<AnalyzeRunResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [profile, sigs] = await Promise.all([
        api.getProfile(companyId),
        api.listSignals(companyId, {
          category,
          impact_type: impactType,
          verified,
          min_relevance: minRelevance || undefined,
          competitor: competitor || undefined,
          since: sinceDate ? `${sinceDate}T00:00:00Z` : undefined,
        }),
      ]);
      setCompany(profile.company);
      setSignals(sigs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load intelligence feed");
    }
  }, [companyId, category, impactType, verified, minRelevance, competitor, sinceDate]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleAnalyzeSnapshots() {
    setAnalyzing(true);
    setError(null);
    setAnalyzeResult(null);
    try {
      const res = await api.analyzeSnapshots(companyId);
      setAnalyzeResult(res);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Snapshot analysis failed");
    } finally {
      setAnalyzing(false);
    }
  }

  return (
    <NavShell companyId={companyId} companyName={company?.name}>
      <div className="space-y-6">
        <PageHeader
          eyebrow="05 / Intelligence Feed"
          title="Extracted & Ranked Signals"
          description="Developments parsed from monitored snapshots and internal documents. Verbatim evidence snippets remain separated from company-specific strategic interpretation."
          actions={
            <Button type="button" disabled={analyzing} onClick={() => void handleAnalyzeSnapshots()}>
              {analyzing ? "Analyzing Snapshots..." : "Analyze New Snapshots"}
            </Button>
          }
        />

        {error && <AlertBanner tone="danger">{error}</AlertBanner>}

        {analyzeResult && (
          <AlertBanner tone="positive">
            Processed {analyzeResult.snapshots_processed} snapshot(s): created{" "}
            {analyzeResult.signals_created} signal(s), skipped {analyzeResult.duplicates_skipped}{" "}
            duplicate(s).
          </AlertBanner>
        )}

        <section className="grid gap-3 border border-[#ded9ce] bg-[#efece5] p-4 sm:grid-cols-6">
          <div>
            <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-[#57534e]">
              Category
            </label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className={`${SELECT_CLASS} w-full text-xs`}
            >
              <option value="all">All Categories</option>
              <option value="customers">customers</option>
              <option value="competitors">competitors</option>
              <option value="market">market</option>
              <option value="internal">internal</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-[#57534e]">
              Impact
            </label>
            <select
              value={impactType}
              onChange={(e) => setImpactType(e.target.value)}
              className={`${SELECT_CLASS} w-full text-xs`}
            >
              <option value="all">All Impacts</option>
              <option value="opportunity">opportunity</option>
              <option value="threat">threat</option>
              <option value="neutral">neutral</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-[#57534e]">
              Verification
            </label>
            <select
              value={verified}
              onChange={(e) => setVerified(e.target.value)}
              className={`${SELECT_CLASS} w-full text-xs`}
            >
              <option value="all">All</option>
              <option value="true">Verified only</option>
              <option value="false">Unverified only</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-[#57534e]">
              Competitor / Term
            </label>
            <input
              value={competitor}
              onChange={(e) => setCompetitor(e.target.value)}
              placeholder="Filter keyword..."
              className={`${INPUT_CLASS} text-xs`}
            />
          </div>
          <div>
            <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-[#57534e]">
              Min Relevance
            </label>
            <input
              type="number"
              min="0"
              max="1"
              step="0.1"
              value={minRelevance}
              onChange={(e) => setMinRelevance(e.target.value)}
              placeholder="0.0 - 1.0"
              className={`${INPUT_CLASS} text-xs`}
            />
          </div>
          <div>
            <label className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-[#57534e]">
              Discovered Since
            </label>
            <input
              type="date"
              value={sinceDate}
              onChange={(e) => setSinceDate(e.target.value)}
              className={`${INPUT_CLASS} text-xs`}
            />
          </div>
        </section>

        <section className="space-y-4">
          {signals.length === 0 ? (
            <div className="border border-[#ded9ce] bg-white p-8 text-sm text-[#57534e]">
              No signals match these filters yet. Crawl approved sources in Source Manager, then
              click &ldquo;Analyze New Snapshots&rdquo;.
            </div>
          ) : (
            signals.map((sig) => {
              const bd = sig.score_breakdown;
              const isExpanded = expandedId === sig.id;
              return (
                <article key={sig.id} className="border border-[#ded9ce] bg-white p-6">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <StatusTag>{sig.category}</StatusTag>
                      <StatusTag
                        tone={
                          sig.impact_type === "opportunity"
                            ? "positive"
                            : sig.impact_type === "threat"
                              ? "danger"
                              : "neutral"
                        }
                      >
                        {sig.impact_type}
                      </StatusTag>
                      <StatusTag>urgency: {sig.urgency}</StatusTag>
                      <StatusTag tone={sig.verified ? "forest" : "warning"}>
                        {sig.verified ? "verified" : "unverified"}
                      </StatusTag>
                      <span className="ml-1 font-mono text-[11px] text-[#57534e]">
                        Area: {sig.affected_business_area}
                      </span>
                    </div>

                    <div className="text-right">
                      <div className="font-mono text-[10px] uppercase tracking-wider text-[#847e74]">
                        Priority Index
                      </div>
                      <div className="font-serif text-2xl font-medium tabular-nums text-[#0f4c3a]">
                        {(sig.priority_score * 100).toFixed(1)}
                      </div>
                    </div>
                  </div>

                  <h2 className="mt-2.5 font-serif text-xl font-medium leading-snug text-[#141413]">
                    {sig.what_happened}
                  </h2>

                  <div className="mt-4 grid gap-4 border-y border-[#efece5] py-4 lg:grid-cols-2">
                    <div className="border-l-2 border-l-[#c7c0b1] pl-3.5">
                      <div className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#847e74]">
                        Evidence Snippet (Fact)
                      </div>
                      <p className="mt-1 font-serif text-sm italic leading-relaxed text-[#57534e]">
                        &ldquo;{sig.evidence_snippet}&rdquo;
                      </p>
                    </div>
                    <div className="border-l-2 border-l-[#0f4c3a] pl-3.5">
                      <div className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#0f4c3a]">
                        Why It Matters (Interpretation)
                      </div>
                      <p className="mt-1 text-sm leading-relaxed text-[#141413]">
                        {sig.interpretation}
                      </p>
                    </div>
                  </div>

                  <div className="mt-4 grid gap-4 sm:grid-cols-3">
                    <ScoreBar label="Source Reliability" value={sig.scores.source_reliability} />
                    <ScoreBar label="Evidence Strength" value={sig.scores.evidence_strength} />
                    <ScoreBar label="Strategic Relevance" value={sig.scores.strategic_relevance} />
                  </div>

                  <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#efece5] pt-3 text-xs">
                    <div className="text-[#141413]">
                      <span className="font-mono text-[11px] uppercase tracking-wider text-[#847e74]">
                        Suggested Action:{" "}
                      </span>
                      {sig.suggested_action}
                    </div>
                    <button
                      type="button"
                      onClick={() => setExpandedId(isExpanded ? null : sig.id)}
                      className="font-mono text-xs font-medium text-[#0f4c3a] hover:underline"
                    >
                      {isExpanded ? "Hide Score Breakdown" : "Why This Ranked High"}
                    </button>
                  </div>

                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[#847e74]">
                    <div>
                      Source:{" "}
                      <a
                        href={sig.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-[#1e40af] hover:underline"
                      >
                        {sig.source_name}
                      </a>{" "}
                      | pub={sig.published_at_text} | disc={sig.discovered_at.slice(0, 10)}
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="mt-3 border border-[#ded9ce] bg-[#f7f5f0] p-3.5 text-xs text-[#57534e]">
                      <p className="leading-relaxed text-[#141413]">{bd.explanation}</p>
                      <div className="mt-2.5 grid grid-cols-3 gap-2 font-mono text-[11px] tabular-nums sm:grid-cols-6">
                        <div>Relevance: {bd.relevance_component.toFixed(3)}</div>
                        <div>Impact: {bd.impact_component.toFixed(3)}</div>
                        <div>Urgency: {bd.urgency_component.toFixed(3)}</div>
                        <div>Credibility: {bd.credibility_component.toFixed(3)}</div>
                        <div>Recency: {bd.recency_component.toFixed(3)}</div>
                        <div>Novelty: {bd.novelty_component.toFixed(3)}</div>
                      </div>
                    </div>
                  )}
                </article>
              );
            })
          )}
        </section>
      </div>
    </NavShell>
  );
}
