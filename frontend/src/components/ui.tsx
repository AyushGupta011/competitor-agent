import React from "react";

export type TagTone = "neutral" | "positive" | "warning" | "danger" | "forest" | "link";

const TONE_CLASSES: Record<TagTone, string> = {
  neutral: "border-[#ded9ce] bg-[#efece5] text-[#57534e]",
  positive: "border-[#b7dec7] bg-[#ecf8f1] text-[#14532d]",
  warning: "border-[#edd6a4] bg-[#fef7e6] text-[#7c3d0b]",
  danger: "border-[#efc3cb] bg-[#fdf1f3] text-[#881337]",
  forest: "border-[#b9d6cc] bg-[#e7f1ed] text-[#0f4c3a]",
  link: "border-[#c7d6f5] bg-[#eef3fc] text-[#1e40af]",
};

export function StatusTag({
  children,
  tone = "neutral",
}: {
  children: React.ReactNode;
  tone?: TagTone;
}) {
  return (
    <span
      className={`inline-flex items-center border px-2 py-0.5 font-mono text-[11px] font-medium tracking-tight ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4 border-b border-[#ded9ce] pb-5">
      <div className="max-w-2xl">
        {eyebrow && (
          <div className="font-mono text-[11px] font-medium uppercase tracking-[0.14em] text-[#847e74]">
            {eyebrow}
          </div>
        )}
        <h1 className="mt-1 font-serif text-3xl font-medium tracking-[-0.02em] text-[#141413]">
          {title}
        </h1>
        {description && (
          <p className="mt-1.5 text-sm leading-relaxed text-[#57534e]">{description}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
    </header>
  );
}

export function AlertBanner({
  tone = "danger",
  children,
}: {
  tone?: "danger" | "positive" | "info";
  children: React.ReactNode;
}) {
  const styles =
    tone === "danger"
      ? "border-[#e6b3bd] border-l-4 border-l-[#9f1239] bg-[#fdf2f4] text-[#881337]"
      : tone === "positive"
        ? "border-[#b7dec7] border-l-4 border-l-[#0f4c3a] bg-[#eff8f3] text-[#14532d]"
        : "border-[#c7d6f5] border-l-4 border-l-[#1e40af] bg-[#f2f6fd] text-[#1e3a8a]";
  return <div className={`border px-4 py-3 text-sm leading-relaxed ${styles}`}>{children}</div>;
}

export function Button({
  children,
  variant = "primary",
  className = "",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "outline" | "danger";
}) {
  const base =
    "inline-flex items-center justify-center gap-2 px-3.5 py-2 text-xs font-medium tracking-wide transition disabled:cursor-not-allowed disabled:opacity-45";
  const variants = {
    primary: "bg-[#0f4c3a] text-white hover:bg-[#0a382a]",
    secondary: "bg-[#141413] text-[#f7f5f0] hover:bg-[#2a2926]",
    outline:
      "border border-[#c7c0b1] bg-white text-[#141413] hover:border-[#847e74] hover:bg-[#efece5]",
    danger:
      "border border-[#e6b3bd] bg-[#fdf2f4] text-[#881337] hover:bg-[#fbe3e8]",
  };
  return (
    <button {...props} className={`${base} ${variants[variant]} ${className}`}>
      {children}
    </button>
  );
}

export function ScoreBar({ label, value }: { label: string; value: number }) {
  const clamped = Math.max(0, Math.min(1, value));
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between font-mono text-[11px] text-[#57534e]">
        <span>{label}</span>
        <span className="tabular-nums font-medium text-[#141413]">{clamped.toFixed(2)}</span>
      </div>
      <div className="h-1 w-full bg-[#e6e1d6]">
        <div className="h-full bg-[#0f4c3a]" style={{ width: `${(clamped * 100).toFixed(0)}%` }} />
      </div>
    </div>
  );
}

export const INPUT_CLASS =
  "w-full border border-[#c7c0b1] bg-white px-3 py-2 text-sm text-[#141413] placeholder:text-[#9a948a] focus:border-[#0f4c3a] focus:outline-none";

export const SELECT_CLASS =
  "border border-[#c7c0b1] bg-white px-3 py-2 text-sm text-[#141413] focus:border-[#0f4c3a] focus:outline-none";
