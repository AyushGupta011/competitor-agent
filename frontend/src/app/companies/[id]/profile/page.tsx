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
import { api, CompanyProfileResponse, ProfileFact } from "@/lib/api";

export default function IntelligenceProfilePage() {
  const params = useParams<{ id: string }>();
  const companyId = params.id;

  const [profile, setProfile] = useState<CompanyProfileResponse | null>(null);
  const [summary, setSummary] = useState("");
  const [industry, setIndustry] = useState("");
  const [savingMeta, setSavingMeta] = useState(false);

  const [newKey, setNewKey] = useState("");
  const [newText, setNewText] = useState("");
  const [newType, setNewType] = useState<"verified" | "assumption">("assumption");
  const [newSourceUrl, setNewSourceUrl] = useState("");
  const [newSnippet, setNewSnippet] = useState("");

  const [editingFact, setEditingFact] = useState<ProfileFact | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api.getProfile(companyId);
      setProfile(data);
      setSummary(data.company.summary);
      setIndustry(data.company.industry);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load profile");
    }
  }, [companyId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleSaveMeta(e: React.FormEvent) {
    e.preventDefault();
    setSavingMeta(true);
    setError(null);
    try {
      await api.updateProfileMeta(companyId, { summary, industry });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update profile");
    } finally {
      setSavingMeta(false);
    }
  }

  async function handleAddFact(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.addFact(companyId, {
        key: newKey,
        fact_text: newText,
        fact_type: newType,
        source_url: newType === "verified" ? newSourceUrl : null,
        evidence_snippet: newType === "verified" ? newSnippet : null,
      });
      setNewKey("");
      setNewText("");
      setNewSourceUrl("");
      setNewSnippet("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add fact");
    }
  }

  async function handleSaveFactEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!editingFact) return;
    setError(null);
    try {
      await api.updateFact(companyId, editingFact.id, {
        key: editingFact.key,
        fact_text: editingFact.fact_text,
        fact_type: editingFact.fact_type,
        source_url: editingFact.source_url,
        evidence_snippet: editingFact.evidence_snippet,
      });
      setEditingFact(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update fact");
    }
  }

  async function handleDeleteFact(factId: string) {
    setError(null);
    try {
      await api.deleteFact(companyId, factId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete fact");
    }
  }

  function renderFactCard(f: ProfileFact) {
    const isEditing = editingFact?.id === f.id;
    if (isEditing && editingFact) {
      return (
        <form
          key={f.id}
          onSubmit={handleSaveFactEdit}
          className="space-y-3 border border-[#0f4c3a] bg-[#f7f5f0] p-4"
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              value={editingFact.key}
              onChange={(e) => setEditingFact({ ...editingFact, key: e.target.value })}
              className={INPUT_CLASS}
              placeholder="Key"
              required
            />
            <select
              value={editingFact.fact_type}
              onChange={(e) =>
                setEditingFact({
                  ...editingFact,
                  fact_type: e.target.value as "verified" | "assumption",
                })
              }
              className={SELECT_CLASS}
            >
              <option value="verified">verified</option>
              <option value="assumption">assumption</option>
            </select>
          </div>
          <textarea
            value={editingFact.fact_text}
            onChange={(e) => setEditingFact({ ...editingFact, fact_text: e.target.value })}
            className={INPUT_CLASS}
            rows={2}
            required
          />
          {editingFact.fact_type === "verified" && (
            <div className="grid gap-2 sm:grid-cols-2">
              <input
                value={editingFact.source_url || ""}
                onChange={(e) => setEditingFact({ ...editingFact, source_url: e.target.value })}
                placeholder="Source URL (required for verified)"
                className={INPUT_CLASS}
                required
              />
              <input
                value={editingFact.evidence_snippet || ""}
                onChange={(e) =>
                  setEditingFact({ ...editingFact, evidence_snippet: e.target.value })
                }
                placeholder="Evidence snippet"
                className={INPUT_CLASS}
              />
            </div>
          )}
          <div className="flex gap-2">
            <Button type="submit">Save</Button>
            <Button type="button" variant="outline" onClick={() => setEditingFact(null)}>
              Cancel
            </Button>
          </div>
        </form>
      );
    }

    return (
      <div
        key={f.id}
        className={`border border-[#ded9ce] border-l-2 bg-white p-4 ${
          f.fact_type === "verified" ? "border-l-[#0f4c3a]" : "border-l-[#b45309]"
        }`}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <span className="font-mono text-[11px] uppercase tracking-wider text-[#847e74]">
              {f.key}
            </span>
            <p className="mt-1 text-sm leading-relaxed text-[#141413]">{f.fact_text}</p>
          </div>
          <div className="flex shrink-0 gap-2.5 font-mono text-[11px]">
            <button
              type="button"
              onClick={() => setEditingFact(f)}
              className="text-[#0f4c3a] hover:underline"
            >
              Edit
            </button>
            <button
              type="button"
              onClick={() => void handleDeleteFact(f.id)}
              className="text-[#881337] hover:underline"
            >
              Delete
            </button>
          </div>
        </div>
        {f.source_url && (
          <div className="mt-2 font-mono text-[11px] text-[#57534e]">
            Source:{" "}
            <a
              href={f.source_url}
              target="_blank"
              rel="noreferrer"
              className="break-all text-[#1e40af] hover:underline"
            >
              {f.source_url}
            </a>
          </div>
        )}
        {f.evidence_snippet && (
          <blockquote className="mt-2 border-l border-[#c7c0b1] pl-3 font-serif text-xs italic text-[#57534e]">
            &ldquo;{f.evidence_snippet}&rdquo;
          </blockquote>
        )}
      </div>
    );
  }

  return (
    <NavShell companyId={companyId} companyName={profile?.company.name}>
      <div className="space-y-8">
        <PageHeader
          eyebrow="01 / Intelligence Profile"
          title="Verified Profile & Assumptions"
          description="Source-backed observations stay isolated from unverified hypotheses. Edits increment context version and keep auditability intact."
          actions={
            profile && (
              <StatusTag tone="forest">Context v{profile.company.context_version}</StatusTag>
            )
          }
        />

        {error && <AlertBanner tone="danger">{error}</AlertBanner>}

        {profile && (
          <>
            <section className="border border-[#ded9ce] bg-white p-6">
              <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
                Company Overview
              </h2>
              <form onSubmit={handleSaveMeta} className="mt-4 space-y-4">
                <div>
                  <label className="mb-1 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                    Industry
                  </label>
                  <input
                    value={industry}
                    onChange={(e) => setIndustry(e.target.value)}
                    className={INPUT_CLASS}
                  />
                </div>
                <div>
                  <label className="mb-1 block font-mono text-[11px] uppercase tracking-wider text-[#57534e]">
                    Strategic Summary
                  </label>
                  <textarea
                    value={summary}
                    onChange={(e) => setSummary(e.target.value)}
                    rows={3}
                    className={INPUT_CLASS}
                  />
                </div>
                <Button type="submit" disabled={savingMeta}>
                  {savingMeta ? "Saving..." : "Save Profile Overview"}
                </Button>
              </form>
            </section>

            <div className="grid gap-6 lg:grid-cols-2">
              <section className="space-y-3">
                <div className="flex items-center justify-between border-b border-[#ded9ce] pb-2">
                  <div>
                    <h2 className="font-serif text-lg font-medium text-[#141413]">
                      Verified Facts ({profile.verified_facts.length})
                    </h2>
                    <p className="text-xs text-[#57534e]">
                      Directly observed on crawled pages or cited search results.
                    </p>
                  </div>
                  <StatusTag tone="positive">Cited</StatusTag>
                </div>
                <div className="space-y-3">
                  {profile.verified_facts.length === 0 ? (
                    <div className="border border-[#ded9ce] bg-white p-5 text-sm text-[#57534e]">
                      No verified facts recorded yet.
                    </div>
                  ) : (
                    profile.verified_facts.map(renderFactCard)
                  )}
                </div>
              </section>

              <section className="space-y-3">
                <div className="flex items-center justify-between border-b border-[#ded9ce] pb-2">
                  <div>
                    <h2 className="font-serif text-lg font-medium text-[#141413]">
                      Assumptions & Hypotheses ({profile.assumptions.length})
                    </h2>
                    <p className="text-xs text-[#57534e]">
                      Inferred statements without direct cited evidence.
                    </p>
                  </div>
                  <StatusTag tone="warning">Unverified</StatusTag>
                </div>
                <div className="space-y-3">
                  {profile.assumptions.length === 0 ? (
                    <div className="border border-[#ded9ce] bg-white p-5 text-sm text-[#57534e]">
                      No unverified assumptions recorded.
                    </div>
                  ) : (
                    profile.assumptions.map(renderFactCard)
                  )}
                </div>
              </section>
            </div>

            <section className="border border-[#ded9ce] bg-white p-6">
              <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
                Add Fact or Assumption
              </h2>
              <form onSubmit={handleAddFact} className="mt-4 space-y-3">
                <div className="grid gap-3 sm:grid-cols-3">
                  <input
                    value={newKey}
                    onChange={(e) => setNewKey(e.target.value)}
                    placeholder="Key (e.g. target_icp)"
                    required
                    className={INPUT_CLASS}
                  />
                  <select
                    value={newType}
                    onChange={(e) => setNewType(e.target.value as "verified" | "assumption")}
                    className={SELECT_CLASS}
                  >
                    <option value="assumption">assumption</option>
                    <option value="verified">verified (requires source URL)</option>
                  </select>
                  <input
                    value={newSourceUrl}
                    onChange={(e) => setNewSourceUrl(e.target.value)}
                    placeholder="Source URL (if verified)"
                    required={newType === "verified"}
                    className={INPUT_CLASS}
                  />
                </div>
                <textarea
                  value={newText}
                  onChange={(e) => setNewText(e.target.value)}
                  placeholder="Fact statement..."
                  rows={2}
                  required
                  className={INPUT_CLASS}
                />
                {newType === "verified" && (
                  <input
                    value={newSnippet}
                    onChange={(e) => setNewSnippet(e.target.value)}
                    placeholder="Supporting evidence snippet..."
                    className={INPUT_CLASS}
                  />
                )}
                <Button type="submit" variant="secondary">
                  Add Entry
                </Button>
              </form>
            </section>
          </>
        )}
      </div>
    </NavShell>
  );
}
