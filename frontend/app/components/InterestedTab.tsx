"use client";

import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import HistoryConfirmation from "./HistoryConfirmation";
import HistoryActionIcon from "./HistoryActionIcon";
import { PERSONAL_HISTORY_CHANGED } from "../../lib/personal-history";
import { scrollExpandedHeading } from "../../lib/navigation-scroll";
import { apiErrorMessage, emptyGuestHistory, historyLoadError } from "../../lib/api-error";
import api, { apiAssetUrl } from "../../lib/api";
import FixtureTeams from "./FixtureTeams";
import { eligibleAttendanceFixture } from "../../lib/attendance-eligibility";
import { retainedMatchMessage } from "../../lib/fixture-status";
import { GuestPersonalPage } from "./GuestExperience";
import { useAuth } from "./AuthProvider";
import TerracePhotoSubmission from "./TerracePhotoSubmission";
import { recordedPhotoAttendance, type PhotoAttendance } from "../../lib/terraces";
import { trackEvent } from "../../lib/analytics";
import { trustworthyScore, partitionMatchdays, reconcileGoingRead, type ConfirmedGoing } from "../../lib/matchdays";
import type { InterestedFixture } from "../types/interested";
import FixtureDateTime from "./FixtureDateTime";
import { type FootprintPeriod } from "../../lib/football-footprint";
import type { FootprintSummary, MyGroundFootprint } from "../types/grounds";
import type { AttendedFixture, MyGround } from "../types/grounds";

type Removal = { fixtureId: number | null; visitId: number | null; venueId: number | null; name: string };
type AttendedMatch = AttendedFixture & { venue_id: number; venue_name: string; venue_city: string | null };
type CardFixture = Pick<InterestedFixture, "fixture_id" | "fixture_date" | "home_team" | "away_team" | "home_team_badge_url" | "away_team_badge_url"> & Partial<Pick<AttendedFixture, "league_name" | "status" | "home_goals" | "away_goals">>;

const displayDate = (value: string, includeTime = false) => new Date(value).toLocaleDateString(undefined, includeTime
  ? { weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true }
  : { day: "numeric", month: "short", year: "numeric" });

function MatchdayCard({ fixture, venueName, venueCity, state, footer }: { fixture: CardFixture; venueName: string | null; venueCity: string | null; state: "upcoming" | "answer" | "attended"; footer: ReactNode }) {
  const score = state === "attended" ? trustworthyScore(fixture) : null;
  return <article className={`tt-panel min-w-0 p-4 sm:p-5 ${state === "answer" ? "border-l-4 border-l-[var(--brand-interactive)]" : ""}`}>
    <p className="text-sm font-bold uppercase tracking-[0.08em] text-[var(--tt-muted)]">{state === "attended" ? displayDate(fixture.fixture_date) : <FixtureDateTime value={fixture.fixture_date} />}{fixture.league_name ? <span className="mt-1 block">{fixture.league_name}</span> : null}</p>
    <Link href={`/fixture/${fixture.fixture_id}`} className="mt-3 block min-w-0 hover:text-[var(--brand-interactive)]">
      <FixtureTeams compact homeTeam={fixture.home_team} awayTeam={fixture.away_team} homeBadgeSrc={apiAssetUrl(fixture.home_team_badge_url)} awayBadgeSrc={apiAssetUrl(fixture.away_team_badge_url)} teamClassName="text-xl leading-tight sm:text-2xl" separatorClassName="text-xs" />
      {score && <p className="mt-2 text-center font-extrabold text-[var(--brand-interactive)]">{score}</p>}
    </Link>
    {state !== "attended" && retainedMatchMessage(fixture.status) && <p className="mt-2 text-sm text-[var(--tt-muted)]">{retainedMatchMessage(fixture.status)}</p>}
    <p className="mt-3 min-w-0 break-words text-base text-[var(--tt-muted)]">{venueName ?? "Ground to be confirmed"}{venueCity ? ` · ${venueCity}` : ""}</p><footer className="mt-2">{footer}</footer>
  </article>;
}

export default function InterestedTab() {
  const { accountKey, authenticated, loading } = useAuth();
  if (!loading && !authenticated) return <GuestPersonalPage ground={false} />;
  return <InterestedTabContent key={accountKey} />;
}

