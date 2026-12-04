"use client";

import * as Dialog from "@radix-ui/react-dialog";
import * as Tabs from "@radix-ui/react-tabs";
import { useState } from "react";
import * as api from "@/lib/api";
import { addJobs, errMsg } from "@/lib/store";
import { Button, ErrorNote, Spinner } from "./ui";

const tabTrigger =
  "relative h-9 px-3 text-[15px] text-ink-soft transition-colors duration-150 hover:text-ink data-[state=active]:text-ink data-[state=active]:font-medium after:absolute after:inset-x-3 after:-bottom-px after:h-[2px] after:bg-transparent data-[state=active]:after:bg-cobalt-solid";

const fieldClass =
  "w-full rounded-[6px] border border-rule bg-sheet px-3 py-2 text-[15px] placeholder:text-ink-soft/70";

export function AddJobForm({ onDone, autoFocus = false }: { onDone: (ids: string[]) => void; autoFocus?: boolean }) {
  const [tab, setTab] = useState("link");
  const [link, setLink] = useState("");
  const [board, setBoard] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ ids: string[]; skipped: number } | null>(null);

  const value = tab === "link" ? link : tab === "board" ? board : text;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.importJobs(tab === "text" ? { text } : { url: (tab === "link" ? link : board).trim() });
      if (!res.jobs.length) {
        setError(
          tab === "text"
            ? "We couldn't find a job posting in that text. Paste the full posting, including the requirements."
            : "We couldn't find any postings at that link. Check the link, or paste the posting text instead.",
        );
        return;
      }
      const ids = await addJobs(res.jobs);
      if (res.jobs.length === 1 && !res.skipped) {
        onDone(ids);
      } else {
        setResult({ ids, skipped: res.skipped });
      }
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  }

  if (result) {
    return (
      <div>
        <p className="text-[15px]">
          Added {result.ids.length} {result.ids.length === 1 ? "job" : "jobs"}.
          {result.skipped > 0 && ` ${result.skipped} couldn't be read and were skipped.`}
        </p>
        <div className="mt-4">
          <Button variant="primary" onClick={() => onDone(result.ids)}>
            Done
          </Button>
        </div>
      </div>
    );
  }

  return (
    <form onSubmit={submit}>
      <Tabs.Root value={tab} onValueChange={(v) => { setTab(v); setError(null); }}>
        <Tabs.List className="mb-4 flex border-b border-rule" aria-label="How to add a job">
          <Tabs.Trigger value="link" className={tabTrigger}>Job link</Tabs.Trigger>
          <Tabs.Trigger value="board" className={tabTrigger}>Company job board</Tabs.Trigger>
          <Tabs.Trigger value="text" className={tabTrigger}>Paste text</Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="link">
          <label htmlFor="job-link" className="mb-1.5 block text-[13px] font-medium text-ink-soft">Link to one posting</label>
          <input
            id="job-link"
            type="url"
            autoFocus={autoFocus}
            value={link}
            onChange={(e) => setLink(e.target.value)}
            placeholder="https://boards.greenhouse.io/company/jobs/123456"
            className={fieldClass}
          />
          <p className="mt-1.5 text-[13px] text-ink-soft">If the page needs a login, paste the posting text instead.</p>
        </Tabs.Content>

        <Tabs.Content value="board">
          <label htmlFor="job-board" className="mb-1.5 block text-[13px] font-medium text-ink-soft">Link to a company&apos;s job board</label>
          <input
            id="job-board"
            type="url"
            value={board}
            onChange={(e) => setBoard(e.target.value)}
            placeholder="https://jobs.lever.co/company"
            className={fieldClass}
          />
          <p className="mt-1.5 text-[13px] text-ink-soft">Works with Greenhouse, Lever and Ashby boards. We add every open posting.</p>
        </Tabs.Content>

        <Tabs.Content value="text">
          <label htmlFor="job-text" className="mb-1.5 block text-[13px] font-medium text-ink-soft">Posting text</label>
          <textarea
            id="job-text"
            rows={8}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={"Job title\nCompany\n\nRequirements\n- ..."}
            className={`${fieldClass} resize-y`}
          />
          <p className="mt-1.5 text-[13px] text-ink-soft">Put the title on the first line and the company on the second.</p>
        </Tabs.Content>
      </Tabs.Root>

      {error && (
        <div className="mt-4">
          <ErrorNote>{error}</ErrorNote>
        </div>
      )}

      <div className="mt-4 flex items-center gap-3">
        <Button type="submit" variant="primary" disabled={busy || value.trim().length < (tab === "text" ? 20 : 8)}>
          {busy ? <Spinner /> : null}
          {busy ? "Adding" : "Add job"}
        </Button>
      </div>
    </form>
  );
}

export function AddJobDialog({
  children,
  onAdded,
}: {
  children: React.ReactNode;
  onAdded?: (ids: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>{children}</Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-[#0a0f1a]/50" />
        <Dialog.Content className="fixed left-1/2 top-[8vh] z-50 max-h-[84vh] w-[min(560px,calc(100vw-24px))] -translate-x-1/2 overflow-y-auto rounded-[6px] border border-rule bg-sheet p-6 shadow-[0_16px_48px_rgb(0_0_0/0.25)]">
          <div className="mb-4 flex items-start justify-between gap-4">
            <Dialog.Title className="text-[18px] font-semibold">Add job</Dialog.Title>
            <Dialog.Close className="-mr-2 -mt-1 rounded-[6px] px-2 py-1 text-[15px] text-ink-soft hover:text-ink">Close</Dialog.Close>
          </div>
          <Dialog.Description className="sr-only">Add a job by link, company job board, or pasted text.</Dialog.Description>
          <AddJobForm
            autoFocus
            onDone={(ids) => {
              setOpen(false);
              onAdded?.(ids);
            }}
          />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
