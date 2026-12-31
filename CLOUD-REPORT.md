# Cloud build of split-check-count B1 (notes in progress)

First command 08:33:15Z. Branch claude/cloud-build-shc-b1 at base f621d796121235551e8f5f9aa79fc283b11cc64b.

The cause, shown at the base: memory's readers (the ten files of receipt-half-1.json),
run as the check runs them (`MOXI_TEST_TIMED=hold`, `MOXI_TEST_LEAVE_OUT=browser`, the
readers' `-m`, `-n 2`), read part 1/2 collected 391, selected 196, ran 191, held 5; part
2/2 collected 391, selected 195, ran 194, held 1. The slice is being built.
