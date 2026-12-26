# Phase 6 synthetic fixtures

`run_database_fixture("good")` creates a synthetic `orders` table and verifies
that total 501 is returned. `run_database_fixture("buggy")` seeds 500 while the
expected observation remains 501. `run_database_fixture("isolation")` creates
a fresh empty `scratch` table and expects no rows. Each fixture call creates a
new database in the sandbox container's temporary directory.
