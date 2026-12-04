"use client";

import * as Tooltip from "@radix-ui/react-tooltip";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { loadHealth, sortedJobs, useStore } from "@/lib/store";
import { percent } from "./Strip";
import { AddJobDialog } from "./AddJob";
import { Button } from "./ui";
import { Onboarding } from "./Onboarding";

const navItem = (active: boolean) =>
  `flex items-center justify-between rounded-[6px] px-2.5 h-9 text-[15px] transition-colors duration-150 ${
    active ? "bg-sheet font-medium text-ink" : "text-ink-soft hover:text-ink"
  }`;

export function Shell({ children }: { children: React.ReactNode }) {
  const s = useStore();
  const path = usePathname();
  useEffect(() => {
    void loadHealth();
  }, []);

  if (!s.hydrated) {
    return <div className="min-h-screen" aria-busy="true" />;
  }
  if (!s.resume) {
    return <Onboarding />;
  }

  const jobs = sortedJobs(s);
  const onJobs = path === "/" || path.startsWith("/jobs");

  return (
    <Tooltip.Provider>
      <div className="min-h-screen md:grid md:grid-cols-[248px_1fr]">
        {/* mobile top bar */}
        <header className="border-b border-rule md:hidden">
          <div className="flex items-center justify-between px-4 pt-3">
            <Link href="/" className="text-[18px] font-semibold tracking-[-0.01em]">CVSyncAI</Link>
            <AddJobDialog>
              <Button variant="primary" className="h-8 px-3">Add job</Button>
            </AddJobDialog>
          </div>
          <nav aria-label="Main" className="flex gap-1 overflow-x-auto px-2 py-2">
            <Link href="/" className={navItem(onJobs) + " gap-2"} aria-current={onJobs ? "page" : undefined}>
              Jobs <span className="text-[13px] text-ink-soft">{s.jobs.length}</span>
            </Link>
            <Link href="/learn" className={navItem(path === "/learn")} aria-current={path === "/learn" ? "page" : undefined}>Learn next</Link>
            <Link href="/resume" className={navItem(path === "/resume")} aria-current={path === "/resume" ? "page" : undefined}>My resume</Link>
          </nav>
        </header>

        {/* desktop sidebar */}
        <aside className="sticky top-0 hidden h-screen flex-col border-r border-rule px-3 py-5 md:flex">
          <Link href="/" className="mb-6 px-2.5 text-[18px] font-semibold tracking-[-0.01em]">CVSyncAI</Link>
          <nav aria-label="Main" className="flex flex-col gap-0.5">
            <Link href="/" className={navItem(onJobs)} aria-current={onJobs ? "page" : undefined}>
              <span>Jobs</span>
              <span className="text-[13px] text-ink-soft">{s.jobs.length}</span>
            </Link>
            <Link href="/learn" className={navItem(path === "/learn")} aria-current={path === "/learn" ? "page" : undefined}>Learn next</Link>
            <Link href="/resume" className={navItem(path === "/resume")} aria-current={path === "/resume" ? "page" : undefined}>My resume</Link>
          </nav>

          <div className="mt-6 min-h-0 flex-1 overflow-y-auto border-t border-rule pt-4">
            <h2 className="mb-1.5 px-2.5 text-[13px] text-ink-soft">Saved jobs</h2>
            {jobs.length === 0 ? (
              <p className="px-2.5 text-[13px] text-ink-soft">Nothing saved yet.</p>
            ) : (
              <ul className="flex flex-col gap-0.5">
                {jobs.map((j) => {
                  const score = s.reports[j.id]?.fit_score ?? s.rankings[j.id]?.final_score;
                  const active = path === `/jobs/${j.id}`;
                  return (
                    <li key={j.id}>
                      <Link
                        href={`/jobs/${j.id}`}
                        aria-current={active ? "page" : undefined}
                        className={`flex items-baseline justify-between gap-2 rounded-[6px] px-2.5 py-1.5 text-[15px] leading-snug ${
                          active ? "bg-sheet font-medium" : "text-ink-soft hover:text-ink"
                        }`}
                      >
                        <span className="truncate">{j.title}</span>
                        {score !== undefined && (
                          <span className="shrink-0 text-[13px] tabular-nums text-ink-soft">{percent(score)}</span>
                        )}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
          <div className="pt-3">
            <AddJobDialog>
              <Button variant="secondary" className="w-full">Add job</Button>
            </AddJobDialog>
          </div>
        </aside>

        <main className="min-w-0 px-4 py-6 md:px-8 md:py-8 lg:px-10">{children}</main>
      </div>
    </Tooltip.Provider>
  );
}
