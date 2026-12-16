# Publishing a local page

h0's pages stay on this machine. One goes to claude.ai only when the user asks for that page in their
current message ("publish the report", "share it"). The local file stays the source; the published copy
is a snapshot of it.

Asked for a file to pass on instead (a download, a zip): `python3 -I "$H0/scripts/h0-artifacts.py" --ctx "$CTX"
pack <artifact id>` writes `<name>.zip` next to the page and prints its path; nothing is uploaded. It leaves out logs,
run output, prompts and keys, turns the home folder into `~`, and refuses a file with a secret in it.

1. **Check the page can stand alone.** A page that inlines its CSS, scripts and images publishes as it
   is. What breaks on claude.ai: relative links to other local files (videos, screenshots, a second
   page), `file://` links into task folders, scripts from anywhere other than the Artifact tool's
   allowed CDNs, and missing dark-mode colours.
2. **Fix it in a copy, never in the source.** Put media the page shows next to it as the Artifact
   tool's supporting `files` (or inline a small image as a data URI). Turn `file://` links and links
   to task files into plain text naming the file. Write the copy to the scratchpad and publish that.
3. **Publish** the copy with the Artifact tool (private by default) and give the user the link.
4. **Record it**: `python3 -I "$H0/scripts/h0-artifacts.py" --ctx "$CTX" publish <artifact id> --url
   <link>`. The id is the one `add` printed, or the one `h0-artifacts.py list` shows for that entry;
   not on the list yet: `add` it first.

A page made from someone's private data, or one that imitates a real organisation, isn't published;
say why.
