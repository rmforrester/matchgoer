"""Reason-only alert presentation. Does not check health, send mail or change alerts."""
from html import escape
import re


def render(reason, observed, *, test=False, env=None):
    env = env or {}
    # Do not echo arbitrary exception messages or configuration into an email.
    code = reason if isinstance(reason, str) and re.fullmatch(r'[A-Z][A-Z0-9_]{1,100}', reason) else 'UNCLASSIFIED_ALERT'
    unknown_evidence = ('MONITOR_CHECK_FAILED', 'MONITOR_CHECK_UNAVAILABLE', 'RECOVERY_ACCEPTANCE',
                        'RETENTION', 'ALERT_UNAVAILABLE')
    amber = any(token in code for token in unknown_evidence) or code == 'UNCLASSIFIED_ALERT'
    status = 'GREEN' if test else 'AMBER' if amber else 'RED'
    if code.startswith('SUPABASE_AUTH_'):
        scope, finding = 'Supabase Auth backup', 'The Auth backup operation did not complete successfully.'
    elif code.startswith('SUPABASE_PHOTOS_'):
        scope, finding = 'Private photo backup', 'The private photo backup operation did not complete successfully.'
    elif code == 'SUPABASE_IDENTITY_CONTINUITY_EXCEPTION':
        scope, finding = 'Auth identity continuity', 'The identity check found a failure or could not establish continuity.'
    elif code.startswith('SUPABASE_'):
        scope, finding = 'Supabase recovery check', 'Supabase recovery protection requires attention.'
    elif code.startswith('RECOVERY_ACCEPTANCE_'):
        scope, finding = 'Deletion-safe restore readiness', 'Required restore-acceptance evidence could not be validated.'
    elif code.startswith('DELETION_SUPPRESSION_'):
        scope, finding = 'Deletion protection', 'A deletion-suppression record could not be made durable.'
    else:
        scope, finding = 'PostgreSQL backup check', 'The backup operation or verification reported an exception.'
    if test:
        finding = 'Safe delivery test only. No production health check or restore was performed.'
    elif 'MONITOR_CHECK_' in code:
        finding = 'The checker could not establish backup health; a failed backup is not confirmed.'
    elif 'RETENTION' in code:
        finding = 'Backup cleanup/retention needs review; this alert does not establish backup creation failure.'
    subject = f'[{status}] Matchgoer recovery — '+('safe test alert' if test else 'attention required')
    verdict = ('Delivery test; no operational health verdict.' if test else
               'Action required for the recovery check below.' if status == 'RED' else
               'Attention required; recovery status is not fully confirmed by this alert.')
    action = ('No operational action required for this synthetic example.' if test else
              'Inspect the technical receipt and restore evidence. Do not bypass mandatory deletion replay.'
              if code.startswith('RECOVERY_ACCEPTANCE_') else
              'Investigate the identity-check receipt; preserve accounts and do not automatically relink identities.'
              if code == 'SUPABASE_IDENTITY_CONTINUITY_EXCEPTION' else
              'Preserve immediate unpublication and stop irreversible erasure until suppression journaling is durable.'
              if code.startswith('DELETION_SUPPRESSION_') else
              'Inspect the source receipt, access and recent backup results. Do not restore into production.')
    reference = 'Existing Railway source-service logs / BACKUP_ALERT; UTC day '+observed.date().isoformat()
    repo, run = env.get('GITHUB_REPOSITORY', ''), env.get('GITHUB_RUN_ID', '')
    if re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo) and re.fullmatch(r'[0-9]+', run):
        reference = 'GitHub checker receipt: https://github.com/'+repo+'/actions/runs/'+run
    lines = [subject, verdict, '', 'Status | Check | Finding', f'{status} | {scope} | {finding}',
             '', 'Action required', action,
             '', 'Metrics and changes', 'Observed UTC day: '+observed.date().isoformat(),
             'Change from previous comparable check: unavailable in this reason-only alert.',
             'Counts, backup timestamp and artifact checksums: see the source technical receipt.',
             '', 'Scope and evidence',
             'Other backup/Auth/photo outcomes are not established by this alert.',
             'Independent checker scheduling is not verified by backup creation.',
             'This notification does not establish a new successful restore.',
             '', 'Technical receipt', reference, 'Reason: '+code]
    e = lambda x: escape(str(x), quote=True)
    color = {'GREEN':'#17643b','AMBER':'#805700','RED':'#a82424'}[status]
    html = ('<!doctype html><html><body><main style="max-width:640px;margin:auto;padding:16px;'
            'font:16px/1.5 Arial,sans-serif;color:#202522;overflow-wrap:anywhere">'
            f'<h1 style="font-size:23px;color:{color}">{e(status)} — Matchgoer recovery</h1>'
            f'<p><strong>{e(verdict)}</strong></p>'
            '<table style="width:100%;table-layout:fixed;border-collapse:collapse;font-size:13px">'
            '<colgroup><col style="width:64px"><col style="width:108px"><col></colgroup><thead><tr>'
            '<th align="left">Status</th><th align="left">Check</th><th align="left">Finding</th>'
            f'</tr></thead><tbody><tr><td style="white-space:nowrap;font-weight:bold;padding:8px">{status}</td>'
            f'<td style="padding:8px;overflow-wrap:normal">{e(scope)}</td><td style="padding:8px">{e(finding)}</td></tr></tbody></table>'
            '<h2 style="font-size:18px">Action required</h2><p>'+e(action)+'</p>'
            '<h2 style="font-size:18px">Metrics and changes</h2><p>Observed UTC day: '+e(observed.date().isoformat())+'<br>'
            'Previous comparison unavailable; counts and checksums are in the source receipt.</p>'
            '<h2 style="font-size:18px">Scope</h2><p>Other systems are not established by this alert. '
            'Backup creation does not verify independent scheduling or a successful restore.</p>'
            '<h2 style="font-size:18px">Technical receipt</h2><p>'+e(reference)+'<br>Reason: '+e(code)+'</p>'
            '</main></body></html>')
    return {'subject':subject,'text':'\n'.join(lines),'html':html}


