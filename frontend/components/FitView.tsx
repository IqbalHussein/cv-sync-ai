"use client";

import { useMemo, useState } from "react";
import type { FitReport, Job, JudgmentStatus, Requirement, RequirementJudgment, Resume } from "@/lib/types";
import { checkFit, useStore } from "@/lib/store";
import { Button, ErrorNote, Notice, Skeleton, Spinner } from "./ui";
import { percent } from "./Strip";
import { ResumeSheet, type ActiveMark } from "./ResumeSheet";

const statusWord: Record<JudgmentStatus, string> = { met: "Met", partial: "Partly met", gap: "Missing" };

function StatusMark({ status }: { status: JudgmentStatus }) {
  const common = "inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-[4px] text-[12px] font-semibold leading-none";
  return (
    <span className="mt-[1px]">
      <span className="sr-only">{statusWord[status]}: </span>
      {status === "met" && (
        <span className={`${common} bg-met text-met-fg`} aria-hidden="true">
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none"><path d="M2.5 6.4 5 8.8l4.5-5.3" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </span>
      )}
      {status === "partial" && (
        <span className={`${common} bg-partial text-partial-fg`} aria-hidden="true">
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none"><path d="M2.5 6h7" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>
        </span>
      )}
      {status === "gap" && (
        <span className={`${common} border border-gap text-gap`} aria-hidden="true">
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none"><path d="m3 3 6 6M9 3 3 9" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
        </span>
      )}
    </span>
  );
}

function RequirementRow({
  req,
  judgment,
  expanded,
  onToggle,
  onActive,
  onShow,
}: {
  req: Requirement;
  judgment: RequirementJudgment | undefined;
  expanded: boolean;
  onToggle: () => void;
  onActive: (m: ActiveMark | null, source: "row" | "chip") => void;
  onShow: (m: ActiveMark) => void;
}) {
  const status = judgment?.status ?? "gap";
  const ids = judgment?.resume_line_ids ?? [];
  const rowMark = ids.length ? { ids, status } : null;
  return (
    <li
      className="border-b border-rule last:border-b-0"
      onMouseEnter={() => onActive(rowMark, "row")}
      onMouseLeave={() => onActive(null, "row")}
    >
      <div className="flex items-start gap-3 py-3">
        <StatusMark status={status} />
        <div className="min-w-0 flex-1">
          <button
            type="button"
            aria-expanded={expanded}
            onClick={onToggle}
            onFocus={() => onActive(rowMark, "row")}
            onBlur={() => onActive(null, "row")}
            className={`w-full rounded-[4px] text-left text-[15px] leading-snug ${status === "gap" ? "" : ""}`}
          >
            <span className={status === "gap" ? "underline decoration-gap decoration-2 underline-offset-4" : ""}>{req.text}</span>
          </button>
          {ids.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {ids.map((id) => (
                <button
                  key={id}
                  type="button"
                  aria-label={`Resume line ${id.replace(/^L/, "")}`}
                  onMouseEnter={(e) => { e.stopPropagation(); onActive({ ids: [id], status }, "chip"); }}
                  onMouseLeave={() => onActive(rowMark, "row")}
                  onFocus={() => onActive({ ids: [id], status }, "chip")}
                  onBlur={() => onActive(null, "chip")}
                  onClick={() => onActive({ ids: [id], status }, "chip")}
                  className="rounded-[4px] border border-rule px-1.5 text-[13px] font-medium tabular-nums text-ink-soft hover:border-cobalt hover:text-cobalt"
                >
                  {id}
                </button>
              ))}
            </div>
          )}
          {ids.length > 0 && (
            <button
              type="button"
              onClick={() => onShow({ ids, status })}
              className="mt-1.5 text-[13px] font-medium text-cobalt underline underline-offset-2 lg:hidden"
            >
              Show in resume
            </button>
          )}
          {expanded && judgment && (
            <p className="row-in mt-2 max-w-[60ch] text-[15px] text-ink-soft">{judgment.reason}</p>
          )}
        </div>
      </div>
    </li>
  );
}

function Group({
  title,
  reqs,
  report,
  open,
  setOpen,
  setActive,
  onShow,
}: {
  title: string;
  reqs: Requirement[];
  report: FitReport;
  open: string | null;
  setOpen: (id: string | null) => void;
  setActive: (m: ActiveMark | null, source: "row" | "chip", reqId: string) => void;
  onShow: (m: ActiveMark) => void;
}) {
  if (!reqs.length) return null;
  const byId = new Map(report.judgments.map((j) => [j.requirement_id, j]));
  return (
    <section className="mb-6 last:mb-0">
      <h3 className="mb-1 text-[18px] font-semibold">{title}</h3>
      <ul>
        {reqs.map((r) => (
          <RequirementRow
            key={r.id}
            req={r}
            judgment={byId.get(r.id)}
            expanded={open === r.id}
            onToggle={() => setOpen(open === r.id ? null : r.id)}
            onActive={(m, src) => setActive(m, src, r.id)}
            onShow={onShow}
          />
        ))}
      </ul>
    </section>
  );
}

