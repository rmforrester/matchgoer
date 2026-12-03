"use client";

import { useEffect, useState } from "react";
import { ticketVisibleOnMatchday } from "../../lib/fixture-ticket-visibility";
import { officialChannelLinks, type OfficialChannels } from "../../lib/official-channels";
import FixtureTickets from "./FixtureTickets";
import { ticketSources, type OfficialTicket } from "../../lib/ticket-sources";

type TicketAction = OfficialTicket;
type Props = { fixtureId?: number; fixtureDate?: string | null; venueTimezone?: string | null; ticketAction?: TicketAction | null; channels?: OfficialChannels | null; teamName: string; ticketGuidance?: { label: string; message: string; source_label: string } | null };

function ActionIcon({ kind }: { kind: "ticket" | "website" | "instagram" }) {
  // The existing UI uses inline SVG; no icon dependency is needed.
  return <svg aria-hidden="true" className="h-5 w-5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
    {kind === "ticket" ? <><path d="M3 7h18v4a2 2 0 0 0 0 4v2H3v-2a2 2 0 0 0 0-4V7Z" /><path d="M15 7v2m0 3v1m0 3v1" /></> : kind === "website" ? <><circle cx="12" cy="12" r="9" /><ellipse cx="12" cy="12" rx="4" ry="9" /><path d="M3 12h18" /></> : <><rect x="3" y="3" width="18" height="18" rx="5" /><circle cx="12" cy="12" r="4" /><circle cx="17.5" cy="6.5" r=".8" fill="currentColor" stroke="none" /></>}
  </svg>;
}

export default function FixtureOfficialActions({ fixtureId, ticketAction, channels, teamName, ticketGuidance, fixtureDate, venueTimezone }: Props) {
  // Start hidden during SSR/hydration; refresh on return and at calendar-minute boundaries (including venue midnight).
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    let clock: number;
    const refresh = () => {
      window.clearTimeout(clock);
      setNow(new Date());
      clock = window.setTimeout(refresh, 60_000 - Date.now() % 60_000);
    };
    refresh();
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => { window.clearTimeout(clock); window.removeEventListener("focus", refresh); document.removeEventListener("visibilitychange", refresh); };
  }, []);
  const visibleTicket = ticketAction?.label.trim().toLowerCase() === "buy tickets"
    ? (now && ticketVisibleOnMatchday(fixtureDate, venueTimezone, now) ? ticketAction : null)
    : ticketAction;
  const sources = ticketSources(visibleTicket, now && ticketVisibleOnMatchday(fixtureDate, venueTimezone, now) ? fixtureId : undefined);
  const links = officialChannelLinks(channels);
  if (!sources.length && !ticketGuidance && links.length === 0) return null;
  const actions = [
    ...links.map(link => ({ ...link, kind: link.label === "Club website" ? "website" as const : "instagram" as const,
      accessibleLabel: `${link.label} for ${teamName}` })),
  ];
  return <nav aria-label={`${teamName} tickets and club links`} className="mt-3 grid grid-cols-2 gap-2">
    <FixtureTickets sources={sources} teamName={teamName} />
    {!ticketAction && ticketGuidance && <div className="mg-utility-panel col-span-2 px-4 py-3 sm:px-5"><p className="mg-section-label">{ticketGuidance.label}</p><p className="mt-1 font-semibold">{ticketGuidance.message}</p></div>}
    {actions.map(action => <a key={action.kind} href={action.url} target="_blank" rel="noopener noreferrer"
      aria-label={`${action.accessibleLabel} (opens in a new tab)`}
      className={`flex min-h-12 w-full items-center justify-center gap-2 border px-2 py-3 text-xs font-extrabold uppercase transition-colors focus-visible:-outline-offset-4 sm:px-4 border-[var(--mg-green)] text-[var(--mg-green)] hover:bg-[var(--mg-paper)]`}>
      <ActionIcon kind={action.kind} /><span>{action.label}</span>
      <svg aria-hidden="true" className="h-4 w-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"><path d="M14 3h7v7m0-7L10 14M10 3H3v18h18v-7" /></svg>
    </a>)}
  </nav>;
}
