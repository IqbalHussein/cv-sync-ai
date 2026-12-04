"use client";

import { useSyncExternalStore } from "react";
import * as api from "./api";
import type { CoverLetter, FitReport, Job, RankedJob, Resume, TailorResult } from "./types";

export type Decision = "accepted" | "rejected";

interface Persisted {
  resume: Resume | null;
  jobs: Job[];
  rankings: Record<string, RankedJob>;
  reports: Record<string, FitReport>;
  tailor: Record<string, TailorResult>;
  decisions: Record<string, Record<string, Decision>>;
  covers: Record<string, CoverLetter>;
}

export interface State extends Persisted {
  hydrated: boolean;
  /** null until /health answers; treated as available meanwhile. */
  llm: boolean | null;
  fitBusy: Record<string, boolean>;
  fitError: Record<string, string>;
}

const KEY = "cvsyncai:v2";

const empty: Persisted = {
  resume: null,
  jobs: [],
  rankings: {},
  reports: {},
  tailor: {},
  decisions: {},
  covers: {},
};

const SERVER_STATE: State = { ...empty, hydrated: false, llm: null, fitBusy: {}, fitError: {} };

let state: State = SERVER_STATE;
let loaded = false;
const listeners = new Set<() => void>();

function load() {
  if (loaded || typeof window === "undefined") return;
  loaded = true;
  try {
    const raw = window.localStorage.getItem(KEY);
    const data = raw ? (JSON.parse(raw) as Partial<Persisted>) : {};
    state = { ...state, ...empty, ...data, hydrated: true };
  } catch {
    state = { ...state, hydrated: true };
  }
}

function persist() {
  const { resume, jobs, rankings, reports, tailor, decisions, covers } = state;
  try {
    window.localStorage.setItem(KEY, JSON.stringify({ resume, jobs, rankings, reports, tailor, decisions, covers }));
  } catch {
    /* storage full or blocked: keep working in memory */
  }
}

function set(patch: Partial<State>, save = true) {
  state = { ...state, ...patch };
  if (save) persist();
  listeners.forEach((l) => l());
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => listeners.delete(l);
}

function getSnapshot(): State {
  load();
  return state;
}

export function useStore(): State {
  return useSyncExternalStore(subscribe, getSnapshot, () => SERVER_STATE);
}

export function getState(): State {
  load();
  return state;
}

/* ---------- actions ---------- */

export function setResume(resume: Resume) {
  // A new resume invalidates everything derived from the old one; jobs stay.
  set({ resume, rankings: {}, reports: {}, tailor: {}, decisions: {}, covers: {} });
}

export function clearAll() {
  set({ ...empty, fitBusy: {}, fitError: {} });
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    /* ignore */
  }
}

export function removeJob(id: string) {
  const omit = <T,>(o: Record<string, T>) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== id));
  set({
    jobs: state.jobs.filter((j) => j.id !== id),
    rankings: omit(state.rankings),
    reports: omit(state.reports),
    tailor: omit(state.tailor),
    decisions: omit(state.decisions),
    covers: omit(state.covers),
  });
}

/** Adds jobs (skipping ids we already have), then runs the fast rank pass. Returns the added ids. */
export async function addJobs(incoming: Job[]): Promise<string[]> {
  const known = new Set(state.jobs.map((j) => j.id));
  const fresh = incoming.filter((j) => !known.has(j.id));
  if (fresh.length) set({ jobs: [...state.jobs, ...fresh] });
  await rankAll();
  return incoming.map((j) => j.id);
}

export async function rankAll() {
  const { resume, jobs } = state;
  if (!resume || !jobs.length) return;
  try {
    const ranked = await api.rank(resume, jobs);
    set({ rankings: Object.fromEntries(ranked.map((r) => [r.job_id, r])) });
  } catch {
    /* the list still works without rank scores */
  }
}

export async function checkFit(jobId: string): Promise<void> {
  const { resume } = state;
  const job = state.jobs.find((j) => j.id === jobId);
  if (!resume || !job || state.fitBusy[jobId]) return;
  const { [jobId]: _gone, ...restErr } = state.fitError;
  void _gone;
  set({ fitBusy: { ...state.fitBusy, [jobId]: true }, fitError: restErr }, false);
  try {
    const report = await api.fitReport(resume, job);
    set({ reports: { ...state.reports, [jobId]: report } });
  } catch (e) {
    set({ fitError: { ...state.fitError, [jobId]: errMsg(e) } }, false);
  } finally {
    const { [jobId]: _b, ...rest } = state.fitBusy;
    void _b;
    set({ fitBusy: rest }, false);
  }
}

export async function checkFitAll() {
  const todo = state.jobs.filter((j) => !state.reports[j.id]);
  // Two at a time keeps the server (and the LLM quota) calm.
  const queue = [...todo];
  const worker = async () => {
    for (let j = queue.shift(); j; j = queue.shift()) await checkFit(j.id);
  };
  await Promise.all([worker(), worker()]);
}

export function setTailor(jobId: string, result: TailorResult) {
  set({
    tailor: { ...state.tailor, [jobId]: result },
    decisions: { ...state.decisions, [jobId]: {} },
  });
}

export function setDecision(jobId: string, bulletId: string, d: Decision | null) {
  const cur = { ...(state.decisions[jobId] ?? {}) };
  if (d) cur[bulletId] = d;
  else delete cur[bulletId];
  set({ decisions: { ...state.decisions, [jobId]: cur } });
}

export function acceptAllClean(jobId: string) {
  const result = state.tailor[jobId];
  if (!result) return;
  const cur = { ...(state.decisions[jobId] ?? {}) };
  for (const b of result.bullets) if (b.flags.length === 0 && cur[b.id] !== "rejected") cur[b.id] = "accepted";
  set({ decisions: { ...state.decisions, [jobId]: cur } });
}

export function setCover(jobId: string, cover: CoverLetter) {
  set({ covers: { ...state.covers, [jobId]: cover } });
}

let healthAsked = false;
export async function loadHealth() {
  if (healthAsked) return;
  healthAsked = true;
  try {
    const h = await api.health();
    set({ llm: h.llm }, false);
  } catch {
    healthAsked = false; // leave llm unknown; try again next load
  }
}

/** For AI actions: an llm_unavailable error flips the app into the no-AI state and returns null (no error to show). */
export function aiErr(e: unknown): string | null {
  if (e instanceof api.ApiError && e.llmUnavailable) {
    set({ llm: false }, false);
    return null;
  }
  return errMsg(e);
}

export function errMsg(e: unknown): string {
  if (e instanceof Error) return e.message;
  return "Something went wrong. Try again.";
}

/* ---------- derived helpers ---------- */

export function sortedJobs(s: State): Job[] {
  const score = (j: Job) => s.reports[j.id]?.fit_score ?? s.rankings[j.id]?.final_score ?? -1;
  return [...s.jobs].sort((a, b) => score(b) - score(a));
}
