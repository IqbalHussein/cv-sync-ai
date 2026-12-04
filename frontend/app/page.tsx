"use client";

import Link from "next/link";
import { AddJobDialog, AddJobForm } from "@/components/AddJob";
import { Strip, percent } from "@/components/Strip";
import { Button, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { checkFit, checkFitAll, sortedJobs, useStore } from "@/lib/store";

export default function JobsPage() {
  const s = useStore();
  const jobs = sortedJobs(s);
  const anyBusy = Object.keys(s.fitBusy).length > 0;
  const unchecked = jobs.filter((j) => !s.reports[j.id]).length;

  if (jobs.length === 0) {
    return (
      <div className="max-w-[640px]">
        <PageHeader title="Add your first job" sub="Paste a job link, a company's job board, or the posting text. We check your resume against it." />
        <div className="sheet p-6">
          <AddJobForm onDone={() => {}} />
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-[1000px]">
      <PageHeader title="Jobs" sub={`${jobs.length} saved, sorted by fit. Check fit to see which requirements your resume meets.`}>
        <Button onClick={() => checkFitAll()} disabled={anyBusy || unchecked === 0}>
          {anyBusy ? <Spinner /> : null}
          Check fit for all
        </Button>
        <AddJobDialog>
          <Button variant="primary">Add job</Button>
        </AddJobDialog>
      </PageHeader>

      <ul className="border-t border-rule">
        {jobs.map((j) => {
          const report = s.reports[j.id];
          const rank = s.rankings[j.id];
          const busy = !!s.fitBusy[j.id];
          const err = s.fitError[j.id];
          const place = [j.company, j.location].filter(Boolean).join(", ");
          return (
            <li key={j.id} className="relative border-b border-rule hover:bg-sheet/60">
              <div className="grid items-center gap-x-6 gap-y-2 py-4 sm:grid-cols-[minmax(0,1fr)_minmax(180px,260px)_auto] sm:px-2">
                <div className="min-w-0">
                  <Link
                    href={`/jobs/${j.id}`}
                    className="block truncate text-[18px] font-medium leading-snug after:absolute after:inset-0 after:content-['']"
                  >
                    {j.title}
                  </Link>
                  <p className="truncate text-[15px] text-ink-soft">{place}</p>
                </div>

                <div className="min-w-0">
                  {report && report.requirements.length > 0 ? (
                    <div className="flex items-center gap-3">
                      <Strip report={report} className="flex-1" height={8} />
                      <span className="w-[44px] text-right text-[15px] font-medium tabular-nums">{percent(report.fit_score)}%</span>
                    </div>
                  ) : report ? (
                    <p className="text-[15px]"><span className="font-medium tabular-nums">{percent(report.fit_score)}%</span> <span className="text-ink-soft">quick estimate</span></p>
                  ) : rank ? (
                    <p className="text-[15px]"><span className="font-medium tabular-nums">{percent(rank.final_score)}%</span> <span className="text-ink-soft">quick match</span></p>
                  ) : (
                    <p className="text-[15px] text-ink-soft">Not scored yet</p>
                  )}
                  {err && <p className="mt-1 text-[13px] text-gap">{err}</p>}
                </div>

                <div className="relative z-10 flex min-w-[150px] items-center justify-between gap-3 sm:justify-end">
                  {report && report.requirements.length > 0 ? (
                    report.must_have_gaps > 0 ? (
                      <span className="text-[15px] text-gap">
                        {report.must_have_gaps} must-have {report.must_have_gaps === 1 ? "gap" : "gaps"}
                      </span>
                    ) : (
                      <span className="text-[15px] text-met-fg">No must-have gaps</span>
                    )
                  ) : (
                    <Button className="h-8 px-3 text-[13px]" disabled={busy} onClick={() => checkFit(j.id)}>
                      {busy ? <Spinner /> : null}
                      {busy ? "Checking" : err ? "Try again" : "Check fit"}
                    </Button>
                  )}
                </div>
              </div>
            </li>
          );
        })}
      </ul>
      {anyBusy && <p className="sr-only" role="status">Checking fit</p>}
      {Object.keys(s.fitError).length > 0 && !anyBusy && (
        <div className="mt-4"><ErrorNote>Some fit checks didn&apos;t finish. Try them again from the rows above.</ErrorNote></div>
      )}
    </div>
  );
}
