"""Provider -> stored -> actual geographic serving, and persistent review dependencies.

Pure reporting: never writes identities, venues or publication policies.
"""
from datetime import timedelta, date
from backend.fixture_coverage import fixture_rows, stamp
from backend.fixture_integrity import ACTIVE


def summarize(state, snapshot):
    now = stamp(snapshot['snapshot_utc'])
    serving = {row['fixture_id']: row for row in fixture_rows(snapshot)}
    fixtures = {row['fixture_id']: row for row in snapshot['fixtures']}
    policies = {row['fixture_id']: row for row in snapshot['policies']}
    schedules = {row['fixture_id']: row for row in snapshot['schedule']}
    scopes, cases, groups = [], {}, {}
    retired = []

    def add(fid, reason, observed=None, dependency=None, reviewed=False):
        row = serving.get(fid) or {}
        raw = fixtures.get(fid) or {}
        observed = observed or {}
        kickoff = row.get('kickoff') or observed.get('kickoff')
        if not kickoff or stamp(kickoff) <= now:
            return
        key = dependency or f'{reason}:{row.get("ground_id") or (observed.get("venue") or {}).get("id") or fid}'
        item = dict(fixture_id=fid, reason=reason, dependency=key, kickoff=kickoff,
                    league_id=row.get('league_id',observed.get('league_id')), season=row.get('season',observed.get('season')),
                    country=row.get('country',observed.get('country')), competition=row.get('competition',observed.get('competition')),
                    home_team=raw.get('home_team'), away_team=raw.get('away_team'),
                    ground_id=row.get('ground_id'), provider_venue=observed.get('venue'),
                    provider_teams=observed.get('teams'), reviewed_hold=reviewed,
                    state='HELD_WITH_REASON' if fid in fixtures else 'INGESTION_EXCEPTION')
        cases[(fid, key)] = item
        return item

    observed_by_id = {}
    for entry in state.get('scopes', {}).values():
        expected = {int(fid): value for fid, value in entry.get('observations', {}).items()
                    if stamp(value['kickoff']) > now}
        observed_by_id.update(expected)
        cohort = {fid: row for fid, row in serving.items()
                  if (row['league_id'], row['season']) == (entry['league_id'], entry['season'])
                  and stamp(row['kickoff']) > now}
        matching = set(expected) & set(cohort)
        missing = sorted(set(expected) - matching)
        stale = sorted(fid for fid, value in expected.items()
                       if (now.date() - date.fromisoformat(value['observed'])).days >= 7)
        for fid in missing:
            reason = entry.get('ingestion_exceptions', {}).get(str(fid), 'INGESTION_GAP')
            if fid in fixtures:
                reason = 'STORED_PROVIDER_IDENTITY_OR_STATUS_CONFLICT'
            add(fid, reason, expected[fid])
        scopes.append(dict(country=entry['country'], competition=entry['competition'],
            league_id=entry['league_id'], season=entry['season'],
            provider_future_fixture_count=len(expected), stored_future_fixture_count=len(cohort),
            provider_ids_stored=len(matching), public=sum(cohort[fid]['visible'] for fid in matching),
            held=sum(cohort[fid]['eligible'] and not cohort[fid]['visible'] for fid in matching),
            excluded=sum(not cohort[fid]['eligible'] for fid in matching), missing_fixture_ids=missing,
            ingestion_exceptions={str(fid):entry.get('ingestion_exceptions', {}).get(str(fid),'INGESTION_GAP') for fid in missing},
            stale_provider_fixture_ids=stale, inventory_complete=not entry['pending'] and not stale and (not (expected or cohort) or (now.date()-date.fromisoformat(entry['metadata_seen'])).days<7),
            pending_slices=len(entry['pending']), slice_exception=entry.get('last_error'), new_provider_season=bool(entry.get('new_season')),
            detected=entry.get('detected')))

    # Rebuilt from current full-season serving facts EVERY run, including scopes not visited today.
    for fid, row in serving.items():
        if stamp(row['kickoff']) <= now or not row['eligible']:
            continue
        if row['visible']:
            observed = observed_by_id.get(fid) or {}
            if observed.get('location_outcome') in {'POSSIBLE_GROUND_MOVE','VENUE_LOCALITY_CONFLICT'} or observed.get('location_outcome','').startswith('UNRESOLVED_'):
                case = add(fid, observed['location_outcome'], observed)
                if case: case['state'] = 'PUBLIC_REVIEW'
            continue
        observed = observed_by_id.get(fid) or {}
        schedule = schedules.get(fid) or {}
        prior = schedule.get('provider_observation') or {}
        provider_teams = observed.get('teams') or {}
        terminal = observed.get('status') in {'CANC','ABD','AWD','WO'}
        matching_provider_identity = all((provider_teams.get(side) or {}).get('id')==prior.get(side+'_team_id') for side in ('home','away'))
        if terminal and matching_provider_identity and not (schedule.get('evidence') or {}).get('official_schedule'):
            retired.append(dict(fixture_id=fid,reason='PROVIDER_CANCELLED_EVENT'))
            continue
        policy = policies.get(fid) or {}
        reviewed = (policy.get('state') in {'DISPUTED','UNRESOLVED'}
                    and bool(policy.get('source_url') or policy.get('evidence_sha256')
                             or policy.get('actor') and not policy['actor'].startswith('AUTOMATED_')))
        dependencies = (schedules.get(fid, {}).get('evidence') or {}).get('ingestion_dependencies', [])
        if dependencies:
            for dependency in dependencies:
                reason=dependency.get('reason','NEW_TEAM_IDENTITY')
                add(fid, reason, observed_by_id.get(fid), reason+':' + str(dependency['provider_team_id']), reviewed)
        else:
            observed = observed_by_id.get(fid)
            reason = row['primary_reason'] or 'UNEXPLAINED_DISCOVER_RESTRICTION'
            if reason == 'CANONICAL_GROUND_UNRESOLVED' and observed:
                reason = observed.get('location_outcome') or 'VENUE_IDENTITY_UNRESOLVED'
            add(fid, reason, observed, reviewed=reviewed)
    for item in cases.values():
        key = item['dependency']
        group = groups.setdefault(key, dict(dependency=key, reason=item['reason'], fixture_ids=[],
            first_kickoff=item['kickoff'], reviewed_hold=item['reviewed_hold']))
        group['fixture_ids'].append(item['fixture_id'])
        group['reviewed_hold'] = group['reviewed_hold'] and item['reviewed_hold']
        group['first_kickoff'] = min(group['first_kickoff'], item['kickoff'])
    dependencies = list(groups.values())
    for group in dependencies:
        group['fixture_ids'] = sorted(set(group['fixture_ids']))
        group['affected_fixture_count'] = len(group['fixture_ids'])
    dependencies.sort(key=lambda group: (
        stamp(group['first_kickoff']) > now + timedelta(hours=72),
        -group['affected_fixture_count'], group['reason'] != 'NEW_TEAM_IDENTITY',
        group['first_kickoff'], group['dependency']))
    metadata_exceptions = [dict(country=name, **error) for name,value in state.get('countries',{}).items() for error in value.get('exceptions',[])]
    metadata_exceptions += [dict(country=name, **result) for name,value in state.get('countries',{}).items() for result in value.get('results',[]) if result.get('state')=='SUPPORTED_LEAGUE_METADATA_MISSING']
    metadata_pending = [name for name in state.get('supported_countries',[]) if name not in state.get('countries',{}) or (now.date()-date.fromisoformat(state['countries'][name]['checked'])).days>=7]
    return dict(status='CHECKED', scopes=scopes, retired_provider_events=retired, metadata_exceptions=metadata_exceptions, metadata_pending_countries=metadata_pending, cases=list(cases.values()), dependencies=dependencies,
        actionable_fixture_count=len({item['fixture_id'] for item in cases.values() if not item['reviewed_hold']}),
        reviewed_hold_fixture_count=len({item['fixture_id'] for item in cases.values() if item['reviewed_hold']}),
        missing_fixture_count=sum(len(scope['missing_fixture_ids']) for scope in scopes),
        incomplete_seasons=sum(not scope['inventory_complete'] for scope in scopes),
        new_seasons=[scope for scope in scopes if scope['new_provider_season'] and scope['detected'] == now.date().isoformat()],
        note='Observed provider IDs, not an official schedule guarantee. Pending/stale slices are never declared complete; current serving facts determine PUBLIC/HELD.')


