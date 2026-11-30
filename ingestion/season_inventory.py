"""Bounded provider inventory in the existing discovery stage and run receipts.

No catalogue creation, season tables, parallel scheduler or hold-release path.
"""
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import select, inspect

from backend.fixture_integrity import RUNS, CURRENT_RUN, ACTIVE, FINISHED, utc

VERSION = 1
METADATA_DAYS = 7
SLICE_DAYS = 31
MAX_METADATA_CALLS = 9
MAX_INGESTION_TRANSACTIONS = 3


def load_state(engine):
    if engine is None or not inspect(engine).has_table(RUNS.name):
        return dict(version=VERSION, countries={}, scopes={})
    with engine.connect() as connection:
        # Checkpointed failed runs are useful too; never replay a stale successful cursor.
        for receipt in connection.execute(select(RUNS.c.receipt).order_by(RUNS.c.started_at.desc()).limit(100)).scalars():
            state = (receipt or {}).get('season_inventory')
            if state and state.get('version') == VERSION:
                return deepcopy(state)
    return dict(version=VERSION, countries={}, scopes={})


def checkpoint(engine, state, write):
    run = CURRENT_RUN.get()
    if not write or run is None:
        return
    with engine.begin() as connection:
        prior = dict(connection.execute(select(RUNS.c.receipt).where(RUNS.c.run_id == run.run_id)).scalar_one())
        prior['season_inventory'] = deepcopy(state)
        connection.execute(RUNS.update().where(RUNS.c.run_id == run.run_id).values(receipt=prior))


def windows(start, end):
    while start <= end:
        stop = min(end, start + timedelta(days=SLICE_DAYS - 1))
        yield [start.isoformat(), stop.isoformat()]
        start = stop + timedelta(days=1)


def usable_future(item, now):
    try:
        return (type(item['fixture']['id']) is int and item['fixture']['id'] > 0
                and utc(item['fixture']['date']) > now
                and (item['fixture'].get('status') or {}).get('short') not in FINISHED | {'CANC','ABD','AWD','WO'})
    except (KeyError, TypeError, ValueError):
        return False


def compact(item):
    return dict(kickoff=item['fixture']['date'], status=(item['fixture'].get('status') or {}).get('short') or 'UNKNOWN_PROVIDER_STATUS',
                teams=item.get('teams'), venue=item['fixture'].get('venue') or {})