# Executive report: aggregate-only inputs; legacy critical alert rendering above is unchanged.
def account_metrics(users, mappings, now, continuity):
    from datetime import datetime, timedelta, time
    from zoneinfo import ZoneInfo
    unique = {str(u['id']): u for u in users}
    bindings = {}
    for row in mappings:
        bindings.setdefault(str(row['subject']), set()).add(row['user_id'])
    internal = {1347, 830}  # Same established /session analytics audience classification.
    mix = {'external': 0, 'internal_test': 0, 'unclassified': 0}
    for subject in unique:
        targets = bindings.get(subject, set())
        kind = 'unclassified' if len(targets) != 1 else 'internal_test' if next(iter(targets)) in internal else 'external'
        mix[kind] += 1
    end = datetime.combine(now.astimezone(ZoneInfo('America/New_York')).date(), time.min,
                           tzinfo=ZoneInfo('America/New_York'))
    def stamp(value):
        value = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace('Z', '+00:00'))
        if value.tzinfo is None: raise ValueError('NAIVE_AUTH_CREATION_TIME')
        return value
    dates = [stamp(u['created_at']) for u in unique.values()]
    growth = {}
    for days, label in [(1, 'yesterday'), (7, 'seven_days'), (30, 'thirty_days')]:
        start = end - timedelta(days=days)
        current = sum(start <= t < end for t in dates)
        previous = sum(start-timedelta(days=days) <= t < start for t in dates)
        growth[label] = {'current': current, 'previous': previous, 'change': current-previous,
                         'start': start.isoformat(), 'end_exclusive': end.isoformat()}
    affected = len({subject for subject in unique if len(bindings.get(subject, set())) != 1})
    return {'auth_accounts': len(unique), 'audience': mix, 'growth': growth,
            'affected_auth_accounts': affected if continuity.get('passed') is True else None, 'continuity': continuity,
            'basis': 'Currently retained Auth creation dates; not a complete historical registration ledger.',
            'classification_basis': 'Existing analytics audience; external is not independently verified non-test status.'}


def _known_checker_slot_gap(checks, now):
    """Only the acknowledged slot mismatch, with a successful run in one daily period.

    This affects founder actionability only; it never certifies verification or
    changes independent_checks' existing expected-slot/health thresholds.
    """
    from datetime import datetime, timedelta
    e = checks.get('verification_evidence') or {}
    if e.get('reason') != 'EXPECTED_SLOT_UNCONFIRMED' or e.get('conclusion') != 'success':
        return False
    try:
        started = datetime.fromisoformat(e['started_at_utc'].replace('Z', '+00:00'))
        due = now.replace(hour=10, minute=35, second=0, microsecond=0)
        if now < due: due -= timedelta(days=1)
        return (started.tzinfo is not None and due-timedelta(days=1) <= started < due
                and e.get('required_since_utc') == due.isoformat()
                and re.fullmatch(r'[0-9]+', str(e.get('run_id', ''))) is not None)
    except (KeyError, TypeError, ValueError):
        return False


