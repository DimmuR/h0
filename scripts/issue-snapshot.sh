#!/usr/bin/env bash
# Snapshot GitHub issues and pull requests into a folder, so h0 reads tickets from
# _h0_context instead of the tracker. Needs a working `gh`.
#
#   issue-snapshot.sh <owner/repo> <number>... [--out <dir>]
#
# Each number (issue or PR, detected) becomes <dir>/issue-<n>.md or <dir>/pr-<n>.md:
# title, body, comments; for a PR also its reviews and inline review threads (path, line).
# Each file ends with a "Linked" list (parent, sub-issues, #refs, cross-references, closing
# PRs) so the caller can choose what else to snapshot; nothing is followed automatically.
# Prints the files written. Exit 2 on bad arguments, 1 when an item can't be read.
set -euo pipefail
case "${1:-}" in -h|--help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"; exit 0 ;; esac
die() { echo "$1" >&2; exit 2; }
[ $# -ge 2 ] || die "usage: issue-snapshot.sh <owner/repo> <number>... [--out <dir>]"
REPO=$1; shift
NUMS=() OUT=.
while [ $# -gt 0 ]; do
  case "$1" in
    --out) OUT=${2:?}; shift 2 ;;
    [0-9]*) [[ $1 =~ ^[0-9]+$ ]] || die "not a number: $1"; NUMS+=("$1"); shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ $REPO == */* ]] || die "repo must be owner/repo: $REPO"
[ ${#NUMS[@]} -gt 0 ] || die "give at least one issue or PR number"
command -v gh >/dev/null || die "gh not installed"
mkdir -p "$OUT"
python3 -I - "$REPO" "$OUT" "${NUMS[@]}" <<'PY'
import datetime, json, re, subprocess, sys

repo, out = sys.argv[1], sys.argv[2].rstrip("/")
nums = [int(n) for n in sys.argv[3:]]
owner, name = repo.split("/", 1)

def gql(query, **vars):
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for k, v in vars.items():
        args += ["-F" if isinstance(v, int) else "-f", f"{k}={v}"]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"gh api graphql failed: {r.stderr.strip()}")
    d = json.loads(r.stdout)
    if d.get("errors"):
        sys.exit(f"graphql error: {d['errors']}")
    return d["data"]

def login(n):
    return ((n or {}).get("author") or {}).get("login")

COMMENT = "id createdAt body url author{login}"
REPO_ITEM = "__typename ... on Issue{number repository{nameWithOwner}} ... on PullRequest{number repository{nameWithOwner}}"
Q = f"""query($o:String!,$r:String!,$n:Int!){{repository(owner:$o,name:$r){{
  issueOrPullRequest(number:$n){{
    __typename
    ... on Issue{{ {COMMENT} number title state labels(first:50){{nodes{{name}}}}
      parent{{number}} subIssues(first:50){{nodes{{number}}}}
      comments(first:100){{nodes{{ {COMMENT} }} pageInfo{{hasNextPage}}}}
      timelineItems(first:100,itemTypes:[CROSS_REFERENCED_EVENT,CONNECTED_EVENT]){{nodes{{
        __typename
        ... on CrossReferencedEvent{{createdAt source{{ {REPO_ITEM} }}}}
        ... on ConnectedEvent{{createdAt subject{{ {REPO_ITEM} }}}}}}}}}}
    ... on PullRequest{{ {COMMENT} number title state baseRefName headRefName
      labels(first:50){{nodes{{name}}}}
      closingIssuesReferences(first:20){{nodes{{number}}}}
      comments(first:100){{nodes{{ {COMMENT} }} pageInfo{{hasNextPage}}}}
      reviews(first:100){{nodes{{ {COMMENT} state submittedAt}} pageInfo{{hasNextPage}}}}
      reviewThreads(first:100){{pageInfo{{hasNextPage}} nodes{{path line originalLine isResolved
        comments(first:100){{nodes{{ {COMMENT} }}}}}}}}}}}}}}}}"""

def fetch(n):
    item = gql(Q, o=owner, r=name, n=n)["repository"]["issueOrPullRequest"]
    if item is None:
        sys.exit(f"{repo}#{n} not found")
    return item

def refs_in(text):
    return {int(m) for m in re.findall(r"(?<![\w/])#(\d+)\b", text or "")}

def write(item):
    """Write one item's file; return (path, {number: how linked})."""
    n, kind = item["number"], ("pr" if item["__typename"] == "PullRequest" else "issue")
    links, texts = {}, []
    body = item.get("body") or ""
    texts.append(body)
    taken = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    head = ["---", f"repo: {repo}", f"{kind}: {n}", f"url: {item['url']}",
            f"title: {json.dumps(item['title'], ensure_ascii=False)}", f"author: {login(item)}",
            f"created: {item['createdAt']}", f"snapshot_taken: {taken}",
            f"state: {item['state']}",
            f"labels: {json.dumps([l['name'] for l in item['labels']['nodes']], ensure_ascii=False)}"]
    if kind == "pr":
        head += [f"base: {item['baseRefName']}", f"head: {item['headRefName']}"]
    lines = head + ["---", "", f"# {'PR' if kind == 'pr' else 'Issue'} #{n} {item['title']}", "",
                    "## Body", "", body.strip() or "(empty)", ""]

    def section(title, nodes, when="createdAt", extra=lambda c: ""):
        kept = [c for c in nodes if c.get(when)]
        res = [f"## {title} ({len(kept)})", ""]
        for c in kept:
            text = c.get("body") or ""
            texts.append(text)
            res += [f"### {login(c)} · {c[when]}{extra(c)}", "", text.strip() or "(empty)", ""]
        return res

    lines += section("Comments", item["comments"]["nodes"])
    if kind == "pr":
        lines += section("Reviews", item["reviews"]["nodes"], "submittedAt",
                         lambda c: f" · {c['state']}")
        threads = item["reviewThreads"]["nodes"]
        lines += [f"## Review threads ({len(threads)})", ""]
        for t in threads:
            where = f"{t['path']}:{t['line'] or t['originalLine']}"
            lines += [f"### {where} · {'resolved' if t['isResolved'] else 'open'}", ""]
            for c in t["comments"]["nodes"]:
                text = c.get("body") or ""
                texts.append(text)
                lines += [f"- **{login(c)}** · {c['createdAt']}:", "",
                          "  " + text.strip().replace("\n", "\n  "), ""]
        for c in item["closingIssuesReferences"]["nodes"]:
            links[c["number"]] = "closed by this PR"
    else:
        if item.get("parent"):
            links[item["parent"]["number"]] = "parent"
        for s in item["subIssues"]["nodes"]:
            links[s["number"]] = "sub-issue"
        for ev in item["timelineItems"]["nodes"]:
            src = ev.get("source") or ev.get("subject") or {}
            if (src.get("repository") or {}).get("nameWithOwner") == repo:
                links.setdefault(src["number"], "cross-referenced" if ev["__typename"] ==
                                 "CrossReferencedEvent" else "connected")
    for r in sorted(refs_in("\n".join(texts)) - {n}):
        links.setdefault(r, "mentioned")
    trunc = [k for k in ("comments", "reviews", "reviewThreads")
             if (item.get(k) or {}).get("pageInfo", {}).get("hasNextPage")]
    lines += ["## Linked", ""]
    lines += [f"- #{k}: {v}" for k, v in sorted(links.items())] or ["none"]
    if trunc:
        lines += ["", f"Truncated: more than 100 {', '.join(trunc)}; only the first 100 are here."]
    path = f"{out}/{kind}-{n}.md"
    open(path, "w").write("\n".join(lines) + "\n")
    return path, links

for n in nums:
    path, _ = write(fetch(n))
    print(path)
PY
