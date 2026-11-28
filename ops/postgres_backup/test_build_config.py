"""Offline backup build contract; never starts a backup, restore or hosted check."""
import importlib.util
import json
from pathlib import Path
import re
import shlex
import subprocess
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BackupBuildContract(unittest.TestCase):
    def test_explicit_backup_config_is_independent_of_api_config(self):
        config = json.loads((HERE / 'railway.json').read_text())
        self.assertEqual(config['build']['builder'], 'DOCKERFILE')
        self.assertEqual(config['build']['dockerfilePath'], 'Dockerfile')
        self.assertEqual(config['deploy']['startCommand'], 'python /app/run_all.py')
        self.assertEqual(config['deploy']['cronSchedule'], '10 7 * * *')
        self.assertIsNone(config['deploy']['healthcheckPath'])
        self.assertIsNone(config['deploy']['healthcheckTimeout'])
        self.assertEqual(config['deploy']['restartPolicyType'], 'NEVER')
        self.assertNotIn('preDeployCommand', config['deploy'])
        self.assertNotIn('environments', config)
        self.assertNotIn('Dockerfile.backend', json.dumps(config))
        self.assertNotIn('/health', json.dumps(config))

    def test_all_docker_copy_inputs_exist_and_are_allowlisted(self):
        dockerfile = (HERE / 'Dockerfile').read_text()
        allowed = {line[1:] for line in (HERE / '.dockerignore').read_text().splitlines()
                   if line.startswith('!')}
        inputs = []
        for line in dockerfile.splitlines():
            if line.startswith('COPY '):
                inputs.extend(shlex.split(line)[1:-1])
        self.assertEqual(len(inputs), 11)
        for source in inputs:
            with self.subTest(source=source):
                self.assertEqual(Path(source).name, source)
                self.assertTrue((HERE / source).is_file())
                self.assertIn(source, allowed)
        self.assertEqual((HERE / '.dockerignore').read_text().splitlines()[0], '*')
        self.assertNotIn('.env', allowed)
        self.assertNotIn('railway.json', inputs)

    def test_image_prerequisites_and_runtime_are_preserved(self):
        dockerfile = (HERE / 'Dockerfile').read_text()
        self.assertRegex(dockerfile.splitlines()[0], r'^FROM postgres:18-bookworm@sha256:[0-9a-f]{64}$')
        for required in ['python3 python3-venv age ca-certificates', 'python3 -m venv /opt/backup-venv',
                         '/opt/backup-venv/bin/pip install', 'WORKDIR /app', 'USER backupjob', 'ENTRYPOINT []']:
            self.assertIn(required, dockerfile)
        self.assertNotIn('HEALTHCHECK', dockerfile)
        self.assertEqual((HERE / 'requirements.txt').read_text().splitlines(),
                         ['boto3==1.40.75', 'psycopg[binary]==3.2.12'])

    def test_orchestrator_command_is_preserved_without_executing_jobs(self):
        module = load('synthetic_backup_run_all', HERE / 'run_all.py')
        with patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run, \
             patch.dict(module.os.environ, {'SUPABASE_RECOVERY_MODE': 'full'}, clear=True):
            self.assertEqual(module.main(), 0)
        self.assertEqual([Path(call.args[0][1]).name for call in run.call_args_list],
                         ['backup.py', 'supabase_recovery.py'])
        self.assertTrue(all(call.kwargs['timeout'] == 2800 for call in run.call_args_list))

    def test_exact_acknowledgement_preserves_prior_baseline(self):
        profiles = json.loads((ROOT / 'ops/production_sources.json').read_text())['services']
        live_path = ROOT / profiles['backup']['files']['identity_monitor.py']['source']
        current = load('reviewed_live_identity_monitor', live_path).baseline()
        approved = load('approved_identity_monitor', HERE / 'identity_monitor.py').baseline()
        self.assertEqual(approved['relationships'][:-1], current['relationships'])
        self.assertEqual(approved['acknowledged_orphans'][:-1], current['acknowledged_orphans'])
        self.assertEqual(len(current['acknowledged_orphans']), 3)
        self.assertEqual(len(approved['acknowledged_orphans']), 4)
        self.assertEqual(approved['acknowledged_orphans'][-1]['identity_key'],
                         '1344c0a548b27908d8e377215d78363f8d9521182aee4ee5117dda1bc42332fe')
        self.assertIn('FOUNDER_TEST_ACCOUNT_MANUAL_AUTH_DELETION',
                      approved['acknowledged_orphans'][-1]['disposition'])

    def test_healthy_growth_is_allowed_and_new_mismatches_fail_closed(self):
        module = load('synthetic_identity_monitor', HERE / 'identity_monitor.py')
        baseline = {'relationships': [], 'acknowledged_orphans': []}
        row = dict(issuer='synthetic', subject='new-healthy-user', user_id=7, account_status='registered')
        self.assertTrue(module.classify([row], {'new-healthy-user'}, baseline)['passed'])
        self.assertFalse(module.classify([row], set(), baseline)['passed'])
        self.assertFalse(module.classify([row, row], {'new-healthy-user'}, baseline)['passed'])


if __name__ == '__main__':
    unittest.main()
