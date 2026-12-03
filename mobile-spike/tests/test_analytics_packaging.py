import importlib.util,json,plistlib,tempfile,unittest,zipfile
from pathlib import Path

W=Path(__file__).resolve().parents[2];M=W/"mobile-spike"
BASE=W.parent/"testflight-ux-eight-20261110/reports/fixture-detail-responsive-release-20261110/native-input.zip"
spec=importlib.util.spec_from_file_location("analytics_packaging",M/"prepare-analytics-ios.py")
pack=importlib.util.module_from_spec(spec);spec.loader.exec_module(pack)

class Packaging(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def test_release_rejects_absent_firebase_before_writing(self):
        with self.assertRaisesRegex(AssertionError,"RELEASE_REQUIRES_REVIEWED_FIREBASE_CONFIG"):
            pack.prepare(BASE,M/"dist",self.root/"out",release=True)
        self.assertFalse((self.root/"out").exists())
    def test_existing_output_is_never_overwritten(self):
        with self.assertRaisesRegex(AssertionError,"OUTPUT_ALREADY_EXISTS"):
            pack.prepare(BASE,M/"dist",self.root)
    def test_native_shell_guards_identity_and_required_files(self):
        out=self.root/"out";r=pack.prepare(BASE,M/"dist",out)
        self.assertFalse(r["release_configuration_gate_passed"])
        self.assertFalse((out/"ios/App/App/GoogleService-Info.plist").exists())
        info=plistlib.loads((out/"ios/App/App/Info.plist").read_bytes())
        self.assertTrue(all(info[k] is False for k in pack.FLAGS))
        self.assertEqual(info["CFBundleURLTypes"][0]["CFBundleURLSchemes"],["com.matchgoer.app"])
        self.assertNotIn("NSUserTrackingUsageDescription",info)
        with zipfile.ZipFile(BASE) as z:
            for n in ["ios/App/App/App.entitlements","ios/App/App/capacitor.config.json","ios/App/App/SceneDelegate.swift","ios/App/CapApp-SPM/Package.swift"]:
                self.assertEqual((out/n).read_bytes(),z.read(n))
        project=(out/"ios/App/App.xcodeproj/project.pbxproj").read_text()
        self.assertIn("version = 13.0.1",project)
        self.assertIn("productName = FirebaseAnalyticsCore",project)
        self.assertNotIn("FirebaseAnalyticsIdentitySupport",project)
        self.assertNotIn("AdSupport",project)
        for n in ["AnalyticsPolicy.swift","MatchgoerAnalytics.swift","native-analytics-rules.json"]:
            self.assertTrue((out/"ios/App/App"/n).is_file())
        self.assertEqual(project.count("PRODUCT_BUNDLE_IDENTIFIER = com.matchgoer.app;"),2)
        self.assertEqual(project.count("MARKETING_VERSION = 0.1.1;"),2)
    def test_schema_is_shared_and_private_attendance_is_excluded(self):
        rules=json.loads((M/"dist/native-analytics-rules.json").read_text())
        self.assertNotIn("attendance_recorded",rules)
        self.assertEqual(rules["fixture_view"],{"surface":["fixture"]})
        self.assertEqual(rules["page_view"]["page_title"],["Matchgoer"])
        self.assertTrue(all("?" not in x and "/42" not in x for x in rules["page_view"]["page_location"]))
    def test_proposed_privacy_delta_preserves_old_categories(self):
        out=self.root/"out";pack.prepare(BASE,M/"dist",out)
        new=plistlib.loads((out/"ios/App/App/PrivacyInfo.xcprivacy").read_bytes())
        with zipfile.ZipFile(BASE) as z:old=plistlib.loads(z.read("ios/App/App/PrivacyInfo.xcprivacy"))
        self.assertEqual(new["NSPrivacyCollectedDataTypes"][:-2],old["NSPrivacyCollectedDataTypes"])
        self.assertFalse(new["NSPrivacyTracking"]);self.assertEqual(new["NSPrivacyTrackingDomains"],[])
        self.assertEqual(new["NSPrivacyAccessedAPITypes"][-1]["NSPrivacyAccessedAPITypeReasons"],["CA92.1"])
    def test_mismatched_config_rejected(self):
        for field,value,error in [("BUNDLE_ID","another.app","BUNDLE_ID"),("PROJECT_ID","wrong-project","PROJECT_MISMATCH"),("GOOGLE_APP_ID","1:123:ios:bbbb","APP_MISMATCH")]:
            config={"BUNDLE_ID":"com.matchgoer.app","PROJECT_ID":"synthetic-unit-tests","GOOGLE_APP_ID":"1:123:ios:aaaa","GCM_SENDER_ID":"123","API_KEY":"A"+"x"*38,"IS_ANALYTICS_ENABLED":True};config[field]=value
            path=self.root/"synthetic.plist";path.write_bytes(plistlib.dumps(config))
            with self.assertRaisesRegex(AssertionError,error):
                pack.prepare(BASE,M/"dist",self.root/"out",path,"synthetic-unit-tests","1:123:ios:aaaa",True)
            self.assertFalse((self.root/"out").exists())
    def test_reviewed_config_resource_is_added_only_for_explicit_release_input(self):
        config={"BUNDLE_ID":"com.matchgoer.app","PROJECT_ID":"synthetic-unit-tests","GOOGLE_APP_ID":"1:123:ios:aaaa","GCM_SENDER_ID":"123","API_KEY":"A"+"x"*38,"IS_ANALYTICS_ENABLED":True}
        path=self.root/"synthetic-test-only.plist";path.write_bytes(plistlib.dumps(config))
        out=self.root/"out";r=pack.prepare(BASE,M/"dist",out,path,"synthetic-unit-tests","1:123:ios:aaaa",True)
        self.assertTrue(r["release_configuration_gate_passed"])
        self.assertEqual((out/"ios/App/App/GoogleService-Info.plist").read_bytes(),path.read_bytes())
        self.assertIn('path = "GoogleService-Info.plist"',(out/"ios/App/App.xcodeproj/project.pbxproj").read_text())
    def test_incomplete_sdk_configuration_never_reaches_runtime(self):
        for field in ["GCM_SENDER_ID","API_KEY"]:
            config={"BUNDLE_ID":"com.matchgoer.app","PROJECT_ID":"synthetic-unit-tests","GOOGLE_APP_ID":"1:123:ios:aaaa","GCM_SENDER_ID":"123","API_KEY":"A"+"x"*38,"IS_ANALYTICS_ENABLED":True};del config[field]
            path=self.root/"synthetic-test-only.plist";path.write_bytes(plistlib.dumps(config))
            with self.assertRaises(AssertionError):pack.prepare(BASE,M/"dist",self.root/"out",path,"synthetic-unit-tests","1:123:ios:aaaa",True)
            self.assertFalse((self.root/"out").exists())
    def test_unread_legacy_analytics_flag_is_not_a_collection_or_linkage_gate(self):
        config={"BUNDLE_ID":"com.matchgoer.app","PROJECT_ID":"synthetic-unit-tests","GOOGLE_APP_ID":"1:123:ios:aaaa","GCM_SENDER_ID":"123","API_KEY":"A"+"x"*38,"IS_ANALYTICS_ENABLED":False}
        path=self.root/"synthetic-test-only.plist";path.write_bytes(plistlib.dumps(config))
        out=self.root/"out";pack.prepare(BASE,M/"dist",out,path,"synthetic-unit-tests","1:123:ios:aaaa",True)
        self.assertFalse(plistlib.loads((out/"ios/App/App/GoogleService-Info.plist").read_bytes())["IS_ANALYTICS_ENABLED"])
        info=plistlib.loads((out/"ios/App/App/Info.plist").read_bytes())
        self.assertTrue(all(info[k] is False for k in pack.FLAGS))

if __name__=="__main__":unittest.main()
