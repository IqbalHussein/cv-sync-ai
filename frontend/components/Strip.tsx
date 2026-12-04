import type { FitReport, JudgmentStatus } from "@/lib/types";

const fill: Record<JudgmentStatus, string> = {
  met: "bg-met",
  partial: "bg-partial",
  gap: "hatch bg-sheet",
};

const label: Record<JudgmentStatus, string> = { met: "met", partial: "partial", gap: "missing" };

/** One segment per requirement, width proportional to weight (must = 2, nice = 1). */
export function Strip({ report, className = "", height = 10 }: { report: FitReport; className?: string; height?: number }) {
  const byId = new Map(report.judgments.map((j) => [j.requirement_id, j.status]));
  const counts: Record<JudgmentStatus, number> = { met: 0, partial: 0, gap: 0 };
  report.requirements.forEach((r) => {
    counts[byId.get(r.id) ?? "gap"] += 1;
  });
  const summary = `${counts.met} met, ${counts.partial} partial, ${counts.gap} missing of ${report.requirements.length} requirements`;
  return (
    <div role="img" aria-label={summary} className={`flex gap-[3px] ${className}`} style={{ height }}>
      {report.requirements.map((r) => {
        const st = byId.get(r.id) ?? "gap";
        return (
          <span
            key={r.id}
            title={`${r.text}: ${label[st]}`}
            className={`block h-full rounded-[2px] ${fill[st]}`}
            style={{ flexGrow: r.kind === "must" ? 2 : 1, flexBasis: 0, minWidth: 4 }}
          />
        );
      })}
    </div>
  );
}

export function percent(x: number) {
  return Math.round(x * 100);
}
