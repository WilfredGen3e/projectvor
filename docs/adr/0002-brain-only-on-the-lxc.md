# ADR 0002 — The knowledge stays on the LXC

- **Status:** accepted
- **Date:** 2026-12-08

## Context

`vor-brain` contains the journal, family information and personal knowledge. A private repo on GitHub is not
encrypted and increases the number of places where that data lives.

## Decision

`vor-brain` is a local git repo on the LXC without a remote. Backup goes through the Proxmox backup of the
LXC (daily, to another node or the NAS, monthly restore test). A nightly export as
`.tar.gz` is on the admin page, behind a login. Only the code (`vor`) is on GitHub.

## Consequences

- The Proxmox backup is the only copy outside the LXC and so must work and be tested.
- Really forgetting means: cleaning the git history and waiting until old backups expire.