def email_lines(summary):
    if not summary or summary.get('status') != 'CHECKED':
        return []
    lines = []
    for scope in summary.get('new_seasons', [])[:3]:
        lines.append(f"NEW PROVIDER SEASON: {scope['country']} / {scope['competition']} {scope['season']}: "
                     f"{scope['provider_future_fixture_count']} provider observed, {scope['provider_ids_stored']} stored, "
                     f"{scope['public']} public, {scope['held']} held, {scope.get('excluded',0)} excluded; {scope['pending_slices']} slices pending.")
    if summary.get('metadata_exceptions'):
        lines.append(f"Provider season metadata: {len(summary['metadata_exceptions'])} exception(s); full detail in receipt.")
    if summary.get('metadata_pending_countries'):
        lines.append(f"Season metadata: {len(summary['metadata_pending_countries'])} country check(s) pending/stale within the shared budget.")
    if summary['missing_fixture_count']:
        lines.append(f"INGESTION GAP: {summary['missing_fixture_count']} observed provider fixture(s) require review; complete IDs in receipt.")
    if summary['incomplete_seasons']:
        lines.append(f"Provider inventory: {summary['incomplete_seasons']} season(s) pending/stale; no completeness pass claimed.")
    actionable = [group for group in summary['dependencies'] if not group['reviewed_hold']]
    if actionable:
        lines.append(f"UNRESOLVED FUTURE INVENTORY: {summary['actionable_fixture_count']} fixtures / {len(actionable)} dependencies.")
        lines.extend(f"{group['reason']}: {group['affected_fixture_count']} fixtures; first {group['first_kickoff']}."
                     for group in actionable[:3])
    return lines
