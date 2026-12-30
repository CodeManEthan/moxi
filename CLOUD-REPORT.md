# Fix pass (opq-b4-f1), cloud session: notes so far

Started 20:28:30 UTC on branch `claude/cloud-build-opq-b4-f1` from 8151a5173d (the first
builder's tip, same files as 48ce12dc63). No merge of main.

So far: brief, verify-b4-opq-b4-vb1.md, b4-build.md, design.md 4.2 and 4.3 and
lead-notes.md#b4-decisions read. Baseline at the start, -n 2 (Linux cloud, 4 cores):
test_app_holds, test_connector_answer, test_module, test_notice_passes, test_settings,
test_asks: 330 passed, 2 skipped in 34 s.

Plan: the release plan is worked out under the journal's lock from the puts still held
(L80, L81); set-aside ends only proven app identities and resolves moved refs (L82); the
message's fresh read goes by put order and names current refs (L83); the journal mends a
torn tail and reads back what it wrote (L84); `expires="never"` (L85); one put per
delivery inside the question log's lock, written with its question in one act (L86,
L88); set-aside answers before it sends, and drains and lock waits are bounded (L87);
real-teller proofs (L89). The full report replaces these notes.

## Hand-in

state: left
left: the whole fix pass; these are notes pushed by the 30-minute rule
owed: none yet
