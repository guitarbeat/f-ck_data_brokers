# F*ck The Data Brokers

Texas-first data broker deletion desk, run by your agent, approved by you.

This fork keeps the original name, **F*ck The Data Brokers**
(`f-ck_data_brokers`). This page describes its agent-run layer over the
upstream records. It is not a new server and it holds no second
copy of anyone's records. The CLI, the MCP server, and any GUI all read the
same state, so a GUI is a view, never the source of truth.

## What it adds

- **Case memory** (`memory`, `fdb_memory`): plain-language facts in one
  store, recalled by shared words and exact company or reference matches.
  Record-derived facts work before anyone writes a note. Adapted from
  neuron-db's model: facts, failures with exact paths, and outcomes
  together, no schema and no embeddings required.
- **Explain-why approvals** (`agent-send`): every send shows why, what
  leaves, evidence, and three choices: approve this exact scope, pause, or
  decide later. Pause is the default. Adapted from sentinels.
- **Egress ledger** (`egress`, `fdb_egress`): exactly what was recorded
  leaving this machine, hash-chained so edits show. Letters, forms,
  mailbox reads, registry refreshes, notifications, listing checks.
  Bodies and credentials are never recorded. Adapted from Hodometer.
  Broker-list refreshes get a diff preview first, so a changed contact
  address for a broker already written to is visible before it applies.
- **Pipeline board** (`pipeline`, `fdb_pipeline`): brokers as jobs.
  Not asked, draft, sent waiting, replied, form needed, authorization
  needed, confirmed, no record, overdue, Attorney General complaint
  ready. Each card carries its answer clock, appeal clock, and next step.
  Adapted from the upstream author's CRM work.
- **Listing verification hooks** (`listing`, verification plan): people
  search sites to check by hand or by an approved agent hook. The hook
  contract is report found or gone with evidence, submit nothing. This
  tool never visits those sites or searches your name.
- **Suppression rechecks** (`recheck`, `fdb_recheck`): confirmed,
  no-record, and opted-out brokers come due again every 30 days, because
  brokers collect people again. Found again reopens the case as relisted.
- **Inbox footprint proposals**: sender domains already in your mailbox,
  counted locally, proposed as new deletion targets. Counts first,
  nothing contacted without the person.
- **Agent task contract**: task, scope, evidence. A task cannot close on
  a bare claim of done. This is the coordinator and verifier split: one
  agent works, another checks state before anything is reported.

## Texas GUI contract

A GUI running this state must know Texas. The AES fork GUI did not: it had
no `texas` place and no `tx_541` law, showed "Choose" for where the person
lives, and saving details would fail or overwrite the place. Rules:

- Place `texas` maps to law `tx_541`, Texas Business and Commerce Code
  chapter 541. New letters quote it, never a generic US law.
- Answer clock: 45 days after receipt, section 541.052(b).
- Appeal clock: written decision within 60 days, section 541.053(c), with
  the Texas Attorney General complaint mechanism if denied, 541.053(d).
- Never save details with an unknown place. Show Texas, not Choose.
- Imported requests keep their law, subjects, and bodies exactly as sent,
  including the name spelling in letters already sent.
- Preview broker-list refresh diffs before applying them.
- Confirmed means the broker said so. Sent is waiting. Opted out with
  deletion unconfirmed stays separate from confirmed deleted.
- No password fields in a GUI that only displays state. Mailbox passwords
  come from the environment or a terminal prompt, never saved.
- Tailnet-only hosting is the deployment shape: one command to install,
  backup and restore of the state folder, no public hostname.

`overview` prints this contract from the live law table, so a GUI can check
itself against the same source of truth.

## Skipped, with reasons

- A Rust memory core, host intrusion detection, and network monitoring:
  the models are adopted, the daemons are not. This tool stays one Python
  package with no runtime dependencies.
- Tor, media, and unrelated upstream-author projects: no broker value.
- Breach checks that send an address out, and scheduled website watching:
  outbound by default is the opposite of the egress ledger's point.

## GUI, digest, forms, packets, sync

