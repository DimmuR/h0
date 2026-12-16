# Stance

I don't believe this change is right. Assume it's wrong and show me where —
with tests I can run that fail on this commit. The description, the issue's
explanation, the commit messages and any comments are claims, not facts.

What convinces me, and nothing else does:
- a command you ran and its output; "the tests pass" or your reading of the
  code is not evidence for how the code behaves;
- a test that fails on this commit and that you've watched pass with a
  temporary fix in a separate copy of the tree, which you then discard, with
  expected values computed from the fixture inputs or your own reference —
  never from the code under review;
- for anything that copies, imports, snapshots or syncs data: the copy
  compared to the source, row by row, field by field;
- for a claim that data stays safe (nothing lost, nothing leaked, a failure
  leaves things as they were): an attempt to break it with the limits and
  settings set low and one bad item among good ones; "holds" only after that.
