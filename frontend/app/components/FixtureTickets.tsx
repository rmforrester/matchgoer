"use client";

import { trackEvent } from "../../lib/analytics";
import { ticketClickParameters, type TicketSource } from "../../lib/ticket-sources";

export default function FixtureTickets({ sources, teamName }: { sources: TicketSource[]; teamName: string }) {
  if (!sources.length) return null;
  const multiple = sources.length > 1;
  const partner = sources.some(source => source.source === "ticombo");
  const actionClass = "flex min-h-12 w-full items-center justify-center gap-2 border border-[var(--mg-green)] bg-[var(--mg-green)] px-3 py-3 text-xs font-extrabold uppercase text-[var(--mg-paper-light)] hover:bg-[var(--mg-green-dark)] focus-visible:-outline-offset-4";
  const link = (source: TicketSource) => <a key={source.source} href={source.url} target="_blank" rel="noopener noreferrer"
    className={multiple ? "block min-h-12 px-3 py-3 hover:bg-[var(--mg-paper)] focus-visible:-outline-offset-4" : `${actionClass} ${source.source === "ticombo" ? "flex-col" : ""}`}
    aria-label={`${source.source === "official" ? source.label : "Ticombo ticket marketplace, partner link"} for ${teamName} (opens in a new tab)`}
    onClick={event => {
      trackEvent("ticket_click", ticketClickParameters(source));
      event.currentTarget.closest("details")?.removeAttribute("open");
    }}>
    <span className="block">{multiple && source.source === "official" ? "Official tickets" : source.label}</span>
    {(multiple || source.source === "ticombo") && <span className="block text-xs font-normal normal-case">{source.description}</span>}
  </a>;
  return <div className="col-span-2 min-w-0">
    {multiple ? <details className="relative" onToggle={event => {
      if (event.currentTarget.open) trackEvent("ticket_selector_opened", { surface: "fixture" });
    }}>
      <summary className={`${actionClass} cursor-pointer list-none`}>Get tickets <span aria-hidden="true">▾</span></summary>
      <div className="absolute left-0 right-0 top-full z-30 mt-1 grid border border-[var(--mg-green)] bg-[var(--mg-paper-light)] p-1 text-sm font-bold text-[var(--mg-green)] shadow-md" aria-label="Choose ticket source">
        {sources.map(link)}
        <p className="px-3 py-2 text-xs font-normal normal-case">Matchgoer may earn a commission from partner ticket purchases.</p>
      </div>
    </details> : link(sources[0])}
    {!multiple && partner && <p className="mt-2 text-xs text-[var(--mg-muted)]">Matchgoer may earn a commission from partner ticket purchases.</p>}
  </div>;
}
