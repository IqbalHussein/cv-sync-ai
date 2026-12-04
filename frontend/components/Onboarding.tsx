"use client";

import { ResumeInput } from "./ResumeInput";

export function Onboarding() {
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-[640px] flex-col justify-center px-5 py-12">
      <p className="mb-10 text-[18px] font-semibold tracking-[-0.01em]">CVSyncAI</p>
      <h1 className="text-[32px] font-semibold leading-[1.15] tracking-[-0.02em] text-balance">See how your resume fits a job, line by line.</h1>
      <p className="mb-8 mt-3 max-w-[54ch] text-[18px] text-ink-soft">
        Start with your resume. Every fit claim points back to a line you wrote, so you can check it yourself.
      </p>
      <ResumeInput />
      <p className="mt-6 text-[13px] text-ink-soft">Your resume and saved jobs stay in this browser. Nothing is stored on the server.</p>
    </main>
  );
}
