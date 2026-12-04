"use client";

import { useEffect, useMemo, useRef } from "react";
import type { JudgmentStatus, ResumeLine } from "@/lib/types";

export interface ActiveMark {
  ids: string[];
  status: JudgmentStatus;
}

const BULLET_SECTIONS = new Set(["experience", "projects", "leadership", "volunteer", "activities"]);

function sectionTitle(s: string) {
  const t = s.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}

interface Group {
  section: string;
  lines: ResumeLine[];
}

function group(lines: ResumeLine[]): Group[] {
  const out: Group[] = [];
  for (const l of lines) {
    const last = out[out.length - 1];
    if (last && last.section === l.section) last.lines.push(l);
    else out.push({ section: l.section, lines: [l] });
  }
  return out;
}

/**
 * The resume as a typeset sheet. `ticks` are quiet margin marks on lines the job's requirements cite;
 * `active` is the highlighter sweep (hover/focus on a requirement or citation chip).
 */
export function ResumeSheet({
  lines,
  ticks = {},
  active = null,
  scroll = false,
  className = "",
}: {
  lines: ResumeLine[];
  ticks?: Record<string, JudgmentStatus>;
  active?: ActiveMark | null;
  scroll?: boolean;
  className?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const groups = useMemo(() => group(lines), [lines]);
  const activeKey = active ? active.ids.join(",") : "";

  useEffect(() => {
    if (!scroll || !activeKey || !box.current) return;
    const container = box.current;
    const first = container.querySelector<HTMLElement>(`[data-line="${activeKey.split(",")[0]}"]`);
    if (!first) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const c = container.getBoundingClientRect();
    const r = first.getBoundingClientRect();
    const target = container.scrollTop + (r.top - c.top) - c.height / 2 + r.height / 2;
    container.scrollTo({ top: Math.max(0, target), behavior: reduce ? "auto" : "smooth" });
  }, [activeKey, scroll]);

  const activeSet = new Set(active?.ids ?? []);

  const renderLine = (l: ResumeLine, i: number, g: Group) => {
    const isOn = activeSet.has(l.id);
    const status = isOn ? active!.status : undefined;
    const tick = ticks[l.id];
    const inner = (
      <span className="mark" data-status={status ?? tick ?? "met"} data-on={isOn ? "true" : "false"}>
        {l.text}
      </span>
    );
    const wrap = "relative";
    if (g.section === "header") {
      return (
        <div key={l.id} data-line={l.id} className={wrap}>
          {i === 0 ? <h2 className="text-[28px] font-medium leading-tight tracking-[-0.01em]">{inner}</h2> : <p className="text-[15px] text-ink-soft">{inner}</p>}
        </div>
      );
    }
    const bullet = BULLET_SECTIONS.has(g.section) && l.text.length > 45;
    return (
      <div key={l.id} data-line={l.id} className={`${wrap} ${bullet ? "flex gap-3 pl-1" : ""}`}>
        {tick && <span className="tick" data-status={tick} aria-hidden="true" />}
        {bullet && <span className="select-none text-ink-soft" aria-hidden="true">•</span>}
        <p className="min-w-0 flex-1">{inner}</p>
      </div>
    );
  };

  return (
    <div
      ref={box}
      className={`sheet doc ${scroll ? "overflow-y-auto" : ""} ${className}`}
      tabIndex={scroll ? 0 : undefined}
      role={scroll ? "region" : undefined}
      aria-label={scroll ? "Your resume" : undefined}
    >
      <div className="mx-auto max-w-[70ch] px-8 py-9 md:px-12 md:py-11">
        {groups.map((g, gi) => (
          <section key={`${g.section}-${gi}`} className={gi === 0 ? "" : "mt-6"}>
            {g.section !== "header" && (
              <h3 className="mb-2 border-b border-rule pb-1 text-[18px] font-medium">{sectionTitle(g.section)}</h3>
            )}
            <div className={g.section === "header" ? "space-y-0.5" : "space-y-2"}>
              {g.lines.map((l, i) => renderLine(l, i, g))}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}
