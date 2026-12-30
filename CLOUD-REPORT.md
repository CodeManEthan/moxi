# B1 build report, second cloud builder: OpenCode 2 under turns' host

Branch `claude/cloud-build-oc2-b1-build-2`, started at `4ed9612a4` (the first builder's tip).
Work in progress; this file is replaced by the full report at the end.

Found so far, holding the stand-in against `openapi-2.7.0.json`:
- every answer of 2.7.0 is wrapped as `{data: ...}` (sessions, inbox, messages, active,
  shells, plugins; lists also carry `cursor` or `location`); the stand-in and the host's
  session read took the bare object;
- events are `{id, created, type, durable, location, data}`; the stand-in sent `properties`;
- the inbox item route is `/api/session/{sessionID}/inbox/{inboxID}`; events carry `inboxID`;
- `POST .../prompt` answers 200 with the inbox item, not 204.
