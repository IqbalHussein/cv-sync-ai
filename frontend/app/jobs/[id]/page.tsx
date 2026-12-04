"use client";

import * as Tabs from "@radix-ui/react-tabs";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { CoverView } from "@/components/CoverView";
import { FitView } from "@/components/FitView";
import { Strip, percent } from "@/components/Strip";
import { TailorView } from "@/components/TailorView";
import { btnClass, Button, Empty } from "@/components/ui";
import { removeJob, useStore } from "@/lib/store";

const tabTrigger =
  "relative h-10 px-4 text-[15px] text-ink-soft transition-colors duration-150 hover:text-ink data-[state=active]:font-medium data-[state=active]:text-ink after:absolute after:inset-x-4 after:-bottom-px after:h-[2px] after:bg-transparent data-[state=active]:after:bg-cobalt-solid";

export default function JobPage() {
  const { id } = useParams<{ id: string }>();
  const s = useStore();
  const router = useRouter();
  const job = s.jobs.find((j) => j.id === decodeURIComponent(id));
  const resume = s.resume;

  if (!job || !resume) {
    return (
      <div className="max-w-[640px]">
        <Empty action={<Link href="/" className={btnClass("secondary")}>Back to jobs</Link>}>
          We can&apos;t find that job. It may have been removed, or saved in another browser.
        </Empty>
      </div>
    );
  }

  const report = s.reports[job.id];
  const rank = s.rankings[job.id];
  const hasReq = report && report.requirements.length > 0;
  const place = [job.company, job.location].filter(Boolean).join(", ");

  return (
    <div>
      <header className="mb-6">
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
          <div className="min-w-0">
            <h1 className="text-[24px] font-semibold leading-tight tracking-[-0.01em]">{job.title}</h1>
            <p className="mt-1 text-[15px] text-ink-soft">{place}</p>
          </div>
          <div className="flex items-center gap-2">
            {job.url && (
              <a href={job.url} target="_blank" rel="noreferrer" className={btnClass("secondary")}>
                Open post
              </a>
            )}
            <Button
              variant="quiet"
              onClick={() => {
                removeJob(job.id);
                router.push("/");
              }}
            >
              Remove
            </Button>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2">
          {hasReq ? (
            <>
              <Strip report={report} className="w-[min(320px,100%)]" />
              <span className="text-[18px] font-medium tabular-nums">{percent(report.fit_score)}% fit</span>
              {report.must_have_gaps > 0 && (
                <span className="text-[15px] text-gap">
                  {report.must_have_gaps} must-have {report.must_have_gaps === 1 ? "gap" : "gaps"}
                </span>
              )}
            </>
          ) : report ? (
            <span className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-[18px] font-medium tabular-nums">{percent(report.fit_score)}% fit</span>
              <span className="text-[13px] text-ink-soft">quick estimate</span>
            </span>
          ) : rank ? (
            <span className="text-[15px] text-ink-soft">
              <span className="text-[18px] font-medium tabular-nums text-ink">{percent(rank.final_score)}%</span> quick match, not checked against each requirement yet
            </span>
          ) : null}
        </div>
      </header>

      <Tabs.Root defaultValue="fit">
        <Tabs.List className="mb-6 flex border-b border-rule" aria-label="Job sections">
          <Tabs.Trigger value="fit" className={tabTrigger}>Fit</Tabs.Trigger>
          <Tabs.Trigger value="tailor" className={tabTrigger}>Tailor</Tabs.Trigger>
          <Tabs.Trigger value="cover" className={tabTrigger}>Cover letter</Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="fit"><FitView job={job} resume={resume} report={report} /></Tabs.Content>
        <Tabs.Content value="tailor"><TailorView job={job} resume={resume} report={report} /></Tabs.Content>
        <Tabs.Content value="cover"><CoverView job={job} resume={resume} report={report} /></Tabs.Content>
      </Tabs.Root>
    </div>
  );
}
