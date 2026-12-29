---
spec: demo-applications
version: 1.0
status: approved
owner: ba-1
tickets: [DEMO-101]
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
- DMO-001.2 Given a gig has closed, when the applicant opens the list, then that gig is not shown.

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

**Status:** Active

**Acceptance criteria:**

- DMO-003.1 Given an application has been submitted, when operations have not yet acted, then its state is awaiting approval.

### DMO-004 · Daily limit on applications

**Requirement:** The system must stop an applicant applying for more gigs in
one day than the daily limit allows.

**Status:** Active

**Acceptance criteria:**

- DMO-004.1 Given an applicant has applied for two gigs today, when they apply for another, then the application is accepted.
- DMO-004.2 Given an applicant has reached the daily limit, when they apply for another, then it is rejected and they are told the limit is reached.

### DMO-005 · Cancel an application

**Requirement:** The system must let an applicant withdraw an application
before the gig starts.

**Status:** Active

**Acceptance criteria:**

- DMO-005.1 Given an application the applicant made, when they cancel it before the gig starts, then it no longer counts towards the daily limit.
- DMO-005.2 Given the gig has already started, when the applicant tries to cancel, then they are told it is too late.

## 5. Limits and targets

| What | Value | Unit | Requirement |
|---|---|---|---|
| Daily application limit | 3 | applications per day | DMO-004 |
| Cover note length | 500 | characters | DMO-002 |
| Gig list page size | 25 | gigs per page | DMO-001 |

## 6. Sensitive data

**Categories touched:** personal

**Why it is needed:** An applicant's contact details are already held by the
business; applications are linked to them so operations know who applied.

## 7. Assumptions and dependencies

- Applicants already have an account. Registration is out of scope here.
- The gig roster is maintained elsewhere and this change only reads it.

## Change log

| Version | Ticket | Requirements |
|---|---|---|
| 1.0 | DEMO-101 | DMO-001 to DMO-005 created |
