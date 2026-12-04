"use client";

import { Fragment, useState } from "react";
import * as api from "@/lib/api";
import type { FitReport, Job, Resume, TailoredBullet } from "@/lib/types";
import { acceptAllClean, aiErr, errMsg, setDecision, setTailor, useStore } from "@/lib/store";
import { Button, ErrorNote, Skeleton, Spinner, Tip } from "./ui";

function Flagged({ bullet }: { bullet: TailoredBullet }) {
  const text = bullet.rewritten;
  const ranges: { start: number; end: number; message: string }[] = [];
  for (const f of bullet.flags) {
    const start = text.indexOf(f.text);
    if (start < 0 || !f.text) continue;
    const end = start + f.text.length;
    if (ranges.some((r) => start < r.end && end > r.start)) continue;
    ranges.push({ start, end, message: f.message });
  }
  ranges.sort((a, b) => a.start - b.start);
  const parts: React.ReactNode[] = [];
  let at = 0;
  ranges.forEach((r, i) => {
    if (r.start > at) parts.push(<Fragment key={`t${i}`}>{text.slice(at, r.start)}</Fragment>);
    parts.push(
      <Tip key={`f${i}`} label={r.message}>
        <mark className="flag-mark text-ink" tabIndex={0}>
          {text.slice(r.start, r.end)}
        </mark>
      </Tip>,
    );
    at = r.end;
  });
  if (at < text.length) parts.push(<Fragment key="tail">{text.slice(at)}</Fragment>);
  return <>{parts}</>;
}

function BulletRow({ jobId, bullet }: { jobId: string; bullet: TailoredBullet }) {
  const s = useStore();
  const d = s.decisions[jobId]?.[bullet.id];
  const flagged = bullet.flags.length > 0;
  return (
    <li className="border-b border-rule py-5 last:border-b-0">
      <div className="grid gap-4 md:grid-cols-2 md:gap-8">
        <div>
          <p className="mb-1 text-[13px] text-ink-soft">
            Original, {bullet.source_line_ids.join(", ")}
          </p>
          <p className={`doc max-w-[60ch] text-[17px] ${d === "accepted" ? "text-ink-soft line-through decoration-ink-soft/50" : "text-ink-soft"}`}>
            {bullet.original}
          </p>
        </div>
        <div
          className={`border-l-2 pl-4 md:-ml-4 ${
            d === "accepted" ? "border-cobalt-solid" : d === "rejected" ? "border-transparent opacity-60" : "border-rule"
          }`}
        >
          <p className="mb-1 text-[13px] text-ink-soft">
            Rewritten{d === "accepted" ? ", accepted" : d === "rejected" ? ", rejected" : ""}
          </p>
          <p className="doc max-w-[60ch] text-[17px]">
            <Flagged bullet={bullet} />
          </p>
          {flagged && (
            <ul className="mt-2 space-y-0.5 text-[13px] text-flag-fg">
              {bullet.flags.map((f, i) => (
                <li key={i}>{f.message}</li>
              ))}
            </ul>
          )}
          <div className="mt-3 flex gap-2">
            <Button
              variant={d === "accepted" ? "primary" : "secondary"}
              className="h-8 px-3 text-[13px]"
              aria-pressed={d === "accepted"}
              onClick={() => setDecision(jobId, bullet.id, d === "accepted" ? null : "accepted")}
            >
              {d === "accepted" ? "Accepted" : "Accept"}
            </Button>
            <Button
              variant="secondary"
              className="h-8 px-3 text-[13px]"
              aria-pressed={d === "rejected"}
              onClick={() => setDecision(jobId, bullet.id, d === "rejected" ? null : "rejected")}
            >
              {d === "rejected" ? "Rejected" : "Reject"}
            </Button>
          </div>
        </div>
      </div>
    </li>
  );
}

