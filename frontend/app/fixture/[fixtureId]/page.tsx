"use client";

import FixtureDateTime from "../../components/FixtureDateTime";
import { formatKickoffTime } from "../../../lib/fixture-format";

import Link from "next/link";
import { use, useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import axios from "axios";
import api, { apiAssetUrl } from "../../../lib/api";
import { canRecordCompletedFixture, retainedMatchMessage, fixtureHasFinishedForSocial, fixtureKickoffConfirmed, fixtureStatusGroup, fixtureStatusLabel } from "../../../lib/fixture-status";
import { useAuth } from "../../components/AuthProvider";
import { GuestFixtureNudge } from "../../components/GuestExperience";
import { useGuestPlans } from "@/app/components/useGuestPlans";
import { PERSONAL_HISTORY_CHANGED } from "@/lib/personal-history";
import { requestAccountGate } from "@/lib/guest-discovery";
import AccountConversionPrompt from "../../components/AccountConversionPrompt";
import FixtureTeams from "../../components/FixtureTeams";
import { accountRoute } from "@/lib/auth-flow";
import { hasPendingAuthAction, parsePendingWhosGoingAction, pendingWhosGoingReturnTo } from "@/lib/pending-auth-action";
import { applyPendingWhosGoing, clearPendingWhosGoing, loadPendingWhosGoing } from "@/lib/account-conversion-checkpoint";
import FixtureKnow from "../../components/FixtureKnow";
import { type FixtureKnow as FixtureKnowData } from "../../../lib/know-v1";
import FixtureDirections from "../../components/FixtureDirections";
import FixtureOfficialActions from "../../components/FixtureOfficialActions";
import type { OfficialChannels } from "../../../lib/official-channels";
import { trackEvent } from "../../../lib/analytics";
import AnalyticsExposure from "../../components/AnalyticsExposure";
import FixturePhotoSharing from "../../components/FixturePhotoSharing";
import MatchdayHighlights, { type MatchdayHighlightsData } from "../../components/MatchdayHighlights";

type BoardPost = {
  post_id: number; parent_post_id: number | null; body: string; deleted: boolean;
  can_delete: boolean; can_report: boolean; created_at: string;
  author: { username: string | null; display_name: string; supported_club: string | null };
  replies?: BoardPost[];
};

type DecisionReason = {
  key: string; emoji: string; label: string; explanation: string; importance: string;
};

type SocialFixture = {
  matchday_highlights?: MatchdayHighlightsData | null;
  fixture: { fixture_id: number; fixture_date: string; venue_timezone?: string | null; home_team: string; home_team_id: number | null; home_team_badge_url: string | null; away_team: string; away_team_id: number | null; away_team_badge_url: string | null; league_name: string; venue_id: number | null; venue_name: string | null; venue_city: string | null; status: string | null; home_goals: number | null; away_goals: number | null };
  terrace_rating: number | null; recommend_percentage: number | null;
  decision_reasons: DecisionReason[]; highlight_eligible: boolean;
  ticket_action: { label: string; url: string; source_label: string } | null;
  official_channels?: OfficialChannels | null;
  ticket_guidance: { label: string; message: string; source_label: string } | null;
  interested: boolean; going?: boolean; open_to_meet: boolean; open_to_meet_count: number;
  profile: { username: string | null; display_name: string; supported_club: string | null } | null;
  own_review: { review_id: number; fixture_id: number | null; state: "blank" | "partial" | "completed"; completed: boolean } | null;
  own_attendance: { attended: boolean; visit_id: number | null; venue_id?: number; visit_date?: string | null };
  board_closed: boolean; posts: BoardPost[];
};

type FixturePageProps = { params: Promise<{ fixtureId: string }>; searchParams: Promise<Record<string, string | string[] | undefined>> };

export default function FixturePage(props: FixturePageProps) {
  const { accountKey } = useAuth();
  const { fixtureId } = use(props.params);
  return <FixturePageContent key={`${accountKey}:${fixtureId}`} {...props} />;
}

function FixturePageContent({ params, searchParams }: FixturePageProps) {
  const { authenticated, loading: authLoading } = useAuth();
  const boardEnabled = process.env.NEXT_PUBLIC_NATIVE_AUTH !== "true";
  const { fixtureId } = use(params);
  const pendingSearchParams = use(searchParams);
  const guestPlans = useGuestPlans();
  const guestPlan = !authenticated ? guestPlans.find(p=>p.fixtureId===Number(fixtureId)) : undefined;
  const router = useRouter();
  const [data, setData] = useState<SocialFixture | null>(null);
  const interested = authenticated ? !!data?.interested : !!guestPlan;
  const going = authenticated ? !!data?.going : guestPlan?.status === "going";
  const [error, setError] = useState("");
  const [body, setBody] = useState("");
  const [replyingTo, setReplyingTo] = useState<number | null>(null);
  const [isAnonymous, setIsAnonymous] = useState(true);
  const [accountPrompt, setAccountPrompt] = useState<"interested" | "mate" | "board" | null>(null);
  const [saving, setSaving] = useState(false);
  const [know, setKnow] = useState<FixtureKnowData | null>(null);
  const [reporting, setReporting] = useState<number | null>(null);
  const [reportReason, setReportReason] = useState("other");
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const attendanceWriting = useRef(false);
  const attendanceHeading = useRef<HTMLHeadingElement>(null);
  const active = useRef(true);
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);

  const recordAttendance = async () => {
    if (!authenticated) { requestAccountGate("ground", `/fixture/${fixtureId}`); return; }
    if (!data || data.own_attendance.attended || attendanceWriting.current || saving || !canRecordCompletedFixture(data.fixture.status, data.fixture.venue_id)) return;
    attendanceWriting.current = true; setSaving(true); setError("");
    try {
      const response = await api.post(`/fixtures/${fixtureId}/attendance`);
      if (!active.current) return;
      const visit = response.data;
      if (!Number.isInteger(visit.visit_id) || visit.visit_id <= 0 || visit.fixture_id !== data.fixture.fixture_id || visit.venue_id !== data.fixture.venue_id) throw new Error("Attendance not confirmed");
      setData(current => current ? { ...current, own_attendance: { attended: true, visit_id: visit.visit_id, venue_id: visit.venue_id, visit_date: visit.visit_date } } : current);
      requestAnimationFrame(() => { if (active.current) attendanceHeading.current?.focus(); });
    } catch {
      if (active.current) setError("We couldn't record this matchday. Try again.");
    } finally {
      attendanceWriting.current = false;
      if (active.current) setSaving(false);
    }
  };
  const pendingActionStarted = useRef(false);

  const load = useCallback(
    () => api.get<SocialFixture>(`/fixtures/${fixtureId}/social`).then((response) => {
      setData(response.data);
      return response.data;
    }),
    [fixtureId]
  );

  useEffect(()=>{const refresh=()=>{if(authenticated)void load().catch(()=>{});};window.addEventListener(PERSONAL_HISTORY_CHANGED,refresh);return()=>window.removeEventListener(PERSONAL_HISTORY_CHANGED,refresh);},[authenticated,load]);

  const requestMessage = (requestError: unknown, fallback: string) => {
    if (!axios.isAxiosError(requestError)) return fallback;
    const detail = requestError.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") return detail.message;
    return fallback;
  };

  useEffect(() => {
    api.get("/session", { params: { create: false } }).then((response) => {
      setIsAnonymous(response.data.anonymous !== false);
      return load();
    }).catch(() => setError("We couldn't load this match. Try again."));
  }, [load]);

  useEffect(() => {
    const recordView = () => { if (data && !authLoading) trackEvent("fixture_view", { surface: "fixture", account_state: authenticated ? "registered" : "guest" }, "loaded"); };
    recordView();
    window.addEventListener("matchgoer-analytics-ready", recordView);
    return () => window.removeEventListener("matchgoer-analytics-ready", recordView);
  }, [data, authLoading, authenticated]);

  useEffect(() => {
    if (!data) return;
    api.get<FixtureKnowData>(`/fixtures/${fixtureId}/know`)
      .then((response) => setKnow(response.data))
      .catch(() => setKnow(null));
  }, [data, fixtureId]);

  useEffect(() => {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(pendingSearchParams)) {
      if (typeof value === "string") params.set(key, value);
    }
    const numericFixtureId = Number(fixtureId);
    const hasUrlAction = hasPendingAuthAction(params);
    const pending = (hasUrlAction ? parsePendingWhosGoingAction(params, numericFixtureId) : null)
      ?? loadPendingWhosGoing(numericFixtureId);
    if ((!hasUrlAction && !pending) || pendingActionStarted.current) return;
    if (!pending) {
      pendingActionStarted.current = true;
      window.setTimeout(() => setError("Your saved Who's Going action expired or could not be verified. Use the button below to try again."), 0);
      router.replace(`/fixture/${fixtureId}`);
      return;
    }
    if (!data || isAnonymous || !data.profile?.display_name?.trim()) return;

    pendingActionStarted.current = true;
    void applyPendingWhosGoing(
      pending,
      (pendingFixtureId) => api.put(`/fixtures/${pendingFixtureId}/open-to-meet`, { open_to_meet: true }).then((response) => response.data),
      load,
    )
      .then(() => {
        clearPendingWhosGoing();
        router.replace(`/fixture/${fixtureId}`);
      })
      .catch((requestError) => setError(requestMessage(requestError, "Your account is ready, but we couldn't enable Who's Going. Try the button again.")))
      ;
  }, [data, fixtureId, isAnonymous, load, pendingSearchParams, router]);

  const toggleInterested = async () => {
    if (!authenticated) { requestAccountGate("interested", `/fixture/${fixtureId}`); return; }
    if (!data || saving) return;
    setSaving(true); setError("");
    try {
      if (data.interested) await api.delete(`/fixtures/${fixtureId}/interested`);
      else {
        await api.post(`/fixtures/${fixtureId}/interested`);
        trackEvent("fixture_saved", { surface: "fixture" });
        if (isAnonymous) setAccountPrompt("interested");
      }
      await load();
    } catch { setError("We couldn't update Interested. Try again."); }
    finally { setSaving(false); }
  };

  const toggleGoing = async () => {
    if (!authenticated) { requestAccountGate("going", `/fixture/${fixtureId}`); return; }
    if (!data || saving) return;
    const next = !data.going;
    setSaving(true); setError("");
    try {
      if (!data.interested) await api.post(`/fixtures/${fixtureId}/interested`);
      const response = await api.put(`/fixtures/${fixtureId}/going`, { going: next });
      if (response.data.going !== next) throw new Error("Plan not confirmed");
      await load();
      trackEvent(next ? "going_selected" : "going_removed", { surface: "matchdays" });
    } catch {
      await load().catch(() => undefined);
      setError("We couldn't confirm your Going choice. Check My Matchdays and try again.");
    } finally { setSaving(false); }
  };

  const toggleMeeting = async () => {
    if (!data || saving) return;
    if (isAnonymous && !data.open_to_meet) { setAccountPrompt("mate"); return; }
    if (!data.profile?.display_name?.trim()) { router.push(accountRoute("/account/onboarding", `/fixture/${fixtureId}`)); return; }
    setSaving(true); setError("");
    try {
      const response = await api.put(`/fixtures/${fixtureId}/open-to-meet`, { open_to_meet: !data.open_to_meet });
      setData((current) => current ? { ...current, interested: response.data.interested, open_to_meet: response.data.open_to_meet, open_to_meet_count: response.data.open_to_meet_count } : current);
    } catch (requestError) { setError(requestMessage(requestError, "We couldn't update Who's Going. Try again.")); }
    finally { setSaving(false); }
  };

  const postMessage = async () => {
    if (!boardEnabled) return;
    const trimmed = body.trim();
    if (!trimmed || trimmed.length > 500) { setError("Message must be 1 to 500 characters."); return; }
    setSaving(true); setError("");
    try {
      await api.post(`/fixtures/${fixtureId}/board/posts`, { body: trimmed, parent_post_id: replyingTo });
      setBody(""); setReplyingTo(null); await load();
    } catch (requestError: unknown) { setError(requestMessage(requestError, "We couldn't post that. Try again.")); }
    finally { setSaving(false); }
  };

  const submitPost = async () => {
    if (!boardEnabled) return;
    if (isAnonymous) { setAccountPrompt("board"); return; }
    if (!data?.profile?.display_name?.trim()) { router.push(accountRoute("/account/onboarding", `/fixture/${fixtureId}`)); return; }
    await postMessage();
  };

  const startReply = (postId: number) => {
    if (!boardEnabled) return;
    if (isAnonymous) { setAccountPrompt("board"); return; }
    if (!data?.profile?.display_name?.trim()) { router.push(accountRoute("/account/onboarding", `/fixture/${fixtureId}`)); return; }
    setReplyingTo(postId);
    requestAnimationFrame(() => composerRef.current?.focus());
  };

  const deletePost = async (postId: number) => { if (!boardEnabled) return; await api.delete(`/board/posts/${postId}`); await load(); };
  const reportPost = async (postId: number) => {
    if (!boardEnabled) return;
    try { await api.post(`/board/posts/${postId}/reports`, { reason: reportReason }); setReporting(null); }
    catch (requestError: unknown) { setError(requestMessage(requestError, "We couldn't report that post. Try again.")); }
  };

  if (!data) return <main className="mx-auto w-full max-w-5xl p-4 sm:p-6"><p className="tt-kicker">01 / Match</p><p className="mt-3 font-semibold" role={error ? "alert" : undefined}>{error || "Loading fixture…"}</p></main>;
  const kickoff = new Date(data.fixture.fixture_date);
  const statusGroup = fixtureStatusGroup(data.fixture.status);
  const confirmedKickoff = fixtureKickoffConfirmed(data.fixture.status, data.fixture.fixture_date);
  const decisionReasons = data.decision_reasons ?? [];
  const hasDecisionReasons = decisionReasons.length > 0;
  const completed = statusGroup === "finished";
  const finishedForSocial = fixtureHasFinishedForSocial(data.fixture.status, data.board_closed);
  const hasResult = completed && data.fixture.home_goals !== null && data.fixture.away_goals !== null;
  const renderPost = (post: BoardPost, reply = false) => (
    <article key={post.post_id} className={`${reply ? "ml-3 border-l-2 border-[var(--mg-green)] pl-4 sm:ml-6" : "border-t border-[var(--mg-rule)] py-5"} min-w-0`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs uppercase tracking-[0.08em]">
        <strong className="min-w-0 break-words text-[var(--brand-interactive)]">{post.author.display_name}</strong><time className="text-[var(--tt-muted)]">{new Date(post.created_at).toLocaleString()}</time>
      </div>
      {post.author.supported_club && <p className="mt-1 text-xs text-[var(--tt-muted)]">Supports {post.author.supported_club}</p>}
      <p className={`mt-3 whitespace-pre-wrap break-words leading-7 ${post.deleted ? "italic text-[var(--tt-muted)]" : ""}`}>{post.body}</p>
      {!post.deleted && <div className="mt-3 flex flex-wrap gap-4 text-xs font-extrabold uppercase tracking-[0.08em]">
        {!reply && !data.board_closed && <button type="button" onClick={() => startReply(post.post_id)} className="min-h-11 text-[var(--brand-interactive)] underline decoration-2 underline-offset-4">Reply</button>}
        {post.can_delete && <button type="button" onClick={() => deletePost(post.post_id)} className="min-h-11 underline decoration-2 underline-offset-4">Delete</button>}
        {post.can_report && <button type="button" onClick={() => setReporting(post.post_id)} className="min-h-11 underline decoration-2 underline-offset-4">Report</button>}
      </div>}
      {reporting === post.post_id && <div className="mt-2 flex flex-col gap-2 sm:flex-row"><label className="sr-only" htmlFor={`report-reason-${post.post_id}`}>Report reason</label><select id={`report-reason-${post.post_id}`} value={reportReason} onChange={(e) => setReportReason(e.target.value)} className="tt-control px-3"><option value="harassment">Harassment</option><option value="spam">Spam</option><option value="unsafe_meetup">Unsafe meetup behavior</option><option value="offensive">Offensive content</option><option value="other">Other</option></select><button type="button" onClick={() => reportPost(post.post_id)} className="mg-primary-action px-4">Submit report</button></div>}
      {post.replies?.map((item) => <div className="mt-3" key={item.post_id}>{renderPost(item, true)}</div>)}
    </article>
  );

  return <main className="mx-auto w-full min-w-0 max-w-6xl px-4 py-5 sm:px-6 sm:py-7 lg:px-8">
    <section aria-labelledby="fixture-heading" className="border border-[var(--mg-ink)] bg-[var(--mg-paper-light)] p-3 sm:p-5">
      <p className="mg-section-label">01 / Match · {data.fixture.league_name}</p>
      <div className="mt-3 grid min-w-0 gap-4">
        <div className="min-w-0">
          <h1 id="fixture-heading" className="sr-only">{data.fixture.home_team} versus {data.fixture.away_team}</h1>
          <FixtureTeams homeTeam={data.fixture.home_team} awayTeam={data.fixture.away_team} homeBadgeSrc={apiAssetUrl(data.fixture.home_team_badge_url)} awayBadgeSrc={apiAssetUrl(data.fixture.away_team_badge_url)} compact className="w-full" teamClassName="text-[clamp(1.5rem,4vw,2.75rem)] leading-[1.05]" badgeClassName="h-12 w-12" separatorClassName="text-xs tracking-[0.12em]" />
          {hasResult && <p className="mg-display-section mt-6 text-[var(--mg-green)]" aria-label={`Final score ${data.fixture.home_goals} to ${data.fixture.away_goals}`}>{data.fixture.home_goals}–{data.fixture.away_goals}</p>}
          {hasResult && <MatchdayHighlights data={data.matchday_highlights} homeTeam={data.fixture.home_team} awayTeam={data.fixture.away_team} />}
        </div>
        <dl className="grid grid-cols-1 gap-x-4 gap-y-3 border-t border-[var(--mg-rule)] pt-3 text-sm sm:grid-cols-2">
          <div className="min-w-0"><dt className="mg-meta font-bold">Date</dt><dd className="mt-0.5 min-w-0 font-bold [overflow-wrap:anywhere] [&_span]:whitespace-normal">{confirmedKickoff ? <FixtureDateTime value={data.fixture.fixture_date} dateOnly long /> : "To be confirmed"}</dd></div>
          <div className="min-w-0"><dt className="mg-meta font-bold">Your timezone</dt><dd className="mt-0.5 min-w-0 font-bold [overflow-wrap:anywhere]">{confirmedKickoff ? formatKickoffTime(kickoff, { timeZoneName: "short" }) : "Kick-off to be confirmed"}</dd></div>
          {((statusGroup !== "upcoming" && !completed) || !confirmedKickoff) && <div><dt className="mg-meta font-bold">Status</dt><dd className="mt-0.5 font-bold">{!confirmedKickoff && statusGroup === "upcoming" ? "Kick-off to be confirmed" : fixtureStatusLabel(data.fixture.status)}</dd></div>}
          <div className="col-span-full"><dt className="mg-meta font-bold">Ground</dt><dd className="mt-0.5 flex min-w-0 flex-wrap items-baseline justify-between gap-2 font-bold"><span className="min-w-0 grow basis-[10rem] break-words">{data.fixture.venue_name || "Ground to be confirmed"}{data.fixture.venue_city ? ` · ${data.fixture.venue_city}` : ""}</span><FixtureDirections venueId={data.fixture.venue_id} /></dd></div>
        </dl>
      </div>
    </section>

    <GuestFixtureNudge fixtureId={Number(fixtureId)} />
    <AccountConversionPrompt open={accountPrompt !== null} kind={accountPrompt ?? "interested"} onDismiss={() => setAccountPrompt(null)} returnTo={accountPrompt === "mate" ? pendingWhosGoingReturnTo(Number(fixtureId)) : `/fixture/${fixtureId}`} />
    {error && <p role="alert" className="mt-4 border-l-4 border-red-700 bg-[var(--tt-paper)] px-4 py-3 font-semibold text-red-800">{error}</p>}

    <FixtureOfficialActions fixtureId={data.fixture.fixture_id} ticketAction={data.ticket_action} fixtureDate={data.fixture.fixture_date} venueTimezone={data.fixture.venue_timezone} channels={data.official_channels} teamName={data.fixture.home_team} ticketGuidance={data.ticket_guidance} />

    {hasDecisionReasons && <section className="mg-editorial-rule mt-6 pt-3" aria-labelledby="why-this-match-heading"><AnalyticsExposure section="decide">
      <p className="mg-section-label">02 / Why this match</p>
      <div className="mg-editorial-accent mt-3 bg-[var(--mg-paper-light)] px-4 py-4 sm:px-5 lg:grid lg:grid-cols-[minmax(0,1.35fr)_minmax(16rem,0.65fr)] lg:gap-10">
        <div>
          <h2 id="why-this-match-heading" className="mg-display-section text-[var(--mg-green)]">{decisionReasons[0].label}</h2>
          <p className="mg-body mt-3 max-w-3xl">{decisionReasons[0].explanation}</p>
        </div>
        {decisionReasons.length > 1 && <div><p className="mg-section-label mt-3 lg:mt-0">Also worth knowing</p><ul className="mt-4 divide-y divide-[var(--mg-rule)] border-t border-[var(--mg-rule)] lg:mt-0 lg:border-l lg:border-t-0 lg:pl-7">
          {decisionReasons.slice(1).map((reason) => <li key={`${reason.key}-${reason.label}`} className="py-3 first:pt-0"><strong className="block text-sm font-extrabold">{reason.label}</strong><span className="mg-body mt-1 block text-[var(--mg-muted)]">{reason.explanation}</span></li>)}
        </ul></div>}
        <div className="mt-4 flex flex-wrap gap-1.5 lg:col-span-2">{decisionReasons.map((reason) => <span key={`tag-${reason.key}-${reason.label}`} className="mg-reason-stamp bg-[var(--mg-paper)]">{reason.label}</span>)}</div>
      </div>
    </AnalyticsExposure></section>}

    {know && <AnalyticsExposure section="know"><FixtureKnow know={know} teamName={data.fixture.home_team} /></AnalyticsExposure>}

    {data.fixture.venue_id && <section className="mg-editorial-rule mt-5 pt-3" aria-labelledby="ground-heading">
      <p className="mg-section-label">05 / The ground</p>
      <div className="mt-2 grid gap-1 border-b border-[var(--mg-rule)] pb-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
        <div className="min-w-0"><h2 id="ground-heading" className="tt-display text-[clamp(1.25rem,2.5vw,1.65rem)] font-extrabold uppercase leading-[1.1] break-words">{data.fixture.venue_name || "The ground"}</h2>{data.fixture.venue_city && <p className="mt-1 text-xs leading-5 text-[var(--tt-muted)]">{data.fixture.venue_city}</p>}</div>
        <Link href={`/venue/${data.fixture.venue_id}${data.fixture.home_team_id ? `?teamId=${data.fixture.home_team_id}` : ""}`} className="mg-tertiary-action inline-flex items-center">Explore the ground →</Link>
      </div>
      {(data.terrace_rating !== null || data.recommend_percentage !== null) && <details className="mt-2 text-xs text-[var(--tt-muted)]"><summary className="cursor-pointer font-bold uppercase tracking-[0.08em]">Community ground ratings</summary><div className="mt-2 flex flex-wrap gap-x-6 gap-y-2">{data.terrace_rating !== null && <span>★ {data.terrace_rating.toFixed(1)} Terrace Rating</span>}{data.recommend_percentage !== null && <span>{Math.round(data.recommend_percentage)}% recommended</span>}</div></details>}
    </section>}

    {(statusGroup === "cancelled" || (statusGroup === "postponed" && finishedForSocial)) ? <section className="mg-editorial-rule mt-6 pt-3" aria-labelledby="matchday-heading"><p className="mg-section-label">06 / Your matchday</p><h2 id="matchday-heading" className="mg-display-section mt-2">Your matchday</h2><p className="mg-body mt-3 max-w-2xl text-[var(--mg-muted)]">{retainedMatchMessage(data.fixture.status, data.interested)}</p>{(data.interested || statusGroup === "postponed") && <button type="button" disabled={saving} onClick={toggleInterested} className="mg-secondary-action mt-4 px-5">{!authenticated ? interested ? "INTERESTED ✓" : "INTERESTED" : data.interested ? "REMOVE FROM MY MATCHDAYS" : "ADD TO MY MATCHDAYS"}</button>}</section> : !finishedForSocial ? <section className="mg-editorial-rule mt-6 pt-3" aria-labelledby="matchday-heading">
      <div>
        <p className="mg-section-label">06 / Your matchday</p>
        <h2 id="matchday-heading" className="mg-display-section mt-2">Your matchday</h2>
        {statusGroup === "postponed" && <p className="mt-3 text-[var(--tt-muted)]">{retainedMatchMessage(data.fixture.status, data.interested)}</p>}
        <div className={`mt-5 grid gap-3 ${boardEnabled ? "sm:grid-cols-2" : ""}`}>
          <button type="button" disabled={saving} aria-pressed={interested} onClick={toggleInterested} className={`${interested ? "mg-primary-action" : "mg-secondary-action"} px-5 py-3 text-left`}>{!authenticated ? interested ? "INTERESTED ✓" : "INTERESTED" : data.interested ? "REMOVE FROM MY MATCHDAYS" : "ADD TO MY MATCHDAYS"}</button>
          <button type="button" disabled={saving} aria-pressed={going} onClick={toggleGoing} className="mg-secondary-action px-5 py-3">{going ? "GOING \u2713" : "GOING"}</button>
          {boardEnabled && <button type="button" disabled={saving} aria-pressed={data.open_to_meet} onClick={toggleMeeting} className={`${data.open_to_meet ? "mg-primary-action" : "mg-secondary-action"} px-5 py-3 text-left`}>{data.open_to_meet ? "✓ Open to meeting supporters" : "Open to meeting supporters"}</button>}
        </div>
        {!authenticated && guestPlan && <p role="status" className="mt-2 text-sm">Saved on this device for now.</p>}
        {authenticated && data.interested && <p role="status" className="mt-2 text-sm font-bold text-[var(--brand-interactive)]">Added to My Matchdays.</p>}
        {boardEnabled && data.open_to_meet_count > 0 && <p className="mt-3 text-xs font-bold text-[var(--tt-muted)]">{data.open_to_meet_count} {data.open_to_meet_count === 1 ? "supporter is" : "supporters are"} open to meeting.</p>}
        {boardEnabled && <p className="mt-2 text-xs leading-5 text-[var(--tt-muted)]">Meet safely in public matchday locations and use your judgment when meeting someone new.</p>}
      </div>
    </section> : null}

    {canRecordCompletedFixture(data.fixture.status, data.fixture.venue_id) && <section className="mg-editorial-rule mt-6 pt-3" aria-labelledby="attendance-heading">
      <h2 ref={attendanceHeading} tabIndex={-1} id="attendance-heading" className="mg-display-section focus-visible:outline-2 focus-visible:outline-offset-2">{data.own_attendance.attended ? "Matchday recorded" : "Did you go?"}</h2>
      {data.own_attendance.attended ? <><p role="status" className="mt-3 font-bold text-[var(--brand-interactive)]">Added to your football history.</p><div className="mt-3 flex flex-wrap gap-x-5 gap-y-2"><Link href="/my-football?tab=interested" className="mg-tertiary-action inline-flex min-h-11 items-center">View my matchdays →</Link><Link href={`/my-football?tab=visited&review=${data.fixture.venue_id}`} className="mg-tertiary-action inline-flex min-h-11 items-center">Rate this ground →</Link>{!isAnonymous && data.own_attendance.visit_id !== null && <FixturePhotoSharing attendance={{ visit_id: data.own_attendance.visit_id, venue_id: data.own_attendance.venue_id ?? data.fixture.venue_id!, venue_name: data.fixture.venue_name ?? "Ground", fixture_id: data.fixture.fixture_id, match_date: data.own_attendance.visit_date ?? null, home_team: data.fixture.home_team, away_team: data.fixture.away_team }} />}</div></> : <><p className="mg-body mt-2">Were you at this match?</p><button type="button" disabled={saving} aria-busy={saving} onClick={() => void recordAttendance()} className="mg-primary-action mt-3 px-5">{saving ? "Saving…" : "Yes, I went"}</button></>}
    </section>}

    {boardEnabled && <section className="mt-5 border-t border-[var(--mg-rule)] pt-3" aria-labelledby="board-heading">
      {finishedForSocial && <p className="mg-section-label">06 / Your matchday</p>}
      <div className="mt-2 flex flex-wrap items-end justify-between gap-3"><h2 id="board-heading" className="mg-display-section">Match Board</h2>{data.posts.length > 0 && <span className="text-xs font-extrabold uppercase tracking-[0.1em] text-[var(--mg-muted)]">{data.posts.length} {data.posts.length === 1 ? "thread" : "threads"}</span>}</div>
      {data.board_closed ? <div className="mg-utility-panel mt-5 p-4 sm:p-5"><p className="mg-display-callout">The board is closed</p><p className="mt-2 text-[var(--mg-muted)]">{statusGroup === "cancelled" ? "This match was cancelled." : "This match has finished."}</p></div> : <div className="mg-utility-panel mt-5 p-4 sm:p-5">{data.posts.length === 0 && <p className="mb-4 max-w-2xl leading-7 text-[var(--mg-muted)]">Ask other supporters about the match, pubs, travel or the ground.</p>}<label htmlFor="match-board-message" className="mg-section-label">{replyingTo ? "Your reply" : "Post to the board"}</label><textarea id="match-board-message" ref={composerRef} value={body} onChange={(e) => setBody(e.target.value)} maxLength={500} rows={4} placeholder={replyingTo ? "Write a reply" : "Ask about travel, pubs, tickets or the ground…"} className="tt-control mt-2 w-full min-w-0 resize-y p-3"/><div className="mt-3 grid gap-3 sm:flex sm:items-center sm:justify-between"><span className="text-xs font-semibold text-[var(--mg-muted)]">{body.length} / 500</span><button type="button" disabled={saving || !body.trim()} onClick={submitPost} className="mg-primary-action w-full px-5 sm:w-auto">{replyingTo ? "Post reply" : "Post to board"}</button></div></div>}
      {data.posts.length > 0 && <div className="mt-6">{data.posts.map((post) => renderPost(post))}</div>}
    </section>}

  </main>;
}
