# Roadmap and feature status

Part of `h0-hub/SKILL.md` (§6). `$Q`, `$CTX` mean what the skill says.

"Roadmap", "what's the status of <a feature> / of <a project>", "what's left in
<feature>":

1. `$Q roadmap` (every feature, plus a count of single tickets; `--all` lists them) or
   `$Q roadmap <work>`: a work id or a unique part of its id or title. The user's name for a
   feature may be neither ("the price alerts" is `ticker-alerts`): pick it
   from the titles `$Q roadmap` prints; unsure, ask.
2. Tell it consequence first: the feature's count line, then what waits on the user
   (blocked, "your turn", in review), what can start next, what waits for what. States come
   from the tasks; an entry with no task shows the roadmap's own status. "built before X
   merged": its code assumes something not merged yet; say what that risks (rework once X
   lands) and offer to restack it when X merges.
3. The feature's queued work: `$Q status --work <work>` (or `list --work`), told as §3.
4. "roadmap.md differs from the tasks": `$Q roadmap --fix` shows the change; with the
   user's OK, `--fix --apply` writes it. "left done although task X is PR #N in review":
   ask whether it merged; yes → §7. Task changes keep `status:` in step;
   never edit it by hand.
5. "Publish the roadmap": publish `<CTX>/work/<work>/roadmap.html` (`$Q roadmap <work> --map`; task
   changes keep it current) as a private claude.ai page with the Artifact tool, URL saved in
   `<CTX>/work/<work>/roadmap.url`. Only on the user's ask, never from a run or stage: when they say
   "publish the roadmap" again, republish to that URL (same link). The script never publishes.
