# Search and update a document with Tallyho

The [Blood app](app/main.blood) indexes two notes and searches for
`title:migartion~`. It finds **Database migration** because `~` allows
one edit, including swapping the `r` and `a`. The app then renames the
note to **Database cutover** before opening the search result.

Run it with [Nix](https://nixos.org/download/) on
[Linux x86-64-v3 or ARM64](../../docs/compatibility.md#build-targets):

```sh
git clone --depth 1 https://github.com/angristan/tallyho.git
cd tallyho
out=$(nix-build examples/quickstart --no-out-link) && "$out/bin/quickstart"
```

```text
Matches: 1 (first ID: plan)
Before reload: Database migration
After reload: Database cutover
Matches after reload: 0
```

The reader keeps the version that matched. After a reload, the same ID
returns the new title and the old query has no matches. The app removes
its temporary index on exit.

## Embed the library

Copy [`tallyho/`](../../tallyho/) into your [workspace](workspace.blood).
The [example build](default.nix) also copies `pkg/regex`
and its test dependency `pkg/verify` from the Blood release that matches
the compiler. In your app’s [package manifest](app/package.blood),
add this to `deps`:

```blood
Dep { name: "tallyho", caps: [.Fs, .Scheduler] }
```

For a small collection, build the index in memory:

```blood
priv fn search_notes() -> tallyho.Page fails { tallyho.Error } {
    let index = tallyho.in_memory(tallyho.Batch { documents: [
        tallyho.Document { id: "plan", text: [
            tallyho.Field { name: "title", value: "Database migration" }
        ] }
    ] })?
    defer tallyho.close(move index)
    tallyho.search(index, tallyho.parse("title:migartion~")?)?
}
```

On disk, `commit(root, batch)?` publishes the whole batch atomically.
Reusing an ID replaces the entire document. After opening a reader with
`let reader = tallyho.open_index(root)?`, immediately arrange cleanup with
`defer tallyho.close(move reader)`. Reuse it for search, highlights and retrieval.
Call `reload_if_changed(root, mut reader)?` between requests to pick up edits.
See the [API guide](../../docs/contracts.md) for writes, snapshots and errors.

## Use the CLI

From the repository root, build `th` and run the same search:

```sh
(
  set -eu
  th="$(nix-build --no-out-link)/bin/th"
  tmp=$(mktemp -d)
  trap 'rm -rf -- "$tmp"' EXIT

  "$th" commit "$tmp/notes" <<'JSON'
{"documents":[
  {"id":"plan","text":[{"name":"title","value":"Database migration"}]},
  {"id":"backup","text":[{"name":"title","value":"Database backups"}]}
]}
JSON
  "$th" query "$tmp/notes" 'title:migartion~'
)
```

The first line confirms the commit. The second gives the snapshot
generation, exact match count and ranked hits:

```jsonl
{"generation":1}
{"generation":1,"total":1,"hits":[{"id":"plan","score":1.0}]}
```

Change the query to `'+title:database -backups'` to require `database` in
the title and exclude `backups`. For JSON queries, use `th search` with
a request on stdin.

Each CLI read opens a fresh snapshot. A commit between `th query` and
`th get` can change the document you retrieve. Use
[`th search-highlighted`](../../docs/cli.md#highlight-matches) to get excerpts and
hits from one snapshot. See the [CLI guide](../../docs/cli.md) for more examples.