def account_founder_action(metrics, checks, now):
    """Executive action policy; diagnostic verdicts and critical send paths stay intact."""
    c = (metrics or {}).get('continuity') or {}
    urgent = []; attention = []
    counts = ['new_orphans', 'changed_identity_relationships', 'duplicate_relationships',
              'current_user_binding_failures', 'malformed_relationships', 'acknowledged_orphan_status_changes']
    if c.get('passed') is False or any(type(c.get(k)) is int and c[k] > 0 for k in counts) or (type((metrics or {}).get('affected_auth_accounts')) is int and metrics['affected_auth_accounts'] > 0):
        urgent.append('Urgently investigate account continuity; preserve accounts and do not automatically relink identities.')
    elif c.get('passed') is not True:
        attention.append('Investigate unavailable account-continuity evidence before treating accounts as healthy.')
    for key, action in [('backup', 'Urgently investigate failed backup creation; preserve the last verified recovery point.'),
                        ('independent', 'Urgently investigate the failed independent recovery check; preserve recovery protections.'),
                        ('restore', 'Urgently investigate failed retained restore acceptance; do not bypass deletion replay.')]:
        if checks.get(key) is False: urgent.append(action)
    if checks.get('backup') is None:
        attention.append('Investigate missing backup-creation evidence; check the scheduled execution receipt.')
    unknown = [k for k in ('independent', 'restore') if checks.get(k) is None]
    if unknown and not _known_checker_slot_gap(checks, now):
        reason = (checks.get('verification_evidence') or {}).get('reason')
        actions = {
            'CHECKER_EVIDENCE_RETRIEVAL_UNAVAILABLE': 'Investigate the failed checker-metadata retrieval; independent verification cannot currently be established.',
            'CHECKER_RUN_MISSING': 'Investigate the missing completed scheduled checker; inspect its execution history.',
            'CHECKER_SOURCE_UNEXPECTED': 'Investigate the unexpected checker trigger or branch; required scheduled-source evidence is unavailable.',
            'EXPECTED_SLOT_UNCONFIRMED': 'Investigate stale or unsuccessful scheduled-checker evidence; the known one-period timing limitation no longer explains it.',
        }
        attention.append(actions.get(reason, 'Investigate missing independent verification or retained restore evidence in the checker receipt.'))
    storage = checks.get('postgres_storage')
    if storage:
        status = storage.get('status')
        if status == 'RED': urgent.append('Urgently review PostgreSQL storage headroom and arrange a safe capacity correction.')
        elif status == 'AMBER': attention.append('Review PostgreSQL storage growth and the diagnostic expansion recommendation.')
        elif status != 'GREEN' and not (status == 'UNVERIFIED' and storage.get('evidence_reason') == 'READ_ACCESS_UNAVAILABLE'):
            attention.append('Investigate the new or unclassified PostgreSQL storage observation failure.')
    actions = urgent + attention
    return ('RED' if urgent else 'AMBER' if attention else 'GREEN', ' '.join(actions) if actions else 'None.')


