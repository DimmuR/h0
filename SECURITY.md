# Security

h0 runs Claude Code sessions on your machine, in your projects, with access to git and (when you
set it up) GitHub. A security problem in h0 can reach your code, your accounts or other people's
repositories, so please report one privately.

## Reporting a problem

Use GitHub's private reporting: the **Security** tab of this repository, then **Report a
vulnerability**. Please don't open a public issue or pull request for it.

Say what you ran (h0 version or commit, platform, the skill or script), what happened, and what
you expected. A minimal way to reproduce it helps most.

h0 is maintained by one person in their own time. You'll get an answer as soon as possible,
usually within a week. A fix goes into `main` first and is named in the next release notes, with
credit if you want it.

## What counts

Anything that breaks one of h0's promises, for example:

- something reaches GitHub or another outside service without your go: a push, a PR, an issue,
  a comment or a review, while sending is off for the project, or a queue run doing it itself;
- a way around the guards that keep queue agents off GitHub, out of your main checkout, or away
  from databases the profile marks as never to touch;
- text from a PR, an issue, a review comment or a file that makes h0 run commands, change its
  rules or send something (prompt injection with a real effect);
- secrets ending up where they shouldn't: in `_h0_context`, in a report or page, in an export
  zip, in a prompt or a posted comment;
- importing an export zip writing outside the target folder, or cleanup deleting something no
  h0 manifest lists;
- a dependency or script h0 ships that does any of the above.

Not in scope: problems in Claude Code itself, GitHub, or your project's own code (report those to
their owners), and what you run yourself with h0's guards turned off.

## Versions

Only the latest release and `main` get fixes.
