import Foundation

final class RecordingSink: AnalyticsSink {
    var available = true
    var enabled = false
    var consented = false
    var resets = 0
    var configurations = 0
    var audience: String?
    var events: [(String, [String: String])] = []
    var actions: [String] = []
    func configure() -> Bool { configurations += 1; actions.append("configure"); return available }
    func collection(_ enabled: Bool) { self.enabled = enabled; actions.append("collection:\(enabled)") }
    func consent(_ accepted: Bool) { self.consented = accepted; actions.append("consent:\(accepted)") }
    func defaults(_ audience: String) { self.audience = audience; actions.append("defaults:\(audience)") }
    func reset() { resets += 1 }
    func event(_ name: String, _ parameters: [String: String]) { events.append((name,parameters)) }
}
let data = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
let rules = try JSONDecoder().decode(AnalyticsPolicy.Rules.self,from:data)
var passed = 0
func check(_ condition: @autoclosure () -> Bool, _ name: String) {
    guard condition() else { fatalError("FAIL: " + name) }
    passed += 1
}
func policy(_ sink: RecordingSink, saved: String? = nil, save: @escaping (String)->Void = {_ in}) -> AnalyticsPolicy {
    AnalyticsPolicy(sink:sink,rules:rules,savedConsent:saved,saveConsent:save)
}

do {
    let sink = RecordingSink(), gate = policy(RecordingSink(), saved: "rejected")
    check(gate.effectiveConsent == "unknown", "no unverified consent at startup")
    check(!gate.update(generation: 1, consent: "accepted", explicitConsent: false, audience: "external", pageAllowed: true), "saved native rejection vetoes stale web consent")
    check(gate.effectiveConsent == "rejected", "Account observes the native rejection")
    check(gate.update(generation: 2, consent: "accepted", explicitConsent: true, audience: "external", pageAllowed: true), "explicit regrant succeeds")
    check(gate.effectiveConsent == "accepted", "Account observes accepted regrant")
    let privatePage = policy(sink)
    check(!privatePage.update(generation: 1, consent: "accepted", explicitConsent: true, audience: "external", pageAllowed: false), "Account itself stays untracked")
    check(privatePage.effectiveConsent == "accepted" && sink.events.isEmpty && !sink.enabled, "consent status needs no telemetry and preserves private-route gate")
}
do {
    let s=RecordingSink(), p=policy(RecordingSink())
    check(!p.update(generation:1,consent:"unknown",explicitConsent:false,audience:"unclassified",pageAllowed:true),"unknown consent")
    let gate=policy(s)
    check(!gate.update(generation:1,consent:"rejected",explicitConsent:false,audience:"external",pageAllowed:true),"rejected consent")
    check(s.configurations==0 && !s.enabled && !s.consented,"no configure/collection without consent")
}
for audience in ["internal","external","unclassified"] {
    let s=RecordingSink(), p=policy(RecordingSink())
    check(p.update(generation:1,consent:"accepted",explicitConsent:false,audience:audience,pageAllowed:true),"known audience accepted")
    let gate=policy(s)
    check(gate.update(generation:1,consent:"accepted",explicitConsent:false,audience:audience,pageAllowed:true),"collection enabled")
    check(s.audience==audience && s.enabled && s.consented,"defaults and consent set")
    check(Array(s.actions.suffix(4)) == ["configure","consent:true","defaults:\(audience)","collection:true"],"classification precedes automatic SDK collection")
}
do {
    let s=RecordingSink(), p=policy(RecordingSink())
    check(!p.update(generation:1,consent:"accepted",explicitConsent:false,audience:nil,pageAllowed:true),"pending audience")
    let gate=policy(s)
    check(!gate.update(generation:1,consent:"accepted",explicitConsent:false,audience:"not-a-category",pageAllowed:true),"invalid audience")
    check(s.configurations==0,"invalid audience never initialises SDK")
    check(!gate.update(generation:2,consent:"accepted",explicitConsent:false,audience:"external",pageAllowed:false),"private route")
}
do {
    let s=RecordingSink(); s.available=false; let p=policy(s)
    check(!p.update(generation:1,consent:"accepted",explicitConsent:true,audience:"external",pageAllowed:true),"missing configuration")
    check(!p.record(generation:1,name:"fixture_view",parameters:["surface":"fixture"]),"no records without config")
    s.available=true
    check(p.update(generation:2,consent:"accepted",explicitConsent:true,audience:"external",pageAllowed:true),"configuration retry")
}
do {
    let s=RecordingSink(); var saved: String?
    let p=policy(s,save:{saved=$0})
    check(p.update(generation:1,consent:"accepted",explicitConsent:true,audience:"internal",pageAllowed:true),"initial acceptance")
    check(p.record(generation:1,name:"fixture_saved",parameters:["surface":"fixture","email":"private@example.test","user_id":"forbidden","latitude":42,"audience_class":"external"]),"allowed event")
    check(s.events[0].1==["surface":"fixture"],"native parameter allowlist")
    check(!p.record(generation:1,name:"arbitrary_event",parameters:[:]),"unknown event")
    check(!p.record(generation:1,name:"attendance_recorded",parameters:["surface":"matchdays"]),"attendance remains disabled")
    check(!p.record(generation:1,name:"page_view",parameters:["page_location":"capacitor://localhost/fixture/42?secret=x"]),"private URL rejected")
    check(p.record(generation:1,name:"page_view",parameters:["page_location":"capacitor://localhost/fixture","page_title":"Matchgoer"]),"safe page")
    check(!p.update(generation:2,consent:"rejected",explicitConsent:false,audience:"internal",pageAllowed:true),"withdrawal disables")
    check(saved=="rejected" && s.resets==1 && !s.enabled && !s.consented,"withdrawal persisted and reset")
    check(!p.record(generation:1,name:"fixture_saved",parameters:["surface":"fixture"]),"old generation rejected")
    check(!p.update(generation:1,consent:"accepted",explicitConsent:true,audience:"external",pageAllowed:true),"late enable rejected")
    let relaunched=policy(s,saved:saved)
    check(!relaunched.update(generation:1,consent:"accepted",explicitConsent:false,audience:"external",pageAllowed:true),"stale web storage cannot undo persisted withdrawal")
    check(relaunched.update(generation:2,consent:"accepted",explicitConsent:true,audience:"external",pageAllowed:true),"fresh explicit reacceptance")
    check(s.audience=="external","internal category does not stick")
}
check(!rules.keys.contains("attendance_recorded"),"generated native schema excludes attendance")
print("Swift native policy assertions PASS: \(passed); SDK/network calls: 0")
