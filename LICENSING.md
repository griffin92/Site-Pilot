# Licensing a copy of Site Pilot

Each customer runs **their own copy**: a separate deployment of this same code
with its own link, password, database and AI key. Nothing is shared between
copies, so one contractor can never see another's projects. This file is the
reference for setting one up. It holds no secrets and none belong in it.

## What goes in a copy's Secrets

Secrets are entered in the host's settings for that one deployment (on
Streamlit: the app's **Settings → Secrets**). They are never put in this
repository.

```toml
APP_PASSWORD = "..."                 # the password this customer signs in with
GEMINI_API_KEY = "..."               # the customer's own key: their AI usage bills to them
FIREBASE_SERVICE_ACCOUNT = '''...''' # a Firebase project used for this customer only
FIREBASE_STORAGE_BUCKET = "..."

[license]
licensee   = "ABC Builders LLC"      # who this copy is licensed to
company    = "ABC Builders"          # printed on reports, emails and the schedule (optional)
expires    = "2027-12-31"            # YYYY-MM-DD; leave the line out for no end date
contact    = "Your name, phone"      # shown in the renewal notices
licensor   = "Your name or company"  # named in the terms
plan       = "super"                 # super, pro or company; leave the line out for everything
terms      = true                    # ask for the terms to be accepted on first open
law        = "Maryland"              # governing law named in the terms (optional)
grace_days = 7                       # days of full use after the end date
```

## What the license block does

| State | When | What the customer sees |
| --- | --- | --- |
| Current | more than 30 days left | "Licensed" in the title block |
| Ending | 30 days or fewer left | a yellow notice with the date and who to contact |
| Grace | past the end date, within `grace_days` | a red notice; everything still works |
| View only | after the grace period | records open, export and print; nothing new is saved; AI tools are off |

A copy with **no** `[license]` block is the owner's own: nothing is checked and
no company name is assumed.

The date holds because the customer cannot edit the Secrets of a copy you
host. If you ever hand the code itself to a customer to host, the check can
be removed by anyone who can edit the code.

## Plans

`plan` in the license block says what this copy includes.

| `plan` | Name | What it has |
|---|---|---|
| `super` | Superintendent | Today, Plan Room, Schedule and look-ahead, Progress, Inspections, Revisions, Daily Report, Notes, Punch List, Photos, RFIs, Directory. No AI tools. |
| `pro` | Pro | All of that, plus the AI side panel and AI buttons, Submittals, Blocking, Changes, Closeout and the Estimator. |
| `company` | Company | Everything. Today that is the same as Pro. |

A Superintendent copy needs no `GEMINI_API_KEY`: sheet numbers are read from
the drawings' own text. With a key, sheets that can't be read that way (a
scanned set) can still be named from a picture of the title block; without
one they are typed in. A copy whose plan is set here cannot change it from
inside the program. What each plan includes is one table in `sp_plan.py`.

## Whose name is printed

The name on PDFs, emails and the schedule workbook is, in order: the
project's own **Your company** (project Settings), then the license's
`company`, then nothing. No name is built into the program.

## Terms of use

`TERMS.md` is the text shown when `terms = true`. One named person accepts it
for the company before the copy can be used; their name, title, the date and
the version of the terms are recorded with the copy and shown under
**Settings → License**. If `TERMS.md` changes, acceptance is asked for again.
Have an attorney review `TERMS.md` before turning this on for a customer.

## The tutorial

On a licensed copy the tutorial offers itself at the start of each session
until someone ticks "Don't show this when the program opens". It is always
available from the **Tutorial** button. English and Spanish.

## Setting up a new customer

1. Create a Firebase project for this customer and download its service-account key.
2. Have the customer create a Gemini API key on their own Google account.
3. Deploy this repository as a new app on your host.
4. Enter the Secrets above for that app: a new password, their AI key, their Firebase details, their `[license]` block.
5. Open the link, sign in, and confirm the title block says "Licensed" and a test project saves.
6. Send the customer the link and the password, separately.

## Before the first paying customer

- Make this repository private. While it is public, anyone can copy the program.
- Check the host's terms. Streamlit Community Cloud's terms restrict apps that
  process personal information to personal, non-commercial use, and it offers
  one private app per account, so customer copies will likely need paid hosting.
- Have an attorney review the license agreement and `TERMS.md`.
