"use client";

import * as Tooltip from "@radix-ui/react-tooltip";
import type { ButtonHTMLAttributes, ReactNode } from "react";

type Variant = "primary" | "secondary" | "quiet";

const base =
  "inline-flex items-center justify-center gap-2 rounded-[6px] px-3.5 h-9 text-[15px] font-medium transition-colors duration-150 disabled:opacity-50 whitespace-nowrap";
const variants: Record<Variant, string> = {
  primary: "bg-cobalt-solid text-white hover:brightness-110 disabled:hover:brightness-100",
  secondary: "border border-rule bg-sheet text-ink hover:border-ink-soft disabled:hover:border-rule",
  quiet: "text-cobalt hover:bg-cobalt/10 px-2.5",
};

export function btnClass(variant: Variant = "secondary", extra = "") {
  return `${base} ${variants[variant]} ${extra}`;
}

export function Button({
  variant = "secondary",
  className = "",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return <button type="button" {...rest} className={btnClass(variant, className)} />;
}

export function Spinner({ className = "" }: { className?: string }) {
  return (
    <svg className={`h-4 w-4 animate-spin ${className}`} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.25" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} aria-hidden="true" />;
}

export function ErrorNote({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 rounded-[6px] border border-gap/50 px-3.5 py-2.5 text-[15px]"
    >
      <p className="text-ink">
        <span className="font-medium text-gap">Something went wrong. </span>
        {children}
      </p>
      {action}
    </div>
  );
}

export function Notice({ children }: { children: ReactNode }) {
  return <p className="rounded-[6px] border border-rule bg-sheet px-3.5 py-2.5 text-[15px] text-ink-soft">{children}</p>;
}

export function Tip({ label, children, side = "top", off = false }: { label: ReactNode; children: ReactNode; side?: "top" | "bottom"; off?: boolean }) {
  if (off) return <>{children}</>;
  return (
    <Tooltip.Root delayDuration={150}>
      <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content
          side={side}
          sideOffset={6}
          className="z-50 max-w-[280px] rounded-[6px] border border-rule bg-sheet px-3 py-2 text-[13px] leading-snug text-ink shadow-[0_4px_16px_rgb(0_0_0/0.15)]"
        >
          {label}
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

export function PageHeader({ title, children, sub }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div>
        <h1 className="text-[24px] font-semibold leading-tight tracking-[-0.01em]">{title}</h1>
        {sub && <p className="mt-1 max-w-[62ch] text-[15px] text-pretty text-ink-soft">{sub}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  );
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="rounded-[6px] border border-dashed border-rule px-5 py-8 text-ink-soft">
      <p className="max-w-[56ch] text-[15px]">{children}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
