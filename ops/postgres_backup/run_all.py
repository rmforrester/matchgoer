"""Independent bounded source outcomes; never skip PostgreSQL for Supabase failure."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def main():
    outcomes = {}
    incident_events = []
    for source, file in [('railway_postgresql', 'backup.py'), ('supabase', 'supabase_recovery.py')]:
        try:
            args = [sys.executable, str(ROOT / file)]
            probe = source == 'supabase' and os.environ.get('SUPABASE_RECOVERY_MODE') == 'probe'
            if probe:
                args.append('--probe')
            # Child critical emails remain immediate; only the parent summary can coalesce.
            # Bound stdout capture using a temporary stream instead of buffering unbounded logs.
            import tempfile
            with tempfile.TemporaryFile(mode='w+', encoding='utf8') as output:
                try:
                    r = subprocess.run(args, timeout=2800, stdout=output, text=True)
                finally:
                    output.seek(0)
                    for line in output:
                        print(line, end='', flush=True)
                        if source == 'railway_postgresql' and len(line) <= 16384 and len(incident_events) < 10:
                            try:
                                event = json.loads(line)
                                if event.get('event') in ('BACKUP_FAILED', 'BACKUP_ALERT'):
                                    incident_events.append({k:event.get(k) for k in ('event','reason','accepted','email_id')})
                            except (ValueError, AttributeError):
                                pass
            outcomes[source] = {'process_succeeded': r.returncode == 0, 'probe_only': probe}
        except subprocess.TimeoutExpired:
            outcomes[source] = {'process_succeeded': False, 'reason': 'SOURCE_PROCESS_TIMEOUT'}
    print(json.dumps({'event': 'INDEPENDENT_RECOVERY_SOURCE_OUTCOMES', 'sources': outcomes}), flush=True)
    try:
        from email_presentation import daily_accounts
        from backup import now
        daily_accounts(outcomes, now(), incident_events=incident_events)
    except Exception as error:
        # Presentation/transport must not skip or redefine either source's backup outcome.
        from backup import notification_diagnostics
        print(json.dumps({'event':'ACCOUNTS_RECOVERY_NOTIFICATION_UNAVAILABLE',
                          **notification_diagnostics(error)}), flush=True)
    return 0 if all(r['process_succeeded'] for r in outcomes.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