function InterestedTabContent() {
  const { email, authenticated, loading: authLoading, issue: authIssue } = useAuth();
  const historySeen = useRef(false);
  const [removal, setRemoval] = useState<Removal | null>(null);
  const [removalError, setRemovalError] = useState("");
  const [historyNotice, setHistoryNotice] = useState("");
  const [removing, setRemoving] = useState(false);
  const historyWrite = useRef(false);
  const [photoAttendances, setPhotoAttendances] = useState<PhotoAttendance[]>([]);
  const [fixtures, setFixtures] = useState<InterestedFixture[]>([]);
  const [footprint, setFootprint] = useState<FootprintSummary | null>(null);
  const [period, setPeriod] = useState<FootprintPeriod>("lifetime");
  const [attendedFixtures, setAttendedFixtures] = useState<AttendedMatch[]>([]);
  const [attendanceResolution, setAttendanceResolution] = useState<InterestedFixture | null>(null);
  const [planFeedback, setPlanFeedback] = useState<Record<number, { error: boolean; message: string; expectedGoing?: boolean }>>({});
  const requestGeneration = useRef(0);
  const active = useRef(true);
  const confirmedGoing = useRef(new Map<number, ConfirmedGoing<InterestedFixture>>());
  const savingGoing = useRef(new Set<number>());
  const focusFixture = useRef<number | null>(null);
  const [loading, setLoading] = useState(true); const [error, setError] = useState("");
  const [updatingFixtureIds, setUpdatingFixtureIds] = useState<number[]>([]); const [matchdayNow, setMatchdayNow] = useState(() => new Date());

  const loadMatchdays = useCallback(async (confirmedAttendance?: PhotoAttendance) => {
    // One bounded retry; overlapping/older loads cannot replace newer state.
    for (let attempt = 0; attempt < 2; attempt++) {
      if (!active.current || authLoading) return;
      const generation = ++requestGeneration.current;
      try {
        const session = await api.get("/session", { params: { create: false } });
        if (!active.current || generation !== requestGeneration.current) return;
        if (emptyGuestHistory(session.data, authenticated, authIssue)
          && !historySeen.current && !confirmedAttendance && !confirmedGoing.current.size) {
          setError(""); setLoading(false); return;
        }
        const [interestedResponse, groundsResponse] = await Promise.all([api.get("/interested"), api.get<MyGroundFootprint | MyGround[]>("/my-grounds", { params: { footprint: true } })]);
        if (!active.current || generation !== requestGeneration.current) return;
        const data = groundsResponse.data;
        const grounds = Array.isArray(data) ? data : data.grounds;
        setFootprint(Array.isArray(data) ? null : data.footprint);
        if (grounds.length || interestedResponse.data.length) historySeen.current = true;
        setError("");
        const ownedPhotos = recordedPhotoAttendance(grounds);
        const attendanceReadBack = !confirmedAttendance || ownedPhotos.some(visit => visit.visit_id === confirmedAttendance.visit_id);
        setPhotoAttendances(attendanceReadBack ? ownedPhotos : [...ownedPhotos, confirmedAttendance]);
        const reconciliation = reconcileGoingRead(interestedResponse.data as InterestedFixture[], confirmedGoing.current);
        setFixtures(reconciliation.rows);
        setAttendedFixtures(grounds.flatMap((ground) => ground.attended_fixtures.map((fixture) => ({ ...fixture, venue_id: ground.venue_id, venue_name: ground.venue_name, venue_city: ground.venue_city }))).sort((a, b) => new Date(b.fixture_date).getTime() - new Date(a.fixture_date).getTime()));
        setPlanFeedback(current => {
          const next = { ...current };
          for (const row of reconciliation.rows) {
            const previous = next[row.fixture_id];
            if (previous?.expectedGoing !== undefined && previous.expectedGoing !== row.going) delete next[row.fixture_id];
          }
          for (const id of reconciliation.confirmed) {
            const going = reconciliation.rows.find(row => row.fixture_id === id)?.going;
            next[id] = { error: false, expectedGoing: going, message: current[id]?.error ? "Your saved plan is up to date." : going ? "✓ You're going to this one." : "Back on your Interested list." };
          }
          for (const id of reconciliation.retry) next[id] = { error: false, message: "Your change was saved. Checking the latest plan…" };
          for (const id of reconciliation.changed) next[id] = { error: false, message: "Your saved plan has changed. Showing the latest state." };
          return next;
        });
        if (reconciliation.changed.some(id => !reconciliation.rows.some(row => row.fixture_id === id))) setError("The latest saved list no longer includes this match.");
        setLoading(false);
        if ((reconciliation.retry.length || !attendanceReadBack) && attempt === 0) continue;
        return;
      } catch (requestError) {
        if (!active.current || generation !== requestGeneration.current) return;
        const message = historyLoadError(requestError, "We couldn't refresh your matchdays. Please try again.");
        if (confirmedGoing.current.size) setPlanFeedback(current => {
          const next = { ...current };
          for (const [id, confirmation] of confirmedGoing.current) next[id] = { error: true, expectedGoing: confirmation.going, message: `Your change was saved, but we couldn't refresh it. ${message}` };
          return next;
        });
        else setError(message);
        setLoading(false);
        return;
      }
    }
  }, [authLoading, authenticated, authIssue]);

  useEffect(() => { void loadMatchdays(); }, [loadMatchdays]);
  useEffect(() => {
    const refresh = () => { if (document.visibilityState === "visible" && savingGoing.current.size === 0 && !historyWrite.current) void loadMatchdays(); };
    window.addEventListener(PERSONAL_HISTORY_CHANGED, refresh);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => { window.removeEventListener(PERSONAL_HISTORY_CHANGED, refresh); window.removeEventListener("focus", refresh); document.removeEventListener("visibilitychange", refresh); };
  }, [loadMatchdays]);
  useEffect(() => {
    const id = focusFixture.current;
    if (id === null || updatingFixtureIds.includes(id)) return;
    focusFixture.current = null;
    if (document.activeElement === document.body || document.activeElement?.id === `going-button-${id}`) document.getElementById(`going-button-${id}`)?.focus();
  }, [updatingFixtureIds]);
  useEffect(() => { const current = active; const generations = requestGeneration; current.current = true; return () => { current.current = false; generations.current++; }; }, []);
  useEffect(() => { const clock = window.setInterval(() => setMatchdayNow(new Date()), 60_000); return () => window.clearInterval(clock); }, []);
  const attendedFixtureIds = useMemo(() => new Set([...attendedFixtures.map((fixture) => fixture.fixture_id), ...photoAttendances.flatMap(visit => visit.fixture_id == null ? [] : [visit.fixture_id])]), [attendedFixtures, photoAttendances]);
  const sections = useMemo(() => partitionMatchdays(fixtures, attendedFixtureIds, matchdayNow), [fixtures, attendedFixtureIds, matchdayNow]);
  const [openSection, setOpenSection] = useState<"going" | "interested" | "awaiting" | "went" | null>(null);
  const upcomingFixtures = sections.going;
  const interestedFixtures = sections.interested;
  const unresolvedFixtures = sections.awaiting;
  const toggleGoing = async (fixture: InterestedFixture) => {
    if (savingGoing.current.has(fixture.fixture_id) || updatingFixtureIds.includes(fixture.fixture_id) || typeof fixture.going !== "boolean") return;
    savingGoing.current.add(fixture.fixture_id);
    focusFixture.current = fixture.fixture_id;
    requestGeneration.current++;
    setUpdatingFixtureIds((current) => [...current, fixture.fixture_id]); setError("");
    setPlanFeedback(current => { const next = { ...current }; delete next[fixture.fixture_id]; return next; });
    try {
      const going = !fixture.going;
      const response = await api.put(`/fixtures/${fixture.fixture_id}/going`, { going });
      if (response.data.going !== going) throw new Error("Intention was not confirmed");
      requestGeneration.current++;
      confirmedGoing.current.set(fixture.fixture_id, { fixture, going, checked: false });
      trackEvent(going ? "going_selected" : "going_removed", { surface: "matchdays" });
      setFixtures((current) => current.map((item) => item.fixture_id === fixture.fixture_id ? { ...item, going } : item));
      setPlanFeedback(current => ({ ...current, [fixture.fixture_id]: { error: false, expectedGoing: going, message: going ? "✓ You're going to this one." : "Back on your Interested list." } }));
      await loadMatchdays();
    }
    catch (requestError) { setPlanFeedback(current => ({ ...current, [fixture.fixture_id]: { error: true, message: apiErrorMessage(requestError, "We couldn't update your plan. Try again.") } })); }
    finally { savingGoing.current.delete(fixture.fixture_id); setUpdatingFixtureIds((current) => current.filter((id) => id !== fixture.fixture_id)); }
  };

  const resolveCompletedFixture = async (fixture: InterestedFixture, attended: boolean) => {
    if (updatingFixtureIds.includes(fixture.fixture_id)) return;
    setAttendanceResolution(null); setUpdatingFixtureIds((current) => [...current, fixture.fixture_id]); setFixtures((current) => current.filter((item) => item.fixture_id !== fixture.fixture_id)); setError("");
    try {
      let confirmed: PhotoAttendance | undefined;
      if (attended && !attendedFixtureIds.has(fixture.fixture_id)) {
        const response = await api.post(`/fixtures/${fixture.fixture_id}/attendance`);
        if (!active.current) return;
        if (!Number.isInteger(response.data.visit_id) || !Number.isInteger(response.data.venue_id) || response.data.fixture_id !== fixture.fixture_id) throw new Error("Attendance not confirmed");
        confirmed = { ...response.data, venue_name: fixture.venue_name || "Ground not recorded", match_date: response.data.visit_date, home_team: fixture.home_team, away_team: fixture.away_team };
        setPhotoAttendances(current => current.some(visit => visit.visit_id === confirmed?.visit_id) ? current : [...current, confirmed!]);
      }
      if (!attended) await api.delete(`/fixtures/${fixture.fixture_id}/interested`);
      if (attended) setAttendanceResolution(fixture);
      await loadMatchdays(confirmed);
    }
    catch (requestError) { setError(apiErrorMessage(requestError, "We couldn't update this matchday. Try again.")); await loadMatchdays(); }
    finally { setUpdatingFixtureIds((current) => current.filter((id) => id !== fixture.fixture_id)); }
  };

  const confirmRemoval = async () => {
    if (!removal || historyWrite.current) return;
    const target = removal;
    historyWrite.current = true; setRemoving(true); requestGeneration.current++; setRemovalError("");
    try {
      if (target.visitId !== null && target.venueId !== null) {
        const { data } = await api.delete(`/venues/${target.venueId}/visits/${target.visitId}`, { params: { check_fixture: true, expected_fixture_id: target.fixtureId } });
        if (data.visit_id !== target.visitId) throw new Error("Removal not confirmed");
      } else if (target.fixtureId !== null) {
        try { await api.delete(`/fixtures/${target.fixtureId}/interested`); }
        catch (error) { if ((error as { response?: { status?: number } }).response?.status !== 404) throw error; }
      }
      if (!active.current) return;
      if (target.fixtureId !== null) {
        confirmedGoing.current.delete(target.fixtureId);
        setFixtures(current => current.filter(fixture => fixture.fixture_id !== target.fixtureId));
        setAttendedFixtures(current => current.filter(fixture => fixture.fixture_id !== target.fixtureId));
      }
      setPhotoAttendances(current => current.filter(visit => visit.visit_id !== target.visitId));
      setRemoval(null); setHistoryNotice("Matchday removed. Your other matchdays and independently saved grounds are kept.");
      await loadMatchdays();
    } catch (requestError) { if (active.current) setRemovalError(apiErrorMessage(requestError, "Nothing was removed. Please try again.")); }
    finally { historyWrite.current = false; setRemoving(false); }
  };
  const removePlanButton = (fixture: InterestedFixture) => <button type="button" disabled={updatingFixtureIds.includes(fixture.fixture_id)} onClick={() => { setRemovalError(""); setRemoval({ fixtureId: fixture.fixture_id, visitId: null, venueId: fixture.venue_id, name: `${fixture.home_team} vs ${fixture.away_team}` }); }} className="tt-action tt-action-secondary mt-2 inline-flex min-h-11 w-full items-center justify-center gap-2 px-3 text-xs"><HistoryActionIcon action="matchday"/>Remove Matchday</button>;
  const removeRecordedButton = (visit: PhotoAttendance) => <button type="button" onClick={() => { setRemovalError(""); setRemoval({ fixtureId: visit.fixture_id, visitId: visit.visit_id, venueId: visit.venue_id, name: visit.home_team && visit.away_team ? `${visit.home_team} vs ${visit.away_team}` : visit.venue_name }); }} className="tt-action tt-action-secondary mt-2 inline-flex min-h-11 w-full items-center justify-center gap-2 px-3 text-xs"><HistoryActionIcon action="matchday"/>Remove Matchday</button>;

  const unlinkedAttendances = photoAttendances.filter(visit => !attendedFixtures.some(fixture => fixture.fixture_id === visit.fixture_id));
  const seasonIds = footprint ? new Set(footprint.season_visit_ids) : null;
  const visibleAttendance = period === "season" && seasonIds ? photoAttendances.filter(visit => seasonIds.has(visit.visit_id)) : photoAttendances;
  const visibleFixtureIds = new Set(visibleAttendance.map(visit => visit.fixture_id));
  const visibleAttended = period === "season" && seasonIds ? attendedFixtures.filter(fixture => visibleFixtureIds.has(fixture.fixture_id)) : attendedFixtures;
  const visibleUnlinked = period === "season" && seasonIds ? unlinkedAttendances.filter(visit => seasonIds.has(visit.visit_id)) : unlinkedAttendances;

  const empty = !loading && upcomingFixtures.length === 0 && interestedFixtures.length === 0 && unresolvedFixtures.length === 0 && attendedFixtures.length === 0 && photoAttendances.length === 0;
  const linkFooter = (fixtureId: number) => <Link href={`/fixture/${fixtureId}`} className="tt-action inline-flex w-full min-w-0 items-center justify-center whitespace-nowrap px-1 text-center sm:px-2">View match →</Link>;

  const planFooter = (fixture: InterestedFixture) => {
    const pending = updatingFixtureIds.includes(fixture.fixture_id);
    const feedback = planFeedback[fixture.fixture_id];
    return <div><div className={`grid gap-2 ${typeof fixture.going === "boolean" ? "grid-cols-2" : "grid-cols-1"}`}>
        {linkFooter(fixture.fixture_id)}
        {typeof fixture.going === "boolean" && <button id={`going-button-${fixture.fixture_id}`} type="button" aria-pressed={fixture.going} aria-busy={pending} aria-describedby={feedback ? `going-feedback-${fixture.fixture_id}` : undefined} disabled={pending} onClick={() => void toggleGoing(fixture)} className={`tt-going-intention min-w-0 cursor-pointer whitespace-nowrap px-2 text-center focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-interactive)] disabled:cursor-wait disabled:opacity-60 ${fixture.going
          ? "inline-flex min-h-11 items-center justify-center border-2 border-[color-mix(in_srgb,var(--tt-gold)_70%,var(--tt-ink))] bg-[color-mix(in_srgb,var(--tt-gold)_20%,var(--tt-paper))] text-xs font-extrabold uppercase text-[var(--tt-ink)]"
          : "tt-action tt-action-secondary"}`}>
          {pending ? "Saving..." : fixture.going ? <><span aria-hidden="true" className="mr-1">✓</span> Going</> : "I'm Going"}
        </button>}
    </div>{removePlanButton(fixture)}{feedback && <p id={`going-feedback-${fixture.fixture_id}`} role={feedback.error ? "alert" : "status"} className={`mt-2 text-sm font-semibold ${feedback.error ? "text-red-800" : "text-[var(--brand-interactive)]"}`}>{feedback.message}</p>}{feedback?.error && confirmedGoing.current.has(fixture.fixture_id) && <button type="button" onClick={() => void loadMatchdays()} className="min-h-11 text-sm font-bold underline">Refresh saved plan</button>}</div>;
  };

  const answerFooter = (fixture: InterestedFixture) => {
    const eligible = fixture.venue_id !== null && eligibleAttendanceFixture(fixture, fixture.venue_id, matchdayNow);
    return <div><div className="grid grid-cols-1 gap-2 sm:grid-cols-3">{eligible && <button type="button" disabled={updatingFixtureIds.includes(fixture.fixture_id)} onClick={() => void resolveCompletedFixture(fixture, true)} className="tt-action flex min-w-0 items-center justify-center px-3 text-center">Yes, I was there</button>}{removePlanButton(fixture)}<Link href={`/fixture/${fixture.fixture_id}`} className="tt-action tt-action-secondary flex min-w-0 items-center justify-center px-3 text-center">View match</Link></div></div>;
  };
  const sectionHeading = (section: "going" | "interested" | "awaiting" | "went", count: number) => <h2><button id={`${section}-heading`} type="button" aria-expanded={openSection === section} aria-controls={`${section}-content`} onClick={event => { if (openSection !== section) scrollExpandedHeading(event.currentTarget); setOpenSection(current => current === section ? null : section); }} className="tt-display flex min-h-14 w-full items-center justify-between py-3 text-left text-2xl text-[var(--brand-interactive)] focus-visible:outline-2 focus-visible:outline-offset-2"><span>{section === "awaiting" ? "DID YOU GO?" : section.toUpperCase()} ({count})</span><span aria-hidden="true">{openSection === section ? "−" : "+"}</span></button></h2>;
  return <><HistoryConfirmation open={removal !== null} title="REMOVE MATCHDAY?" label="Remove Matchday" busy={removing} error={removalError}
    description="Remove this matchday from your history?"
    onCancel={() => { if (!historyWrite.current) { setRemoval(null); setRemovalError(""); } }} onConfirm={() => void confirmRemoval()} /><main className="mx-auto max-w-6xl px-4 py-7 sm:px-6 sm:py-10">
    {historyNotice && <p role="status" className="mb-4 border-l-4 border-[var(--brand-interactive)] p-3 text-sm font-bold">{historyNotice}</p>}
    <header className="border-b-[3px] border-[var(--tt-ink)] pb-4"><h1 className="tt-display text-4xl leading-none sm:text-5xl">My Matchdays</h1><p className="mt-2 text-sm text-[var(--tt-muted)]">The occasions you&apos;re looking forward to and the matches you remember.</p><p className="mt-1 text-xs text-[var(--tt-muted)]">Times shown in your current timezone.</p></header>
    {loading && <p className="mt-8 font-semibold text-[var(--tt-muted)]">Loading your matchdays…</p>}{error && <p role="alert" className="mt-6 border-l-4 border-red-700 bg-[var(--tt-paper)] px-4 py-3 font-semibold text-red-800">{error} <button type="button" onClick={() => void loadMatchdays()} className="min-h-11 underline">Try again</button></p>}{attendanceResolution && <section role="status" className="mt-5 border border-[var(--brand-interactive)] bg-[var(--tt-paper)] p-4">
      <h2 className="tt-display text-2xl leading-none text-[var(--brand-interactive)]">✓ Matchday recorded</h2>
      <p className="mt-2 break-words font-bold">{attendanceResolution.home_team} vs {attendanceResolution.away_team}</p>
      <p className="mt-1 text-sm text-[var(--tt-muted)]">Added to your football history.</p>
      <Link href="/my-stadiums" className="mt-3 inline-flex min-h-11 items-center text-xs font-extrabold uppercase text-[var(--brand-interactive)] underline underline-offset-4">View my grounds →</Link>
    </section>}
    {!loading && <section className="border-b border-[var(--tt-rule)] mt-4" aria-labelledby="going-heading">{sectionHeading("going", upcomingFixtures.length)}<div id="going-content" hidden={openSection !== "going"} className="pb-4"><div className="mt-4 grid gap-4 md:grid-cols-2">{upcomingFixtures.map((fixture) => <MatchdayCard key={fixture.fixture_id} fixture={fixture} venueName={fixture.venue_name} venueCity={fixture.venue_city} state="upcoming" footer={planFooter(fixture)} />)}</div>{!error && upcomingFixtures.length === 0 && <p className="text-sm">No matchdays in the diary yet. Find your next one.</p>}</div></section>}
    {!loading && <section className="border-b border-[var(--tt-rule)]" aria-labelledby="interested-heading">{sectionHeading("interested", interestedFixtures.length)}<div id="interested-content" hidden={openSection !== "interested"} className="pb-4"><div className="mt-4 grid gap-4 md:grid-cols-2">{interestedFixtures.map((fixture) => <MatchdayCard key={fixture.fixture_id} fixture={fixture} venueName={fixture.venue_name} venueCity={fixture.venue_city} state="upcoming" footer={planFooter(fixture)} />)}</div>{!error && interestedFixtures.length === 0 && <p className="text-sm">Nothing on your radar yet. Find a match worth going to.</p>}</div></section>}
    {!loading && <section className="border-b border-[var(--tt-rule)]" aria-labelledby="awaiting-heading">{sectionHeading("awaiting", unresolvedFixtures.length)}<div id="awaiting-content" hidden={openSection !== "awaiting"} className="pb-4"><div className="mt-4 grid gap-4 md:grid-cols-2">{unresolvedFixtures.map((fixture) => <MatchdayCard key={fixture.fixture_id} fixture={fixture} venueName={fixture.venue_name} venueCity={fixture.venue_city} state="answer" footer={answerFooter(fixture)} />)}</div>{!error && unresolvedFixtures.length === 0 && <p className="text-sm">Nothing to look back on just yet.</p>}</div></section>}
    {!loading && <section className="border-b border-[var(--tt-rule)]" aria-labelledby="went-heading">{sectionHeading("went", visibleAttended.length + visibleUnlinked.length)}<div id="went-content" hidden={openSection !== "went"} className="pb-4"><div className="mt-3 flex gap-2" aria-label="Show attended matchdays from">{([{ key: "lifetime", label: "All Time" }, { key: "season", label: "This Season" }] as const).map(option => <button key={option.key} type="button" aria-pressed={period === option.key} onClick={() => setPeriod(option.key)} className="tt-action tt-action-secondary px-3 text-xs">{option.label}</button>)}</div>{period === "season" && !footprint && <p role="status" className="mt-2 text-xs">Season information is unavailable. Keeping your attendance visible.</p>}<div className="mt-5 grid gap-4 md:grid-cols-2">{visibleAttended.map((fixture) => <MatchdayCard key={fixture.fixture_id} fixture={fixture} venueName={fixture.venue_name} venueCity={fixture.venue_city} state="attended" footer={<>{linkFooter(fixture.fixture_id)}{photoAttendances.filter(visit => visit.fixture_id === fixture.fixture_id).map(visit => <div key={`visit-${visit.visit_id}`}>{removeRecordedButton(visit)}<TerracePhotoSubmission key={`${email}:${visit.visit_id}`} attendance={visit} /></div>)}</>} />)}</div><div className="mt-4 grid gap-4 md:grid-cols-2">{visibleUnlinked.map(visit => <article key={visit.visit_id} className="tt-panel min-w-0 p-4"><h3 className="tt-display break-words text-2xl">{visit.venue_name}</h3><p className="mt-2 text-sm">Historical matchday &middot; {visit.match_date ? visit.match_date : "Date not recorded"}</p><div key={`visit-${visit.visit_id}`}>{removeRecordedButton(visit)}<TerracePhotoSubmission key={`${email}:${visit.visit_id}`} attendance={visit} /></div></article>)}</div>{!error && visibleAttended.length === 0 && visibleUnlinked.length === 0 && <p className="text-sm">Your matchday story starts here. Record a match you&apos;ve attended.</p>}</div></section>}
    {empty && <section className="tt-panel mt-7 border-l-[8px] border-l-[var(--brand-interactive)] p-6"><p className="tt-kicker">Your matchday history starts here</p><p className="mt-2 max-w-xl text-sm leading-6 text-[var(--tt-muted)]">Shortlist a fixture, then come back after the match to remember the occasion.</p><Link href="/" className="tt-action mt-5 inline-flex items-center justify-center px-5">Find a match →</Link></section>}
  </main></>;
}
