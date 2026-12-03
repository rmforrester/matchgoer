"""Small product-preservation contracts, not substitutes for browser/iPhone acceptance."""
from pathlib import Path
import json, unittest

ROOT = Path(__file__).resolve().parents[1]
def source(name):
    return (ROOT / name).read_text(encoding='utf-8-sig')
COMP = 'frontend/app/components/'

class ProductPreservation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = json.loads(source('docs/matchgoer-product-capabilities.json'))

    def test_every_capability_has_a_product_contract_and_evidence(self):
        records = self.baseline['capabilities']
        self.assertEqual(len(records), len({r['id'] for r in records}))
        for record in records:
            with self.subTest(capability=record['id']):
                for field in ['name','user_types','surface','status','entry_points','dependencies',
                              'authorization','persistence','expected_user_behavior',
                              'known_platform_differences','regression_coverage','evidence',
                              'founder_decision_reference','current_build21_proof']:
                    self.assertTrue(record[field], field)
                self.assertIs(record['removal_authorized'], False)
                self.assertTrue(record['evidence'][0]['deployed_build20_sha256'])

    def test_native_account_destination_does_not_bypass_auth_picker(self):
        nav = source('mobile-spike/NativeNavigation.tsx')
        self.assertIn('label:"Account",href:"/account"', nav)
        self.assertNotIn('signinRoute(', nav)
        account = source('frontend/app/account/page.tsx')
        self.assertIn('<AccountAuthChoices', account)
        router = source('mobile-spike/main.tsx')
        for route in ['/account/profile','/account/photos','/account/moderation','/account/submissions']:
            self.assertIn('path==="'+route+'"', router)

    def test_auth_choices_retain_all_existing_methods(self):
        for name in ['frontend/app/signin/SigninForm.tsx','frontend/app/signup/SignupForm.tsx',COMP+'AccountAuthChoices.tsx']:
            text = source(name)
            self.assertIn('<AppleSignInButton', text)
            self.assertIn('<GoogleSignInButton', text)
        for name in ['frontend/app/signin/SigninForm.tsx','frontend/app/signup/SignupForm.tsx']:
            self.assertIn('type="email"',source(name))
            self.assertIn('type="password"',source(name))

    def test_account_destinations_keep_existing_controls(self):
        account = source('frontend/app/account/page.tsx')
        for route in ['/account/profile','/account/photos','/account/analytics','/privacy','/account/delete','/account/safety']:
            self.assertIn(route, account)
        self.assertIn('<LogoutButton', account)
        self.assertIn('personal%20data%20request',account)
        self.assertIn('<PasswordUpdateForm',source(COMP+'ProfileScreen.tsx'))

    def test_your_photos_cannot_replace_dedicated_admin_moderation(self):
        text = source(COMP+'AccountDestinations.tsx')
        self.assertIn('<OwnPhotoSubmissions', text)
        self.assertIn('<TerraceModeration pendingOnly', text)
        self.assertIn('/account/submissions', text)
        self.assertIn('moderation.allowed',source('frontend/app/account/page.tsx'))
        mod = source(COMP+'TerraceModeration.tsx')
        for part in ['/approve','/reject','Reason for rejection','pending_count','response.data.status !== expected']:
            self.assertIn(part,mod)

    def test_full_submission_tools_and_attention_are_not_lost(self):
        tools = source('frontend/app/account/submissions/page.tsx')
        self.assertIn('<TipReviews',tools)
        self.assertIn('<TerraceModeration',tools)
        mod = source(COMP+'TerraceModeration.tsx')
        for part in ['DeletionRequestQueue','APPROVED','REJECTED','REPORTS','/resolve']:
            self.assertIn(part,mod)
        attention = source(COMP+'ModeratorAttentionDot.tsx')
        for route in ['/terraces/moderator/photos','/terraces/moderator/reports','/moderator/tips']:
            self.assertIn(route,attention)

    def test_web_social_capability_and_native_exclusion_remain_explicit(self):
        fixture = source('frontend/app/fixture/[fixtureId]/page.tsx')
        self.assertIn('const boardEnabled = process.env.NEXT_PUBLIC_NATIVE_AUTH !== "true"',fixture)
        for marker in ['Match Board','Open to meeting supporters','deletePost','reportPost']:
            self.assertIn(marker,fixture)
        self.assertIn('enabled: false',source('frontend/lib/ticket-sources.ts'))

    def test_future_change_control_is_persisted(self):
        control = self.baseline['change_control']
        self.assertTrue(control['explicit_founder_removal_decision_required'])
        self.assertFalse(control['regression_may_normalize_baseline'])
        self.assertEqual(len(self.baseline['future_codex_contract']),6)
        self.assertIn('never permission to remove',source('AGENTS.md'))

if __name__ == '__main__':
    unittest.main(verbosity=2)