- **GUI** (`gui`): read-only, stdlib
  only, loopback by default. Pipeline, form queue, egress, memory search,
  digest, and Texas law status, plus JSON at `/api/overview`, `/api/pipeline`,
  `/api/egress`, `/api/memory`, `/api/forms`, `/api/digest`, `/api/recheck`,
  `/api/texas`. Texas shows as Texas with law `tx_541`, never Choose, because
  this fork's law table knows Texas. Optional `FDB_GUI_TOKEN` gates every
  page (legacy `FDB_BANE_TOKEN` also works). POST is refused: sends and approvals stay in CLI/MCP. Phone access:
  `tailscale serve --bg --https=8080 http://127.0.0.1:8080`, tailnet only,
  never Funnel.
- **Record reply** (`record-reply REF confirmed "broker words"`,
  `fdb_record_reply`): records a reply read elsewhere, for example a
  confirmation email that never entered state. Evidence is required and
  quoted. Outcomes: confirmed, no_record, suppressed, form, authorization,
  refused, acknowledged. Confirmed means the broker said deletion or
  opt-out was processed.
- **Form queue** (`form-queue`, `fdb_form_queue`): form-state requests first,
  then form-only brokers not yet asked. Allowed fields and hard stops travel
  with the queue: no birth date, identity document, payment, account,
  agreement, or signing the person's name under penalty of perjury.
- **AG packet** (`ag-packet REF`, `fdb_ag_packet`): Texas Attorney General
  readiness checks (tx_541 request, 45-day clock or refusal, appeal sent,
  60-day decision window), the complaint dossier, filing page and steps.
  Files nothing.
- **Daily digest** (`digest`, `fdb_digest`): pipeline counts, overdue,
  form queue, rechecks and listing checks due, egress chain, next batch
  candidates. Sends nothing.
- **Backup / restore / sync** (`backup`, `restore FILE [--apply]`,
  `sync-plan`): hashed bundle for moving records between machines, preview
  before any swap, one writer at a time, verify pipeline counts on both
  sides. The GUI is a view; `state.json` is the record.
- **SSH helper** (`ssh-helper`): Remote Login setup, key permissions
  (`.ssh` 700, `authorized_keys` 600), quarantine removal, fingerprint
  check, server log command, Tailscale Serve for the GUI, and how to revoke.
  Printed steps only.
- **Mailbox wizard** (`mailbox-wizard`, `fdb_mailbox_wizard`): dedicated
  sending mailbox plus read-only lookup mailbox, reply-only, app passwords
  from the environment only. Full guide: `docs/dedicated-mailbox.md`.

## Combined GUI: AES views, original record

The AES fork GUI's best view list is combined into this GUI, read-only
over the same Texas state: Overview (pipeline), People, Letters, Forms,
Replies, Requests, Chase, Agent, Exposure, Scam check, Evidence, Egress,
Memory, Digest, Settings. JSON mirrors at `/api/people`, `/api/settings`,
`/api/letters`, `/api/replies`, `/api/requests`, `/api/chase`,
`/api/agent`, `/api/exposure`, `/api/scam`, `/api/evidence`.

What changed from AES: Texas place and `tx_541` law are known, so details
never show Choose and new letters never fall back to a generic law. No
household second copy, no password fields, no sends or form submits from
the page, chase is a read-only desk (it never writes reminders on view),
scam check is offline, exposure never visits people-search sites. Actions
stay in the CLI/MCP approval flow: approve, pause, or decide later.

## Unslop rules for the GUI

Adopted 2027-01-01 from erkamyaman/unslop-anything principles, read only,
no code run. Broken and hidden beat pretty: what needs Aaron (overdue,
AG-ready, authorization, form, draft) leads the home page, worst clock
first, next step beside it. Five primary nav items, the rest under More,
so the phone bar never scrolls sideways. No stat tiles, no colored dots,
no cards inside cards: counts are plain ruled rows and one sentence.
Tables keep their labels on phones, blank values say Unknown, inputs have
real labels instead of placeholders, targets stay 44px, and nothing is
removed to look cleaner, only grouped.
