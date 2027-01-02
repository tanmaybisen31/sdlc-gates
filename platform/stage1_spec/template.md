---
spec: <feature-name>
version: 0.1
status: draft
owner: <BA name or handle>
tickets: [<TICKET-ID>]
---

# <Feature name>

<!--
  HOW TO USE THIS TEMPLATE

  You do not fill this in by hand. Run /draft-spec and work through it with
  Claude, which drafts from the files you put in the ticket folder.

  Nine checks read this file. They answer one question: is this spec complete
  and testable enough to design from? Whether a requirement is RIGHT is your
  judgement, not theirs.

  Two rules the checks enforce that are easy to miss:
    - Every section must have content. Where nothing applies, write "None"
      rather than leaving it blank. A script cannot tell empty from forgotten.
    - Never paste real customer data: no names, phone numbers, email addresses,
      policy or claim numbers, national IDs or card numbers. The gate scans for
      them and will refuse the file.

  Delete the EXAMPLE block in section 4 before you submit. The gate refuses a
  spec that still contains it.

  This spec stays in business language. It never names an endpoint, a table or
  a field — those belong to the design record in stage 2.
-->

## 1. Purpose

<!-- Two or three sentences. What is wrong today, and for whom. No solution. -->

## 2. Scope

**In scope**

-

**Out of scope**

-

<!--
  Out of scope is not optional and cannot be "None" in practice — it is what
  stops scope growing quietly between this stage and design. If you truly
  cannot name anything, say why.
-->

## 3. Users

<!-- Who uses this, and what each of them is trying to do. One line each. -->

-

## 4. Requirements

<!--
  One block per requirement. Keep the field names exactly: the gate reads them.

  ID        <PREFIX>-NNN, assigned by the platform script. You never type one.
  Status    Active | Added in vX.Y | Changed in vX.Y | Withdrawn in vX.Y
            A withdrawn requirement stays in the file. Its ID is never reused.
  Criteria  <PREFIX>-NNN.M, at least one, written Given / When / Then.
            Each must be something a tester can mark true or false.
-->

### DMO-001 · <short requirement title>

**Requirement:** The system must <one sentence, in plain business language>.

**Status:** Active

**Acceptance criteria:**

- DMO-001.1 Given <starting situation>, when <the user does something>, then <the observable outcome>.

---

<!-- ============ EXAMPLE — DELETE THIS WHOLE BLOCK ============

### DMO-004 · Daily limit on applications

**Requirement:** The system must stop a user applying for more than five gigs
in one day.

**Status:** Changed in v1.1

**Acceptance criteria:**

- DMO-004.1 Given a user has applied for 4 gigs today, when they apply for
  another, then the application is accepted.
- DMO-004.2 Given a user has applied for 5 gigs today, when they apply for
  another, then it is rejected and they are told the daily limit is reached.
- DMO-004.3 Given a user reached the limit yesterday, when the day rolls over,
  then they can apply again.

============ END EXAMPLE ============ -->

## 5. Limits and targets

<!--
  Every limit and target is a number with a unit. "Fast", "soon" and "a few"
  are not values. If a limit belongs to one requirement, cite its ID.

  A limit on a single field (a maximum length) is enforced on the field in
  stage 2. A limit across requests (five per day) cannot be — it must become a
  named error the design can define.
-->

| What | Value | Unit | Requirement |
|---|---|---|---|
|  |  |  |  |

## 6. Sensitive data

**Categories touched:** <personal | financial | health | credentials | none>

**Why it is needed:** <one line per category, or "None">

<!--
  An explicit answer is required even when there is none, because a script
  cannot tell an empty section from a forgotten one. Write "none" and move on.

  Name the KIND of data, never an actual value.
-->

## 7. Assumptions and dependencies

<!--
  Anything taken as true but not verified, and anything outside this change
  that it relies on. Each one is a risk the architect inherits. "None" is a
  valid answer.
-->

-

## Change log

<!--
  One row per approved version, newest first. The row must list exactly the
  requirement IDs that changed, which the gate compares against the last
  approved version of this file.

  Version: 1.0 at first approval, then +0.1 per approved change. A major
  version is only for a redesign, and the BA marks it as one deliberately.
-->

| Version | Ticket | Requirements |
|---|---|---|
| 0.1 | <TICKET-ID> | Initial draft |
