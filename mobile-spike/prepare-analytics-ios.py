"""Prepare the existing build-14 native shell locally; never signs/runs/uploads it."""
import argparse, hashlib, json, plistlib, re, zipfile
from pathlib import Path, PurePosixPath

BASE_SHA = "23ebda2d993a0d7c02c59d35a5beaeeeffc0027315e0612e3d63012e8db0c86b"
SDK_VERSION = "13.0.1"
FLAGS = ["FIREBASE_ANALYTICS_COLLECTION_ENABLED", "GOOGLE_ANALYTICS_IDFV_COLLECTION_ENABLED",
         "GOOGLE_ANALYTICS_DEFAULT_ALLOW_ANALYTICS_STORAGE", "GOOGLE_ANALYTICS_DEFAULT_ALLOW_AD_STORAGE",
         "GOOGLE_ANALYTICS_DEFAULT_ALLOW_AD_USER_DATA", "GOOGLE_ANALYTICS_DEFAULT_ALLOW_AD_PERSONALIZATION_SIGNALS",
         "GOOGLE_ANALYTICS_REGISTRATION_WITH_AD_NETWORK_ENABLED", "GOOGLE_ADS_ON_DEVICE_CONVERSION_EVENT_DATA_ENABLED",
         "FirebaseAutomaticScreenReportingEnabled"]

def sha(data): return hashlib.sha256(data).hexdigest()

def once(text, old, new):
    assert text.count(old) == 1, "BASELINE_ANCHOR_DRIFT"
    return text.replace(old, new)

