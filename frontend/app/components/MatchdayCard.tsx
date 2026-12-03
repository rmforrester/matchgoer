import type {ReactNode} from "react";
import Link from "next/link";
import {apiAssetUrl} from "@/lib/api";
import FixtureTeams from "./FixtureTeams";
import FixtureDateTime from "./FixtureDateTime";
import {trustworthyScore} from "@/lib/matchdays";
import {retainedMatchMessage} from "@/lib/fixture-status";
import type {InterestedFixture} from "../types/interested";
import type {AttendedFixture} from "../types/grounds";
type CardFixture = Pick<InterestedFixture, "fixture_id" | "fixture_date" | "home_team" | "away_team" | "home_team_badge_url" | "away_team_badge_url"> & Partial<Pick<AttendedFixture, "league_name" | "status" | "home_goals" | "away_goals">>;
const displayDate=(value:string)=>new Date(value).toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric"});
export default function MatchdayCard({ fixture, venueName, venueCity, state, footer, badge }: { fixture: CardFixture; venueName: string | null; venueCity: string | null; state: "upcoming" | "answer" | "attended"; footer: ReactNode; badge?: ReactNode }) {
  const score = state === "attended" ? trustworthyScore(fixture) : null;
  return <article className={`tt-panel min-w-0 p-4 sm:p-5 ${state === "answer" ? "border-l-4 border-l-[var(--brand-interactive)]" : ""}`}>
    <p className="text-sm font-bold uppercase tracking-[0.08em] text-[var(--tt-muted)]">{state === "attended" ? displayDate(fixture.fixture_date) : <FixtureDateTime value={fixture.fixture_date} />}{fixture.league_name ? <span className="mt-1 block">{fixture.league_name}</span> : null}</p>
    {badge && <div className="mt-2">{badge}</div>}
    <Link href={`/fixture/${fixture.fixture_id}`} className="mt-3 block min-w-0 hover:text-[var(--brand-interactive)]">
      <FixtureTeams compact homeTeam={fixture.home_team} awayTeam={fixture.away_team} homeBadgeSrc={apiAssetUrl(fixture.home_team_badge_url)} awayBadgeSrc={apiAssetUrl(fixture.away_team_badge_url)} teamClassName="text-xl leading-tight sm:text-2xl" separatorClassName="text-xs" />
      {score && <p className="mt-2 text-center font-extrabold text-[var(--brand-interactive)]">{score}</p>}
    </Link>
    {state !== "attended" && retainedMatchMessage(fixture.status) && <p className="mt-2 text-sm text-[var(--tt-muted)]">{retainedMatchMessage(fixture.status)}</p>}
    <p className="mt-3 min-w-0 break-words text-base text-[var(--tt-muted)]">{venueName ?? "Ground to be confirmed"}{venueCity ? ` · ${venueCity}` : ""}</p><footer className="mt-2">{footer}</footer>
  </article>;
}

