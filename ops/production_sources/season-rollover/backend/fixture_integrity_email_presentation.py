"""Presentation only. Alert decisions and integrity classifications live elsewhere."""
from collections import Counter
from html import escape

LABELS = {
    'VENUE_UNKNOWN': 'Venue not identified', 'UNRESOLVED_VENUE': 'Venue not resolved',
    'VENUE_COORDINATES_MISSING': 'Stadium coordinates missing',
    'VENUE_COORDINATE_COUNTRY_CONFLICT': 'Stadium location conflicts with its country',
    'VENUE_DISPUTED': 'Venue is disputed',
    'VERIFIED_VENUE_ASSIGNMENT_REGRESSION': 'A verified venue assignment changed',
    'VERIFIED_FIXTURE_IDENTITY_REGRESSION': 'A verified fixture identity changed',
}


def label(reason):
    return LABELS.get(reason, str(reason).replace('_', ' ').capitalize())


def comparison(current, previous):
    """Only already-recorded, like-for-like reconciliation metrics; no state writes."""
    def metrics(run):
        receipt = (run or {}).get('receipt') or {}
        report = receipt.get('report') or {}
        accounting = receipt.get('accounting') or {}
        values = {'New fixtures': accounting.get('inserted'),
                  'Fixture updates': accounting.get('updated'),
                  'Provider requests': report.get('total_provider_requests')}
        return {k: v for k, v in values.items() if type(v) is int}
    current_report = ((current or {}).get('receipt') or {}).get('report') or {}
    previous_report = ((previous or {}).get('receipt') or {}).get('report') or {}
    comparable = bool(current_report.get('mode') and
                      current_report.get('mode') == previous_report.get('mode') and
                      current_report.get('policy') == previous_report.get('policy') and
                      (current or {}).get('source_sha') == (previous or {}).get('source_sha'))
    old = metrics(previous) if comparable else {}
    return {'metrics': [{'name': k, 'value': v, 'delta': v-old[k] if k in old else None,
                         'limit': current_report.get('max_requests') if k=='Provider requests' else None}
                        for k, v in metrics(current).items()],
            'previous_run_id': previous.get('run_id') if previous and comparable else None,
            'previous_scheduled_for': str(previous.get('scheduled_for')) if previous and comparable else None,
            'warning_delta_available': False}


