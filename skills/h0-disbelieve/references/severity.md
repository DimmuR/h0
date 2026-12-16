# Severity

Three levels, the same in every h0 review and the one scale every h0 file cites:
**critical**, **major**, **minor**. Not a feeling. Critical: a false premise; wrong
data persisted where
the old code raised; another tenant's data reachable; a fix at the wrong layer with no test
for the residual; a request whose work, at the profile's prod size, exceeds its request
timeout; a limit or cap that silently leaves part of the work undone.
Major: silent degradation, an untested behaviour change, a compatibility gap, a query count
that grows with N, a bug fix whose test already passes before the fix (the fix is unproven). A reachable guard no test sees is major when its trigger is on a risk
path (access, data loss, a limit, concurrency), else minor; the code is right today, so it
is never critical. A behaviour a user can hit today that differs from what the change, its
ACs or its own docs promise is at least major, whatever the path.
Minor: an untested guard; a break of a project rule or lesson with no wrong output today; a
**second owner** (a rule decided in a second place) that agrees with the first today (major
when it guards permissions or data; two places that give different answers to a named input
are a behaviour bug, at least major).
Unreachable survivors have no severity. Anything smaller than minor (style, wording, taste,
a nicer shape for code that works) is not a finding: nobody fixes it, so drop it. It is a
minor only when you can name what it improves for a reader or a user (a name or comment that
says the opposite of what the code does, a rule broken); it is more when you can construct
an input that behaves wrongly today.
A finding the base has too is listed as pre-existing, with whether it breaks what the
change is for (the linked issue, else the PR title): such a row is still this change's to fix.
