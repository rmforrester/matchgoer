import ast,copy,importlib.util,io,json,sys,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch,MagicMock
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'ops/postgres_backup'))
def module(name,path):
 s=importlib.util.spec_from_file_location(name,ROOT/path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
accounts=module('action_accounts','ops/postgres_backup/email_presentation.py')
fixtures=module('action_fixtures','ops/production_sources/season-rollover/backend/fixture_integrity_email_presentation.py')
NOW=datetime(2026,12,16,7,13,tzinfo=timezone.utc)
def metrics():return dict(affected_auth_accounts=0,auth_accounts=19,application_registered_records=23,audience=dict(external=17,internal_test=2,unclassified=0),continuity=dict(passed=True,new_orphans=0,acknowledged_unresolved_orphans=4))
def checks():return dict(backup=True,independent=True,restore=True,postgres_storage=dict(status='UNVERIFIED',evidence_reason='READ_ACCESS_UNAVAILABLE',action='Known access limitation',used_bytes=1000000000,capacity_bytes=5000000000,utilisation_percent=20.0,nominal_available_bytes=4000000000,temporary_requirement='UNVERIFIED'))
def gap(now=NOW):
 due=now.replace(hour=10,minute=35,second=0,microsecond=0)
 if now<due:due-=timedelta(days=1)
 return dict(reason='EXPECTED_SLOT_UNCONFIRMED',conclusion='success',run_id='49492092755',required_since_utc=due.isoformat(),started_at_utc=(due-timedelta(hours=3)).isoformat())
def summary():
 c=dict(stored=100,visible=80,eligible=100,missing=20,held=10,coverage_percent=80,coverage_change_pp=-2,inventory_change=5)
 totals={s:{str(w):dict(c)for w in ['FULL_SEASON',7,14,30,90]}for s in ['Worldwide','British & Irish']}
 return dict(current_facts_rechecked=True,critical_count=0,warning_count=10,groups=[dict(count=10)],urgent=[],deferred_scopes=[dict(league_id=942,season=2026)],league_coverage=dict(status='CHECKED',primary_period='FULL_SEASON',version='discover-full-season-stored-v2',totals=totals,leagues=[],previous_snapshot_utc=None,comparison_note='Retained comparison',fixture_retention_execution=dict(status='CHECKED',compacted=0)),executive_metrics=dict(movement_status='BASELINE',confirmed_public_integrity_defects=None,provider_requests=526,provider_ceiling=750,new_unresolved_inventory=0,protective_exclusions=0,unexpected_visibility_losses=0),provider_inventory={})
class AccountsActionability(unittest.TestCase):
 def render(self,m=None,c=None):return accounts.render_accounts(m or metrics(),c or checks(),NOW)
 def test_acknowledged_storage_green_subject_unknown_detail(self):
  x=self.render();self.assertTrue(x['subject'].startswith('[GREEN]'));self.assertIn('PostgreSQL storage: UNVERIFIED',x['text']);self.assertIn('Founder action: None.',x['text']);self.assertIn('Diagnostic assessment: AMBER',x['text'])
 def test_known_slot_gap_green_without_verification_pass(self):
  c=checks();c.update(independent=None,restore=None,verification_evidence=gap());x=self.render(c=c);self.assertTrue(x['subject'].startswith('[GREEN]'));self.assertIn('Independent verification: UNVERIFIED',x['text']);self.assertIsNone(c['independent'])
 def test_old_success_cannot_remain_green_indefinitely(self):
  c=checks();g=gap();g['started_at_utc']='2026-12-12T01:00:00Z';c.update(independent=None,restore=None,verification_evidence=g);self.assertTrue(self.render(c=c)['subject'].startswith('[AMBER]'))
 def test_failed_checker_cannot_use_known_gap(self):
  c=checks();g=gap();g['conclusion']='failure';c.update(independent=None,restore=None,verification_evidence=g);self.assertIn('[AMBER]',self.render(c=c)['subject'])
 def test_missing_evidence_context_amber(self):
  c=checks();c.update(independent=None,restore=None);self.assertIn('[AMBER]',self.render(c=c)['subject'])
 def test_new_retrieval_failure_amber(self):
  c=checks();c.update(independent=None,restore=None,verification_evidence=dict(reason='CHECKER_EVIDENCE_RETRIEVAL_UNAVAILABLE'));x=self.render(c=c);self.assertIn('[AMBER]',x['subject']);self.assertIn('Founder action: Investigate',x['text'])
 def test_unknown_new_storage_failure_amber(self):
  c=checks();c['postgres_storage']['evidence_reason']='OBSERVATION_EXPIRED';self.assertIn('[AMBER]',self.render(c=c)['subject'])
 def test_real_storage_amber(self):
  c=checks();c['postgres_storage']['status']='AMBER';self.assertIn('[AMBER]',self.render(c=c)['subject'])
 def test_real_storage_red_not_hidden_by_known_reason(self):
  c=checks();c['postgres_storage']['status']='RED';self.assertIn('[RED]',self.render(c=c)['subject'])
 def test_identity_failure_red(self):
  m=metrics();m['continuity']['passed']=False;self.assertIn('[RED]',self.render(m=m)['subject'])
 def test_unexplained_orphan_red_even_inconsistent_pass(self):
  m=metrics();m['continuity']['new_orphans']=1;self.assertIn('[RED]',self.render(m=m)['subject'])
 def test_duplicate_red(self):
  m=metrics();m['continuity']['duplicate_relationships']=1;self.assertIn('[RED]',self.render(m=m)['subject'])
 def test_affected_accounts_red(self):
  m=metrics();m['affected_auth_accounts']=1;self.assertIn('[RED]',self.render(m=m)['subject'])
 def test_backup_failure_red(self):
  c=checks();c['backup']=False;self.assertIn('[RED]',self.render(c=c)['subject'])
 def test_independent_failure_red(self):
  c=checks();c['independent']=False;self.assertIn('[RED]',self.render(c=c)['subject'])
 def test_restore_failure_red(self):
  c=checks();c['restore']=False;self.assertIn('[RED]',self.render(c=c)['subject'])
 def test_unknown_accounts_amber(self):self.assertIn('[AMBER]',accounts.render_accounts(None,checks(),NOW)['subject'])
 def test_legacy_critical_alert_unchanged(self):self.assertIn('[RED]',accounts.render('SUPABASE_IDENTITY_CONTINUITY_EXCEPTION',NOW)['subject'])
 def test_no_pii_in_action(self):
  c=checks();c['postgres_storage'].update(status='UNVERIFIED',evidence_reason='private@example.test SECRET');m=metrics();m.update(email='private@example.test',token='SECRET');x=json.dumps(self.render(m,c));self.assertNotIn('private@example.test',x);self.assertNotIn('SECRET',x)
 def test_input_not_mutated(self):
  m,c=metrics(),checks();before=copy.deepcopy((m,c));self.render(m,c);self.assertEqual((m,c),before)
 def test_same_day_idempotency_coalescing_logic_untouched(self):
  self.assertFalse(accounts.same_incident_already_alerted(metrics(),checks(),dict(railway_postgresql=dict(process_succeeded=True),supabase=dict(process_succeeded=True)),[]))
 def test_existing_freshness_verdicts_preserved(self):
  for run,expected in [(dict(id=1,event='schedule',head_branch='master',created_at=NOW.isoformat(),conclusion='success'),True),(dict(id=1,event='schedule',head_branch='master',created_at=NOW.isoformat(),conclusion='failure'),False),(dict(id=1,event='schedule',head_branch='master',created_at='2026-12-12T00:00:00Z',conclusion='success'),None),(dict(id=1,event='workflow_dispatch',head_branch='master',created_at=NOW.isoformat(),conclusion='success'),None)]:
   response=MagicMock();response.__enter__.return_value=response;response.read.return_value=json.dumps(dict(workflow_runs=[run])).encode()
   with patch('urllib.request.urlopen',return_value=response):self.assertIs(accounts.independent_checks(NOW)['independent'],expected)
class FixturesActionability(unittest.TestCase):
 def render(self,s=None,h=None):return fixtures.render(h or dict(passed=True),s or summary(),NOW)
 def test_routine_backlog_green_diagnostic_amber(self):
  x=self.render();self.assertIn('[GREEN]',x['subject']);self.assertIn('Diagnostic assessment: AMBER',x['text']);self.assertIn('British & Irish: AMBER',x['text']);self.assertIn('Founder action: None.',x['text'])
 def test_baseline_not_failure(self):self.assertIn('[GREEN]',self.render()['subject'])
 def test_critical_red(self):
  s=summary();s['critical_count']=1;self.assertIn('[RED]',self.render(s)['subject'])
 def test_execution_failure_red_guard(self):self.assertIn('[RED]',self.render(h=dict(passed=False,reason='MISSED_SCHEDULED_RUN'))['subject'])
 def test_missing_execution_evidence_red_guard(self):self.assertIn('[RED]',self.render(h=dict(passed=None))['subject'])
 def test_public_defect_red(self):
  s=summary();s['executive_metrics']['confirmed_public_integrity_defects']=1;self.assertIn('[RED]',self.render(s)['subject'])
 def test_budget_violation_red(self):
  s=summary();s['executive_metrics']['provider_requests']=751;self.assertIn('[RED]',self.render(s)['subject'])
 def test_visibility_loss_amber(self):
  s=summary();s['executive_metrics']['unexpected_visibility_losses']=2;x=self.render(s);self.assertIn('[AMBER]',x['subject']);self.assertIn('Review 2 unexpected',x['text'])
 def test_new_unresolved_amber(self):
  s=summary();s['executive_metrics']['new_unresolved_inventory']=3;self.assertIn('[AMBER]',self.render(s)['subject'])
 def test_new_protective_exclusion_amber(self):
  s=summary();s['executive_metrics']['protective_exclusions']=1;self.assertIn('[AMBER]',self.render(s)['subject'])
 def test_new_coverage_evidence_failure_amber(self):
  s=summary();s['league_coverage']['status']='UNAVAILABLE';self.assertIn('[AMBER]',self.render(s)['subject'])
 def test_new_current_facts_failure_amber(self):
  s=summary();s['current_facts_rechecked']=False;self.assertIn('[AMBER]',self.render(s)['subject'])
 def test_retention_failure_amber(self):
  s=summary();s['league_coverage']['fixture_retention_execution']['status']='UNVERIFIED';self.assertIn('[AMBER]',self.render(s)['subject'])
 def test_retention_pending_amber(self):
  s=summary();s['league_coverage']['fixture_retention_execution']['status']='PENDING';self.assertIn('[AMBER]',self.render(s)['subject'])
 def test_new_movement_evidence_failure_amber(self):
  s=summary();s['executive_metrics']['movement_status']='UNVERIFIED';self.assertIn('[AMBER]',self.render(s)['subject'])
 def test_provider_metadata_failure_amber(self):
  s=summary();s['provider_inventory']=dict(status='UNAVAILABLE',metadata_exceptions=[dict(reason='NETWORK')]);self.assertIn('[AMBER]',self.render(s)['subject'])
 def test_routine_budget_deferral_not_attention(self):self.assertIn('[GREEN]',self.render()['subject'])
 def test_no_raw_reason_or_pii_in_action(self):
  s=summary();s['executive_metrics']['unexpected_visibility_losses']=1;s['extra']='SECRET private@example.test';x=json.dumps(self.render(s));self.assertNotIn('SECRET',x);self.assertNotIn('private@example.test',x)
 def test_inputs_not_mutated(self):
  s=summary();b=copy.deepcopy(s);self.render(s);self.assertEqual(s,b)
if __name__=='__main__':unittest.main(verbosity=2)