def render_detail(health, summary, now):
    """GREEN preview is supported; the caller preserves quiet-on-success delivery."""
    failed = health.get('passed') is not True
    critical = summary.get('critical_count', 0)
    warnings = summary.get('warning_count', 0)
    deferred = summary.get('deferred_scopes') or []
    checked = summary.get('current_facts_rechecked') is True
    coverage = summary.get('league_coverage') or {}
    coverage_checked = coverage.get('status') == 'CHECKED' and coverage.get('primary_period') == 'FULL_SEASON'
    worldwide = coverage.get('totals', {}).get('Worldwide', {}).get('FULL_SEASON', {})
    coverage_gap = bool(worldwide.get('missing'))
    gaps = bool(summary.get('groups') or summary.get('coverage_entries') or warnings or deferred or not checked
                or not coverage_checked or coverage_gap)
    inventory = summary.get('provider_inventory') or {}
    gaps = gaps or inventory.get('status') == 'UNAVAILABLE' or bool(inventory.get('metadata_exceptions') or inventory.get('metadata_pending_countries') or inventory.get('missing_fixture_count') or inventory.get('actionable_fixture_count') or inventory.get('incomplete_seasons'))
    status = 'RED' if failed or critical else 'AMBER' if gaps else 'GREEN'
    title = 'critical incident' if status == 'RED' else 'coverage warning' if status == 'AMBER' else 'healthy'
    subject = f'[{status}] Matchgoer fixtures — {title}'
    verdict = ('Action required: reconciliation execution or its monitoring evidence needs investigation.' if failed else
               'Action required: fixture checks found a critical venue-integrity issue.' if critical else
               'Reconciliation is healthy; fixture coverage needs attention.' if status == 'AMBER' else
               'Fixture checks are healthy. No action required.')
    rows = [
        ('RED' if failed else 'GREEN', 'Reconciliation',
         'Successful execution is not confirmed' if failed else 'Completed successfully'),
        ('RED' if critical else 'GREEN' if checked else 'AMBER', 'Venue integrity',
         f'{critical} critical fixture(s)' if checked else 'Not checked; current venue evidence unavailable'),
        ('AMBER' if warnings or summary.get('coverage_entries') or not checked or not coverage_checked or coverage_gap else 'GREEN', 'Coverage',
         (f"Stored Discover (full season): {worldwide['visible']}/{worldwide['eligible']}; "
          f'{warnings} imminent warning fixture(s); gaps are not execution failures') if coverage_checked else
         'League coverage not checked; no coverage pass claimed'),
        ('AMBER' if deferred or not checked else 'GREEN', 'Discovery budget',
         f'{len(deferred)} competition scope(s) deferred' if checked else 'Not checked'),
    ]
    actions = []
    if failed:
        reason = health.get('reason') or 'EXECUTION_EVIDENCE_UNAVAILABLE'
        actions.append(f'Check reconciliation execution/monitoring evidence ({reason}). '
                       'Missing evidence does not prove that reconciliation failed.')
    if critical:
        actions.append(f'Investigate {critical} critical venue-integrity fixture(s). '
                       'Keep existing location safeguards in place; do not guess a replacement venue.')
        cases = [x for x in summary.get('urgent', []) if x.get('priority') == 'P0']
        for item in cases[:3]:
            teams = ' vs '.join(str(item[k]) for k in ('home_team', 'away_team') if item.get(k))
            actions.append(f"{teams+' — ' if teams else ''}Fixture {item['fixture_id']}: {label(item['reason'])}.")
        if len(cases) > 3:
            actions.append(f'{len(cases)-3} additional critical reason entries are in the technical receipt.')
    if status == 'AMBER':
        actions.append('Review unresolved coverage when practical. Unaffected fixtures continue normally.')
        if deferred:
            actions.append('Some competition discovery checks were deferred by the existing budget; '
                           'coverage for those scopes is not confirmed by this run.')
    metrics = []
    context = summary.get('presentation_comparison') or {}
    for item in context.get('metrics', []):
        delta = item.get('delta')
        change = f" ({delta:+d} versus previous comparable run)" if delta is not None else ' (comparison unavailable)'
        limit = item.get('limit')
        cap = f' / {limit}' if type(limit) is int else ''
        metrics.append(f"{item['name']}: {item['value']}{cap}{change}")
    if context.get('previous_run_id'):
        metrics.append(f"Compared with {context['previous_scheduled_for']} UTC; run {context['previous_run_id']}.")
    metrics.append('Coverage-warning change: unavailable; the previous rechecked summary is not retained here.')
    from backend.fixture_coverage import email_lines
    metrics.extend(email_lines(summary.get('league_coverage')))
    from backend.provider_inventory import email_lines as inventory_email_lines
    metrics.extend(inventory_email_lines(summary.get('provider_inventory')))
    categories = Counter(x['reason'] for x in summary.get('urgent', []) if x.get('priority') == 'P1')
    for reason, count in categories.most_common(3):
        metrics.append(f'Top warning reason: {label(reason)} — {count} reason entries (may overlap).')
    for title,key in [('Venue locality conflicts requiring review','actionable_locality_conflicts'),
                      ('Provider/canonical identity conflicts requiring review','provider_identity_conflicts')]:
        cases = summary.get(key) or []
        metrics.append(f'{title}: {len(cases)}')
        for case in cases[:3]:
            bound = case.get('current_bound_ground_locality') or case.get('bound_ground_locality') or 'unbound'
            observed = case.get('current_observed_provider_locality') or case.get('observed_provider_locality') or 'not supplied'
            name = case.get('current_observed_provider_name') or case.get('provider_venue_name')
            suffix = f" ({name})" if key == 'provider_identity_conflicts' and name else ''
            metrics.append(f"{case['fixture_id']} {bound} ? observed {observed}{suffix}")
    metrics.append('Complete raw diagnostics and review cases: technical receipt/detail (not limited to the first 100 warnings).')
    if not context.get('metrics'):
        metrics.append('Insert/update/request metrics are not available in this alert.')
    references = [f"Reconciliation receipt: fixture_integrity_runs / {summary.get('run_id') or health.get('run_id') or 'unavailable'}",
                  'Full current alert detail: Railway Fixture Integrity monitor logs / FIXTURE_INTEGRITY_MONITOR_DETAIL',
                  'Full observed fixture IDs/reasons: the referenced reconciliation receipt; email is a summary.',
                  'Not checked here: backups, Auth/photo recovery or independent backup-checker scheduling.']
    if deferred:
        references.append('Deferred scopes (competition/season): ' + ', '.join(
            f"{x['league_id']}/{x['season']}" for x in deferred))
    lines = [subject, verdict, f"Checked: {now.strftime('%Y-%m-%d UTC')}", '', 'Status | System | Result']
    lines += [' | '.join(row) for row in rows]
    if actions: lines += ['', 'Action required'] + ['- '+x for x in actions]
    lines += ['', 'Metrics and changes'] + ['- '+x for x in metrics]
    lines += ['', 'Technical references'] + references
    color = {'GREEN': '#17643b', 'AMBER': '#805700', 'RED': '#a82424'}[status]
    e = lambda x: escape(str(x), quote=True)
    table = ''.join('<tr>'+''.join(f'<td style="padding:8px;border-bottom:1px solid #ddd;vertical-align:top;'
                    f'{"white-space:nowrap;font-weight:bold" if i == 0 else "overflow-wrap:normal"}">{e(v)}</td>'
                    for i,v in enumerate(row))+'</tr>' for row in rows)
    bullets = lambda values: '<ul>'+''.join(f'<li style="margin:8px 0">{e(x)}</li>' for x in values)+'</ul>'
    html = ('<!doctype html><html><body><main style="max-width:640px;margin:auto;padding:16px;'
            'font:16px/1.5 Arial,sans-serif;color:#202522;overflow-wrap:anywhere">'
            f'<h1 style="font-size:23px;color:{color}">{e(status)} — Matchgoer fixtures</h1>'
            f'<p><strong>{e(verdict)}</strong></p><p>{e(now.strftime("%Y-%m-%d UTC"))}</p>'
            '<table style="width:100%;table-layout:fixed;border-collapse:collapse;font-size:13px">'
            '<colgroup><col style="width:64px"><col style="width:108px"><col></colgroup><thead><tr>'
            '<th align="left" style="padding:8px">Status</th><th align="left" style="padding:8px">System</th><th align="left" style="padding:8px">Result</th>'
            f'</tr></thead><tbody>{table}</tbody></table>'
            + ('<h2 style="font-size:18px">Action required</h2>'+bullets(actions) if actions else '')
            + '<h2 style="font-size:18px">Metrics and changes</h2>'+bullets(metrics)
            + '<h2 style="font-size:18px">Technical references</h2>'+bullets(references)+'</main></body></html>')
    return {'subject': subject, 'text': '\n'.join(lines), 'html': html}



