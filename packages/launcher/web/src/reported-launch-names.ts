// The facts component, desk boxes and phone row are built separately. Keep the names
// reported for each claim on the page so a reconnect or a later report keeps the history.
const REPORTED_NAMES = /* @__PURE__ */ Symbol.for("moxi.launcher.reportedLaunchNames");
const page = globalThis as typeof globalThis & { [REPORTED_NAMES]?: Map<string, Set<string>> };

export function recordLaunchName(claim: string, name: string): void {
  const reports = (page[REPORTED_NAMES] ??= new Map());
  let names = reports.get(claim);
  if (names === undefined) reports.set(claim, (names = new Set()));
  names.add(name);
}

export function hasReportedLaunchName(claim: string, name: string): boolean {
  return page[REPORTED_NAMES]?.get(claim)?.has(name) ?? false;
}
