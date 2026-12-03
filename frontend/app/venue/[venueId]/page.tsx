"use client";
import { useGuestPlans } from "@/app/components/useGuestPlans";

import TerracePublicGallery from "../../components/TerracePublicGallery";

import { formatKickoffTime } from "../../../lib/fixture-format";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import api from "../../../lib/api";

import VenueHeader from "../../components/VenueHeader";
import AwayDayScore from "../../components/AwayDayScore";
import MatchdayTips from "../../components/MatchdayTips";
import VenueGuide from "../../components/VenueGuide";
import type { VenueGuide as VenueGuideData } from "../../../lib/venue-guide";
import { requestAccountGate } from "@/lib/guest-discovery";
import AccountConversionPrompt from "../../components/AccountConversionPrompt";
import FixtureTeams from "../../components/FixtureTeams";
import type { MyGround } from "../../types/grounds";
import { fixtureStatusGroup, fixtureStatusLabel } from "../../../lib/fixture-status";
import { useAuth } from "../../components/AuthProvider";

type Venue = {
  venue_id: number;
  name: string;
  city: string;
  country: string;
  capacity: number | null;
  address: string | null;
  latitude: number | null;
  longitude: number | null;
};

type Tip = {
  tip_id: number;
  venue_id: number;
  tip: string;
  helpful_votes: number;
  report_count: number;
  status: string;
  created_at: string;
};

type AwayDayScoreData = {
  away_day_score: number | null;
  review_count: number;
  recommend_percentage: number | null;
  category_scores: {
    overall_experience: number | null;
    atmosphere: number | null;
    pubs_restaurants: number | null;
    getting_there: number | null;
    stadium_food_facilities: number | null;
  };
};

type VenueFixture = {
  fixture_id: number;
  fixture_date: string;
  home_team: string;
  away_team: string;
  league_name: string;
  status: string | null;
  interested_count: number;
};
type Props = {
  params: Promise<{
    venueId: string;
  }>;
};

export default function VenuePage(props: Props) {
  const { accountKey } = useAuth();
  const { venueId } = use(props.params);
  return <VenuePageContent key={`${accountKey}:${venueId}`} {...props} />;
}