def visibility_movement(before, after, verified_ids=()):
    """Exact common-fixture comparison only; never substitute aggregate percentage movement."""
    if before is None or after is None:
        return {k:None for k in ['verified_recoveries','new_unresolved_inventory','protective_exclusions','unexpected_visibility_losses','ordinary_inventory_added','ordinary_inventory_removed']}
    b = {r['fixture_id']:r for r in before}; a = {r['fixture_id']:r for r in after}
    if len(b) != len(before) or len(a) != len(after): raise ValueError('DUPLICATE_VISIBILITY_LEDGER')
    common = b.keys() & a.keys()
    gains = {i for i in common if not b[i]['visible'] and a[i]['visible']}
    losses = {i for i in common if b[i]['visible'] and not a[i]['visible']}
    protected = {i for i in losses if a[i].get('held') is True}
    return {'verified_recoveries':len(gains & set(verified_ids)),
            'new_unresolved_inventory':sum(a[i].get('eligible') is True and not a[i]['visible'] for i in a.keys()-b.keys()),
            'protective_exclusions':len(protected), 'unexpected_visibility_losses':len(losses-protected),
            'ordinary_inventory_added':len(a.keys()-b.keys()),'ordinary_inventory_removed':len(b.keys()-a.keys())}


def executive_context(current, previous=None, before=None, after=None, verified_ids=()):
    receipt = (current or {}).get('receipt') or {}; report = receipt.get('report') or {}
    discovery = report.get('global_fixture_discovery') or {}; rollover = discovery.get('season_inventory') or {}
    metrics = visibility_movement(before, after, verified_ids)
    movement = (receipt.get('league_coverage') or {}).get('fixture_movements') or {}
    prior_ledger = (((previous or {}).get('receipt') or {}).get('league_coverage') or {}).get('fixture_ledger') or {}
    current_ledger = (receipt.get('league_coverage') or {}).get('fixture_ledger') or {}
    # Use the writer's completed, atomic frame, not a later live monitoring snapshot.
    valid_frame = (movement.get('reconciled') is True and movement.get('status') == 'CHECKED'
                   and prior_ledger.get('run_id') == (previous or {}).get('run_id')
                   and current_ledger.get('run_id') == (current or {}).get('run_id')
                   and movement.get('opening_utc') == prior_ledger.get('snapshot_utc')
                   and movement.get('closing_utc') == current_ledger.get('snapshot_utc')
                   and current_ledger.get('run_id') is not None)
    if valid_frame:
        categories = movement['categories']
        n = lambda key: categories.get(key, {}).get('count', 0)
        metrics.update(new_public_inventory=n('new_public_inventory'),
                       recovered_existing_fixtures=n('recovered_existing_fixtures'),
                       new_unresolved_inventory=n('new_unresolved_inventory'),
                       protective_exclusions=n('protective_exclusions'),
                       unexpected_visibility_losses=n('unexpected_visibility_losses'),
                       ordinary_inventory_added=movement['delta']['stored'] + sum(-g['delta']['stored'] for g in categories.values() if g['delta']['stored'] < 0),
                       ordinary_inventory_removed=sum(-g['delta']['stored'] for g in categories.values() if g['delta']['stored'] < 0),
                       natural_inventory_departures=n('natural_future_inventory_departures'),
                       movement_frame=movement['frame_id'], movement_interval=[movement['opening_utc'],movement['closing_utc']],
                       movement_opening=movement['opening'], movement_closing=movement['closing'],
                       movement_delta=movement['delta'], movement_reconciled=True)
    metrics['movement_status'] = movement.get('status', 'UNVERIFIED') if valid_frame else 'BASELINE' if movement.get('status') == 'BASELINE' else 'UNVERIFIED'
    return {**metrics,
            'provider_requests':(current or {}).get('requests_attempted'),
            'provider_ceiling':report.get('max_requests'),
            'rollover_progress':len(rollover['metadata'])+len(rollover.get('slices') or []) if isinstance(rollover.get('metadata'),list) else None,
            'rollover_metadata_results':len(rollover['metadata']) if isinstance(rollover.get('metadata'),list) else None,
            'rollover_slices_advanced':len(rollover['slices']) if isinstance(rollover.get('slices'),list) else None,
            'confirmed_public_integrity_defects':None}