def render_accounts(metrics, checks, now):
    def number(value): return str(value) if type(value) is int and value >= 0 else 'UNVERIFIED'
    def state(value): return 'GREEN' if value is True else 'RED' if value is False else 'UNVERIFIED'
    continuity = (metrics or {}).get('continuity') or {}
    passed = continuity.get('passed')
    account = state(passed)
    labels = [('Accounts', account), ('Backup creation', state(checks.get('backup'))),
              ('Independent verification', state(checks.get('independent'))),
              ('Retained restore acceptance', state(checks.get('restore')))]
    if 'postgres_storage' in checks:
        labels.append(('PostgreSQL storage', checks['postgres_storage']['status']))
    diagnostic_overall = 'RED' if any(s == 'RED' for _, s in labels) else 'AMBER' if any(s == 'UNVERIFIED' for _, s in labels) else 'GREEN'
    overall, action = account_founder_action(metrics, checks, now)
    m = metrics or {}; mix = m.get('audience') or {}; growth = m.get('growth') or {}
    lines = [f'[{overall}] Matchgoer Accounts & Recovery',
             ' / '.join(f'{name}: {status}' for name,status in labels),
             'Diagnostic assessment: '+diagnostic_overall,
             'Affected current Auth accounts: '+number(m.get('affected_auth_accounts')),
             'Registered Auth accounts: '+number(m.get('auth_accounts'))+'; application registered records: '+number(m.get('application_registered_records')),
             'External / internal-test / unclassified: '+' / '.join(number(mix.get(k)) for k in ['external','internal_test','unclassified'])]
    for key, title in [('yesterday','Yesterday'),('seven_days','Last 7 days'),('thirty_days','Last 30 days')]:
        g = growth.get(key) or {}; change = g.get('change')
        lines.append(f'{title}: {number(g.get("current"))}; prior comparable period {number(g.get("previous"))}; change '+(f'{change:+d}' if type(change) is int else 'UNVERIFIED'))
    loss = 0 if passed is True else None
    lines += ['Unexpected identity losses detected: '+number(loss),
              'Known retained orphans: '+number(continuity.get('acknowledged_unresolved_orphans'))+'; unexplained: '+number(continuity.get('new_orphans')),
              'Growth uses complete Eastern-time calendar periods and unique Auth accounts, not linked login methods.',
              'Creation counts cover retained accounts; deleted historical registrations are not fully represented.',
              'External/internal classification follows existing analytics rules, not forensic test-account proof.',
              'Restore acceptance does not certify a restore of the latest backup.',
              'Founder action: '+action,
              'Technical receipt: ACCOUNTS_RECOVERY_DETAIL; observed '+now.isoformat()+' UTC.']
    if 'postgres_storage' in checks:
        try:
            from .storage_reporting import lines as storage_lines
        except ImportError:
            from storage_reporting import lines as storage_lines
        lines[-1:-1] = storage_lines(checks['postgres_storage'])
    e = lambda value: escape(str(value), quote=True)
    return {'subject': lines[0], 'text': '\n'.join(lines),
            'html': '<!doctype html><meta charset="utf-8"><main style="max-width:640px;margin:auto;font:16px/1.45 Arial">'+''.join('<p>'+e(line)+'</p>' for line in lines[1:])+'</main>'}


def collect_accounts(now):
    try:
        from . import supabase_recovery as s
        from .identity_monitor import baseline, classify
    except ImportError:
        import supabase_recovery as s
        from identity_monitor import baseline, classify
    # No email, names, provider identities, tokens, sessions or password columns are selected.
    with s.connect_pg(s.pg_config()) as conn:
        with conn.cursor() as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute('SET LOCAL statement_timeout=15000')
            cur.execute('SELECT id::text,created_at FROM auth.users')
            users = [dict(id=i, created_at=t) for i,t in cur.fetchall()]
        conn.rollback()
    with s.connect_pg(s.b.pg_environment()) as conn:
        with conn.cursor() as cur:
            cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            cur.execute('SET LOCAL statement_timeout=15000')
            cur.execute('SELECT i.issuer,i.subject,i.user_id,u.account_status FROM user_identities i JOIN users u USING(user_id)')
            rows = [dict(issuer=i,subject=subject,user_id=u,account_status=st) for i,subject,u,st in cur.fetchall()]
            cur.execute("SELECT count(*) FROM users WHERE account_status='registered'")
            application_count = cur.fetchone()[0]
        conn.rollback()
    result = classify(rows, {u['id'] for u in users}, baseline())
    metrics = account_metrics(users, rows, now, result)
    metrics['application_registered_records'] = application_count
    return metrics


