# The agent approval gate

An agent working beside the person proposes; the person approves. Every change an agent
proposes waits for approval, and the tool enforces the parts it can:

- **Sends are dry-run by default for an agent.**

  ```sh
  python fuck_data_brokers.py agent-send --limit 20            # scope only, sends nothing
  python fuck_data_brokers.py agent-send --limit 20 --send     # only with approval, below
  ```

  The dry run shows the exact scope: how many emails, from which mailbox, to whom.
  A real send needs the person's approval of that exact scope, given for that one run:

  ```sh
  FDB_AGENT_SEND_APPROVED=20 python fuck_data_brokers.py agent-send --limit 20 --send
  ```

  The approval names the count, so a stale approval cannot cover a bigger batch.
  It is never stored as standing permission, and an agent must never set it for itself.

- **Imported and assistant-added brokers stay held.** They are marked `unseen`: letters
  are written but never sent automatically. Only the person approving them
  (`import approve`) releases them. See docs/dedicated-mailbox.md.

- **Reading mailboxes needs no approval.** `daily` and `inbox` only look, change only
  this tool's own records, and report counts. Their summaries carry no company,
  address or letter text, so they are safe to relay and to notify with.

- **Hard stops stay with the person.** The tool and the agent never sign the person's
  name, pay, create an account, or agree to anything. A form that demands the person's
  own declaration under penalty of perjury stops and goes back to the person, with the
  form filled as far as it safely can be. Identity documents are refused, not sent.

- **Routine correspondence** the person has authorized in advance (confirming receipt,
  restating the request, refusing an ID demand, appealing a refusal, chasing silence)
  may go without per-message approval, inside the scope the person set. Anything
  outside that scope, a new personal detail, a legal threat, a settlement, a choice
  only the person can make, goes back to the person first.

- **Secrets stay out.** App passwords come from the environment or a prompt for one
  run and are never saved by the mailbox config, never committed, and never relayed.
