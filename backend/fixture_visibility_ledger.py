"""Bounded, non-PII visibility evidence. Never changes fixture eligibility or policies."""
import hashlib
import json
from datetime import datetime

VERSION = 'fixture-visibility-ledger-v1'
MAX_ROWS = 100000
MAX_BYTES = 16 * 1024 * 1024
COLUMNS = ['fixture_id', 'league_id', 'season', 'home_team_id', 'away_team_id',
           'kickoff_epoch_utc', 'eligible', 'public', 'explicit_hold', 'canonical_ground_id',
           'reason', 'policy_revision', 'schedule_revision', 'status']
METRICS = ('stored', 'eligible', 'public', 'unresolved')


def instant(value):
    value = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace('Z', '+00:00'))
    if value.tzinfo is None:
        raise ValueError('LEDGER_REQUIRES_OFFSET')
    return value


def epoch(value):
    return int(instant(value).timestamp())


def encoded(value):
    return json.dumps(value, separators=(',', ':'), ensure_ascii=True).encode('utf-8')


def rows(ledger):
    if not ledger or ledger.get('status') != 'CHECKED' or ledger.get('version') != VERSION:
        raise ValueError('LEDGER_UNAVAILABLE_OR_VERSION_MISMATCH')
    if ledger.get('columns') != COLUMNS or len(ledger['rows']) > MAX_ROWS or len(encoded(ledger)) > MAX_BYTES:
        raise ValueError('LEDGER_SCHEMA_OR_SIZE')
    result = {}
    for row in ledger['rows']:
        # Locally established canonical teams may use negative IDs (e.g. Kalamaria).
        # Preserve them exactly; they are distinct from positive provider identities.
        if (len(row) != len(COLUMNS) or any(type(x) is not int or x <= 0 for x in row[:3])
                or any(type(x) is not int or x == 0 for x in row[3:5])):
            raise ValueError('LEDGER_INVALID_IDENTITY')
        if row[0] in result:
            raise ValueError('DUPLICATE_VISIBILITY_LEDGER')
        if any(type(x) is not bool for x in row[6:9]) or row[7] and not row[6]:
            raise ValueError('LEDGER_INVALID_STATE')
        if type(row[5]) is not int or row[5] < epoch(ledger['snapshot_utc']):
            raise ValueError('LEDGER_NON_FUTURE_ROW')
        result[row[0]] = row
    return result


def vector(row):
    return (1, int(row[6]), int(row[7]), int(row[6] and not row[7])) if row else (0, 0, 0, 0)


def totals(items):
    return dict(zip(METRICS, (sum(vector(r)[j] for r in items) for j in range(4))))


def build(snapshot, fixture_rows, eligibility_version, *, run_id=None):
    """Reuses the existing serving snapshot, including actual API SQL/geographic checks."""
    if len(fixture_rows) > MAX_ROWS:
        return dict(status='UNAVAILABLE', reason='LEDGER_ROW_LIMIT', version=VERSION)
    raw = {r['fixture_id']: r for r in snapshot['fixtures']}
    policies = {r['fixture_id']: r for r in snapshot['policies']}
    schedule = {r['fixture_id']: r for r in snapshot['schedule']}
    out = []
    for r in fixture_rows:
        f = raw[r['fixture_id']]; p = policies.get(r['fixture_id'], {}); s = schedule.get(r['fixture_id'], {})
        identity = {k: f[k] for k in COLUMNS[:5]}
        # A stale/mismatched policy is not proof of a protective exclusion.
        held = bool((p.get('state') in ('DISPUTED', 'UNRESOLVED') and p.get('identity') == identity)
                    or (s.get('schedule_hold') and s.get('identity') == identity))
        out.append([*[f[k] for k in COLUMNS[:5]], epoch(r['kickoff']), r['eligible'], r['visible'],
                    held, r['ground_id'], r['primary_reason'], p.get('revision'), s.get('revision'),
                    s.get('effective_status') or f['status']])
    result = dict(status='CHECKED', version=VERSION, eligibility_version=eligibility_version,
                  scope='ALL_STORED_FUTURE_EFFECTIVE_KICKOFF', snapshot_utc=snapshot['snapshot_utc'],
                  run_id=run_id, columns=COLUMNS, rows=sorted(out), totals=totals(out))
    if len(encoded(result)) > MAX_BYTES:
        return dict(status='UNAVAILABLE', reason='LEDGER_BYTE_LIMIT', version=VERSION)
    rows(result)  # Reject duplicate or malformed identities; no silent overwrite.
    return result


def departures(connection, previous, current_ids):
    """Indexed bounded lookups for disappeared IDs; no broad history scan/provider I/O."""
    from sqlalchemy import text
    try:
        missing = sorted(rows(previous).keys() - set(current_ids))
    except (ValueError, KeyError, TypeError):
        return []
    found = []
    for start in range(0, len(missing), 500):
        batch = missing[start:start + 500]
        from sqlalchemy import bindparam
        query = text('''SELECT f.fixture_id,f.league_id,f.season,f.home_team_id,f.away_team_id,
            coalesce(s.effective_kickoff,f.fixture_date) kickoff,
            coalesce(s.effective_status,f.status) status,s.superseded_by
            FROM fixtures f LEFT JOIN fixture_schedule_integrity s USING(fixture_id)
            WHERE f.fixture_id IN :ids''').bindparams(bindparam('ids', expanding=True))
        found.extend(dict(r) for r in connection.execute(query, {'ids': batch}).mappings())
    if connection.dialect.name == 'sqlite':
        from backend.fixture_integrity import utc
        for r in found:
            r['kickoff'] = utc(r['kickoff'])
    return [[*[r[k] for k in COLUMNS[:5]], epoch(r['kickoff']), r['status'], r['superseded_by']]
            for r in sorted(found, key=lambda x: x['fixture_id'])]


