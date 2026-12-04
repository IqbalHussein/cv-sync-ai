"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { useState } from "react";
import { ResumeInput } from "@/components/ResumeInput";
import { ResumeSheet } from "@/components/ResumeSheet";
import { Button, PageHeader } from "@/components/ui";
import { clearAll, useStore } from "@/lib/store";

export default function ResumePage() {
  const s = useStore();
  const [replacing, setReplacing] = useState(false);
  const [confirm, setConfirm] = useState(false);
  if (!s.resume) return null;

  return (
    <div className="max-w-[860px]">
      <PageHeader
        title="My resume"
        sub="Stored only in this browser. The server never keeps your resume or your jobs."
      >
        <Button onClick={() => setReplacing((r) => !r)} aria-expanded={replacing}>
          {replacing ? "Keep this resume" : "Replace resume"}
        </Button>
        <Dialog.Root open={confirm} onOpenChange={setConfirm}>
          <Dialog.Trigger asChild>
            <Button variant="quiet" className="!text-gap">Clear all my data</Button>
          </Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-40 bg-[#0a0f1a]/50" />
            <Dialog.Content className="fixed left-1/2 top-[20vh] z-50 w-[min(440px,calc(100vw-24px))] -translate-x-1/2 rounded-[6px] border border-rule bg-sheet p-6 shadow-[0_16px_48px_rgb(0_0_0/0.25)]">
              <Dialog.Title className="text-[18px] font-semibold">Clear all your data?</Dialog.Title>
              <Dialog.Description className="mt-2 text-[15px] text-ink-soft">
                This removes your resume, saved jobs, fit checks, tailored bullets and cover letters from this browser. It can&apos;t be undone.
              </Dialog.Description>
              <div className="mt-5 flex justify-end gap-2">
                <Dialog.Close asChild><Button>Keep my data</Button></Dialog.Close>
                <Button
                  variant="primary"
                  className="!bg-gap"
                  onClick={() => {
                    clearAll();
                    setConfirm(false);
                  }}
                >
                  Clear everything
                </Button>
              </div>
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      </PageHeader>

      {replacing && (
        <div className="mb-6">
          <p className="mb-3 text-[15px] text-ink-soft">Replacing your resume clears the fit checks and tailored text built from the old one. Your saved jobs stay.</p>
          <ResumeInput compact onDone={() => setReplacing(false)} />
        </div>
      )}

      <ResumeSheet lines={s.resume.lines} />
    </div>
  );
}