def fixture_founder_action(health, summary, diagnostic_status):
    """Actionability only; preserve render_detail and its critical escalation guard."""
    metrics = summary.get('executive_metrics') or {}
    critical = summary.get('critical_count') or 0
    if diagnostic_status == 'RED':
        if health.get('passed') is not True:
            return 'RED', 'Urgently investigate reconciliation execution or missing monitoring evidence; preserve safeguards.'
        return 'RED', 'Urgently review '+str(critical)+' critical fixture-integrity finding(s); preserve protective holds.'
    defects = metrics.get('confirmed_public_integrity_defects')
    if type(defects) is int and defects > 0:
        return 'RED', 'Urgently review '+str(defects)+' confirmed incorrect public fixture(s); protect supporters before coverage recovery.'
    used, cap = metrics.get('provider_requests'), metrics.get('provider_ceiling')
    if type(used) is int and type(cap) is int and used > cap:
        return 'RED', 'Urgently investigate the exceeded provider request ceiling; do not increase the limit.'
    actions = []
    for key, title in [('unexpected_visibility_losses','unexpected fixture visibility loss(es)'),
                       ('new_unresolved_inventory','newly unresolved fixture(s)'),
                       ('protective_exclusions','new protective exclusion(s)')]:
        n = metrics.get(key)
        if type(n) is int and n > 0:
            actions.append('Review '+str(n)+' '+title+' in the movement receipt; retain integrity holds.')
    if summary.get('current_facts_rechecked') is not True:
        actions.append('Investigate unavailable current fixture-integrity evidence.')
    cov = summary.get('league_coverage') or {}
    if cov.get('status') != 'CHECKED' or cov.get('primary_period') != 'FULL_SEASON':
        actions.append('Investigate missing or invalid coverage evidence.')
    retention = cov.get('fixture_retention_execution')
    if retention and retention.get('status') != 'CHECKED':
        actions.append('Investigate ledger retention progress; new detail is withheld until cleanup is healthy.')
    if metrics.get('movement_status') in ('UNVERIFIED','UNAVAILABLE'):
        actions.append('Investigate unavailable comparable fixture-movement evidence; do not infer zero changes.')
    inventory = summary.get('provider_inventory') or {}
    if inventory.get('status') in ('UNAVAILABLE','FAILED') or inventory.get('metadata_exceptions'):
        actions.append('Investigate provider-inventory evidence or metadata failures in the receipt.')
    return ('AMBER', ' '.join(actions)) if actions else ('GREEN', 'None.')