export function FitView({ job, resume, report }: { job: Job; resume: Resume; report: FitReport | undefined }) {
  const s = useStore();
  const busy = !!s.fitBusy[job.id];
  const error = s.fitError[job.id];
  const [open, setOpen] = useState<string | null>(null);
  const [hover, setHover] = useState<ActiveMark | null>(null);
  const [pinned, setPinned] = useState<ActiveMark | null>(null);

  const ticks = useMemo(() => {
    const t: Record<string, JudgmentStatus> = {};
    if (!report) return t;
    for (const j of report.judgments) {
      for (const id of j.resume_line_ids) {
        if (j.status === "gap") continue;
        if (t[id] !== "met") t[id] = j.status;
      }
    }
    return t;
  }, [report]);

  const active = hover ?? pinned;

  if (!report) {
    return (
      <div className="grid gap-6 lg:grid-cols-[minmax(320px,400px)_1fr]">
        <div>
          {error && (
            <div className="mb-4">
              <ErrorNote action={<Button onClick={() => checkFit(job.id)}>Try again</Button>}>{error}</ErrorNote>
            </div>
          )}
          {busy ? (
            <div aria-busy="true" aria-label="Checking fit">
              <p className="mb-4 flex items-center gap-2 text-[15px] text-ink-soft"><Spinner /> Reading the posting and your resume</p>
              <div className="space-y-4">
                {[0, 1, 2, 3, 4].map((i) => (
                  <div key={i} className="flex gap-3"><Skeleton className="h-5 w-5" /><Skeleton className="h-5 flex-1" /></div>
                ))}
              </div>
            </div>
          ) : (
            <div className="rounded-[6px] border border-dashed border-rule px-5 py-6">
              <p className="max-w-[44ch] text-[15px] text-ink-soft">
                No fit check yet. We&apos;ll pull the requirements from this posting and mark each one against a line of your resume.
              </p>
              <div className="mt-4"><Button variant="primary" onClick={() => checkFit(job.id)}>Check fit</Button></div>
            </div>
          )}
        </div>
        <ResumeSheet lines={resume.lines} />
      </div>
    );
  }

  if (report.method === "fallback_hybrid" || report.requirements.length === 0) {
    return (
      <div className="grid gap-6 lg:grid-cols-[minmax(320px,400px)_1fr]">
        <div>
          <p className="text-[18px] font-semibold">{percent(report.fit_score)}% fit</p>
          <div className="mt-3">
            <Notice>
              This is a quick estimate from keyword and meaning overlap. The requirement-by-requirement check needs AI, which is off on this server.
            </Notice>
          </div>
          {s.llm !== false && (
            <div className="mt-3"><Button onClick={() => checkFit(job.id)} disabled={busy}>{busy ? <Spinner /> : null}Check again</Button></div>
          )}
        </div>
        <ResumeSheet lines={resume.lines} />
      </div>
    );
  }

  const must = report.requirements.filter((r) => r.kind === "must");
  const nice = report.requirements.filter((r) => r.kind === "nice");

  const setActive = (m: ActiveMark | null, source: "row" | "chip", reqId: string) => {
    void source;
    void reqId;
    setHover(m);
  };

  // Narrow screens: the sheet sits below the list, so pin the highlight and bring the first cited line into view.
  const showInResume = (m: ActiveMark) => {
    setPinned(m);
    const el = document.querySelector<HTMLElement>(`[data-line="${m.ids[0]}"]`);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el?.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
  };

  const handleOpen = (id: string | null) => {
    setOpen(id);
    const j = id ? report.judgments.find((x) => x.requirement_id === id) : undefined;
    setPinned(j && j.resume_line_ids.length ? { ids: j.resume_line_ids, status: j.status } : null);
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(320px,400px)_1fr]">
      <div className="min-w-0">
        <Group title="Must-have" reqs={must} report={report} open={open} setOpen={handleOpen} setActive={setActive} onShow={showInResume} />
        <Group title="Nice to have" reqs={nice} report={report} open={open} setOpen={handleOpen} setActive={setActive} onShow={showInResume} />
      </div>
      <div className="min-w-0 lg:sticky lg:top-6 lg:self-start">
        <ResumeSheet lines={resume.lines} ticks={ticks} active={active} scroll className="lg:max-h-[calc(100vh-3rem)] max-h-[70vh]" />
      </div>
    </div>
  );
}