def compare(previous, current, departure_rows=()):
    """Exhaustive transitions with exact signed opening/closing reconciliation."""
    try:
        rows(current)
    except (ValueError, KeyError, TypeError) as error:
        return dict(status='UNVERIFIED', reason=str(error))
    if previous is None:
        return dict(status='BASELINE', reason='FIRST_LEDGER_RECEIPT_NO_HISTORICAL_COMPARISON')
    try:
        b, a = rows(previous), rows(current)
        if any(previous.get(k) != current.get(k) for k in ('eligibility_version', 'scope')):
            raise ValueError('LEDGER_COMPARISON_CONTRACT_CHANGED')
        if instant(previous['snapshot_utc']) >= instant(current['snapshot_utc']):
            raise ValueError('LEDGER_INTERVAL_NOT_INCREASING')
        if previous.get('run_id') and previous.get('run_id') == current.get('run_id'):
            raise ValueError('LEDGER_SAME_RUN')
        if totals(b.values()) != previous['totals'] or totals(a.values()) != current['totals']:
            raise ValueError('LEDGER_TOTAL_MISMATCH')
    except (ValueError, KeyError, TypeError) as error:
        return dict(status='UNVERIFIED', reason=str(error))
    gone = {r[0]: r for r in departure_rows}
    if len(gone) != len(departure_rows):
        return dict(status='UNVERIFIED', reason='DUPLICATE_DEPARTURE_EVIDENCE')
    groups = {}
    for fid in sorted(b.keys() | a.keys()):
        old, new = b.get(fid), a.get(fid)
        if old and new and old[:5] != new[:5]:
            category = 'identity_changed_unverified'
        elif not old:
            category = 'new_public_inventory' if new[7] else 'new_unresolved_inventory' if new[6] else 'new_excluded_inventory'
        elif not new:
            d = gone.get(fid)
            if d and old[:5] == d[:5] and d[5] < epoch(current['snapshot_utc']):
                category = 'natural_future_inventory_departures'
            else:
                category = 'missing_future_inventory_unverified'
        elif old[6] != new[6]:
            category = 'eligibility_reentries' if new[6] else 'protective_exclusions' if old[7] and new[8] else 'status_or_supersession_exclusions'
        elif old[7] != new[7]:
            category = 'recovered_existing_fixtures' if new[7] else 'protective_exclusions' if new[8] else 'unexpected_visibility_losses'
        else:
            continue
        group = groups.setdefault(category, dict(fixture_ids=[], count=0, delta=dict.fromkeys(METRICS, 0)))
        group['fixture_ids'].append(fid); group['count'] += 1
        for i, k in enumerate(METRICS):
            group['delta'][k] += vector(new)[i] - vector(old)[i]
    opening, closing = totals(b.values()), totals(a.values())
    delta = {k: sum(g['delta'][k] for g in groups.values()) for k in METRICS}
    assert all(opening[k] + delta[k] == closing[k] for k in METRICS), 'LEDGER_DOES_NOT_RECONCILE'
    frame = [previous.get('run_id'), current.get('run_id'), previous['snapshot_utc'], current['snapshot_utc']]
    return dict(status='UNVERIFIED' if any(k.endswith('_unverified') for k in groups) else 'CHECKED',
                frame_id=hashlib.sha256(encoded(frame)).hexdigest(), opening_utc=previous['snapshot_utc'],
                closing_utc=current['snapshot_utc'], opening=opening, closing=closing, delta=delta,
                categories=groups, reconciled=True,
                attribution='New inventory means new to the compared future-inventory frame, not necessarily a new provider ID. Observed recoveries do not prove editorial causality or official schedule completeness.')


def attach(connection, snapshot, fixture_rows, coverage, previous=None, *, run_id=None):
    """Bounded observational attachment; never stores prior ledgers recursively."""
    try:
        ledger = build(snapshot, fixture_rows, coverage['version'], run_id=run_id)
        prior = (previous or {}).get('fixture_ledger')
        evidence = departures(connection, prior, [r['fixture_id'] for r in fixture_rows]) if prior else []
        movement = compare(prior, ledger, evidence)
        payload = dict(fixture_ledger=ledger, fixture_movements=movement, fixture_departures=evidence)
        if len(encoded(payload)) > MAX_BYTES:
            raise ValueError('LEDGER_ATTACHMENT_BYTE_LIMIT')
        coverage.update(payload)
    except Exception as error:
        coverage.update(fixture_ledger=dict(status='UNAVAILABLE', reason=type(error).__name__, version=VERSION),
                        fixture_movements=dict(status='UNVERIFIED', reason='LEDGER_COLLECTION_FAILED'))
    return coverage
