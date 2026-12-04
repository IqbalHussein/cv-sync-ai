"use client";

import { useEffect, useRef, useState } from "react";
import * as api from "@/lib/api";
import type { FitReport, Job, Resume } from "@/lib/types";
import { aiErr, errMsg, setCover, useStore } from "@/lib/store";
import { Button, ErrorNote, Skeleton, Spinner, Tip } from "./ui";

export function CoverView({ job, resume, report }: { job: Job; resume: Resume; report: FitReport | undefined }) {
  const s = useStore();
  const cover = s.covers[job.id];
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<string | null>(null);
  const noAi = s.llm === false;
  const area = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [cover?.text]);

  async function generate() {
    setBusy(true);
    setError(null);
    try {
      setCover(job.id, await api.coverLetter(resume, job, report ?? null));
    } catch (e) {
      setError(aiErr(e));
    } finally {
      setBusy(false);
    }
  }

  async function doExport(format: "docx" | "pdf") {
    if (!cover) return;
    setExporting(format);
    setError(null);
    try {
      await api.exportCoverLetter(cover.text, job, format);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setExporting(null);
    }
  }

  return (
    <div className="max-w-[860px]">
      {error && (
        <div className="mb-4">
          <ErrorNote action={<Button onClick={generate}>Try again</Button>}>{error}</ErrorNote>
        </div>
      )}

      {!cover && !busy && (
        <div className="rounded-[6px] border border-dashed border-rule px-5 py-6">
          {noAi && (
            <p className="mb-3 max-w-[56ch] text-[15px] text-ink">
              Cover letters need AI, which isn&apos;t set up on this server yet. Your fit score and Learn next still work.
            </p>
          )}
          <p className="max-w-[56ch] text-[15px] text-ink-soft">
            We draft a short letter from your resume and this posting, then check it for numbers, tools and names your resume doesn&apos;t support. You can edit it before you download.
          </p>
          <div className="mt-4"><Button variant="primary" onClick={generate} disabled={noAi}>Write cover letter</Button></div>
        </div>
      )}

      {busy && (
        <div aria-busy="true" className="sheet p-10">
          <p className="mb-5 flex items-center gap-2 text-[15px] text-ink-soft"><Spinner /> Drafting your letter</p>
          <div className="space-y-3"><Skeleton className="h-4 w-1/3" /><Skeleton className="h-4" /><Skeleton className="h-4" /><Skeleton className="h-4 w-4/5" /></div>
        </div>
      )}

      {cover && !busy && (
        <>
          <div className="sheet">
            <label htmlFor="cover-text" className="sr-only">Cover letter text</label>
            <textarea
              id="cover-text"
              ref={area}
              value={cover.text}
              onChange={(e) => setCover(job.id, { ...cover, text: e.target.value })}
              className="doc block w-full resize-none bg-transparent px-8 py-9 text-[17px] md:px-14 md:py-12"
              style={{ minHeight: 360 }}
              spellCheck
            />
          </div>

          {cover.flags.length > 0 ? (
            <div className="mt-4 rounded-[6px] border border-flag-border bg-flag px-4 py-3">
              <p className="text-[15px] font-medium">Check before you send</p>
              <ul className="mt-1.5 space-y-1 text-[15px]">
                {cover.flags.map((f, i) => (
                  <li key={i}>
                    <mark className="flag-mark text-ink">{f.text}</mark>
                    <span className="text-flag-fg">, {f.message}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="mt-3 text-[13px] text-ink-soft">No unsupported claims found.</p>
          )}

          <div className="mt-5 flex flex-wrap items-center gap-2">
            {(["docx", "pdf"] as const).map((f) => (
              <Tip key={f} label="Needs the API" off={!api.USE_FIXTURES}>
                <span tabIndex={api.USE_FIXTURES ? 0 : -1} className="inline-flex">
                  <Button disabled={api.USE_FIXTURES || !!exporting} onClick={() => doExport(f)}>
                    {exporting === f ? <Spinner /> : null}
                    {f === "docx" ? "Download .docx" : "Download PDF"}
                  </Button>
                </span>
              </Tip>
            ))}
            <Button variant="quiet" onClick={generate} disabled={noAi}>Write again</Button>
          </div>
        </>
      )}
    </div>
  );
}
