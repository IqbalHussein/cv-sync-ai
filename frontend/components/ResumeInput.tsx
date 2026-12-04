"use client";

import { useRef, useState } from "react";
import * as api from "@/lib/api";
import { errMsg, setResume } from "@/lib/store";
import { Button, ErrorNote, Spinner } from "./ui";

/** Sheet-shaped drop zone with a paste-text alternative. Used by onboarding and "Replace resume". */
export function ResumeInput({ onDone, compact = false }: { onDone?: () => void; compact?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [pasting, setPasting] = useState(false);
  const [text, setText] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  async function submit(input: { file: File } | { text: string }) {
    setBusy(true);
    setError(null);
    try {
      const r = await api.parseResume(input);
      setResume(r);
      onDone?.();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  function onFile(f: File | undefined) {
    if (!f) return;
    if (!/\.(pdf|txt)$/i.test(f.name)) {
      setError("We can read PDF and plain text files. Save your resume as a PDF or paste the text instead.");
      return;
    }
    if (f.size > 5 * 1024 * 1024) {
      setError("That file is over 5 MB. Export a smaller PDF or paste the text instead.");
      return;
    }
    void submit({ file: f });
  }

  return (
    <div className="w-full">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          onFile(e.dataTransfer.files[0]);
        }}
        className={`sheet flex flex-col items-start justify-center gap-4 border-dashed px-8 ${
          compact ? "min-h-[180px] py-8" : "min-h-[260px] py-10"
        } ${over ? "!border-cobalt" : ""}`}
        style={over ? { borderColor: "var(--cobalt)" } : undefined}
      >
        <div className="doc">
          <p className="text-[22px] font-medium leading-snug">Drop your resume, PDF or text</p>
          <p className="mt-1 text-[16px] text-ink-soft">Up to 5 MB. We read it in your browser session and don&apos;t keep it on our server.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.txt,application/pdf,text/plain"
            className="sr-only"
            aria-label="Resume file"
            tabIndex={-1}
            onChange={(e) => onFile(e.target.files?.[0])}
          />
          <Button variant="primary" disabled={busy} onClick={() => fileRef.current?.click()}>
            {busy && !pasting ? <Spinner /> : null}
            Choose a file
          </Button>
          <Button variant="quiet" disabled={busy} onClick={() => setPasting((p) => !p)} aria-expanded={pasting}>
            {pasting ? "Hide pasted text" : "Paste text instead"}
          </Button>
        </div>
      </div>

      {pasting && (
        <div className="mt-4">
          <label htmlFor="paste-resume" className="mb-1.5 block text-[13px] font-medium text-ink-soft">
            Resume text
          </label>
          <textarea
            id="paste-resume"
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={9}
            placeholder="Paste your resume here, one line per bullet."
            className="doc w-full resize-y rounded-[6px] border border-rule bg-sheet p-3 text-[16px] placeholder:text-ink-soft/70"
          />
          <div className="mt-2">
            <Button variant="primary" disabled={busy || text.trim().length < 20} onClick={() => submit({ text })}>
              {busy ? <Spinner /> : null}
              Use this text
            </Button>
          </div>
        </div>
      )}

      {error && (
        <div className="mt-4">
          <ErrorNote>{error}</ErrorNote>
        </div>
      )}
    </div>
  );
}