function VenuePageContent({
  params,
}: Props) {
  const { venueId } = use(params);
  const { authenticated } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const requestedTeamId = Number(searchParams.get("teamId"));
  const teamId = Number.isInteger(requestedTeamId) && requestedTeamId > 0 ? requestedTeamId : null;

  const [venue, setVenue] =
    useState<Venue | null>(null);

  const [tips, setTips] =
    useState<Tip[]>([]);

  const [awayDayScore, setAwayDayScore] =
    useState<AwayDayScoreData | null>(null);
  const [guide, setGuide] = useState<VenueGuideData | null>(null);

  const [myGround, setMyGround] =
    useState<MyGround | null>(null);

const [venueFixtures, setVenueFixtures] =
  useState<VenueFixture[]>([]);

const [interestedFixtureIds, setInterestedFixtureIds] =
  useState<number[]>([]);
  const guestPlans = useGuestPlans();
  const visibleInterestedFixtureIds = authenticated ? interestedFixtureIds : guestPlans.map(p=>p.fixtureId);

const [updatingInterestedFixtureIds, setUpdatingInterestedFixtureIds] = useState<number[]>([]);
const [showAccountPrompt, setShowAccountPrompt] = useState(false);

  const [loading, setLoading] =
    useState(true);



  useEffect(() => {
  // -------------------------------------------------
  // Resolve an existing identity without creating one
  // -------------------------------------------------

  let hasIdentity = false;
  api
    .get("/session", { params: { create: false } })
    .then((session) => {
      hasIdentity = session.data.user_id != null;
      // -------------------------------------------------
      // Load venue
      // -------------------------------------------------

      return api
        .get(`/venue/${venueId}`)
        .then((response) => {
          setVenue(response.data);
        });
    })
    .then(() => {
      // -------------------------------------------------
      // Load matchday tips
      // -------------------------------------------------

      return api
        .get(`/venues/${venueId}/tips`)
        .then((response) => {
          setTips(response.data);
        });
    })
    .then(() => {
      return api
        .get(`/venues/${venueId}/guide`, { params: { team_id: teamId ?? undefined } })
        .then((response) => {
          setGuide(response.data);
        })
        .catch(() => {
          setGuide(null);
        });
    })
    .then(() => {
      // -------------------------------------------------
      // Load Away Day Score
      // -------------------------------------------------

      return api
        .get(
          `/venues/${venueId}/away-day-score`
        )
        .then((response) => {
          setAwayDayScore(
            response.data
          );
        });
    })
    .then(() => {

// -------------------------------------------------
// Load venue fixtures
// -------------------------------------------------

api
  .get(
    `/venues/${venueId}/fixtures`
  )
  .then((response) => {
    setVenueFixtures(
      response.data
    );
  })
  .catch((error) => {
    console.error(
      "Venue fixtures loading error:",
      error
    );
  });

  // -------------------------------------------------
// Load user's interested fixtures
// -------------------------------------------------

if (hasIdentity) api
  .get("/interested")
  .then((response) => {
    const fixtureIds = response.data.map(
      (fixture: {
        fixture_id: number;
      }) =>
        Number(fixture.fixture_id)
    );

    setInterestedFixtureIds(
      fixtureIds
    );
  })
  .catch((error) => {
    console.error(
      "Interested fixtures loading error:",
      error
    );
  });
      // -------------------------------------------------
      // Load user's stadium reviews
      // -------------------------------------------------

      if (!hasIdentity) return;
      return api
        .get("/my-grounds")
        .then((response) => {
          const grounds: MyGround[] =
            response.data;

          const currentGround =
            grounds.find(
              (ground) =>
                Number(ground.venue_id) ===
                Number(venueId)
            );

          setMyGround(
            currentGround ?? null
          );
        });
    })
    .catch((error) => {
      console.error(
        "Venue page loading error:",
        error
      );
    })
    .finally(() => {
      setLoading(false);
    });
}, [teamId, venueId]);

  if (loading) {
    return <main className="mx-auto w-full max-w-5xl p-4 sm:p-6"><p className="tt-kicker">01 / The ground</p><p className="mt-3 font-semibold">Loading ground…</p></main>;
  }

  if (!venue) {
    return <main className="mx-auto w-full max-w-5xl p-4 sm:p-6"><p className="tt-kicker">01 / The ground</p><h1 className="tt-display mt-2 text-5xl">Ground not found</h1></main>;
  }

  // -------------------------------------------------
  // Determine user's review status
  // -------------------------------------------------

  const hasVisited =
    myGround !== null;

  const reviewState = myGround?.review?.state;

  const openReview = () => {
    router.push(`/my-football?tab=visited&review=${venueId}`);
  };

  const addToVisited = () => {
    if (!authenticated) { requestAccountGate("ground", `/venue/${venueId}`); return; }
    router.push(`/my-football?tab=visited&recordVenue=${Number(venueId)}#record-matchday`);
  };
  const upcomingFixtures = venueFixtures
    .filter((fixture) => new Date(fixture.fixture_date) >= new Date())
    .sort((left, right) => new Date(left.fixture_date).getTime() - new Date(right.fixture_date).getTime());
  const featuredFixtures = upcomingFixtures.slice(0, 4);

  return (
    <main className="mx-auto w-full min-w-0 max-w-5xl px-4 py-6 sm:px-6 sm:py-10">
      <AccountConversionPrompt open={showAccountPrompt} kind="interested" onDismiss={() => setShowAccountPrompt(false)} />

      <VenueHeader venue={venue} clubName={guide?.club_name}>
        {authenticated && myGround?.review?.overall_score != null && <div className="mt-4 border-t border-[var(--tt-rule)] pt-3 text-sm">
          <p className="font-extrabold text-[var(--brand-interactive)]">YOUR RATING · {myGround.review.overall_score.toFixed(1)}/10</p>
          <Link href={`/my-football?tab=visited&review=${Number(venueId)}`} className="inline-flex min-h-11 items-center text-xs font-extrabold underline focus-visible:outline-2 focus-visible:outline-offset-2">VIEW YOUR REVIEW →</Link>
        </div>}
      </VenueHeader>


      {hasVisited && <>
      <section className="tt-panel mt-4 p-4 sm:p-5" aria-labelledby="visit-heading">
        <p className="tt-kicker">Your visit</p>
        <div className="mt-1 grid gap-5 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
          <div><h2 id="visit-heading" className="tt-display text-4xl leading-none sm:text-5xl">You&apos;ve been here</h2><p className="mt-2 max-w-2xl text-[var(--tt-muted)]">{myGround.latest_visit_date ? `Last visit · ${new Date(`${myGround.latest_visit_date}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}` : "Date not recorded"}</p></div>
          <button type="button" onClick={openReview} className="tt-action px-5">{reviewState === "completed" ? "Edit my review" : reviewState === "partial" ? "Continue review" : "Rate this ground"}</button>
        </div>
      </section>
        <MatchdayTips tips={tips} venueId={venue?.venue_id ?? Number(venueId)} />
      </>}

      {guide && <VenueGuide guide={guide} />}

      <AwayDayScore reviewCount={awayDayScore?.review_count} recommendPercentage={awayDayScore?.recommend_percentage} categoryScores={awayDayScore?.category_scores} />
      <TerracePublicGallery key={venueId} mode="venue" venueId={venue?.venue_id ?? Number(venueId)} />

      {!hasVisited && <section className="tt-section-rule mt-10 pt-4" aria-labelledby="visit-heading">
        <p className="tt-kicker">Your visit</p>
        <div className="mt-1 grid gap-5 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
          <div><h2 id="visit-heading" className="tt-display text-4xl leading-none sm:text-5xl">Make it one of yours</h2><p className="mt-2 max-w-2xl text-[var(--tt-muted)]">Been here? Add it to your football world.</p></div>
          <button type="button" onClick={addToVisited} className="tt-action px-5">Add Ground</button>
        </div>
      </section>}

      {!hasVisited && <MatchdayTips tips={tips} venueId={venue?.venue_id ?? Number(venueId)} />}

      <section className="tt-section-rule mt-10 pt-4" aria-labelledby="fixtures-heading">
        <p className="tt-kicker">05 / What&apos;s on</p>
        <h2 id="fixtures-heading" className="tt-display mt-1 text-4xl leading-none sm:text-5xl">Upcoming fixtures</h2>
        {upcomingFixtures.length === 0 ? <p className="mt-4 text-sm text-[var(--tt-muted)]">Nothing scheduled here yet.</p> : <><p className="mt-2 text-xs text-[var(--tt-muted)]">Times shown in your current timezone.</p><div className="mt-5 grid gap-3 sm:grid-cols-2">{featuredFixtures.map((fixture) => {
        const isInterested =
          visibleInterestedFixtureIds.includes(
            Number(fixture.fixture_id)
          );

        const fixtureDate =
          new Date(
            fixture.fixture_date
          );
        const statusGroup = fixtureStatusGroup(fixture.status);

        return (
          <article key={fixture.fixture_id} className="tt-panel flex min-w-0 flex-col overflow-hidden">
            <Link href={`/fixture/${fixture.fixture_id}`} className="min-w-0 flex-1 p-4 hover:text-[var(--brand-interactive)] sm:p-5" aria-label={`${fixture.home_team} versus ${fixture.away_team}`}>
              <p className="tt-kicker">{fixture.league_name}</p>
              <FixtureTeams homeTeam={fixture.home_team} awayTeam={fixture.away_team} className="mt-3" teamClassName="text-[1.65rem] leading-[0.9]" separatorClassName="my-1 text-[0.65rem] tracking-[0.16em]" />
              <p className="mt-4 text-xs font-extrabold uppercase tracking-[0.08em]">{statusGroup === "postponed" || statusGroup === "cancelled" ? fixtureStatusLabel(fixture.status) : <>{fixtureDate.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })} · {formatKickoffTime(fixtureDate)}</>}</p>
              {fixture.interested_count > 0 && <p className="mt-2 text-xs font-bold text-[var(--tt-muted)]">{fixture.interested_count} interested</p>}
            </Link>
            <button
              type="button"
onClick={() => {
  if (!authenticated) { requestAccountGate("interested", `/fixture/${fixture.fixture_id}`); return; }
  if (updatingInterestedFixtureIds.includes(fixture.fixture_id)) return;
  setUpdatingInterestedFixtureIds((current) => [...current, fixture.fixture_id]);
  if (isInterested) {

    api
      .delete(
        `/fixtures/${fixture.fixture_id}/interested`
      )
      .then(() => {

        setInterestedFixtureIds(
          (current) =>
            current.filter(
              (id) =>
                id !== fixture.fixture_id
            )
        );

        setVenueFixtures(
          (current) =>
            current.map(
              (item) =>
                item.fixture_id ===
                fixture.fixture_id
                  ? {
                      ...item,
                      interested_count:
                        Math.max(
                          0,
                          item.interested_count - 1
                        ),
                    }
                  : item
            )
        );

      })
      .catch((error) => {
        console.error(
          "Remove Interested error:",
          error
        );
      }).finally(() => setUpdatingInterestedFixtureIds((current) => current.filter((id) => id !== fixture.fixture_id)));

    return;
  }

  api
    .post(
      `/fixtures/${fixture.fixture_id}/interested`
    )
    .then((sessionResponse) => {
      const anonymous = sessionResponse.data.anonymous !== false;

      setInterestedFixtureIds(
        (current) => [
          ...current,
          fixture.fixture_id,
        ]
      );

      setVenueFixtures(
        (current) =>
          current.map(
            (item) =>
              item.fixture_id ===
              fixture.fixture_id
                ? {
                    ...item,
                    interested_count:
                      item.interested_count + 1,
                  }
                : item
          )
      );
      if (anonymous) setShowAccountPrompt(true);

    })
    .catch((error) => {
      console.error(
        "Add Interested error:",
        error
      );
    }).finally(() => setUpdatingInterestedFixtureIds((current) => current.filter((id) => id !== fixture.fixture_id)));
}}
              disabled={updatingInterestedFixtureIds.includes(fixture.fixture_id)}
              aria-pressed={isInterested}
              className={`tt-action rounded-none border-x-0 border-b-0 px-4 ${isInterested ? "bg-[var(--brand-interactive)]" : "tt-action-secondary"}`}
            >
              {isInterested
                ? "✓ Interested"
                : "Interested"}
            </button>

          </article>
        );
      })}</div>{upcomingFixtures.length > 4 && <p className="mt-4 text-xs font-extrabold uppercase tracking-[0.08em] text-[var(--tt-muted)]">Showing the next 4 of {upcomingFixtures.length} upcoming fixtures.</p>}</>}
      </section>

    </main>
  );
}