def prepare(base, dist, output, firebase=None, expected_project=None, expected_app=None, release=False, build_number="15"):
    assert sha(base.read_bytes()) == BASE_SHA, "BUILD14_ARCHIVE_DRIFT"
    assert not output.exists(), "OUTPUT_ALREADY_EXISTS"
    if release:
        assert firebase and expected_project and expected_app, "RELEASE_REQUIRES_REVIEWED_FIREBASE_CONFIG"
    if firebase:
        config = plistlib.loads(firebase.read_bytes())
        assert config.get("BUNDLE_ID") == "com.matchgoer.app", "FIREBASE_BUNDLE_ID_MISMATCH"
        assert re.fullmatch(r"1:\d+:ios:[0-9a-f]+", config.get("GOOGLE_APP_ID", "")), "INVALID_FIREBASE_APP_ID"
        assert re.fullmatch(r"[0-9]+",config.get("GCM_SENDER_ID","")), "INVALID_FIREBASE_SENDER"
        assert config["GOOGLE_APP_ID"].split(":")[1] == config["GCM_SENDER_ID"], "FIREBASE_SENDER_MISMATCH"
        assert re.fullmatch(r"A[A-Za-z0-9_-]{38}",config.get("API_KEY","")), "INVALID_FIREBASE_PUBLIC_API_KEY"
        # IS_ANALYTICS_ENABLED is legacy, unread metadata in Firebase 13.0.1.
        # Consent is enforced by Info.plist defaults and the runtime Swift gate.
        assert config.get("PROJECT_ID"), "MISSING_FIREBASE_PROJECT"
        assert expected_project and config["PROJECT_ID"] == expected_project, "REVIEWED_PROJECT_MISMATCH"
        assert expected_app and config["GOOGLE_APP_ID"] == expected_app, "REVIEWED_APP_MISMATCH"
    with zipfile.ZipFile(base) as z:
        original = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    entries = dict(original)
    for name in entries:
        assert not PurePosixPath(name).is_absolute() and ".." not in PurePosixPath(name).parts
    for path in dist.rglob("*"):
        if path.is_file(): entries["ios/App/App/public/" + path.relative_to(dist).as_posix()] = path.read_bytes()
    app = "ios/App/App/"
    assert "MatchgoerAnalytics" in entries[app+"public/bundle.js"].decode(), "NATIVE_BRIDGE_NOT_BUNDLED"
    # The reused consent JSX retains an inert script-src string; native's
    # next/script adapter returns null. No gtag/dataLayer transport may ship.
    assert b"dataLayer" not in entries[app+"public/bundle.js"], "BROWSER_ANALYTICS_LEAK"
    assert b"function Script() {\n  return null;\n}" in entries[app+"public/bundle.js"], "NATIVE_SCRIPT_ADAPTER_DRIFT"
    rules = json.loads(entries[app+"public/native-analytics-rules.json"])
    assert "attendance_recorded" not in rules and "page_view" in rules
    entries[app+"native-analytics-rules.json"] = entries[app+"public/native-analytics-rules.json"]
    for name in ["AnalyticsPolicy.swift", "MatchgoerAnalytics.swift"]:
        entries[app+name] = (Path(__file__).parent/"analytics-ios"/name).read_bytes()
    def text(name): return entries[name].decode().replace("\r\r\n", "\n").replace("\r\n", "\n")
    entries[app+"AppDelegate.swift"] = once(text(app+"AppDelegate.swift"),
        "// Override point for customization after application launch.", "MatchgoerAnalyticsPlugin.bootstrap()").encode()
    entries[app+"MatchgoerAuth.swift"] = once(text(app+"MatchgoerAuth.swift"),
        "bridge?.registerPluginInstance(MatchgoerAuthPlugin())",
        "bridge?.registerPluginInstance(MatchgoerAuthPlugin()); bridge?.registerPluginInstance(MatchgoerAnalyticsPlugin())").encode()
    info = plistlib.loads(entries[app+"Info.plist"])
    info.update({k: False for k in FLAGS})
    entries[app+"Info.plist"] = plistlib.dumps(info,sort_keys=False)
    # Proposed local manifest delta; App Store Connect is never touched here.
    privacy = plistlib.loads(entries[app+"PrivacyInfo.xcprivacy"])
    for kind in ["NSPrivacyCollectedDataTypeDeviceID", "NSPrivacyCollectedDataTypeCoarseLocation"]:
        assert not any(x["NSPrivacyCollectedDataType"] == kind for x in privacy["NSPrivacyCollectedDataTypes"])
        privacy["NSPrivacyCollectedDataTypes"].append({"NSPrivacyCollectedDataType": kind,
            "NSPrivacyCollectedDataTypeLinked": True, "NSPrivacyCollectedDataTypeTracking": False,
            "NSPrivacyCollectedDataTypePurposes": ["NSPrivacyCollectedDataTypePurposeAnalytics"]})
    privacy["NSPrivacyAccessedAPITypes"].append({"NSPrivacyAccessedAPIType": "NSPrivacyAccessedAPICategoryUserDefaults",
                                                "NSPrivacyAccessedAPITypeReasons": ["CA92.1"]})
    entries[app+"PrivacyInfo.xcprivacy"] = plistlib.dumps(privacy,sort_keys=False)

    project = "ios/App/App.xcodeproj/project.pbxproj"; pbx = text(project)
    source_names = ["AnalyticsPolicy.swift", "MatchgoerAnalytics.swift"]
    resource_names = ["native-analytics-rules.json"] + (["GoogleService-Info.plist"] if firebase else [])
    build_ids = {}; refs = {}
    for i,name in enumerate(source_names+resource_names):
        build_ids[name] = f"C0110000000000000000{i:04X}"; refs[name] = f"C0120000000000000000{i:04X}"
        kind = "sourcecode.swift" if name.endswith(".swift") else "text.plist.xml" if name.endswith(".plist") else "text.json"
        pbx = once(pbx,"/* Begin PBXBuildFile section */", "/* Begin PBXBuildFile section */\n"+
            f'{build_ids[name]} = {{isa = PBXBuildFile; fileRef = {refs[name]}; }};')
        pbx = once(pbx,"/* Begin PBXFileReference section */", "/* Begin PBXFileReference section */\n"+
            f'{refs[name]} = {{isa = PBXFileReference; lastKnownFileType = {kind}; path = "{name}"; sourceTree = "<group>"; }};')
    pbx = once(pbx,'                A10000000000000000000002 /* MatchgoerAuth.swift */,',
               '                A10000000000000000000002 /* MatchgoerAuth.swift */,\n'+
               '\n'.join(refs[n]+',' for n in source_names+resource_names))
    pbx = once(pbx,'                A10000000000000000000001 /* MatchgoerAuth.swift in Sources */,',
               '                A10000000000000000000001 /* MatchgoerAuth.swift in Sources */,\n'+
               '\n'.join(build_ids[n]+',' for n in source_names))
    pbx = once(pbx,'                B80000000000000000000001 /* PrivacyInfo.xcprivacy in Resources */,',
               '                B80000000000000000000001 /* PrivacyInfo.xcprivacy in Resources */,\n'+
               '\n'.join(build_ids[n]+',' for n in resource_names))
    package_id = "C01300000000000000000000"
    for i,name in enumerate(["FirebaseCore", "FirebaseAnalyticsCore"]):
        product_id = f"C0140000000000000000{i:04X}"; build_id = f"C0150000000000000000{i:04X}"
        pbx = once(pbx,"/* Begin PBXBuildFile section */", "/* Begin PBXBuildFile section */\n"+
                   f"{build_id} = {{isa = PBXBuildFile; productRef = {product_id}; }};")
        pbx = once(pbx,'4D22ABE92AF431CB00220026 /* CapApp-SPM in Frameworks */,',
                   f'4D22ABE92AF431CB00220026 /* CapApp-SPM in Frameworks */,\n{build_id},')
        pbx = once(pbx,'4D22ABE82AF431CB00220026 /* CapApp-SPM */,',f'4D22ABE82AF431CB00220026 /* CapApp-SPM */,\n{product_id},')
        pbx = once(pbx,"/* Begin XCSwiftPackageProductDependency section */", "/* Begin XCSwiftPackageProductDependency section */\n"+
                   f'{product_id} = {{isa = XCSwiftPackageProductDependency; package = {package_id}; productName = {name}; }};')
    pbx = once(pbx,'D4C12C0A2AAA248700AAC8A2 /* XCLocalSwiftPackageReference "CapApp-SPM" */,',
               f'D4C12C0A2AAA248700AAC8A2 /* XCLocalSwiftPackageReference "CapApp-SPM" */,\n{package_id},')
    pbx = once(pbx,"/* Begin XCLocalSwiftPackageReference section */",
        f'/* Begin XCRemoteSwiftPackageReference section */\n{package_id} = {{isa = XCRemoteSwiftPackageReference; repositoryURL = "https://github.com/firebase/firebase-ios-sdk.git"; requirement = {{kind = exactVersion; version = {SDK_VERSION}; }}; }};\n/* End XCRemoteSwiftPackageReference section */\n/* Begin XCLocalSwiftPackageReference section */')
    assert pbx.count("MARKETING_VERSION = 1.0;")==2 and pbx.count("CURRENT_PROJECT_VERSION = 1;")==2
    pbx = pbx.replace("MARKETING_VERSION = 1.0;", "MARKETING_VERSION = 0.1.1;")
    assert re.fullmatch(r"[1-9][0-9]*", build_number), "INVALID_BUILD_NUMBER"
    pbx = pbx.replace("CURRENT_PROJECT_VERSION = 1;",f"CURRENT_PROJECT_VERSION = {build_number};")
    pbx = pbx.replace("PRODUCT_BUNDLE_IDENTIFIER = com.matchgoer.spike;","PRODUCT_BUNDLE_IDENTIFIER = com.matchgoer.app;")
    entries[project] = pbx.encode()
    if firebase: entries[app+"GoogleService-Info.plist"] = firebase.read_bytes()
    output.mkdir(parents=True)
    for name,data in entries.items():
        p = output/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data)
    changed = sorted(n for n in entries if entries[n] != original.get(n))
    receipt = {"base_archive_sha256": BASE_SHA, "firebase_sdk": SDK_VERSION, "products": ["FirebaseCore","FirebaseAnalyticsCore"],
        "version":"0.1.1", "provisional_build_number": build_number, "firebase_configuration_present":bool(firebase),
        "destination_link_to_existing_GA4_property":"Requires independent console confirmation; not inferred from plist",
        "release_configuration_gate_passed":bool(release and firebase), "changed_entries":changed,
        "files":[{"path":n,"sha256":sha(b)} for n,b in sorted(entries.items())], "signed":False,"uploaded":False}
    (output/"preparation-receipt.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
    return receipt

if __name__ == "__main__":
    p=argparse.ArgumentParser(); p.add_argument("--base-archive",required=True,type=Path);p.add_argument("--dist",type=Path,default=Path(__file__).parent/"dist")
    p.add_argument("--output",required=True,type=Path);p.add_argument("--firebase-config",type=Path);p.add_argument("--expected-project");p.add_argument("--expected-app");p.add_argument("--release",action="store_true");p.add_argument("--build-number",default="15")
    a=p.parse_args();r=prepare(a.base_archive,a.dist,a.output,a.firebase_config,a.expected_project,a.expected_app,a.release,a.build_number)
    print(json.dumps({k:v for k,v in r.items() if k not in ["files","changed_entries"]}))