export function TailorView({ job, resume, report }: { job: Job; resume: Resume; report: FitReport | undefined }) {
  const s = useStore();
  const result = s.tailor[job.id];
  const decisions = s.decisions[job.id] ?? {};
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<string | null>(null);

  async function generate() {
    setBusy(true);
    setError(null);
    try {
      setTailor(job.id, await api.tailor(resume, job, report ?? null));
    } catch (e) {
      setError(aiErr(e));
    } finally {
      setBusy(false);
    }
  }

  const accepted = result?.bullets.filter((b) => decisions[b.id] === "accepted") ?? [];
  const cleanLeft = result?.bullets.filter((b) => !b.flags.length && decisions[b.id] !== "accepted" && decisions[b.id] !== "rejected").length ?? 0;

  async function doExport(format: "docx" | "pdf") {
    setExporting(format);
    setError(null);
    try {
      await api.exportResume(resume, accepted, format);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setExporting(null);
    }
  }

  const noAi = s.llm === false;
  const exportDisabled = api.USE_FIXTURES || accepted.length === 0;
  const exportTip = api.USE_FIXTURES ? "Needs the API" : "Accept at least one bullet first";

  return (
    <div className="max-w-[1000px]">
      {error && (
        <div className="mb-4">
          <ErrorNote action={<Button onClick={generate}>Try again</Button>}>{error}</ErrorNote>
        </div>
      )}

      {!result && !busy && (
        <div className="rounded-[6px] border border-dashed border-rule px-5 py-6">
          {noAi && (
            <p className="mb-3 max-w-[56ch] text-[15px] text-ink">
              Tailoring needs AI, which isn&apos;t set up on this server yet. Your fit score and Learn next still work.
            </p>
          )}
          <p className="max-w-[56ch] text-[15px] text-ink-soft">
            We rewrite the resume lines that matter most for this job. Every rewrite is checked against your original: numbers, tools and names that aren&apos;t in your resume get flagged.
          </p>
          <div className="mt-4">
            <Button variant="primary" onClick={generate} disabled={noAi}>Tailor my resume</Button>
          </div>
        </div>
      )}

      {busy && (
        <div aria-busy="true">
          <p className="mb-4 flex items-center gap-2 text-[15px] text-ink-soft"><Spinner /> Rewriting your bullets</p>
          <div className="space-y-6">
            {[0, 1, 2].map((i) => (
              <div key={i} className="grid gap-4 md:grid-cols-2 md:gap-8">
                <Skeleton className="h-12" />
                <Skeleton className="h-12" />
              </div>
            ))}
          </div>
        </div>
      )}

      {result && !busy && (
        <>
          <div className="mb-1 flex flex-wrap items-center justify-between gap-3">
            <p className="text-[15px] text-ink-soft">
              {result.bullets.length} rewritten {result.bullets.length === 1 ? "bullet" : "bullets"}, {accepted.length} accepted.
              {result.bullets.some((b) => b.flags.length) && " Amber marks show text that isn't in your resume."}
            </p>
            <div className="flex gap-2">
              <Button onClick={() => acceptAllClean(job.id)} disabled={cleanLeft === 0}>Accept all without warnings</Button>
              <Button variant="quiet" onClick={generate} disabled={noAi}>Tailor again</Button>
            </div>
          </div>
          {result.dropped > 0 && (
            <p className="mt-2 text-[13px] text-ink-soft">
              {result.dropped} {result.dropped === 1 ? "bullet was" : "bullets were"} dropped because {result.dropped === 1 ? "it pointed" : "they pointed"} at resume lines that don&apos;t exist.
            </p>
          )}
          <ul className="mt-2 border-t border-rule">
            {result.bullets.map((b) => (
              <BulletRow key={b.id} jobId={job.id} bullet={b} />
            ))}
          </ul>

          <div className="sticky bottom-0 z-10 mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-rule bg-paper py-3">
            <p className="text-[15px] text-ink-soft">
              {accepted.length === 0 ? "Accepted bullets replace their original lines in the download." : `${accepted.length} ${accepted.length === 1 ? "bullet" : "bullets"} will replace the original lines.`}
            </p>
            <div className="flex gap-2">
              {(["docx", "pdf"] as const).map((f) => (
                <Tip key={f} label={exportTip} off={!exportDisabled}>
                  <span tabIndex={exportDisabled ? 0 : -1} className="inline-flex">
                    <Button
                      variant="secondary"
                      disabled={exportDisabled || !!exporting}
                      onClick={() => doExport(f)}
                    >
                      {exporting === f ? <Spinner /> : null}
                      {f === "docx" ? "Download .docx" : "Download PDF"}
                    </Button>
                  </span>
                </Tip>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