def render(health, summary, now):
    # Retain the complete existing escalation calculation; only replace presentation.
    prior = render_detail(health, summary, now)
    diagnostic_status = prior['subject'].split(']')[0].lstrip('[')
    def count(v): return f'{v:,}' if type(v) is int and v >= 0 else 'UNVERIFIED'
    checks = 'GREEN' if health.get('passed') is True else 'RED' if health.get('passed') is False else 'UNVERIFIED'
    checked = summary.get('current_facts_rechecked') is True
    critical = summary.get('critical_count') if checked else None
    metrics = summary.get('executive_metrics') or {}
    cov = summary.get('league_coverage') or {}; coverage_checked = cov.get('status') == 'CHECKED' and cov.get('primary_period') == 'FULL_SEASON'
    retention = cov.get('fixture_retention_execution')
    status, action = fixture_founder_action(health, summary, diagnostic_status)
    subject = f'[{status}] Matchgoer Fixture Operations'
    lines = [subject, 'Diagnostic assessment: '+diagnostic_status, 'Reconciliation: '+checks+'; critical integrity findings: '+count(critical),
             'New confirmed incorrect public fixtures: '+count(metrics.get('confirmed_public_integrity_defects')),
             ('Recovered existing fixtures: '+count(metrics.get('recovered_existing_fixtures')) if metrics.get('movement_status') == 'CHECKED' else 'Verified recoveries: '+count(metrics.get('verified_recoveries')))+'; newly unresolved inventory: '+count(metrics.get('new_unresolved_inventory')),
             'New protective exclusions: '+count(metrics.get('protective_exclusions'))+'; unexpected visibility losses: '+count(metrics.get('unexpected_visibility_losses'))]
    for scope in ['British & Irish','Worldwide']:
        c = ((cov.get('totals') or {}).get(scope) or {}).get('FULL_SEASON') or {}
        known = coverage_checked and all(type(c.get(k)) is int for k in ['visible','eligible','missing','held'])
        line = scope+': '+('AMBER ' if known and c['missing'] else 'GREEN ' if known else '')+(f"{c['visible']:,}/{c['eligible']:,} public" if known else 'UNVERIFIED')
        if known and type(c.get('coverage_percent')) in (float,int): line += f" ({c['coverage_percent']:.2f}%)"
        delta = c.get('coverage_change_pp') if known else None
        inventory = c.get('inventory_change') if known else None
        line += '; coverage change '+(f'{delta:+.2f}pp' if type(delta) in (float,int) else 'UNVERIFIED')
        if type(inventory) is int: line += f'; eligible inventory {inventory:+d}'
        lines.append(line)
        if scope == 'Worldwide':
            lines.append('Existing non-public backlog: '+count(c.get('missing') if known else None)+'; explicit holds: '+count(c.get('held') if known else None))
    budget = count(metrics.get('provider_requests'))+'/'+count(metrics.get('provider_ceiling'))
    rollover = metrics.get('rollover_progress')
    inventory = summary.get('provider_inventory') or {}
    rollover_state = ('UNVERIFIED' if rollover is None else 'progress '+count(rollover) if rollover else
                      'pending / no progress; inspect residual capacity')
    lines += ['Provider requests: '+budget+'; deferred scopes: '+str(len(summary.get('deferred_scopes') or [])),
              'Rollover: '+(count(metrics.get('rollover_metadata_results'))+' metadata results; '+count(metrics.get('rollover_slices_advanced'))+' slices' if rollover is not None else rollover_state),
              ('New public inventory: '+count(metrics.get('new_public_inventory'))+'; naturally departed: '+count(metrics.get('natural_inventory_departures')) if metrics.get('movement_status') == 'CHECKED' else 'Ordinary inventory added/removed: '+count(metrics.get('ordinary_inventory_added'))+'/'+count(metrics.get('ordinary_inventory_removed'))),
              ('Movement reconciles opening/closing inventory; interval '+ ' to '.join(metrics['movement_interval']) if metrics.get('movement_status') == 'CHECKED' else 'Coverage change includes inventory movement; exact common-cohort attribution requires retained fixture ledgers. Backlog is not an execution failure.')]
    if metrics.get('movement_status') == 'CHECKED':
        lines.append('Comparable public inventory: '+str(metrics['movement_opening']['public'])+' → '+str(metrics['movement_closing']['public'])+
                     '; eligible '+str(metrics['movement_opening']['eligible'])+' → '+str(metrics['movement_closing']['eligible'])+'.')
    if retention:
        lines.append('Ledger retention: '+('GREEN' if retention.get('status') == 'CHECKED' else 'UNVERIFIED')+
                     '; detailed window30d; compacted '+count(retention.get('compacted'))+'.')
    lines += ['Founder action: '+action, 'Technical evidence: FIXTURE_INTEGRITY_MONITOR_DETAIL / fixture_integrity_runs; '+now.isoformat()+' UTC.']
    e = lambda value: escape(str(value), quote=True)
    return {'subject':subject,'text':'\n'.join(lines),
            'html':'<!doctype html><meta charset="utf-8"><main style="max-width:640px;margin:auto;font:16px/1.45 Arial">'+''.join('<p>'+e(x)+'</p>' for x in lines[1:])+'</main>'}
