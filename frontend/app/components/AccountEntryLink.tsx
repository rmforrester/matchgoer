"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { flushAnalytics } from "@/lib/analytics";
import { continueAfterTelemetry } from "@/lib/guest-discovery";

export default function AccountEntryLink({ href, onEntry, className, children }: { href: string; onEntry: () => void; className: string; children: ReactNode }) {
  const router = useRouter();
  return <Link href={href} className={className} onClick={event => {
    try { onEntry(); } catch { /* Optional telemetry cannot prevent navigation. */ }
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    void continueAfterTelemetry(() => router.push(href), flushAnalytics);
  }}>{children}</Link>;
}