def run_season_inventory(engine, client, day, registry, *, write=False, ceiling=750,
                         country=None, previous=None):
    from ingestion.global_discovery import configured_scope, scope_object, event_proofs
    from ingestion.pipeline import plan_fixture_discovery, apply_fixture_discovery_plan
    proofs = event_proofs(registry)
    state = deepcopy(previous) if previous is not None else load_state(engine)
    now = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
    for entry in state['scopes'].values():
        entry['pending'] = [window for window in entry['pending'] if window[1] >= day.isoformat()]
        for fid, observed in list(entry['observations'].items()):
            if utc(observed['kickoff']) <= now:
                entry['observations'].pop(fid)
                entry['ingestion_exceptions'].pop(fid,None)
    initial = client.requests_made
    report = dict(version=VERSION, passed=True, metadata=[], slices=[], exceptions=[], accounting_exceptions=[], inserted=0, atomic_ingestion_calls=0)
    approved = {}
    for item in registry['scopes']:
        if configured_scope(item) and (country is None or item['country'] == country):
            key = item['country'], item['league_id']
            approved.setdefault(key, []).append(item)

    state['supported_countries'] = sorted({key[0] for key in approved})

    def save():
        checkpoint(engine, state, write)

    def capacity():
        # The caller has already reserved highlights and the global discovery ceiling.
        if client.failures or client.requests_made >= ceiling:
            return False
        if not client.quota_is_fresh():
            if client.requests_made + 2 > ceiling:
                return False
            client.get('/status', use_cache=False)
        return not client.failures and client.requests_made < ceiling and client.highlights_quota_available()

    def age(value):
        return (day - date.fromisoformat(value)).days if value else 10**6

    countries = sorted({key[0] for key in approved},
                       key=lambda name: (state['countries'].get(name, {}).get('checked', ''), name))
    for name in countries[:MAX_METADATA_CALLS]:
        if age(state['countries'].get(name, {}).get('checked')) < METADATA_DAYS:
            continue
        if not capacity():
            break
        try:
            # Uncached metadata: an old cache must not conceal a newly advertised season.
            records = client.get('/leagues', use_cache=False, complete_inventory=True, country=name)
            country_result = []
            country_exceptions = []
            seen = set()
            for record in records:
                lid = record.get('league', {}).get('id')
                if (name, lid) not in approved:
                    continue  # No scope expansion from a provider catalogue response.
                if record.get('country', {}).get('name') != name or lid in seen:
                    raise ValueError('METADATA_SCOPE_CONFLICT')
                seen.add(lid)
                templates = approved[(name, lid)]
                known = max(x['provider_season'] for x in templates)
                floor = min(x['provider_season'] for x in templates)
                template = max(templates, key=lambda x: x['provider_season'])
                newer = []
                years = set()
                for season in record.get('seasons', []):
                    year = season.get('year')
                    if type(year) is not int or year < floor:
                        continue
                    if year in years:
                        raise ValueError('DUPLICATE_SEASON_METADATA')
                    years.add(year)
                    if year > known:
                        newer.append(year)
                    key = f'{lid}/{year}'
                    try:
                        start, end = date.fromisoformat(season['start']), date.fromisoformat(season['end'])
                        if end < start:
                            raise ValueError()
                    except (KeyError, TypeError, ValueError):
                        country_exceptions.append(dict(league_id=lid, season=year, reason='SEASON_DATES_INCOMPLETE'))
                        report['exceptions'].append(country_exceptions[-1])
                        continue
                    if end < day:
                        continue
                    entry = state['scopes'].setdefault(key, dict(country=name, league_id=lid, season=year,
                        competition=template['display_name'], observations={}, ingestion_exceptions={},
                        pending=[], last_work='', cycle_completed=None, detected=day.isoformat(), new_season=year > known))
                    # Provider boundaries are evidence, not calendar-year guesses.
                    if entry.get('metadata_start') != start.isoformat() or entry.get('metadata_end') != end.isoformat():
                        entry['pending'] = list(windows(max(day,start), end))
                    entry.update(metadata_start=start.isoformat(), metadata_end=end.isoformat(), metadata_seen=day.isoformat())
                    if not entry['pending'] and age(entry.get('cycle_completed')) >= METADATA_DAYS:
                        entry['pending'] = list(windows(max(day, start), end))
                country_result.append(dict(league_id=lid, known_season=known, new_seasons=newer,
                    state='NEW_PROVIDER_SEASON' if newer else 'NEXT_SEASON_NOT_AVAILABLE'))
            for (_, lid) in sorted(key for key in approved if key[0] == name and key[1] not in seen):
                country_result.append(dict(league_id=lid, state='SUPPORTED_LEAGUE_METADATA_MISSING'))
            state['countries'][name] = dict(checked=day.isoformat(), results=country_result, exceptions=country_exceptions)
            report['metadata'].extend(dict(country=name, **item) for item in country_result)
            save()
        except Exception as error:
            report['passed'] = False
            report['exceptions'].append(dict(country=name, reason=type(error).__name__))
            break  # No speculative retries or silently accepted partial metadata.

    # One slice per scope per pass; oldest work first, preventing a large season from monopolising progress.
    eligible = [entry for entry in state['scopes'].values()
                if (entry['country'], entry['league_id']) in approved and entry['pending']]
    eligible.sort(key=lambda e: (not (e['new_season'] and e['cycle_completed'] is None), e['last_work'], e['pending'][0][0], e['league_id'], e['season']))
    while eligible:
        eligible.sort(key=lambda e: (not (e['new_season'] and e['cycle_completed'] is None), e['last_work'], e['pending'][0][0], e['league_id'], e['season']))
        entry = eligible.pop(0)
        if write and report['atomic_ingestion_calls'] >= MAX_INGESTION_TRANSACTIONS:
            break
        if not capacity():
            break
        lo, hi = entry['pending'][0]
        if hi < day.isoformat():
            entry['pending'].pop(0)
            save()
            continue
        lo = max(lo, day.isoformat())
        start = datetime.combine(date.fromisoformat(lo), datetime.min.time(), tzinfo=timezone.utc)
        end = datetime.combine(date.fromisoformat(hi) + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        templates = approved[(entry['country'], entry['league_id'])]
        template = max(templates, key=lambda x: x['provider_season'])
        scope = replace(scope_object(template, registry.get('venue_reviews', ()), registry.get('team_reviews', ()),
                                    registry.get('home_ground_reviews', ())), provider_season=entry['season'],
                        display_season=str(entry['season']), retain_unresolved_teams=True)
        received_ids=[]
        try:
            items = client.fixtures_between(scope.league_id, scope.provider_season, lo, hi)
            received_ids=sorted({item.get('fixture',{}).get('id') for item in items if type(item.get('fixture',{}).get('id')) is int})
            # Validate exact scope/date even when all records are already stored.
            valid, seen = [], {}
            for item in items:
                fid = item.get('fixture', {}).get('id')
                if type(fid) is not int or fid <= 0:
                    raise ValueError('MALFORMED_PROVIDER_FIXTURE_ID')
                if fid in seen and seen[fid] != item:
                    raise ValueError('CONTRADICTORY_PROVIDER_DUPLICATE')
                seen[fid] = item
                league = item.get('league', {})
                if (league.get('id'), league.get('season'), league.get('country')) != (scope.league_id, scope.provider_season, scope.country):
                    raise ValueError('IDENTITY_SCOPE_MISMATCH')
                if not start <= utc(item['fixture']['date']) < end:
                    raise ValueError('OUTSIDE_PROVIDER_SLICE')
                if usable_future(item, now):
                    valid.append(item)
                else:
                    report['accounting_exceptions'].append(dict(fixture_id=fid,reason='PROVIDER_STATUS_OR_KICKOFF_EXCLUDED'))
            valid = [seen[fid] for fid in sorted({x['fixture']['id'] for x in valid})]
            # A complete refreshed date slice is authoritative for provider presence, not for venue release.
            for fid, observed in list(entry['observations'].items()):
                if lo <= observed['kickoff'][:10] <= hi:
                    entry['observations'].pop(fid)
                    entry['ingestion_exceptions'].pop(fid, None)
            for item in valid:
                entry['observations'][str(item['fixture']['id'])] = dict(compact(item), observed=day.isoformat(), league_id=scope.league_id, season=scope.provider_season, country=scope.country, competition=scope.display_name)
            inserted = 0
            deferred = False
            for offset in range(0, len(valid), 50):
                payloads = {(scope.league_id, scope.provider_season): valid[offset:offset+50]}
                with engine.connect() as connection:
                    plan = plan_fixture_discovery(connection, payloads, start, end, approved_scopes=(scope,), event_proofs=proofs)
                if plan['errors'] or plan['overflow']:
                    raise ValueError('INVENTORY_PLAN_REJECTED')
                for fid, outcome in plan.get('location_outcomes', {}).items():
                    if str(fid) in entry['observations']:
                        entry['observations'][str(fid)]['location_outcome'] = outcome
                for review in plan.get('existing_venue_reviews', []):
                    entry['observations'][str(review['fixture_id'])]['location_outcome'] = review['reason']
                report['accounting_exceptions'].extend(plan['held'])
                for held in plan['held']:
                    entry['ingestion_exceptions'][str(held['fixture_id'])] = held['reason']
                if write and (plan['rows'] or plan.get('existing_venue_reviews')):
                    if report['atomic_ingestion_calls'] >= MAX_INGESTION_TRANSACTIONS:
                        deferred = True
                        report['accounting_exceptions'].extend(dict(fixture_id=item['fixture']['id'],reason='INGESTION_TRANSACTION_BUDGET_DEFERRED')for item in valid[offset:])
                        break
                    count = apply_fixture_discovery_plan(engine, payloads, start, end,
                        expected_rows=plan['rows'], approved_scopes=(scope,), event_proofs=proofs, preflight_plan=plan)
                    inserted += count
                    report['inserted'] += count
                    report['atomic_ingestion_calls'] += 1
                save()  # Durable after each bounded, atomic ingestion commit, including partial runs.
            if not deferred:
                entry['pending'].pop(0)
            entry['last_work'] = day.isoformat()
            if not entry['pending']:
                entry['cycle_completed'] = day.isoformat()
            entry.pop('last_error',None)
            report['slices'].append(dict(league_id=scope.league_id, season=scope.provider_season,
                start=lo, end=hi, provider_future_fixture_count=len(valid), inserted=inserted,
                deferred_reason='INGESTION_TRANSACTION_BUDGET_DEFERRED' if deferred else None))
            save()
            if entry['pending'] and not deferred:
                eligible.append(entry)
        except Exception as error:
            entry['last_work'] = day.isoformat()
            entry['last_error'] = dict(reason=type(error).__name__, fixture_ids=received_ids)
            report['accounting_exceptions'].extend(dict(fixture_id=fid,reason='INVENTORY_SLICE_FAILURE')for fid in received_ids)
            report['passed'] = False
            report['exceptions'].append(dict(league_id=scope.league_id, season=scope.provider_season,
                                             start=lo, end=hi, reason=type(error).__name__,fixture_ids=received_ids))
            save()
            break
    save()
    metadata_pending = [name for name in state['supported_countries'] if age(state['countries'].get(name,{}).get('checked'))>=METADATA_DAYS]
    metadata_unknown = any(value.get('exceptions') or any(result.get('state')=='SUPPORTED_LEAGUE_METADATA_MISSING' for result in value.get('results',[])) for value in state['countries'].values())
    report['coverage_complete'] = bool(report['passed'] and not metadata_pending and not metadata_unknown and not any(entry['pending'] or entry['ingestion_exceptions'] for entry in state['scopes'].values()))
    report['metadata_pending_countries'] = metadata_pending
    report.update(provider_requests=client.requests_made-initial, state=state,
        pending_slices=sum(len(x['pending']) for x in state['scopes'].values()),
        next_metadata_check_days=METADATA_DAYS,
        note='Counts are checked date-slice unions; a season is complete only after all pending slices succeed. No pass for unobserved provider inventory.')
    return report
