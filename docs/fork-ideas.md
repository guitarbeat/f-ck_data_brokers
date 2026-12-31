# Ideas cherry-picked from forks

Upstream (gary23w) is tracked directly; this branch merges it as it moves.
Fork ideas are adapted to the command line and an agent beside the person.
No web server holds the records, and nothing here sends on its own.

## Adopted from AES256Afro/F_ckTheDataBrokers

- Multi-mailbox daily read, held CSV/Excel imports, counts-only
  notifications, agent approval gate. See docs/dedicated-mailbox.md and
  docs/agent-approval.md.
- Deadlines and progress: `progress` shows confirmed, no-record, opted-out
  unconfirmed, overdue, due soon, and sending days left.
- Printable request records: `record`, `record REF`, `--hide`, `--html`.
- Listing checks, adapted: `listing` is a people-search checklist to check
  by hand, matched to requests already sent, with `listing --note SITE
  found|gone`. The tool never visits those sites or searches your name,
  because that would hand it to them again.
- Scam check, adapted offline: `scam "link or message"` reads fixed signs
  and visits nothing, so checking cannot tip off the sender.

## Adopted from SmadjaPaul (TypeScript rewrite, ideas only)

- Exact-text agreement: `agent-send` dry-run prints a fingerprint of
  recipients, subjects and bodies. Approving that fingerprint approves
  that exact text; edited text needs fresh approval.
- Complaint dossier: `complaint REF` assembles the record, why it is ready,
  the regulator, and what to include. It sends nothing.
- A partial erasure does not close a request: opted out stays separate
  from confirmed deleted in `progress`.

## Skipped, with reasons

- Household and multi-person handling (AES): one person's records stay in
  one place here; separate FDB_HOME folders already separate people.
- Breach check by email address (AES exposure): sending your address to a
  breach service is a choice to make knowingly, not a default. The
  existing `password` command checks a password fingerprint locally.
- Website watch (AES): uptime and certificate watching is a different
  tool's job and would keep this one reaching out to sites on a schedule.
- Web interface, accounts, agent tokens, Kubernetes and signed images
  (both forks): a server holding broker records is attack surface this
  fork deliberately avoids. The agent gate gives the safety without it.
- Launcher retitle (jpowen898): branding only, no behavior.

## Adopted from gary23w's other work (BrokerBane)

See docs/brokerbane.md. Case memory from neuron-db's model, explain-why
approvals from sentinels, an egress ledger from Hodometer, a pipeline
board from his CRM work, listing verification hooks, suppression
rechecks, inbox footprint proposals, and an agent task contract that
cannot close without evidence. Models adopted, daemons skipped: this
fork stays one Python package, local records only, nothing sent on its
own, and Texas chapter 541 is a first-class place and law for any GUI.
