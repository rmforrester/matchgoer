import importlib.util
import json
from pathlib import Path
from datetime import datetime, timezone
import unittest
from unittest.mock import patch, MagicMock
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path); m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
accounts=module('exec_accounts','ops/postgres_backup/email_presentation.py')
fixtures=module('exec_fixtures','ops/production_sources/season-rollover/backend/fixture_integrity_email_presentation.py')
NOW=datetime(2026,12,7,17,tzinfo=timezone.utc)
def continuity(**kw):
    r=dict(passed=True,acknowledged_unresolved_orphans=4,new_orphans=0);r.update(kw);return r
class Executive(unittest.TestCase):
    def metrics(self):
        users=[dict(id='a',created_at='2026-12-06T05:00:00Z'),dict(id='b',created_at='2026-12-07T05:00:00Z')]
        rows=[dict(subject='a',user_id=1347),dict(subject='b',user_id=9)]
        return accounts.account_metrics(users,rows,NOW,continuity())
    def summary(self,**kw):
        c=dict(visible=80,eligible=100,missing=20,held=3,coverage_percent=80,coverage_change_pp=-1.0,inventory_change=2)
        r=dict(current_facts_rechecked=True,critical_count=0,warning_count=0,groups=[],urgent=[],deferred_scopes=[],league_coverage=dict(status='CHECKED',primary_period='FULL_SEASON',totals={'Worldwide':{'FULL_SEASON':c},'British & Irish':{'FULL_SEASON':c}}));r.update(kw);return r
    def test_unique_accounts_not_provider_methods(self):
        u=[dict(id='a',created_at=NOW,providers=['email','apple']),dict(id='a',created_at=NOW)]
        m=accounts.account_metrics(u,[dict(subject='a',user_id=9)],NOW,continuity());self.assertEqual(m['auth_accounts'],1)
    def test_complete_eastern_period_boundary(self):
        m=self.metrics();self.assertEqual(m['growth']['yesterday']['current'],1);self.assertEqual(m['growth']['yesterday']['end_exclusive'],'2026-12-07T00:00:00-05:00')
    def test_expected_growth_not_identity_failure(self):
        m=self.metrics();self.assertEqual(m['auth_accounts'],2);self.assertEqual(m['affected_auth_accounts'],0);self.assertTrue(m['continuity']['passed'])
    def test_existing_audience_and_unclassified(self):
        m=self.metrics();self.assertEqual(m['audience'],dict(external=1,internal_test=1,unclassified=0))
    def test_known_orphans_not_affected_accounts(self):
        m=self.metrics();s=accounts.render_accounts(m,dict(backup=True,independent=True,restore=True),NOW);self.assertIn('[GREEN]',s['subject']);self.assertIn('Known retained orphans: 4',s['text'])
    def test_unexpected_identity_loss_keeps_red(self):
        m=self.metrics();m['continuity']=continuity(passed=False,new_orphans=1);m['affected_auth_accounts']=None;s=accounts.render_accounts(m,dict(backup=True,independent=True,restore=True),NOW);self.assertIn('[RED]',s['subject']);self.assertIn('unexplained: 1',s['text']);self.assertNotIn('Affected current Auth accounts: 0',s['text'])
    def test_failed_backup_red(self):self.assertIn('[RED]',accounts.render_accounts(self.metrics(),dict(backup=False),NOW)['subject'])
    def test_failed_verification_red(self):self.assertIn('[RED]',accounts.render_accounts(self.metrics(),dict(backup=True,independent=False),NOW)['subject'])
    def test_unknown_is_not_green(self):
        s=accounts.render_accounts(None,{},NOW);self.assertIn('[AMBER]',s['subject']);self.assertNotIn('GREEN',s['text'])
    def test_no_pii_or_extra_fields_echoed(self):
        m=self.metrics();m['email']='private@example.test';m['name']='PRIVATE_PERSON';m['token']='SECRET_TOKEN';s=json.dumps(accounts.render_accounts(m,{},NOW));self.assertNotIn('private@example.test',s);self.assertNotIn('PRIVATE_PERSON',s);self.assertNotIn('SECRET_TOKEN',s)
    def test_recovery_dedup_and_no_inventory_recovery(self):
        b=[dict(fixture_id=1,visible=False),dict(fixture_id=2,visible=True)];a=[dict(fixture_id=1,visible=True),dict(fixture_id=3,visible=True,eligible=True)];m=fixtures.visibility_movement(b,a,[1,1]);self.assertEqual(m['verified_recoveries'],1);self.assertEqual(m['ordinary_inventory_added'],1);self.assertEqual(m['ordinary_inventory_removed'],1);self.assertEqual(m['unexpected_visibility_losses'],0)
    def test_new_hold_separated_from_unexpected_loss(self):
        m=fixtures.visibility_movement([dict(fixture_id=1,visible=True),dict(fixture_id=2,visible=True)],[dict(fixture_id=1,visible=False,held=True),dict(fixture_id=2,visible=False,held=False)]);self.assertEqual(m['protective_exclusions'],1);self.assertEqual(m['unexpected_visibility_losses'],1)
    def test_duplicate_ledger_refused(self):
        with self.assertRaises(ValueError):fixtures.visibility_movement([dict(fixture_id=1)]*2,[])
    def test_missing_comparison_not_zero(self):self.assertIsNone(fixtures.visibility_movement(None,[])['verified_recoveries'])
    def test_backlog_does_not_mean_execution_failed(self):
        s=fixtures.render(dict(passed=True),self.summary(),NOW);self.assertIn('Reconciliation: GREEN',s['text']);self.assertIn('[GREEN]',s['subject']);self.assertIn('Diagnostic assessment: AMBER',s['text']);self.assertIn('Founder action: None.',s['text']);self.assertIn('Existing non-public backlog: 20',s['text'])
    def test_critical_threshold_preserved(self):
        for passed in [True,False,None]:
            for critical in [0,1,5]:
                summary=self.summary(critical_count=critical)
                actual=fixtures.render(dict(passed=passed),summary,NOW)['subject'].split(']')[0]
                if passed is not True or critical:self.assertEqual(actual,fixtures.render_detail(dict(passed=passed),summary,NOW)['subject'].split(']')[0])
                else:self.assertEqual(actual,'[GREEN')
    def test_unknown_fixture_metrics_unverified(self):
        s=fixtures.render(dict(passed=True),self.summary(),NOW);self.assertIn('Verified recoveries: UNVERIFIED',s['text'])
    def test_provider_ceiling_not_inferred(self):
        s=fixtures.render(dict(passed=True),self.summary(),NOW);self.assertIn('Provider requests: UNVERIFIED/UNVERIFIED',s['text'])
    def test_actionable_public_defect_prioritised(self):
        s=fixtures.render(dict(passed=True),self.summary(executive_metrics={'confirmed_public_integrity_defects':1}),NOW);self.assertIn('[RED]',s['subject']);self.assertIn('Urgently review 1 confirmed incorrect public fixture',s['text'])
    def test_dst_calendar_interval_is_local_not_rolling_hours(self):
        observed=datetime(2026,11,2,12,tzinfo=timezone.utc)
        users=[dict(id='a',created_at='2026-11-01T04:00:00Z'),dict(id='b',created_at='2026-11-02T04:59:59Z'),dict(id='c',created_at='2026-11-02T05:00:00Z')]
        m=accounts.account_metrics(users,[],observed,continuity())
        self.assertEqual(m['growth']['yesterday']['current'],2)
    def test_thirty_second_reading_bound(self):
        a=accounts.render_accounts(self.metrics(),dict(backup=True,independent=True,restore=True),NOW)
        f=fixtures.render(dict(passed=True),self.summary(),NOW)
        self.assertLessEqual(len(a['text'].split()),155)
        self.assertLessEqual(len(f['text'].split()),155)
    def test_manual_stale_test_never_proves_independent_health(self):
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=json.dumps(dict(workflow_runs=[dict(id=1,event='workflow_dispatch',head_branch='master',created_at=NOW.isoformat(),conclusion='success')])).encode()
        with patch('urllib.request.urlopen',return_value=response):self.assertIsNone(accounts.independent_checks(NOW)['independent'])
    def test_actual_failed_natural_verification_is_not_green(self):
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=json.dumps(dict(workflow_runs=[dict(id=1,event='schedule',head_branch='master',created_at=NOW.isoformat(),conclusion='failure')])).encode()
        with patch('urllib.request.urlopen',return_value=response):self.assertIs(accounts.independent_checks(NOW)['independent'],False)
    def test_stale_verification_unknown_not_green(self):
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=json.dumps(dict(workflow_runs=[dict(id=1,event='schedule',head_branch='master',created_at='2026-12-05T10:35:00Z',conclusion='success')])).encode()
        with patch('urllib.request.urlopen',return_value=response):self.assertIsNone(accounts.independent_checks(NOW)['restore'])
    def test_coverage_reuses_retained_scopes_without_new_config_export(self):
        mon=module('candidate_monitor_contract','ops/production_sources/season-rollover/backend/fixture_integrity_email_monitor.py')
        r=dict(league_id=1,season=2026,country='England',competition='Example',window_days='FULL_SEASON')
        self.assertEqual(mon.coverage_definitions({'league_coverage':{'leagues':[r,{**r,'window_days':7}]}}),{(1,2026):dict(country='England',competition='Example')})
    def test_all_profiles_using_changed_presentation_inputs_are_resealed(self):
        import hashlib
        profiles=json.loads((ROOT/'ops/production_sources.json').read_text())['services']
        inputs={'ops/postgres_backup/backup.py','ops/postgres_backup/email_presentation.py','ops/postgres_backup/run_all.py','ops/production_sources/season-rollover/backend/fixture_integrity_email_monitor.py','ops/production_sources/season-rollover/backend/fixture_integrity_email_presentation.py'}
        for profile in profiles.values():
            for item in profile['files'].values():
                if item['source']in inputs:self.assertEqual(item['sha256'],hashlib.sha256((ROOT/item['source']).read_bytes()).hexdigest())
    def test_legacy_account_critical_alert_preserved(self):
        self.assertIn('[RED]',accounts.render('SUPABASE_IDENTITY_CONTINUITY_EXCEPTION',NOW)['subject'])
if __name__=='__main__':unittest.main()
