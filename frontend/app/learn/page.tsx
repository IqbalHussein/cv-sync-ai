"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import * as api from "@/lib/api";
import { Button, Empty, ErrorNote, Notice, PageHeader, Skeleton } from "@/components/ui";
import { btnClass } from "@/components/ui";
import { checkFitAll, errMsg, useStore } from "@/lib/store";
import type { MarketGapReport } from "@/lib/types";

type Result = { key: string; data?: MarketGapReport; error?: string };

export default function LearnPage() {
  const s = useStore();
  const [result, setResult] = useState<Result | null>(null);
  const [retry, setRetry] = useState(0);

  const reports = useMemo(() => s.jobs.map((j) => s.reports[j.id]).filter(Boolean), [s.jobs, s.reports]);
  const key = useMemo(
    () => `${retry}|${s.jobs.map((j) => j.id).join(",")}|${reports.map((r) => `${r.job_id}:${r.fit_score}`).join(",")}`,
    [s.jobs, reports, retry],
  );

  useEffect(() => {
    if (!s.resume || s.jobs.length === 0) return;
    let live = true;
    api
      .marketGaps(s.resume, s.jobs, reports)
      .then((data) => live && setResult({ key, data }))
      .catch((e) => live && setResult({ key, error: errMsg(e) }));
    return () => {
      live = false;
    };
  }, [key, s.resume, s.jobs, reports]);

  const fresh = result && result.key === key ? result : null;
  const titles = new Map(s.jobs.map((j) => [j.id, j.title]));
  const maxMissing = Math.max(1, ...(fresh?.data?.gaps.map((g) => g.jobs_missing) ?? [1]));
  const skillsOnly = fresh?.data?.method === "skills_only";
  const unchecked = s.jobs.length - reports.length;

  return (
    <div className="max-w-[860px]">
      <PageHeader
        title="Learn next"
        sub={
          skillsOnly
            ? "Skills your saved jobs ask for that your resume doesn't mention, ranked by how many jobs ask for them."
            : "Skills that show up as gaps across your saved jobs. The solid part of each bar is how many jobs the skill would move over the fit threshold."
        }
      />

      {s.jobs.length === 0 ? (
        <Empty action={<Link href="/" className={btnClass("primary")}>Add a job</Link>}>
          No jobs yet. Add a few jobs you&apos;d apply to and we&apos;ll show which skills would unlock the most of them.
        </Empty>
      ) : (
        <>
          {unchecked > 0 && (
            <div className="mb-5">
              <Notice>
                {unchecked} of {s.jobs.length} jobs {unchecked === 1 ? "hasn't" : "haven't"} had a fit check, so this list uses keywords only.{" "}
                <button type="button" className="font-medium text-cobalt underline underline-offset-2" onClick={() => checkFitAll()}>
                  Check fit for all
                </button>
              </Notice>
            </div>
          )}

          {!fresh && (
            <div aria-busy="true" className="space-y-6">
              {[0, 1, 2].map((i) => (
                <div key={i}><Skeleton className="mb-2 h-5 w-32" /><Skeleton className="h-4" /></div>
              ))}
            </div>
          )}

          {fresh?.error && (
            <ErrorNote action={<Button onClick={() => setRetry((n) => n + 1)}>Try again</Button>}>{fresh.error}</ErrorNote>
          )}

          {fresh?.data && fresh.data.gaps.length === 0 && (
            <Empty>No gaps found. Your resume covers the skills your saved jobs ask for.</Empty>
          )}

          {fresh?.data && fresh.data.gaps.length > 0 && (
            <ol className="border-t border-rule">
              {fresh.data.gaps.map((g) => {
                const solid = skillsOnly ? 0 : (g.jobs_unlocked / maxMissing) * 100;
                const total = (g.jobs_missing / maxMissing) * 100;
                return (
                  <li key={g.skill} className="border-b border-rule py-5">
                    <div className="grid gap-x-6 gap-y-2 sm:grid-cols-[140px_1fr]">
                      <h2 className="text-[18px] font-semibold leading-tight">{g.skill}</h2>
                      <div>
                        <div
                          role="img"
                          aria-label={
                            skillsOnly
                              ? `${g.skill}: asked for by ${g.jobs_missing} of your saved jobs`
                              : `${g.skill}: unlocks ${g.jobs_unlocked} of ${g.jobs_missing} jobs missing it`
                          }
                          className="relative h-3 w-full"
                        >
                          <div
                            className={`absolute inset-y-0 left-0 rounded-[2px] ${skillsOnly ? "bg-cobalt-solid" : "bg-cobalt/30"}`}
                            style={{ width: `${total}%` }}
                          />
                          {!skillsOnly && (
                            <div className="absolute inset-y-0 left-0 rounded-[2px] bg-cobalt-solid" style={{ width: `${solid}%` }} />
                          )}
                        </div>
                        <p className="mt-2 text-[15px]">
                          {skillsOnly ? (
                            <span className="text-ink-soft">Asked for by {g.jobs_missing} saved {g.jobs_missing === 1 ? "job" : "jobs"}: </span>
                          ) : (
                            <>
                              {g.jobs_unlocked > 0 ? (
                                <span className="font-medium">Unlocks {g.jobs_unlocked} {g.jobs_unlocked === 1 ? "job" : "jobs"}</span>
                              ) : (
                                <span className="text-ink-soft">Doesn&apos;t unlock a job on its own</span>
                              )}
                              <span className="text-ink-soft">, missing from {g.jobs_missing} saved {g.jobs_missing === 1 ? "job" : "jobs"}: </span>
                            </>
                          )}
                          {g.job_ids.map((id, i) => (
                            <span key={id}>
                              {i > 0 && ", "}
                              {titles.has(id) ? (
                                <Link href={`/jobs/${id}`} className="text-cobalt underline underline-offset-2">{titles.get(id)}</Link>
                              ) : id}
                            </span>
                          ))}
                        </p>
                        {g.resources.length > 0 ? (
                          <ul className="mt-2 space-y-1">
                            {g.resources.map((r) => (
                              <li key={r.url} className="text-[15px]">
                                <a href={r.url} target="_blank" rel="noreferrer" className="text-cobalt underline underline-offset-2">{r.title}</a>
                                <span className="text-ink-soft">, {r.type.toLowerCase()}</span>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="mt-2 text-[13px] text-ink-soft">No course picked for this skill yet.</p>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </>
      )}
    </div>
  );
}
