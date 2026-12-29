---
spec: demo-applications
version: 1.1
status: draft
owner: ba-1
tickets: [DEMO-101, DEMO-142]
---

# Applications

## 1. Purpose

Applicants have no way to put themselves forward for a gig without telephoning
the operations desk, which is open eight hours a day. Operations spend most of
the morning taking those calls and re-keying them. We want applicants to apply
themselves, at any hour, and operations to spend their time on the exceptions.

## 2. Scope

**In scope**

- Browsing gigs that are open for applications
- Applying for a gig, and cancelling an application
- A cap on how many gigs one applicant may apply for in a day
- Reminding an applicant before a gig they were given

**Out of scope**

- Choosing who gets a gig. Operations continue to decide that by hand.
- Payment, invoicing and timesheets
- Anything on the operations roster screens

## 3. Users

- **Applicant** — browses open gigs and applies for the ones they want
- **Operations** — reviews what came in and assigns people to gigs

## 4. Requirements

### DMO-001 · Browse open gigs

**Requirement:** The system must show an applicant every gig that is open for
applications, newest first.

**Status:** Active

**Acceptance criteria:**

- DMO-001.1 Given three gigs are open, when the applicant opens the list, then all three are shown with the newest at the top.
- DMO-001.2 Given a gig has closed, when the applicant emails ops.desk@example.com or calls 0501234567, then they are told it is gone.

### DMO-002 · Apply for a gig

**Requirement:** The system must let an applicant apply for an open gig and
record the time they applied.

**Status:** Active

**Acceptance criteria:**

- DMO-002.1 Given an open gig the applicant has not applied for, when they apply, then the application is recorded with the time.
- DMO-002.2 Given the applicant has already applied for that gig, when they apply again, then they are told they have already applied.

### DMO-003 · Operations approve each application by hand

**Requirement:** The system must hold every application until a member of
operations approves it.

**Status:** Withdrawn in v1.1

**Acceptance criteria:**

- DMO-003.1 Given an application has been submitted, when operations have not yet acted, then its state is awaiting approval.

### DMO-004 · Daily limit on applications

**Requirement:** The system must stop an applicant applying for more gigs in
one day than the daily limit allows.

**Status:** Changed in v1.1

**Acceptance criteria:**

- DMO-004.1 Given an applicant has applied for four gigs today, when they apply for another, then the application is accepted.
- DMO-004.2 Given an applicant has reached the daily limit, when they apply for another, then it is rejected and they are told the limit is reached.
- DMO-004.3 Given an applicant reached the limit yesterday, when the day rolls over, then they can apply again.

### DMO-005 · Cancel an application

**Requirement:** The system must let an applicant withdraw an application
before the gig starts.

**Status:** Active

**Acceptance criteria:**

- DMO-005.1 Given an application the applicant made, when they cancel it before the gig starts, then it no longer counts towards the daily limit.
- DMO-005.2 Given the gig has already started, when the applicant tries to cancel, then they are told it is too late.

### DMO-006 · Remind an applicant before a gig

**Requirement:** The system must remind an applicant ahead of a gig they were
given, if they asked to be reminded.

**Status:** Added in v1.1

**Acceptance criteria:**

- DMO-006.1 Given an applicant was given a gig and asked for reminders, when the reminder window is reached, then a reminder is sent once.
- DMO-006.2 Given an applicant did not ask for reminders, when the reminder window is reached, then nothing is sent.
- DMO-006.3 Given a reminder was already sent for that gig, when the window is reached again, then a second reminder is not sent.

## 5. Limits and targets

| What | Value | Unit | Requirement |
|---|---|---|---|
| Daily application limit | 5 | applications per day | DMO-004 |
| Cover note length | 500 | characters | DMO-002 |
| Gig list page size | 25 | gigs per page | DMO-001 |
| Reminder lead time | 24 | hours before the gig | DMO-006 |

## 6. Sensitive data

**Categories touched:** personal

**Why it is needed:** An applicant's contact details are already held by the
business; applications are linked to them so operations know who applied, and
reminders are sent to the channel the applicant chose.

## 7. Assumptions and dependencies

- Applicants already have an account. Registration is out of scope here.
- The gig roster is maintained elsewhere and this change only reads it.
- A channel for sending reminders exists; choosing it belongs to the design.

## Change log

| Version | Ticket | Requirements |
|---|---|---|
| 1.1 | DEMO-142 | DMO-003 withdrawn, DMO-004 changed, DMO-006 added |
| 1.0 | DEMO-101 | DMO-001 to DMO-005 created |
