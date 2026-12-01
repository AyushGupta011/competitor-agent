"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { NavShell } from "@/components/NavShell";
import {
  AlertBanner,
  Button,
  PageHeader,
  SELECT_CLASS,
  StatusTag,
} from "@/components/ui";
import { ActionItem, api, BriefResponse, Company } from "@/lib/api";

const SECTION_ORDER = [
  { key: "customer_signals", title: "Customer Signals" },
  { key: "competitor_intelligence", title: "Competitor Intelligence" },
  { key: "market_intelligence", title: "Market Intelligence" },
  { key: "internal_intelligence", title: "Internal Intelligence" },
  { key: "opportunities", title: "Opportunities" },
  { key: "risks_and_threats", title: "Risks & Threats" },
  { key: "recommended_actions", title: "Recommended Actions This Week" },
  { key: "what_to_watch", title: "What To Watch" },
];

export default function MondayBriefPage() {
  const params = useParams<{ id: string }>();
  const companyId = params.id;

  const [company, setCompany] = useState<Company | null>(null);
  const [briefs, setBriefs] = useState<BriefResponse[]>([]);
  const [selectedBrief, setSelectedBrief] = useState<BriefResponse | null>(null);
  const [actions, setActions] = useState<ActionItem[]>([]);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [profile, briefList, actionList] = await Promise.all([
        api.getProfile(companyId),
        api.listBriefs(companyId),
        api.listActions(companyId),
      ]);
      setCompany(profile.company);
      setBriefs(briefList);
      setSelectedBrief((prev) =>
        prev ? briefList.find((b) => b.id === prev.id) ?? briefList[0] ?? null : briefList[0] ?? null
      );
      setActions(actionList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load briefs");
    }
  }, [companyId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleGenerateBrief() {
    setGenerating(true);
    setError(null);
    try {
      const created = await api.generateBrief(companyId);
      setSelectedBrief(created);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Brief generation failed");
    } finally {
      setGenerating(false);
    }
  }

  async function handleUpdateActionStatus(actionId: string, status: ActionItem["status"]) {
    setError(null);
    try {
      await api.updateAction(companyId, actionId, { status });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update action");
    }
  }

  return (
    <NavShell companyId={companyId} companyName={company?.name}>
      <div className="space-y-8">
        <PageHeader
          eyebrow="06 / Executive Briefing"
          title="Monday Morning Brief"
          description="Grounded executive memo synthesized strictly from database signals. Every claim cites a stored signal ID listed in the Source Appendix."
          actions={
            <Button type="button" disabled={generating} onClick={() => void handleGenerateBrief()}>
              {generating ? "Generating Brief..." : "Generate Monday Brief"}
            </Button>
          }
        />

        {error && <AlertBanner tone="danger">{error}</AlertBanner>}

        {briefs.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border border-[#ded9ce] bg-[#efece5] px-4 py-3 text-xs">
            <div className="flex items-center gap-2.5">
              <span className="font-mono uppercase tracking-wider text-[#57534e]">
                Brief Edition:
              </span>
              <select
                value={selectedBrief?.id || ""}
                onChange={(e) => {
                  const found = briefs.find((b) => b.id === e.target.value) || null;
                  setSelectedBrief(found);
                }}
                className={`${SELECT_CLASS} py-1.5 text-xs`}
              >
                {briefs.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.title} ({b.period_end.slice(0, 10)})
                  </option>
                ))}
              </select>
            </div>
            {selectedBrief && (
              <div className="flex flex-wrap gap-2 font-mono text-[11px]">
                <a
                  href={api.getBriefExportUrl(companyId, selectedBrief.id, "html")}
                  target="_blank"
                  rel="noreferrer"
                  className="border border-[#c7c0b1] bg-white px-3 py-1.5 text-[#141413] hover:bg-[#f7f5f0]"
                >
                  Export HTML
                </a>
                <a
                  href={api.getBriefExportUrl(companyId, selectedBrief.id, "email")}
                  target="_blank"
                  rel="noreferrer"
                  className="border border-[#c7c0b1] bg-white px-3 py-1.5 text-[#141413] hover:bg-[#f7f5f0]"
                >
                  Email Text
                </a>
                <a
                  href={api.getBriefExportUrl(companyId, selectedBrief.id, "pdf")}
                  className="bg-[#141413] px-3 py-1.5 text-white hover:bg-[#2a2926]"
                >
                  Download PDF
                </a>
              </div>
            )}
          </div>
        )}

        {!selectedBrief ? (
          <section className="border border-[#ded9ce] bg-white p-8 text-sm text-[#57534e]">
            No briefs generated yet. Analyze snapshots in the Intelligence Feed first, then click
            &ldquo;Generate Monday Brief&rdquo;.
          </section>
        ) : (
          <article className="border border-[#ded9ce] bg-white">
            <div className="border-b-2 border-[#141413] px-6 py-7 sm:px-10">
              <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] uppercase tracking-[0.14em] text-[#847e74]">
                <span>
                  Reporting Period: {selectedBrief.period_start.slice(0, 10)} —{" "}
                  {selectedBrief.period_end.slice(0, 10)}
                </span>
              </div>
              <h2 className="mt-2 font-serif text-3xl font-medium tracking-[-0.02em] text-[#141413]">
                {selectedBrief.title}
              </h2>

              <div className="mt-6 border-t border-[#ded9ce] pt-5">
                <h3 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#0f4c3a]">
                  Executive Summary (Top 5)
                </h3>
                <ol className="mt-3 divide-y divide-[#efece5]">
                  {selectedBrief.executive_summary.length === 0 ? (
                    <li className="py-2 text-sm text-[#57534e]">
                      No executive summary items available.
                    </li>
                  ) : (
                    selectedBrief.executive_summary.map((it, idx) => (
                      <li key={idx} className="flex items-baseline gap-3 py-2.5 text-sm leading-relaxed">
                        <span className="shrink-0 font-mono text-xs text-[#847e74]">
                          0{idx + 1}
                        </span>
                        <div className="text-[#141413]">
                          {it.claim}{" "}
                          <span className="ml-1 inline-block font-mono text-[11px] text-[#1e40af]">
                            [{it.signal_id.slice(0, 8)}]
                          </span>
                        </div>
                      </li>
                    ))
                  )}
                </ol>
              </div>
            </div>

            <div className="grid divide-y divide-[#ded9ce] lg:grid-cols-2 lg:divide-x lg:divide-y-0">
              {SECTION_ORDER.map(({ key, title }, sIdx) => {
                const sec = selectedBrief.sections[key] || { items: [] };
                const items = sec.items || [];
                return (
                  <section
                    key={key}
                    className={`p-6 sm:p-8 ${sIdx >= 2 ? "border-t border-[#ded9ce]" : ""}`}
                  >
                    <h3 className="font-serif text-xl font-medium text-[#141413]">{title}</h3>
                    {sec.empty_notice && (
                      <p className="mt-2 border-l-2 border-[#d97706] pl-3 font-mono text-xs italic text-[#7c3d0b]">
                        {sec.empty_notice}
                      </p>
                    )}
                    <div className="mt-4 divide-y divide-[#efece5]">
                      {items.map((it, idx) => {
                        const sid = String(it.signal_id || "");
                        if (key === "opportunities") {
                          return (
                            <div key={idx} className="py-3 first:pt-0 last:pb-0">
                              <div className="flex flex-wrap items-baseline justify-between gap-2">
                                <span className="font-semibold text-[#0f4c3a]">
                                  {String(it.title || "")}
                                </span>
                                <StatusTag tone="forest">
                                  [{sid.slice(0, 8)}] {String(it.priority || "")}
                                </StatusTag>
                              </div>
                              <p className="mt-1.5 text-xs leading-relaxed text-[#57534e]">
                                <strong className="font-mono text-[10px] uppercase text-[#847e74]">
                                  Evidence:{" "}
                                </strong>
                                {String(it.evidence || "")}
                              </p>
                              <p className="mt-1 text-xs leading-relaxed text-[#141413]">
                                <strong className="font-mono text-[10px] uppercase text-[#847e74]">
                                  Impact:{" "}
                                </strong>
                                {String(it.impact || "")}
                              </p>
                              <p className="mt-1 text-xs text-[#0f4c3a]">
                                <strong className="font-mono text-[10px] uppercase">
                                  Next step:{" "}
                                </strong>
                                {String(it.next_step || "")}
                              </p>
                            </div>
                          );
                        }
                        if (key === "recommended_actions") {
                          return (
                            <div key={idx} className="py-3 first:pt-0 last:pb-0">
                              <div className="flex items-baseline justify-between gap-2">
                                <span className="font-semibold text-[#141413]">
                                  {String(it.title || "")}
                                </span>
                                <span className="font-mono text-[11px] text-[#1e40af]">
                                  [{sid.slice(0, 8)}]
                                </span>
                              </div>
                              <p className="mt-1 text-xs leading-relaxed text-[#57534e]">
                                <strong className="font-mono text-[#141413]">
                                  {String(it.owner || "")}
                                </strong>{" "}
                                — {String(it.reason || "")}
                              </p>
                            </div>
                          );
                        }
                        return (
                          <div
                            key={idx}
                            className="py-2.5 text-sm leading-relaxed text-[#141413] first:pt-0 last:pb-0"
                          >
                            {String(it.claim || "")}{" "}
                            <span className="font-mono text-[11px] text-[#1e40af]">
                              [{sid.slice(0, 8)}]
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </section>
                );
              })}
            </div>

            <section className="border-t border-[#ded9ce] bg-[#f7f5f0] p-6 sm:p-8">
              <div className="flex items-baseline justify-between gap-3">
                <h3 className="font-serif text-xl font-medium text-[#141413]">Source Appendix</h3>
                <span className="font-mono text-xs text-[#57534e]">
                  {selectedBrief.source_appendix.length} referenced signals
                </span>
              </div>
              <div className="mt-4 overflow-x-auto border border-[#ded9ce] bg-white">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[#ded9ce] bg-[#efece5] font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                    <tr>
                      <th className="px-3 py-2.5">Signal ID</th>
                      <th className="px-3 py-2.5">Source</th>
                      <th className="px-3 py-2.5">Published</th>
                      <th className="px-3 py-2.5">Discovered</th>
                      <th className="px-3 py-2.5">Evidence Snippet</th>
                      <th className="px-3 py-2.5">Verification / Scores</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#efece5] text-[#57534e]">
                    {selectedBrief.source_appendix.map((row) => (
                      <tr key={row.signal_id} className="align-top">
                        <td className="px-3 py-2.5 font-mono text-[#1e40af]">
                          {row.signal_id.slice(0, 8)}
                        </td>
                        <td className="px-3 py-2.5">
                          <a
                            href={row.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="font-medium text-[#1e40af] hover:underline"
                          >
                            {row.source_name}
                          </a>
                        </td>
                        <td className="px-3 py-2.5 font-mono">{row.published_date}</td>
                        <td className="px-3 py-2.5 font-mono">{row.discovery_date.slice(0, 10)}</td>
                        <td className="max-w-md px-3 py-2.5 font-serif italic text-[#141413]">
                          &ldquo;{row.evidence_snippet}&rdquo;
                        </td>
                        <td className="px-3 py-2.5 font-mono text-[11px] tabular-nums">
                          {row.verified ? "verified" : "unverified"} | rel=
                          {row.source_reliability.toFixed(2)} ev={row.evidence_strength.toFixed(2)}{" "}
                          strat={row.strategic_relevance.toFixed(2)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </article>
        )}

        <section className="border border-[#ded9ce] bg-white">
          <div className="border-b border-[#ded9ce] bg-[#efece5] px-6 py-3 font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
            Action Tracking ({actions.length})
          </div>
          {actions.length === 0 ? (
            <p className="p-6 text-sm text-[#57534e]">
              Actions generated by briefs will appear here for status tracking.
            </p>
          ) : (
            <div className="divide-y divide-[#efece5]">
              {actions.map((act) => (
                <div
                  key={act.id}
                  className="flex flex-wrap items-center justify-between gap-4 px-6 py-4"
                >
                  <div>
                    <div className="text-sm font-semibold text-[#141413]">{act.title}</div>
                    <div className="mt-0.5 text-xs text-[#57534e]">
                      <span className="font-mono text-[#141413]">{act.owner}</span> — {act.reason}
                    </div>
                  </div>
                  <select
                    value={act.status}
                    onChange={(e) =>
                      void handleUpdateActionStatus(
                        act.id,
                        e.target.value as ActionItem["status"]
                      )
                    }
                    className={`${SELECT_CLASS} py-1.5 font-mono text-xs`}
                  >
                    <option value="open">open</option>
                    <option value="in_progress">in_progress</option>
                    <option value="done">done</option>
                    <option value="dismissed">dismissed</option>
                  </select>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </NavShell>
  );
}
