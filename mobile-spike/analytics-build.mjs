import { resolve } from "node:path";
// Shared components use both relative and @/ imports. Resolve all of them to
// one native singleton; only the adapter/core may read the original contract.
export function nativeAnalyticsPlugin(here) {
  const shared = resolve(here, "../frontend/lib/analytics.ts");
  const native = resolve(here, "native-analytics.ts");
  const readers = new Set([native, resolve(here, "native-analytics-core.ts")]);
  return { name: "matchgoer-native-analytics", setup(build) {
    build.onResolve({ filter: /(?:^|\/)analytics(?:\.ts)?$/ }, args => {
      if (readers.has(args.importer)) return;
      const candidate = args.path.startsWith("@/") ? resolve(here, "../frontend", args.path.slice(2)) : resolve(args.resolveDir, args.path);
      if (candidate === shared || candidate + ".ts" === shared) return { path: native };
    });
  } };
}
