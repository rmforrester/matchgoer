import Foundation

let root=URL(fileURLWithPath:CommandLine.arguments[1])
let data=try Data(contentsOf:root.appendingPathComponent("ios/App/App.xcodeproj/project.pbxproj"))
let project=try PropertyListSerialization.propertyList(from:data,options:[],format:nil) as! [String:Any]
let objects=project["objects"] as! [String:[String:Any]]
let products=objects.values.filter { $0["isa"] as? String == "XCSwiftPackageProductDependency" }.compactMap{$0["productName"] as? String}
precondition(products.contains("FirebaseCore") && products.contains("FirebaseAnalyticsCore"))
precondition(!products.contains("FirebaseAnalyticsIdentitySupport"))
for object in objects.values where object["isa"] as? String == "PBXBuildFile" {
    if let ref=object["fileRef"] as? String { precondition(objects[ref] != nil) }
    if let ref=object["productRef"] as? String { precondition(objects[ref] != nil) }
}
for name in ["Info.plist","PrivacyInfo.xcprivacy"] {
    _=try PropertyListSerialization.propertyList(from:Data(contentsOf:root.appendingPathComponent("ios/App/App/"+name)),options:[],format:nil)
}
print("Native Xcode project/Foundation plist parse PASS; product/resource references valid; not an iOS SDK compile")
