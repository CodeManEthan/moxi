// Rows in `/api/rows`' shape, for the Node tests.

/** A written daemon row, with `fields` laid over it. */
export function row(fields = {}) {
  return {
    id: "services/web", module: "services", name: "web", form: "written", kind: "daemon",
    doc: "serves the docs", needed_by: null, project: null, purpose: null, title: null,
    launches_session: false, flag: true, switch: null,
    has_switch: true, verdict: { state: "ok", reason: "running", fix: null, unknown: false, cause: null },
    state: "active", enabled: true, pid: 4242, since: "2026-11-03T09:15:00Z", ended: null, exit: null, next_run: null,
    detail: null,
    last_run: null, checked: null, streak: null, timing: null, ends_slots: false, has_settings: false, argv: ["/usr/bin/python3", "-m", "http.server"], cwd: null,
    unit: null, schedule: null, health: null, stopped: null, removing: false, platform: "linux",
    wrapped: false, approval: null,
    ...fields,
  };
}

/** A written timer row, with `fields` laid over it. */
export function timer(fields = {}) {
  return row({
    id: "services/backup", name: "backup", kind: "timer", state: "inactive", pid: null, since: null,
    schedule: "every 5m", timing: { every: "5m", at: null, days: null },
    last_run: { failed: false, text: "ok", at: "2026-11-03T10:00:00Z", exit: 0 },
    ...fields,
  });
}

/** An adopted triggered row: a service another unit's run starts, idle between runs. */
export function triggered(fields = {}) {
  return row({
    id: "services/note", name: "note", form: "adopted", kind: "triggered", doc: "notes a failed run",
    verdict: { state: "ok", reason: "idle until another unit's run starts it", fix: null, unknown: false, cause: "idle" },
    state: "inactive", enabled: null, pid: null, since: null, argv: null, unit: "note@tick.service",
    ...fields,
  });
}

/** A module daemon row. */
export function moduleRow(fields = {}) {
  return row({
    id: "cache/watch", module: "cache", name: "watch", form: "module", doc: "watch the caches",
    switch: "cache.watch.enabled", argv: null, platform: null, ...fields,
  });
}

export function rows(list, fields = {}) {
  return { state: "up", detail: null, at: "2026-11-03T10:05:00Z", rows: list, problems: [], in_machine_zone: true,
           ...fields };
}
