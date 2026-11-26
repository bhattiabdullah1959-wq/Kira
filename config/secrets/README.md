# KIRA secrets

One file per secret, named after the service: `youtube.token`,
`instagram.token`, `x.token`. The bridge reads them at call time; they are
never logged, never sent to the browser and never stored in the database.

This folder is mounted read-only into the bridge container at
`/run/kira-secrets`. Files here are gitignored. Keep permissions at 600 and
ownership to the user the bridge runs as (uid 1000 by default).

Nothing is required for a house without social: the folder can stay empty.
