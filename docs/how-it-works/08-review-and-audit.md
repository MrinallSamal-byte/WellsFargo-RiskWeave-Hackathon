# 8. Review and audit

[Index](README.md) · [Next: screens](09-screens.md)

Code: `code/src/riskweave/review/`, `audit/`.

## Who may do what

| Action | Analyst | Reviewer or admin | Needs a reason |
|---|:---:|:---:|:---:|
| Acknowledge, start investigation | Yes | Yes | No |
| Request information, add note | Yes | Yes | Yes |
| Challenge a record | Yes | Yes | Yes |
| Escalate | Yes | Yes | Yes |
| Dismiss (also needs a reason code) | Yes | Yes | Yes |
| Approve an escalation (not your own) | No | Yes | No |
| Confirm, reopen | No | Yes | Yes |
| Propose a pattern for the risk list (only records the request) | No | Yes | Yes |

A viewer can read everything and change nothing.

## What a decision does

| Action | Effect |
|---|---|
| Challenge a record | Its weight is halved and the risk is re-scored at once |
| Dismiss | The risk is muted until its score rises 0.15 and 2 new records arrive |
| Confirm, dismiss | The risk is closed to further decisions until a reviewer **reopens** it |
| Escalate | It cannot be moved back to acknowledged or under investigation |

A decision on an outdated version is refused (version lock), as is a step the status no longer allows. Both return
"conflict".

## Identity

The role comes from request headers chosen in the screen's "Acting as" list. **This is not authentication**: anyone who
can reach the server can claim any role. Setting `API_KEYS` requires a key for calls that change things.

## The audit log

Every change is appended to a chain in which each entry carries a SHA-256 hash of the one before. Database triggers
block updates and deletes. `GET /api/audit/verify` recomputes the chain and `GET /api/audit/export` downloads it.

Recorded events include start-up and reset; each day's start and end; records accepted, re-versioned, repeated, set
aside or masked; episodes opened and closed; graph changes; hypotheses created, scores computed and state changes;
insight versions; reviewer actions; rejected model output; and evaluation runs.

## What survives a restart

The audit log is kept. Everything else is rebuilt by replaying from the first day, so **review decisions, dismissals and
records added by hand are lost**.
