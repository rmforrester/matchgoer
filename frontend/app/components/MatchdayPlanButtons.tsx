import type {ButtonHTMLAttributes} from "react";
import HistoryActionIcon from "./HistoryActionIcon";

type IntentionProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "className" | "aria-pressed"> & {selected:boolean};

/** Shared presentation only. Each caller keeps its own persistence handlers. */
export function MatchdayIntentionButton({selected,children,...props}:IntentionProps){
 return <button type="button" {...props} aria-pressed={selected} className={`tt-going-intention min-w-0 cursor-pointer whitespace-nowrap px-2 text-center focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-interactive)] disabled:cursor-wait disabled:opacity-60 ${selected
  ? "inline-flex min-h-11 items-center justify-center border-2 border-[color-mix(in_srgb,var(--tt-gold)_70%,var(--tt-ink))] bg-[color-mix(in_srgb,var(--tt-gold)_20%,var(--tt-paper))] text-xs font-extrabold uppercase text-[var(--tt-ink)]"
  : "tt-action tt-action-secondary"}`}>{children}</button>;
}

export function MatchdayRemoveButton(props:Omit<ButtonHTMLAttributes<HTMLButtonElement>,"className"|"children">){
 return <button type="button" {...props} className="tt-action tt-action-secondary mt-2 inline-flex min-h-11 w-full items-center justify-center gap-2 px-3 text-xs"><HistoryActionIcon action="matchday"/>Remove Matchday</button>;
}
