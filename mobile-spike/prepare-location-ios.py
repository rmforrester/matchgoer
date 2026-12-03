"""Add foreground native location to an existing sealed production input; no sync/sign/upload."""
from pathlib import Path
import argparse,zipfile,plistlib,hashlib,json

def prepare(base,output,bundle):
    assert not output.exists(), "OUTPUT_EXISTS"
    with zipfile.ZipFile(base) as z: entries={n:z.read(n) for n in z.namelist() if not n.endswith("/")}
    app="ios/App/App/";info=plistlib.loads(entries[app+"Info.plist"]);config=json.loads(entries[app+"capacitor.config.json"])
    assert info["CFBundleDisplayName"]=="Matchgoer" and config["appId"]=="com.matchgoer.app" and not config.get("server",{}).get("url"), "PRODUCTION_INPUT_REQUIRED"
    assert info["NSLocationWhenInUseUsageDescription"]=="Matchgoer uses your location to find football near you."
    entries[app+"MatchgoerLocation.swift"]=(Path(__file__).parent/"location-ios/MatchgoerLocation.swift").read_bytes()
    auth=entries[app+"MatchgoerAuth.swift"].decode();marker="bridge?.registerPluginInstance(MatchgoerAnalyticsPlugin())";assert auth.count(marker)==1
    entries[app+"MatchgoerAuth.swift"]=auth.replace(marker,marker+"; bridge?.registerPluginInstance(MatchgoerLocationPlugin())").encode()
    project="ios/App/App.xcodeproj/project.pbxproj";text=entries[project].decode();build="C01600000000000000000001";ref="C01600000000000000000002";assert build not in text and ref not in text
    for marker,addition in [("/* Begin PBXBuildFile section */",f'{build} /* MatchgoerLocation.swift in Sources */ = {{isa = PBXBuildFile; fileRef = {ref}; }};'),("/* Begin PBXFileReference section */",f'{ref} /* MatchgoerLocation.swift */ = {{isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = MatchgoerLocation.swift; sourceTree = "<group>"; }};'),("A10000000000000000000002 /* MatchgoerAuth.swift */,",f'{ref} /* MatchgoerLocation.swift */,') ,("A10000000000000000000001 /* MatchgoerAuth.swift in Sources */,",f'{build} /* MatchgoerLocation.swift in Sources */,')]:
        assert text.count(marker)==1,("PROJECT_MARKER_DRIFT",marker);text=text.replace(marker,marker+"\n"+addition)
    entries[project]=text.encode();data=bundle.read_bytes();assert b"MatchgoerLocation" in data
    entries[app+"public/bundle.js"]=data
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED)as z:
        for n,data in sorted(entries.items()):z.writestr(n,data)
    manifest={"zip_sha256":hashlib.sha256(output.read_bytes()).hexdigest(),"base_sha256":hashlib.sha256(base.read_bytes()).hexdigest(),"version":info["CFBundleShortVersionString"],"build":info["CFBundleVersion"],"files":[{"path":n,"size":len(v),"sha256":hashlib.sha256(v).hexdigest()}for n,v in sorted(entries.items())]}
    output.with_suffix(".manifest.json").write_text(json.dumps(manifest,indent=2));return manifest
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--base",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--bundle",type=Path,required=True);a=p.parse_args();print(json.dumps({"prepared":True,"sha256":prepare(a.base,a.output,a.bundle)["zip_sha256"]}))