def independent_checks(now):
    import json, urllib.request
    from datetime import datetime, timedelta
    # Reuse the existing independent workflow, without triggering it or requiring a new secret.
    url = 'https://api.github.com/repos/rmforrester/matchgoer/actions/workflows/postgres-backup-check.yml/runs?per_page=1&status=completed&event=schedule&branch=master'
    request = urllib.request.Request(url, headers={'User-Agent':'Matchgoer-Accounts-Recovery/1.0','Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=15) as response:
        raw = response.read(262145)
    if len(raw) > 262144: raise ValueError('CHECKER_METADATA_TOO_LARGE')
    runs = json.loads(raw)['workflow_runs']
    if not runs: return {'independent':None,'restore':None,'verification_evidence':{'reason':'CHECKER_RUN_MISSING'}}
    run = runs[0]
    if run.get('event') != 'schedule' or run.get('head_branch') != 'master': return {'independent':None,'restore':None,'verification_evidence':{'reason':'CHECKER_SOURCE_UNEXPECTED'}}
    started = datetime.fromisoformat(run['created_at'].replace('Z','+00:00'))
    due = now.replace(hour=10, minute=35, second=0, microsecond=0)
    if now < due: due -= timedelta(days=1)
    if started < due:
        evidence = {'reason':'EXPECTED_SLOT_UNCONFIRMED','started_at_utc':started.isoformat(),
                    'required_since_utc':due.isoformat(),'conclusion':run.get('conclusion'),
                    'run_id':str(run.get('id')) if type(run.get('id')) is int else None}
        return {'independent':None,'restore':None,'verification_evidence':evidence}
    good = run['conclusion'] == 'success'
    # Overall success requires both existing verification steps. A failed aggregate cannot
    # identify whether backup objects, restore evidence, or workflow setup failed.
    return {'independent': True if good else False if run.get('conclusion') == 'failure' else None, 'restore': True if good else None,
            'independent_run_id':str(run.get('id')) if type(run.get('id')) is int else None,
            'independent_started_at_utc':started.isoformat()}


def same_incident_already_alerted(metrics, checks, outcomes, events):
    """Same invocation only; never deduplicate an independent/new/unknown finding."""
    if not metrics or (metrics.get('continuity') or {}).get('passed') is not True:
        return False
    if any(checks.get(k) is not True for k in ('independent', 'restore')):
        return False
    storage = checks.get('postgres_storage')
    if storage and storage.get('status') != 'GREEN':
        return False
    if (outcomes.get('railway_postgresql') or {}).get('process_succeeded') is not False:
        return False
    if (outcomes.get('supabase') or {}).get('process_succeeded') is not True:
        return False
    failures = [e for e in events if e.get('event') == 'BACKUP_FAILED']
    alerts = [e for e in events if e.get('event') == 'BACKUP_ALERT']
    if len(failures) != 1 or len(alerts) != 1:
        return False
    reason = failures[0].get('reason')
    a = alerts[0]
    return bool(reason and a.get('reason') == reason and a.get('accepted') is True and a.get('email_id'))


def daily_accounts(outcomes, now, *, incident_events=(), storage_observation=None, previous_storage_observation=None):
    import json
    try:
        from . import backup as b
    except ImportError:
        import backup as b
    try: metrics = collect_accounts(now)
    except Exception: metrics = None
    try: checks = independent_checks(now)
    except Exception:
        checks = {'independent':None,'restore':None,
                  'verification_evidence':{'reason':'CHECKER_EVIDENCE_RETRIEVAL_UNAVAILABLE'}}
    sources = [outcomes.get(k) or {} for k in ['railway_postgresql','supabase']]
    checks['backup'] = (False if any(x.get('process_succeeded') is False for x in sources) else
                        True if all(x.get('process_succeeded') is True and not x.get('probe_only') for x in sources) else None)
    try:
        from .storage_reporting import assess, report as storage_report
    except ImportError:
        from storage_reporting import assess, report as storage_report
    # No capacity credential is added. Missing authorized evidence remains explicit.
    checks['postgres_storage'] = (assess(storage_observation, previous_storage_observation, now)
                                  if storage_observation is not None else storage_report(b,now))
    print(json.dumps({'event':'ACCOUNTS_RECOVERY_DETAIL','observed_at_utc':now.isoformat(),
                      'metrics':metrics,'checks':checks}),flush=True)
    try:
        payload = render_accounts(metrics, checks, now)
    except Exception as error:
        raise b.BackupError('BACKUP_ACCOUNTS_PRESENTATION_FAILED',
                            diagnostics={'transport':'INVALID_RESPONSE'}) from None
    # Retain the executive report even if its redundant same-run send is coalesced.
    print(json.dumps({'event':'ACCOUNTS_RECOVERY_PRESENTATION','subject':payload['subject'],
                      'text':payload['text']}),flush=True)
    if same_incident_already_alerted(metrics, checks, outcomes, incident_events):
        result = {'event':'ACCOUNTS_RECOVERY_NOTIFICATION_COALESCED',
                  'reason':'SAME_RUN_INCIDENT_ALREADY_ALERTED','immediate_critical_alert_preserved':True}
        print(json.dumps(result),flush=True)
        return result
    delivered = b.alert('DAILY_ACCOUNTS_RECOVERY', now, payload=payload)
    print(json.dumps({'event':'ACCOUNTS_RECOVERY_NOTIFICATION_RESULT',**delivered}),flush=True)
    return delivered
