"""Idempotent API-Football dry-run and write pipeline."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import MetaData, Table, create_engine, select

from backend.database_target import ExpectedDatabaseTarget, verify_database_target
from config.leagues import LeagueScope
from config.venue_overrides import ManualVenueOverride, manual_override_for
from ingestion.api_football import ApiFootballClient
from ingestion.coordinates import NominatimCoordinateEnricher, valid_coordinates
from ingestion.provider_text import normalize_provider_text
from ingestion.venue_identity import CanonicalVenues
from ingestion.team_identity import (
    ACCEPTABLE_IDENTITY_RESOLUTIONS,
    ProviderTeamObservation,
    TeamIdentityReviewRequired,
    resolve_provider_team_batch,
)


@dataclass
class QaReport:
    country: str
    league: str
    league_id: int | None
    provider_season: int
    display_season: str
    season_available: bool = False
    fixture_coverage: str = "unavailable"
    team_coverage: str = "unavailable"
    venue_availability: str = "unavailable"
    teams: int = 0
    venues: int = 0
    fixtures: int = 0
    new_teams: int = 0
    updated_teams: int = 0
    new_venues: int = 0
    updated_venues: int = 0
    new_fixtures: int = 0
    updated_fixtures: int = 0
    fixtures_linked_to_venues: int = 0
    fixtures_missing_venue: int = 0
    fixtures_linked_fixture_provider: int = 0
    fixtures_linked_fixture_provider_name: int = 0
    fixtures_linked_home_team_fallback: int = 0
    fixtures_linked_manual_verified: int = 0
    fixtures_direct_home_team_conflicts: int = 0
    teams_without_venue_ids: int = 0
    venues_with_valid_coordinates: int = 0
    venues_missing_coordinates: int = 0
    coordinates_requiring_geocoding: int = 0
    unresolved_geocoding: int = 0
    unresolved_venues: list[dict[str, Any]] = field(default_factory=list)
    ambiguous_venue_matches: list[dict[str, Any]] = field(default_factory=list)
    observed_venue_name_candidates: list[dict[str, Any]] = field(default_factory=list)
    provider_reference_review_candidates: list[dict[str, Any]] = field(default_factory=list)
    duplicate_provider_ids: list[str] = field(default_factory=list)
    failed_api_requests: list[str] = field(default_factory=list)
    api_requests: int = 0
    api_cache_hits: int = 0
    team_identity_receipts: list[dict[str, Any]] = field(default_factory=list)
    identity_review_required: list[dict[str, Any]] = field(default_factory=list)

    def serializable(self) -> dict[str, Any]:
        return asdict(self)


class TerraceTalkImporter:
    def __init__(self, client: ApiFootballClient, database_url: str, *, expected_target: ExpectedDatabaseTarget | None = None, target_environment: str | None = None) -> None:
        self.client = client
        self.expected_target = expected_target
        self.target_environment = target_environment
        self.engine = create_engine(database_url, connect_args={"connect_timeout": 10})
        metadata = MetaData()
        metadata.reflect(
            self.engine,
            only=["fixtures", "venues", "teams", "venue_names", "venue_provider_refs"],
        )
        self.fixtures: Table = metadata.tables["fixtures"]
        self.venues: Table = metadata.tables["venues"]
        self.teams: Table = metadata.tables["teams"]
        self.venue_names: Table = metadata.tables["venue_names"]
        self.venue_provider_refs: Table = metadata.tables["venue_provider_refs"]

    @staticmethod
    def _normalize_venue_name(value: str) -> str:
        return " ".join(re.sub(r"[-\u2010-\u2015]+", " ", value.strip().lower()).split())

    @classmethod
    def _normalize_venue_identity_name(cls, value: str) -> str:
        normalized = unicodedata.normalize("NFKD", cls._normalize_venue_name(value))
        ascii_name = "".join(character for character in normalized if not unicodedata.combining(character))
        return re.sub(r"^(?:stadium|stadion)\s+", "", ascii_name)

    def _canonical_venue_name_mapping(self, connection) -> dict[str, int]:
        """Exact venue identity aliases derived from linked canonical team names.

        Provider strings such as ``Stadium Viktoria Zizkov`` identify the venue
        through the resident club identity. Ordinary venue labels are not
        inferred here: a direct name/default conflict must otherwise remain a
        reviewed decision rather than silently changing an established link.
        """
        candidates: dict[str, set[int]] = {}

        def add(name: str | None, venue_id: int | None) -> None:
            if not name or venue_id is None:
                return
            key = self._normalize_venue_identity_name(name)
            if key:
                candidates.setdefault(key, set()).add(venue_id)

        for row in connection.execute(
            select(self.teams.c.venue_id, self.teams.c.team_name).where(self.teams.c.venue_id.is_not(None))
        ):
            add(row.team_name, row.venue_id)
        return {name: next(iter(venue_ids)) for name, venue_ids in candidates.items() if len(venue_ids) == 1}

    def _fallback_identity_names(self, connection, provider_venue_ids: set[int]) -> dict[int, set[str]]:
        """Accepted canonical and reviewed alias names for team-default fallbacks."""
        provider_mapping = self._provider_mapping(connection, provider_venue_ids)
        if not provider_mapping:
            return {}
        venue_ids = set(provider_mapping.values())
        names_by_venue: dict[int, set[str]] = {venue_id: set() for venue_id in venue_ids}
        for row in connection.execute(
            select(self.venues.c.venue_id, self.venues.c.name).where(self.venues.c.venue_id.in_(venue_ids))
        ):
            names_by_venue[row.venue_id].add(self._normalize_venue_identity_name(row.name))
        for row in connection.execute(
            select(self.venue_names.c.venue_id, self.venue_names.c.name).where(
                self.venue_names.c.venue_id.in_(venue_ids)
            )
        ):
            names_by_venue[row.venue_id].add(self._normalize_venue_identity_name(row.name))
        return {
            provider_id: names_by_venue.get(venue_id, set())
            for provider_id, venue_id in provider_mapping.items()
        }

    @staticmethod
    def _venue_update_values(values: dict[str, Any]) -> dict[str, Any]:
        """Provider omissions must not erase established hosted venue metadata."""
        return {
            key: value for key, value in values.items()
            if key != "provider_venue_id" and value is not None
        }

    def _venue_observations(self, team_payloads, fixture_payloads, country: str):
        observations: dict[int, list[dict[str, Any]]] = {}
        for item in [*team_payloads, *fixture_payloads]:
            raw = item.get("venue") or (item.get("fixture") or {}).get("venue") or {}
            record = self._venue_record(raw, country)
            if record:
                observations.setdefault(record["provider_venue_id"], []).append(record)
        return observations

    def _retained_coordinate_identity_conflict(self, canonical, observations):
        """Flag an identity change before inherited coordinates can be retained."""
        def normalized(value):
            return self._normalize_venue_identity_name(value or "")

        reasons: set[str] = set()
        for incoming in observations:
            if canonical.get("country") and incoming.get("country") and normalized(canonical["country"]) != normalized(incoming["country"]):
                reasons.add("conflicting_country")
            if canonical.get("city") and incoming.get("city") and normalized(canonical["city"]) != normalized(incoming["city"]):
                reasons.add("conflicting_city")
            if canonical.get("name") and incoming.get("name") and normalized(canonical["name"]) != normalized(incoming["name"]):
                reasons.add("unresolved_name_change")
        if not reasons:
            return None
        return {
            "existing_venue_id": canonical["venue_id"],
            "provider": "api_football",
            "incoming_provider_venue_id": observations[0]["provider_venue_id"],
            "canonical": {key: canonical.get(key) for key in ("name", "city", "country", "latitude", "longitude")},
            "observations": [
                {key: item.get(key) for key in ("name", "city", "country")}
                for item in observations
            ],
            "reasons": sorted(reasons),
            "action": "preserve canonical identity and coordinates; require reviewed reconciliation",
        }

    def _provider_mapping(self, connection, provider_ids: set[int]) -> dict[int, int]:
        if not provider_ids:
            return {}
        mapping = dict(connection.execute(
            select(
                self.venue_provider_refs.c.provider_venue_id,
                self.venue_provider_refs.c.venue_id,
            ).where(
                self.venue_provider_refs.c.provider == "api_football",
                self.venue_provider_refs.c.provider_venue_id.in_(provider_ids),
            )
        ).all())
        missing = provider_ids - set(mapping)
        if missing:
            mapping.update(dict(connection.execute(
                select(self.venues.c.provider_venue_id, self.venues.c.venue_id)
                .where(self.venues.c.provider_venue_id.in_(missing))
            ).all()))
        if 'canonical_venue_id' in self.venues.c:
            links = dict(connection.execute(select(self.venues.c.venue_id, self.venues.c.canonical_venue_id).where(self.venues.c.canonical_venue_id.is_not(None)).limit(10001)).all())
            identity = CanonicalVenues(links)
            mapping = {provider: identity.canonical(venue) for provider, venue in mapping.items()}
        return mapping

    def _sync_current_name(self, connection, venue_id: int, name: str | None, source: str) -> str | None:
        if not name or not name.strip():
            return name
        normalized = self._normalize_venue_name(name)
        current = connection.execute(
            select(
                self.venue_names.c.venue_name_id,
                self.venue_names.c.name,
                self.venue_names.c.normalized_name,
                self.venue_names.c.source,
            )
            .where(
                self.venue_names.c.venue_id == venue_id,
                self.venue_names.c.name_type == "current",
            )
        ).first()
        if current and self._normalize_venue_name(current.name) == normalized:
            return current.name
        if current and (current.source or "").startswith("reviewed_") and source == "api_football":
            return current.name
        if current:
            connection.execute(
                self.venue_names.update()
                .where(self.venue_names.c.venue_name_id == current.venue_name_id)
                .values(name_type="historical")
            )
        existing = connection.execute(
            select(self.venue_names.c.venue_name_id).where(
                self.venue_names.c.venue_id == venue_id,
                self.venue_names.c.normalized_name == normalized,
            )
        ).scalar_one_or_none()
        values = {"name": name.strip(), "name_type": "current", "valid_to": None, "source": source}
        if existing is None:
            connection.execute(self.venue_names.insert().values(
                venue_id=venue_id, normalized_name=normalized, **values
            ))
        else:
            connection.execute(
                self.venue_names.update()
                .where(self.venue_names.c.venue_name_id == existing)
                .values(**values)
            )
        return name.strip()

    @staticmethod
    def _accepted_checkpoint_coordinates() -> dict[int, tuple[float, float]]:
        checkpoint_path = Path(__file__).resolve().parents[1] / ".cache" / "nominatim" / "coordinate-dry-run-2026.json"
        if not checkpoint_path.exists():
            return {}
        payload = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        return {
            int(venue_id): (float(result["latitude"]), float(result["longitude"]))
            for venue_id, result in payload.items()
            if result.get("status") == "geocoded"
            and valid_coordinates(result.get("latitude"), result.get("longitude"))
        }

    def _existing_ids(self, table: Table, column: str, identifiers: set[int]) -> set[int]:
        if not identifiers:
            return set()
        with self.engine.connect() as connection:
            return set(connection.execute(select(table.c[column]).where(table.c[column].in_(identifiers))).scalars())

    def _records(self, scope: LeagueScope) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
        if scope.league_id is None:
            raise ValueError("A resolved API-Football league ID is required for import.")
        coverage = self.client.league_for_season(scope.league_id, scope.provider_season)
        available = bool(coverage and any(item.get("league", {}).get("id") == scope.league_id for item in coverage))
        if not available:
            return [], [], False
        return self.client.teams(scope.league_id, scope.provider_season), self.client.fixtures(scope.league_id, scope.provider_season), True

    @staticmethod
    def _team_observations(team_payloads, fixture_payloads, scope: LeagueScope) -> list[ProviderTeamObservation]:
        observations: dict[tuple[str, int, str, int, int], ProviderTeamObservation] = {}
        for item in team_payloads:
            team = item.get("team") or {}
            if team.get("id") and str(team.get("name") or "").strip():
                observation = ProviderTeamObservation(
                    "api_football", int(team["id"]), str(team["name"]),
                    int(scope.league_id), int(scope.provider_season), scope.country,
                )
                observations[observation.key] = observation
        for item in fixture_payloads:
            league = item.get("league") or {}
            league_id = int(league.get("id") or scope.league_id)
            season = int(league.get("season") or scope.provider_season)
            country = league.get("country") or scope.country
            for team in (item.get("teams") or {}).values():
                if team.get("id") and str(team.get("name") or "").strip():
                    observation = ProviderTeamObservation(
                        "api_football", int(team["id"]), str(team["name"]), league_id, season, country,
                    )
                    observations[observation.key] = observation
        return list(observations.values())

    @staticmethod
    def _identity_key(team: dict[str, Any], league: dict[str, Any], scope: LeagueScope):
        return (
            "api_football", int(team["id"]), str(team["name"]),
            int(league.get("id") or scope.league_id),
            int(league.get("season") or scope.provider_season),
        )

    @staticmethod
    def _venue_record(raw: dict[str, Any], country: str) -> dict[str, Any] | None:
        if not raw.get("id"):
            return None
        return {
            "provider_venue_id": raw["id"], "name": raw.get("name"), "address": normalize_provider_text(raw.get("address")),
            "city": normalize_provider_text(raw.get("city")), "country": raw.get("country") or country,
            "capacity": raw.get("capacity"), "latitude": raw.get("latitude"), "longitude": raw.get("longitude"),
        }

    @staticmethod
    def _home_team_venues(team_payloads: list[dict[str, Any]]) -> dict[int, int]:
        return {
            item["team"]["id"]: item["venue"]["id"]
            for item in team_payloads
            if item.get("team", {}).get("id") and item.get("venue", {}).get("id")
        }

    @staticmethod
    def _fixture_venue_link(
        fixture: dict[str, Any],
        home_team_id: int | None,
        home_team_venues: dict[int, int],
        scope: LeagueScope,
        canonical_name_venues: dict[str, int] | None = None,
        fallback_identity_names: dict[int, set[str]] | None = None,
    ) -> tuple[int | None, str, int | None, ManualVenueOverride | None]:
        direct_venue_id = (fixture.get("venue") or {}).get("id")
        home_team_venue_id = home_team_venues.get(home_team_id) if home_team_id else None
        override = manual_override_for(
            scope.league_id,
            scope.provider_season,
            home_team_id,
            fixture.get("id"),
        )
        if override:
            return None, override.source, home_team_venue_id, override
        if direct_venue_id:
            return direct_venue_id, "fixture_provider", home_team_venue_id, None
        direct_venue_name = (fixture.get("venue") or {}).get("name")
        if direct_venue_name and canonical_name_venues:
            internal_venue_id = canonical_name_venues.get(
                TerraceTalkImporter._normalize_venue_identity_name(direct_venue_name)
            )
            if internal_venue_id is not None:
                return internal_venue_id, "fixture_provider_name", home_team_venue_id, None
        if home_team_venue_id:
            if direct_venue_name:
                accepted_names = (fallback_identity_names or {}).get(home_team_venue_id, set())
                observed_name = TerraceTalkImporter._normalize_venue_identity_name(direct_venue_name)
                if observed_name not in accepted_names:
                    return None, "home_team_fallback_conflict", home_team_venue_id, None
            return home_team_venue_id, "home_team_fallback", None, None
        return None, "unresolved", None, None

    def dry_run(self, scope: LeagueScope) -> QaReport:
        report = QaReport(scope.country, scope.display_name, scope.league_id, scope.provider_season, scope.display_season)
        try:
            team_payloads, fixture_payloads, report.season_available = self._records(scope)
        except RuntimeError:
            report.failed_api_requests = self.client.failures.copy()
            report.api_requests, report.api_cache_hits = self.client.requests_made, self.client.cache_hits
            return report
        if not report.season_available:
            report.failed_api_requests.append("League or requested provider season is unavailable.")
            return report
        observations = self._venue_observations(team_payloads, fixture_payloads, scope.country)
        report.fixture_coverage = "available" if fixture_payloads else "available, no fixtures returned"
        report.team_coverage = "available" if team_payloads else "available, no teams returned"
        teams: dict[int, dict[str, Any]] = {}
        venues: dict[int, dict[str, Any]] = {}
        manual_overrides: set[ManualVenueOverride] = set()
        fixture_ids: set[int] = set()
        for item in team_payloads:
            team = item.get("team", {})
            if team.get("id"):
                if team["id"] in teams:
                    report.duplicate_provider_ids.append(f"team:{team['id']}")
                teams[team["id"]] = team
            venue = self._venue_record(item.get("venue") or {}, scope.country)
            if venue:
                if venue["provider_venue_id"] in venues:
                    report.duplicate_provider_ids.append(f"venue:{venue['provider_venue_id']}")
                venues[venue["provider_venue_id"]] = venue
        home_team_venues = self._home_team_venues(team_payloads)
        with self.engine.connect() as connection:
            canonical_name_venues = self._canonical_venue_name_mapping(connection)
            fallback_identity_names = self._fallback_identity_names(
                connection, set(home_team_venues.values())
            )
        report.teams_without_venue_ids = len(teams) - len(home_team_venues)
        for item in fixture_payloads:
            fixture = item.get("fixture", {})
            fixture_id = fixture.get("id")
            home_team_id = item.get("teams", {}).get("home", {}).get("id")
            if fixture_id in fixture_ids:
                report.duplicate_provider_ids.append(f"fixture:{fixture_id}")
            elif fixture_id:
                fixture_ids.add(fixture_id)
            venue_id, link_source, home_team_venue_id, override = self._fixture_venue_link(
                fixture, home_team_id, home_team_venues, scope, canonical_name_venues,
                fallback_identity_names,
            )
            if link_source == "fixture_provider":
                report.fixtures_linked_fixture_provider += 1
                if home_team_venue_id and home_team_venue_id != venue_id:
                    report.fixtures_direct_home_team_conflicts += 1
            elif link_source == "fixture_provider_name":
                report.fixtures_linked_fixture_provider_name += 1
            elif link_source == "home_team_fallback":
                report.fixtures_linked_home_team_fallback += 1
                observed_name = (fixture.get("venue") or {}).get("name")
                if observed_name and venue_id:
                    report.observed_venue_name_candidates.append({
                        "fixture_id": fixture_id,
                        "provider_venue_id": venue_id,
                        "observed_name": observed_name,
                        "reason": "fixture venue name observed without a fixture provider venue ID",
                    })
            elif link_source == "home_team_fallback_conflict":
                observed_name = (fixture.get("venue") or {}).get("name")
                report.observed_venue_name_candidates.append({
                    "fixture_id": fixture_id,
                    "provider_venue_id": home_team_venue_id,
                    "observed_name": observed_name,
                    "reason": "fixture venue name materially contradicts home-team fallback venue identity",
                })
                report.unresolved_venues.append({
                    "fixture_id": fixture_id,
                    "home_team_id": home_team_id,
                    "observed_name": observed_name,
                    "fallback_provider_venue_id": home_team_venue_id,
                    "reason": "material fixture venue identity contradiction",
                })
            elif link_source == "manual_verified":
                report.fixtures_linked_manual_verified += 1
                if override:
                    manual_overrides.add(override)
            else:
                report.unresolved_venues.append({
                    "fixture_id": fixture_id,
                    "home_team_id": home_team_id,
                    "reason": "fixture and home-team provider venue IDs missing",
                })
            venue = self._venue_record(fixture.get("venue") or {}, scope.country)
            if venue:
                venues.setdefault(venue["provider_venue_id"], venue)
        report.teams, report.venues, report.fixtures = len(teams), len(venues) + len(manual_overrides), len(fixture_ids)
        report.venue_availability = "available" if venues else "not exposed by team/fixture responses"
        old_teams = self._existing_ids(self.teams, "team_id", set(teams))
        with self.engine.connect() as connection:
            old_venues = set(self._provider_mapping(connection, set(venues)))
            for provider_id, internal_id in self._provider_mapping(connection, set(observations)).items():
                canonical = connection.execute(
                    select(self.venues).where(self.venues.c.venue_id == internal_id)
                ).mappings().one()
                conflict = self._retained_coordinate_identity_conflict(
                    canonical, observations[provider_id]
                )
                if conflict:
                    report.provider_reference_review_candidates.append(conflict)
            existing_venues = connection.execute(select(
                self.venues.c.venue_id, self.venues.c.provider_venue_id, self.venues.c.name,
                self.venues.c.address, self.venues.c.city,
                self.venues.c.latitude, self.venues.c.longitude,
            )).all()
        for provider_id in set(venues) - old_venues:
            candidate = venues[provider_id]
            candidate_address = (candidate.get("address") or "").strip().lower()
            candidate_city = (candidate.get("city") or "").strip().lower()
            for existing in existing_venues:
                same_address = bool(candidate_address and candidate_city) and (
                    candidate_address == (existing.address or "").strip().lower()
                    and candidate_city == (existing.city or "").strip().lower()
                )
                same_coordinates = (
                    valid_coordinates(candidate.get("latitude"), candidate.get("longitude"))
                    and valid_coordinates(existing.latitude, existing.longitude)
                    and float(candidate["latitude"]) == float(existing.latitude)
                    and float(candidate["longitude"]) == float(existing.longitude)
                )
                if same_address or same_coordinates:
                    report.provider_reference_review_candidates.append({
                        "incoming_provider_venue_id": provider_id,
                        "incoming_name": candidate.get("name"),
                        "existing_venue_id": existing.venue_id,
                        "existing_provider_venue_id": existing.provider_venue_id,
                        "existing_name": existing.name,
                        "evidence": "exact address/city" if same_address else "exact coordinates",
                        "action": "review; never auto-merge",
                    })
        with self.engine.connect() as connection:
            existing_manual_venues = sum(
                connection.execute(
                    select(self.venues.c.venue_id).where(
                        self.venues.c.provider_venue_id.is_(None),
                        self.venues.c.name == override.venue_name,
                        self.venues.c.city == override.city,
                        self.venues.c.country == override.country,
                    )
                ).scalar_one_or_none() is not None
                for override in manual_overrides
            )
        old_fixtures = self._existing_ids(self.fixtures, "fixture_id", fixture_ids)
        report.new_teams, report.updated_teams = len(teams) - len(old_teams), len(old_teams)
        report.new_venues = len(venues) - len(old_venues) + len(manual_overrides) - existing_manual_venues
        report.updated_venues = len(old_venues) + existing_manual_venues
        report.new_fixtures, report.updated_fixtures = len(fixture_ids) - len(old_fixtures), len(old_fixtures)
        report.fixtures_linked_to_venues = (
            report.fixtures_linked_fixture_provider
            + report.fixtures_linked_fixture_provider_name
            + report.fixtures_linked_home_team_fallback
            + report.fixtures_linked_manual_verified
        )
        report.fixtures_missing_venue = report.fixtures - report.fixtures_linked_to_venues
        accepted_coordinates = self._accepted_checkpoint_coordinates()
        with self.engine.connect() as connection:
            provider_mapping = self._provider_mapping(connection, set(venues))
            coordinates_by_venue = {
                row.venue_id: (row.latitude, row.longitude)
                for row in connection.execute(
                select(self.venues.c.venue_id, self.venues.c.latitude, self.venues.c.longitude)
                .where(self.venues.c.venue_id.in_(set(provider_mapping.values())))
                )
            }
            existing_coordinates = {
                provider_id: coordinates_by_venue.get(venue_id, (None, None))
                for provider_id, venue_id in provider_mapping.items()
            }
        report.venues_with_valid_coordinates = sum(
            valid_coordinates(*existing_coordinates.get(venue_id, (None, None)))
            or valid_coordinates(*accepted_coordinates.get(venue_id, (None, None)))
            for venue_id in venues
        ) + sum(valid_coordinates(override.latitude, override.longitude) for override in manual_overrides)
        report.venues_missing_coordinates = report.venues - report.venues_with_valid_coordinates
        report.coordinates_requiring_geocoding = report.unresolved_geocoding = report.venues_missing_coordinates
        report.failed_api_requests = self.client.failures.copy()
        report.api_requests, report.api_cache_hits = self.client.requests_made, self.client.cache_hits
        return report

    def write_import(self, scope: LeagueScope, geocode: bool = True) -> QaReport:
        """Idempotent upsert; never deletes data and updates mutable fixtures."""
        report = self.dry_run(scope)
        if not report.season_available:
            return report
        team_payloads, fixture_payloads, _ = self._records(scope)
        teams = {
            item["team"]["id"]: {
                **item["team"],
                "provider_venue_id": (item.get("venue") or {}).get("id"),
            }
            for item in team_payloads
            if item.get("team", {}).get("id")
        }
        home_team_venues = self._home_team_venues(team_payloads)
        observations = self._venue_observations(team_payloads, fixture_payloads, scope.country)
        venues: dict[int, dict[str, Any]] = {}
        for item in [*team_payloads, *fixture_payloads]:
            raw = item.get("venue") or (item.get("fixture") or {}).get("venue") or {}
            venue = self._venue_record(raw, scope.country)
            if venue:
                venues.setdefault(venue["provider_venue_id"], venue)
        with self.engine.connect() as connection:
            provider_mapping = self._provider_mapping(connection, set(venues))
            coordinates_by_venue = {
                row.venue_id: (row.latitude, row.longitude)
                for row in connection.execute(
                select(self.venues.c.venue_id, self.venues.c.latitude, self.venues.c.longitude)
                .where(self.venues.c.venue_id.in_(set(provider_mapping.values())))
                )
            }
            existing_coordinates = {
                provider_id: coordinates_by_venue.get(venue_id, (None, None))
                for provider_id, venue_id in provider_mapping.items()
            }
        accepted_coordinates = self._accepted_checkpoint_coordinates()
        enricher = NominatimCoordinateEnricher() if geocode else None
        for venue in venues.values():
            provider_venue_id = venue["provider_venue_id"]
            saved_coordinates = existing_coordinates.get(provider_venue_id)
            audited_coordinates = accepted_coordinates.get(provider_venue_id)
            if saved_coordinates and valid_coordinates(*saved_coordinates):
                venue["latitude"], venue["longitude"] = saved_coordinates
            elif audited_coordinates and valid_coordinates(*audited_coordinates):
                venue["latitude"], venue["longitude"] = audited_coordinates
            else:
                # Provider payload coordinates are not accepted without audit.
                venue["latitude"], venue["longitude"] = None, None
                if enricher is not None:
                    result = enricher.enrich(venue)
                    venue["latitude"], venue["longitude"] = result.latitude, result.longitude
        with self.engine.begin() as connection:
            verify_database_target(connection, self.expected_target, self.target_environment)
            identity_receipts = resolve_provider_team_batch(
                connection, self._team_observations(team_payloads, fixture_payloads, scope)
            )
            report.team_identity_receipts = [
                identity_receipts[key].serializable() for key in sorted(identity_receipts)
            ]
            blocked = [
                receipt for receipt in identity_receipts.values()
                if receipt.identity_resolution not in ACCEPTABLE_IDENTITY_RESOLUTIONS
            ]
            if blocked:
                report.identity_review_required = [receipt.serializable() for receipt in blocked]
                raise TeamIdentityReviewRequired(blocked)
            canonical_name_venues = self._canonical_venue_name_mapping(connection)
            fallback_identity_names = self._fallback_identity_names(
                connection, set(home_team_venues.values())
            )
            provider_to_internal = self._provider_mapping(connection, set(venues))
            for provider_venue_id, values in venues.items():
                internal_venue_id = provider_to_internal.get(provider_venue_id)
                if internal_venue_id is not None:
                    canonical = connection.execute(
                        select(self.venues).where(self.venues.c.venue_id == internal_venue_id).with_for_update()
                    ).mappings().one()
                    conflict = self._retained_coordinate_identity_conflict(
                        canonical, observations[provider_venue_id]
                    )
                    if conflict:
                        if conflict not in report.provider_reference_review_candidates:
                            report.provider_reference_review_candidates.append(conflict)
                        continue
                if internal_venue_id is None:
                    internal_venue_id = connection.execute(
                        self.venues.insert().values(**values).returning(self.venues.c.venue_id)
                    ).scalar_one()
                    self._sync_current_name(connection, internal_venue_id, values.get("name"), "api_football")
                else:
                    mutable_values = self._venue_update_values(values)
                    mutable_values["name"] = self._sync_current_name(
                        connection, internal_venue_id, values.get("name"), "api_football"
                    )
                    connection.execute(
                        self.venues.update().where(self.venues.c.venue_id == internal_venue_id).values(**mutable_values)
                    )
                existing_ref = connection.execute(select(self.venue_provider_refs.c.venue_provider_ref_id).where(
                    self.venue_provider_refs.c.provider == "api_football",
                    self.venue_provider_refs.c.provider_venue_id == provider_venue_id,
                )).scalar_one_or_none()
                if existing_ref is None:
                    has_primary = connection.execute(select(self.venue_provider_refs.c.venue_provider_ref_id).where(
                        self.venue_provider_refs.c.venue_id == internal_venue_id,
                        self.venue_provider_refs.c.provider == "api_football",
                        self.venue_provider_refs.c.is_primary.is_(True),
                    )).scalar_one_or_none() is not None
                    connection.execute(self.venue_provider_refs.insert().values(
                        venue_id=internal_venue_id, provider="api_football",
                        provider_venue_id=provider_venue_id, is_primary=not has_primary,
                    ))
                provider_to_internal[provider_venue_id] = internal_venue_id

            manual_internal_ids: dict[ManualVenueOverride, int] = {}
            for item in fixture_payloads:
                fixture = item.get("fixture") or {}
                home_team_id = (item.get("teams") or {}).get("home", {}).get("id")
                _, link_source, _, override = self._fixture_venue_link(
                    fixture, home_team_id, home_team_venues, scope, canonical_name_venues,
                    fallback_identity_names,
                )
                if link_source != "manual_verified" or override is None or override in manual_internal_ids:
                    continue
                if override.canonical_provider_venue_id is not None:
                    internal_venue_id = connection.execute(
                        select(self.venue_provider_refs.c.venue_id).where(
                            self.venue_provider_refs.c.provider == override.provider,
                            self.venue_provider_refs.c.provider_venue_id == override.canonical_provider_venue_id,
                        )
                    ).scalar_one_or_none()
                    if internal_venue_id is None:
                        raise RuntimeError(
                            "Reviewed provider-backed venue override is unresolved: "
                            f"{override.provider}:{override.canonical_provider_venue_id}"
                        )
                    manual_internal_ids[override] = internal_venue_id
                    continue
                internal_venue_id = connection.execute(
                    select(self.venues.c.venue_id).where(
                        self.venues.c.provider_venue_id.is_(None),
                        self.venues.c.name == override.venue_name,
                        self.venues.c.city == override.city,
                        self.venues.c.country == override.country,
                    )
                ).scalar_one_or_none()
                manual_values = {
                    "provider_venue_id": None, "name": override.venue_name, "address": None,
                    "city": override.city, "country": override.country, "capacity": None,
                    "latitude": override.latitude, "longitude": override.longitude,
                }
                if internal_venue_id is None:
                    internal_venue_id = connection.execute(
                        self.venues.insert().values(**manual_values).returning(self.venues.c.venue_id)
                    ).scalar_one()
                else:
                    connection.execute(
                        self.venues.update().where(self.venues.c.venue_id == internal_venue_id).values(**manual_values)
                    )
                self._sync_current_name(connection, internal_venue_id, override.venue_name, override.source)
                manual_internal_ids[override] = internal_venue_id
            for team_id, team in teams.items():
                receipt = identity_receipts[self._identity_key(team, {}, scope)]
                canonical_team_id = receipt.canonical_team_id
                if canonical_team_id is None:
                    raise TeamIdentityReviewRequired([receipt])
                if receipt.identity_resolution == "REVIEWED_SCOPED_OVERRIDE":
                    continue
                values = {
                    "team_name": team.get("name"),
                    "venue_id": provider_to_internal.get(team.get("provider_venue_id")),
                    "active": not bool(team.get("national")),
                }
                if connection.execute(select(self.teams.c.team_id).where(self.teams.c.team_id == canonical_team_id)).scalar_one_or_none() is None:
                    connection.execute(self.teams.insert().values(team_id=canonical_team_id, **values))
                else:
                    connection.execute(self.teams.update().where(self.teams.c.team_id == canonical_team_id).values(**values))
            canonical_identity = CanonicalVenues(dict(connection.execute(select(self.venues.c.venue_id, self.venues.c.canonical_venue_id).where(self.venues.c.canonical_venue_id.is_not(None)).limit(10001)).all())) if 'canonical_venue_id' in self.venues.c else CanonicalVenues({})
            for item in fixture_payloads:
                fixture, league, teams_payload, goals = item["fixture"], item["league"], item["teams"], item["goals"]
                venue = fixture.get("venue") or {}
                provider_venue_id, link_source, _, override = self._fixture_venue_link(
                    fixture, teams_payload["home"]["id"], home_team_venues, scope,
                    canonical_name_venues, fallback_identity_names,
                )
                internal_venue_id = (
                    manual_internal_ids.get(override) if link_source == "manual_verified"
                    else provider_venue_id if link_source == "fixture_provider_name"
                    else provider_to_internal.get(provider_venue_id)
                )
                if 'canonical_venue_id' in self.venues.c and internal_venue_id is not None:
                    # Direct-name/manual decisions retain their authority; only an
                    # explicitly persisted physical equivalence changes the ID.
                    internal_venue_id = canonical_identity.canonical(internal_venue_id)
                venue_name = override.venue_name if override else venue.get("name")
                venue_city = override.city if override else venue.get("city")
                home_receipt = identity_receipts[self._identity_key(teams_payload["home"], league, scope)]
                away_receipt = identity_receipts[self._identity_key(teams_payload["away"], league, scope)]
                values = {"fixture_date": datetime.fromisoformat(fixture["date"].replace("Z", "+00:00")), "venue_id": internal_venue_id, "venue_name": venue_name, "venue_city": venue_city, "league_id": league["id"], "league_name": league["name"], "country": league.get("country") or scope.country, "season": scope.provider_season, "round": league.get("round"), "status": fixture.get("status", {}).get("short"), "home_team_id": home_receipt.canonical_team_id, "home_team": teams_payload["home"]["name"], "away_team_id": away_receipt.canonical_team_id, "away_team": teams_payload["away"]["name"], "home_goals": goals.get("home"), "away_goals": goals.get("away")}
                where = self.fixtures.c.fixture_id == fixture["id"]
                if connection.execute(select(self.fixtures.c.fixture_id).where(where)).scalar_one_or_none() is None:
                    connection.execute(self.fixtures.insert().values(fixture_id=fixture["id"], **values))
                else:
                    connection.execute(self.fixtures.update().where(where).values(**values))
        return report


def plan_fixture_discovery(connection, payloads, start, end, *, max_candidates=50, approved_scopes=None, event_proofs=None):
    """Read-only, insert-only plan. Reuse canonical resolvers; allocate no identities."""
    from datetime import timezone
    from config.leagues import NEW_FIXTURE_DISCOVERY_SCOPES
    from config.venue_overrides import DISCOVERY_EVENT_VENUES

    global_rules = approved_scopes is not None
    scopes = {(s.league_id, s.provider_season): s for s in (NEW_FIXTURE_DISCOVERY_SCOPES if approved_scopes is None else approved_scopes)}
    metadata = MetaData()
    tables = {name: Table(name, metadata, autoload_with=connection) for name in
              ("fixtures", "teams", "venues", "venue_provider_refs", "venue_names")}
    existing = {r["fixture_id"]: dict(r) for r in connection.execute(select(tables["fixtures"])).mappings()}
    from backend.fixture_integrity import venue_decisions, verified_venue
    fixture_verifications = venue_decisions(connection)
    from backend.fixture_integrity import SCHEDULE, available
    schedule_states = {}

    venues = {r["venue_id"]: dict(r) for r in connection.execute(select(tables["venues"])).mappings()}
    refs = list(connection.execute(select(tables["venue_provider_refs"])).mappings())
    aliases = list(connection.execute(select(tables["venue_names"])).mappings())
    team_rows = {r['team_id']:dict(r) for r in connection.execute(select(tables['teams'])).mappings()}
    team_ids = set(team_rows)
    normalize = TerraceTalkImporter._normalize_venue_identity_name

    def utc(value):
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            # Reflected SQLite timestamps are naive; provider timestamps are not.
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    grouped, held, errors = {}, [], []
    for scope_key, items in payloads.items():
        if scope_key not in scopes:
            errors.append("UNAPPROVED_SCOPE")
            continue
        for item in items:
            try:
                fid = item["fixture"]["id"]
                if type(fid) is not int or fid <= 0:
                    raise ValueError()
                grouped.setdefault(fid, []).append((scope_key, item))
            except (KeyError, TypeError, ValueError):
                errors.append("MALFORMED_FIXTURE_ID")
    candidate_ids = set(grouped) - set(existing)
    report = dict(candidates=len(candidate_ids), inserted=0, held=held, errors=errors,
                  overflow=len(candidate_ids) > max_candidates, rows=[], existing=0, location_outcomes={})
    if report["overflow"]:
        report["errors"].append("CANDIDATE_OVERFLOW_NO_DISCOVERY_WRITE")
        return report
    if global_rules and any(getattr(scope,'retain_unresolved_teams',False) for scope in scopes.values()) and available(connection):
        schedule_states = {r['fixture_id']:dict(r) for r in connection.execute(select(SCHEDULE).where(SCHEDULE.c.fixture_id.in_(grouped))).mappings()}
    natural = {(utc(r["fixture_date"]), r["home_team_id"], r["away_team_id"]): fid
               for fid, r in existing.items()}
    for fid, observations in sorted(grouped.items()):
        try:
            scope_key, item = observations[0]
            if any(other != observations[0] for other in observations[1:]):
                raise ValueError("CONTRADICTORY_DUPLICATE")
            league, raw, teams = item["league"], item["fixture"], item["teams"]
            if (type(league["id"]) is not int or type(league["season"]) is not int
                    or (league["id"], league["season"]) != scope_key or league.get("country") != scopes[scope_key].country):
                raise ValueError("IDENTITY_SCOPE_MISMATCH")
            kickoff = datetime.fromisoformat(raw["date"].replace("Z", "+00:00"))
            if kickoff.tzinfo is None:
                raise ValueError("NAIVE_PROVIDER_KICKOFF")
            kickoff = utc(kickoff)
            if not start <= kickoff < end:
                raise ValueError("OUTSIDE_DISCOVERY_WINDOW")
            observations_team = []
            for side in ("home", "away"):
                team = teams[side]
                if type(team["id"]) is not int or team["id"] <= 0 or not str(team["name"] or "").strip():
                    raise ValueError("MALFORMED_TEAM")
                observations_team.append(ProviderTeamObservation("api_football", team["id"], team["name"], *scope_key, scopes[scope_key].country))
            receipts = resolve_provider_team_batch(connection, observations_team)
            resolved = [receipts[o.key] for o in observations_team]
            if global_rules:
                from dataclasses import replace
                for index,receipt in enumerate(resolved):
                    reviews=[r for r in getattr(scopes[scope_key],'team_reviews',())
                        if (r['provider_team_id'],r['league_id'],r['season'],r['observed_name']) ==
                        (receipt.provider_team_id,*scope_key,receipt.observed_name)]
                    if reviews:
                        review=reviews[0]
                        # Reviewed abbreviation only. Never allocate, merge IDs, or override a DB mapping.
                        if (len(reviews)!=1 or not review.get('source','').startswith('https://')
                                or review['canonical_team_id']!=receipt.provider_team_id
                                or team_rows.get(receipt.provider_team_id,{}).get('team_name')!=review['canonical_name']
                                or receipt.identity_resolution not in {'IDENTITY_COMPATIBLE','NEEDS_IDENTITY_REVIEW'}):
                            raise ValueError('REVIEWED_TEAM_ALIAS_CONFLICT')
                        resolved[index]=replace(receipt,canonical_team_id=receipt.provider_team_id,
                            canonical_name=review['canonical_name'],identity_resolution='REVIEWED_SCOPED_OVERRIDE')
            if any(r.identity_resolution not in {"IDENTITY_COMPATIBLE", "REVIEWED_SCOPED_OVERRIDE"}
                   or r.canonical_team_id not in team_ids for r in resolved):
                if not (global_rules and getattr(scopes[scope_key], "retain_unresolved_teams", False)):
                    raise ValueError("TEAM_IDENTITY_REVIEW")
            unresolved_teams = [dict(side=side, provider_team_id=receipt.provider_team_id,
                provider_team_name=receipt.observed_name, identity_resolution=receipt.identity_resolution,
                reason='NEW_TEAM_IDENTITY' if receipt.canonical_team_id not in team_ids else 'TEAM_IDENTITY_REVIEW')
                for side, receipt in zip(('home','away'),resolved)
                if receipt.identity_resolution not in {'IDENTITY_COMPATIBLE','REVIEWED_SCOPED_OVERRIDE'}
                or receipt.canonical_team_id not in team_ids]
            home, away = (None if any(x['side']==side for x in unresolved_teams) else receipt.canonical_team_id
                          for side,receipt in zip(('home','away'),resolved))
            if teams['home']['id'] == teams['away']['id'] or (home is not None and home == away):
                raise ValueError("IDENTICAL_TEAMS")
            if fid in existing:
                current = existing[fid]
                if any(current[k] != v for k, v in dict(league_id=scope_key[0], season=scope_key[1],
                                                       home_team_id=home, away_team_id=away).items()):
                    raise ValueError("EXISTING_IDENTITY_CONFLICT")
                report["existing"] += 1
                if not (global_rules and getattr(scopes[scope_key], "retain_unresolved_teams", False)):
                    continue
            if any(r['fixture_id'] != fid and r.get('league_id') == scope_key[0]
                   and r.get('season') == scope_key[1] and r.get('home_team_id') == home
                   and r.get('away_team_id') == away and r.get('status') == 'PST'
                   for r in existing.values()):
                raise ValueError('POSSIBLE_REPLACEMENT_IDENTITY_REVIEW')
            status = raw["status"]["short"]
            if status not in {"NS", "TBD", "1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "PST",
                              "FT", "AET", "PEN", "CANC", "ABD", "AWD", "WO"}:
                raise ValueError("UNSUPPORTED_STATUS")
            goals = item["goals"]
            if any(v is not None and (type(v) is not int or v < 0) for v in (goals["home"], goals["away"])):
                raise ValueError("INVALID_SCORE")
            completion_cutoff = min(datetime.now(timezone.utc), end - timedelta(days=30))
            if status in {"FT", "AET", "PEN"} and (None in (goals["home"], goals["away"]) or kickoff >= completion_cutoff):
                raise ValueError("INVALID_COMPLETED_FIXTURE")
            event = raw.get("venue") or {}
            try:
                pid = event.get("id")
                if global_rules:
                    from ingestion.discovery_venues import resolve_event_venue, reviewed_home_proof
                    proof_key = (fid, *scope_key, teams['home']['id'], teams['away']['id'], kickoff.isoformat())
                    proof = (event_proofs or {}).get(proof_key)
                    if proof is None and fid not in fixture_verifications:
                        proof = reviewed_home_proof(item, getattr(scopes[scope_key], 'home_ground_reviews', ()))
                    vid, location = resolve_event_venue(event, scopes[scope_key], venues, refs, aliases, proof)
                    venue = venues.get(vid, {})
                else:
                    names = {vid: {normalize(v["name"] or "")} for vid, v in venues.items()}
                    for alias in aliases:
                        if not alias.get("valid_to") and alias["venue_id"] in names:
                            names[alias["venue_id"]].add(normalize(alias["name"] or ""))
                    proof = DISCOVERY_EVENT_VENUES.get((fid, *scope_key, teams["home"]["id"], teams["away"]["id"], kickoff.isoformat()))
                    if proof and event.get("name") and normalize(event["name"]) not in names.get(proof["venue_id"], set()):
                        raise ValueError("REVIEWED_EVENT_VENUE_CONFLICT")
                    if type(pid) is int and pid > 0:
                        ids = {r["venue_id"] for r in refs if r["provider"] == "api_football"
                               and r["provider_venue_id"] == pid and not r.get("valid_to")}
                        ids.update(vid for vid, v in venues.items() if v.get("provider_venue_id") == pid)
                    elif pid is not None:
                        raise ValueError("INVALID_PROVIDER_VENUE_ID")
                    elif proof:
                        ids = {proof["venue_id"]}
                    elif event.get("name"):
                        ids = {vid for vid in names if normalize(event["name"]) in names[vid]}
                    else:
                        ids = set()
                    if len(ids) > 1:
                        raise ValueError("AMBIGUOUS_OR_UNKNOWN_VENUE")
                    vid = next(iter(ids)) if ids else None
                    venue = venues.get(vid, {})
                    location = "UNRESOLVED_EVENT_VENUE"
                    if vid is not None:
                        if not venue:
                            raise ValueError("UNKNOWN_CANONICAL_VENUE")
                        if proof and vid != proof["venue_id"]:
                            raise ValueError("REVIEWED_EVENT_VENUE_CONFLICT")
                        if venue.get("canonical_venue_id") not in (None, vid):
                            raise ValueError("VENUE_EQUIVALENCE_REVIEW")
                        expected_name = event.get("name") or (proof or {}).get("venue_name")
                        expected_city = event.get("city") or (proof or {}).get("city")
                        if expected_name and normalize(expected_name) not in names[vid]:
                            raise ValueError("VENUE_NAME_CONFLICT")
                        if expected_city and normalize(expected_city) != normalize(venue.get("city") or ""):
                            raise ValueError("VENUE_CITY_CONFLICT")
                        if venue.get("country") not in ({"USA", "Canada"} if scope_key[0] == 253 else {"USA"}) and not proof:
                            raise ValueError("VENUE_COUNTRY_CONFLICT")
                        from backend.fixture_integrity import venue_geography
                        if venue_geography({'country':scopes[scope_key].country},venue)['hold']:
                            raise ValueError('VENUE_GEOGRAPHIC_CONFLICT')
                        lat, lon = venue.get("latitude"), venue.get("longitude")
                        location = "MAP_READY"
                        if lat is None or lon is None:
                            location = "KNOWN_VENUE_MISSING_COORDINATES"
                        elif not valid_coordinates(lat, lon) or (float(lat), float(lon)) == (0, 0):
                            # Do not expose invalid existing points through location serving.
                            vid, location = None, "INVALID_COORDINATES_UNLINKED"
            except ValueError as error:
                # A location-only failure must not discard a valid event identity.
                # Keep provider labels, withhold its ground, and retry normally.
                if str(error) not in {'VENUE_COUNTRY_CONFLICT', 'VENUE_CITY_CONFLICT', 'VENUE_NAME_CONFLICT', 'VENUE_EQUIVALENCE_REVIEW', 'VENUE_GEOGRAPHIC_CONFLICT', 'UNKNOWN_CANONICAL_VENUE', 'AMBIGUOUS_EVENT_VENUE', 'AMBIGUOUS_REVIEWED_HOME_GROUND', 'AMBIGUOUS_OR_UNKNOWN_VENUE', 'INVALID_PROVIDER_VENUE_ID', 'VENUE_LOCALITY_CONFLICT', 'REVIEWED_EVENT_VENUE_CONFLICT'}:
                    raise
                if getattr(error, 'venue_diagnostic', None):
                    detail = dict(error.venue_diagnostic)
                    bound = venues.get((existing.get(fid) or {}).get('venue_id'), {})
                    bound = venues.get(bound.get('canonical_venue_id')) or bound
                    detail.update(fixture_id=fid, policy_reason='VENUE_DISPUTED',
                                  bound_ground_id=bound.get('venue_id'), bound_ground_locality=bound.get('city'))
                    report.setdefault('locality_conflicts', []).append(detail)
                vid, venue, location = None, {}, 'UNRESOLVED_' + str(error)
            if unresolved_teams:
                if fid in fixture_verifications:
                    raise ValueError('VENUE_VERIFICATION_IDENTITY_CONFLICT')
                vid, location = None, 'TEAM_IDENTITY_REVIEW'
                report.setdefault('identity_dependencies', {})[fid] = unresolved_teams
            verification = fixture_verifications.get(fid)
            if verification:
                pinned = verified_venue(dict(fixture_id=fid, league_id=scope_key[0], season=scope_key[1], home_team_id=home, away_team_id=away), verification)
                if pinned is not None:
                    report['locality_conflicts'] = [x for x in report.get('locality_conflicts', []) if x['fixture_id'] != fid]
                    vid, location = pinned, 'MAP_READY'
                    venue = venues[vid]
            if fid in existing:
                bound = venues.get(existing[fid].get('venue_id')) or {}
                bound = venues.get(bound.get('canonical_venue_id')) or bound
                reason = None
                if location.startswith('UNRESOLVED_') and location != 'UNRESOLVED_EVENT_VENUE':
                    reason = location
                elif vid is not None and bound and vid != bound.get('venue_id'):
                    reason = 'POSSIBLE_GROUND_MOVE'
                elif event.get('city') and bound:
                    from ingestion.venue_identity import normalize_identity
                    observed_city = normalize_identity(event['city'])
                    stored_city = normalize_identity(bound.get('city'))
                    allowed = {normalize_identity(city)
                        for review in scopes[scope_key].venue_reviews if review['venue_id']==bound.get('venue_id')
                        for city in review.get('localities',())}
                    if observed_city and stored_city and observed_city != stored_city and observed_city not in allowed and vid != bound.get('venue_id'):
                        reason = 'VENUE_LOCALITY_CONFLICT'
                effective = schedule_states.get(fid) or {}
                schedule_changed = (status != effective.get('effective_status',existing[fid]['status'])
                    or kickoff != utc(effective.get('effective_kickoff',existing[fid]['fixture_date'])))
                if reason or schedule_changed:
                    diagnostic = dict(fixture_id=fid, reason=reason or 'PROVIDER_SCHEDULE_CHANGE',
                        raw_provider_venue=event, classification='NO_CHANGE')
                    if reason: diagnostic['venue_mapping']='DISPUTED'
                    report.setdefault('existing_venue_reviews', []).append(diagnostic)
                continue  # Never rewrite existing bindings, identities or HOME facts here.
            key = (kickoff, home, away) if home is not None and away is not None else (kickoff, "provider:"+str(teams["home"]["id"]), "provider:"+str(teams["away"]["id"]))
            if key in natural:
                prior = natural[key]
                if any(row["fixture_id"] == prior for row in report["rows"]):
                    report["rows"] = [row for row in report["rows"] if row["fixture_id"] != prior]
                    held.append(dict(fixture_id=prior, reason="NATURAL_IDENTITY_CONFLICT"))
                raise ValueError("NATURAL_IDENTITY_CONFLICT")
            natural[key] = fid
            report["location_outcomes"][fid] = location
            report["rows"].append(dict(fixture_id=fid, fixture_date=kickoff, venue_id=vid,
                venue_name=event.get("name") or venue.get("name"), venue_city=event.get("city") or venue.get("city"),
                league_id=scope_key[0], league_name=scopes[scope_key].display_name, country=scopes[scope_key].country, season=scope_key[1],
                round=league.get("round"), status=status, home_team_id=home, home_team=resolved[0].canonical_name or teams["home"]["name"],
                away_team_id=away, away_team=resolved[1].canonical_name or teams["away"]["name"], home_goals=goals["home"], away_goals=goals["away"]))
        except (KeyError, TypeError, ValueError, RuntimeError, AttributeError) as error:
            # Only categorical, non-secret diagnostics; no provider exception bodies.
            reason = str(error) if type(error) is ValueError and str(error).isupper() else type(error).__name__
            held.append(dict(fixture_id=fid, reason=reason))
    return report


def run_fixture_discovery(engine, client, day, *, write=False, max_requests=750, expected_rows=None, approved_scopes=None, event_proofs=None):
    """At most five inventory calls plus one quota bootstrap; no automatic retries."""
    from datetime import timedelta, timezone
    from config.leagues import NEW_FIXTURE_DISCOVERY_SCOPES

    start = datetime.combine(day - timedelta(days=7), datetime.min.time(), tzinfo=timezone.utc)
    end = datetime.combine(day + timedelta(days=31), datetime.min.time(), tzinfo=timezone.utc)
    selected_scopes = NEW_FIXTURE_DISCOVERY_SCOPES if approved_scopes is None else approved_scopes
    planner_options = {} if approved_scopes is None else dict(approved_scopes=approved_scopes, event_proofs=event_proofs)
    initial = client.requests_made
    result = dict(enabled=True, passed=False, candidates=0, inserted=0, held=[], overflow=False,
                  errors=[], rows=[], window_start=start.isoformat(), window_end_exclusive=end.isoformat())
    try:
        if client.failures:
            raise ValueError("PRIOR_PROVIDER_FAILURE")
        bootstrap = not client.quota_is_fresh()
        if client.requests_made + len(selected_scopes) + int(bootstrap) > max_requests:
            raise ValueError("SHARED_REQUEST_BUDGET_EXHAUSTED")
        if bootstrap:
            client.get("/status", use_cache=False)
        payloads = {}
        for scope in selected_scopes:
            if not client.highlights_quota_available():
                raise ValueError("QUOTA_HEADROOM_UNAVAILABLE")
            payloads[(scope.league_id, scope.provider_season)] = client.fixtures_between(
                scope.league_id, scope.provider_season, start.date().isoformat(), (end - timedelta(days=1)).date().isoformat())
        with engine.connect() as connection:
            plan = plan_fixture_discovery(connection, payloads, start, end, **planner_options)
        result.update(plan)
        if plan["errors"] or plan["overflow"]:
            return result
        if expected_rows is not None:
            def frozen(rows):
                return sorted(json.dumps(dict(row, fixture_date=datetime.fromisoformat(
                    str(row["fixture_date"]).replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()),
                    sort_keys=True) for row in rows)
            if frozen(plan["rows"]) != frozen(expected_rows):
                raise ValueError("APPROVED_DISCOVERY_MANIFEST_CHANGED")
        if write and plan["rows"]:
            result["inserted"] = apply_fixture_discovery_plan(engine,payloads,start,end,
                expected_rows=plan['rows'],approved_scopes=approved_scopes,event_proofs=event_proofs,preflight_plan=plan)
        result["locality_conflicts"] = plan.get("locality_conflicts", [])
        result["passed"] = True
    except Exception as error:
        result["errors"].append(str(error) if type(error) is ValueError and str(error).isupper() else type(error).__name__)
    finally:
        result["provider_requests"] = client.requests_made - initial
        result["quota"] = client.quota
        result["quota_fresh"] = client.quota_is_fresh()
        result["provider_http_status"] = getattr(client, "last_status_code", None)
        result["retry_after_present"] = bool(getattr(client, "retry_after", None))
        result["shared_request_budget"] = max_requests
        result["would_insert"] = len(result["rows"])
        result["held_count"] = len(result["held"])
        result["coverage_complete"] = not result["held"] and not result["errors"] and not result["overflow"]
        result["rows"] = [dict(row, fixture_date=row["fixture_date"].isoformat()) for row in result["rows"]]
    return result


def apply_fixture_discovery_plan(engine, payloads, start, end, *, expected_rows, approved_scopes=None, event_proofs=None, preflight_plan=None):
    """Controlled exact <=50 candidate publication; caller must separately authorize hosted writes.

    Supports explicitly frozen initial-recovery windows without widening scheduled discovery.
    The same transaction protects old fixtures and canonical inputs for both call sites.
    """
    planner_options = {} if approved_scopes is None else dict(approved_scopes=approved_scopes,event_proofs=event_proofs)
    plan = preflight_plan
    if plan is None:
        with engine.connect() as connection:
            plan = plan_fixture_discovery(connection,payloads,start,end,**planner_options)
    if plan['errors'] or plan['overflow']:
        raise ValueError('DISCOVERY_PREFLIGHT_FAILED')
    def frozen(rows):
        return sorted(json.dumps(dict(row,fixture_date=datetime.fromisoformat(str(row['fixture_date']).replace('Z','+00:00')).astimezone(timezone.utc).isoformat()),sort_keys=True) for row in rows)
    if frozen(plan['rows']) != frozen(expected_rows):
        raise ValueError('APPROVED_DISCOVERY_MANIFEST_CHANGED')
    if not plan['rows'] and not plan.get('existing_venue_reviews'):
        return 0
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.exec_driver_sql("SET LOCAL lock_timeout = '10s'")
            connection.exec_driver_sql("SET LOCAL statement_timeout = '120s'")
            connection.exec_driver_sql("SET LOCAL idle_in_transaction_session_timeout = '120s'")
            # Serialize discovery and existing ingestion; protect resolver inputs too.
            connection.exec_driver_sql("LOCK TABLE fixtures IN SHARE ROW EXCLUSIVE MODE")
            connection.exec_driver_sql("LOCK TABLE teams, venues, venue_provider_refs, venue_names, team_identity_overrides IN SHARE MODE")
        locked = plan_fixture_discovery(connection, payloads, start, end, **planner_options)
        if locked["errors"] or locked["overflow"]:
            raise ValueError("DISCOVERY_REVALIDATION_FAILED")
        # A concurrent identical insertion is a no-op; any other drift aborts.
        planned = {r["fixture_id"]: r for r in plan["rows"]}
        if locked.get('existing_venue_reviews') != plan.get('existing_venue_reviews') or locked["held"] != plan["held"] or any(planned.get(r["fixture_id"]) != r for r in locked["rows"]):
            raise ValueError("DISCOVERY_PREIMAGE_CHANGED")
        fixtures = Table("fixtures", MetaData(), autoload_with=connection)
        before = {r["fixture_id"]: dict(r) for r in connection.execute(select(fixtures)).mappings()}
        locked_ids={r['fixture_id'] for r in locked['rows']}
        for fid,row in planned.items():
            if fid not in locked_ids:
                actual=before.get(fid)
                if actual is None:
                    raise ValueError('CONCURRENT_DISCOVERY_IDENTITY_CONFLICT')
                for field,value in row.items():
                    observed=actual[field]
                    if field=='fixture_date' and observed.tzinfo is None:
                        observed=observed.replace(tzinfo=timezone.utc)
                    if observed!=value:
                        raise ValueError('CONCURRENT_DISCOVERY_VALUE_CONFLICT')
        for row in locked["rows"]:
            connection.execute(fixtures.insert().values(**row))
        from backend.fixture_integrity import transaction_integrity
        transaction_integrity(connection, [p for items in payloads.values() for p in items],
                              preimages=before, manifest=locked.get('existing_venue_reviews'), stage='discovery')
        # Unresolved provider teams are stored without inventing canonical clubs.
        # Their exact provider identity and explicit hold commit with the event.
        from backend.fixture_integrity import SCHEDULE, identity, observation
        raw_by_id = {p['fixture']['id']: p for items in payloads.values() for p in items}
        for diagnostic in locked.get('existing_venue_reviews', []):
            fid = diagnostic['fixture_id']
            incoming = observation(raw_by_id[fid])
            if incoming['status'] not in {'CANC','ABD','AWD','WO'}:
                continue
            current = connection.execute(select(SCHEDULE).where(SCHEDULE.c.fixture_id==fid)).mappings().first()
            if current and current['provider_observation']==incoming and not (current['evidence']or{}).get('official_schedule'):
                evidence = dict(current['evidence'] or {})
                evidence['ingestion_provider_status'] = incoming['status']
                connection.execute(SCHEDULE.update().where(SCHEDULE.c.fixture_id==fid).values(
                    schedule_hold=True, state='SUSPECTED_CONFLICT', evidence=evidence))
        for row in locked['rows']:
            dependencies = locked.get('identity_dependencies', {}).get(row['fixture_id'])
            if dependencies:
                current = connection.execute(select(SCHEDULE).where(SCHEDULE.c.fixture_id==row['fixture_id'])).mappings().first()
                if current:
                    evidence = dict(current['evidence'] or {})
                    evidence['ingestion_dependencies'] = dependencies
                    connection.execute(SCHEDULE.update().where(SCHEDULE.c.fixture_id==row['fixture_id']).values(
                        schedule_hold=True, state='SUSPECTED_CONFLICT', evidence=evidence,
                        provider_observation=observation(raw_by_id[row['fixture_id']]), observed_at=datetime.now(timezone.utc)))
                else:
                    connection.execute(SCHEDULE.insert().values(fixture_id=row['fixture_id'],
                        identity=identity(row), state='SUSPECTED_CONFLICT',
                        provider_observation=observation(raw_by_id[row['fixture_id']]),
                        observed_at=datetime.now(timezone.utc), effective_kickoff=row['fixture_date'],
                        effective_status=row['status'], schedule_hold=True,
                        evidence={'ingestion_dependencies':dependencies}, conflicts=[], history=[], revision=1))
        after = {r["fixture_id"]: dict(r) for r in connection.execute(select(fixtures)).mappings()}
        if any(after.get(fid) != row for fid, row in before.items()) or set(after) - set(before) != {r["fixture_id"] for r in locked["rows"]}:
            raise ValueError("DISCOVERY_INSERT_ONLY_GUARD_FAILED")
        for row in locked["rows"]:
            actual = after[row["fixture_id"]]
            for field, value in row.items():
                observed = actual[field]
                if field == "fixture_date" and observed.tzinfo is None:
                    observed = observed.replace(tzinfo=timezone.utc)
                if observed != value:
                    raise ValueError("DISCOVERY_READBACK_FAILED")
        count = len(locked["rows"])
    return count
