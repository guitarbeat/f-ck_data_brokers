# A dedicated mailbox, and reading the mailboxes brokers still write to

Letters go out from one main mailbox. When that mailbox is new and made only for these
requests, brokers still write to the address they hold, and some send their confirmation
links there. So the tool reads up to three more mailboxes, read-only, beside the main one.

This is also how a dedicated sending mailbox replaces a rate-limited one: the dedicated
mailbox sends at its provider's pace, and the daily read still catches every reply,
wherever it lands.

## Set up the dedicated mailbox (main, sends)

1. Create the mailbox yourself and finish its phone or identity verification yourself.
   A free Gmail made only for this works. Name it so a broker reading it knows an
   assistant writes from it, for example `avery@gmail.com`.
2. Turn on 2-Step Verification, then make an app password:
   https://myaccount.google.com/apppasswords. Google shows 16 letters once.
   That app password is what this tool uses. Your account password never goes here.
3. Point the profile at it, with reply-only on, so letters give brokers only the address
   they may already hold and ask them not to add the new one to their records:

   ```sh
   python fuck_data_brokers.py setup          # email = dedicated address, other email = lookup address, reply-only = y
   python fuck_data_brokers.py setup --mail smtp
   ```

   For Proton Mail, run Proton Mail Bridge on the same computer and use
   `setup --mail bridge` with the servers and password Bridge shows.
4. Give the app password to a run through the environment, never in a file in this repo:

   ```sh
   FDB_SMTP_PASS='the app password' python fuck_data_brokers.py send --limit 20
   ```

   Or save it in the system password manager with `setup --mail smtp --remember`.

## Add the lookup mailbox (read-only)

The address brokers already hold, where replies and confirmation links land:

```sh
python fuck_data_brokers.py mailboxes add someone@gmail.com --provider gmail
python fuck_data_brokers.py mailboxes list
python fuck_data_brokers.py mailboxes test
```

Providers: `gmail` (smtp.gmail.com:587, imap.gmail.com:993, reads INBOX and
[Gmail]/Spam), `proton` (Bridge on 127.0.0.1, 1025/1143, reads INBOX and Spam), and
`other` (give `--imap-host`, `--imap-port`, `--user`, `--folders` yourself).
Up to three read-only mailboxes. Outlook.com, Hotmail and Live take only Microsoft's
own sign-in, so they cannot be read over IMAP here.

App passwords are never saved. Each read-only mailbox takes its password from its own
environment variable for the run, named in `mailboxes list`, for example:

```sh
FDB_MAILBOX_M_1A2B3C4D_PASS='the app password' python fuck_data_brokers.py daily
```

At a terminal, you are asked instead. The saved config (`mailboxes.json` in your
records folder) holds servers and folders only.

## The daily read

```sh
python fuck_data_brokers.py daily            # read main + read-only mailboxes, deduped
python fuck_data_brokers.py daily --notify   # plus a counts-only notification
```

It reads every configured mailbox that has a password for the run, feeds replies into
the same classification as `inbox`, and reads the same message once even when it sits
in two mailboxes. One mailbox failing is noted and the others are still read. It sends
nothing, so it is safe to schedule daily, for example with cron:

```cron
15 9 * * *  cd /path/to/f-ck_data_brokers && FDB_HOME=/path/to/records FDB_SMTP_PASS=... FDB_MAILBOX_M_1A2B3C4D_PASS=... python fuck_data_brokers.py daily --notify
```

Keep passwords in your scheduler's secret store, not in a committed file.

## Notifications, counts only

Set `FDB_NOTIFY_URL`, `FDB_NOTIFY_KIND` (`ntfy`, `gotify` or `webhook`) and, if needed,
`FDB_NOTIFY_TOKEN` for the run. The message carries counts only: replies read, requests
waiting, past deadline, imports held. No company, address, name or letter, since a
notification service may be run by someone else.

## Importing brokers, held until approved

```sh
python fuck_data_brokers.py import template > brokers.csv
python fuck_data_brokers.py import brokers.csv --dry-run   # what would be held, nothing added
python fuck_data_brokers.py import brokers.csv             # added, held unchecked
python fuck_data_brokers.py import held                    # look them over
python fuck_data_brokers.py import approve all             # or a key, an import id, a name
```

CSV and .xlsx both work, including registry exports (California's CSV, Texas's Excel
export). Rows already on your list, free-mail addresses, inactive registrations and
duplicates are left out with a reason. Imported brokers are held: their letters are
written but never sent automatically until you approve them.
