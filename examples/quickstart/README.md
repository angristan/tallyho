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

Use [Blood 0.0.30](../../docs/compatibility.md#build-targets) and Git.
Run these commands in the directory containing your app’s `package.blood`.
To try the example, copy the [app directory](app/) outside this repository
and run them there.

```sh
rev=c37412448eb77f560b69fa47fcd801a088f7ef3b
blood pkg add "github:angristan/tallyho@$rev" --path tallyho --caps Fs,Scheduler
blood --frozen check
```

`--path` selects the library. `--caps` grants it filesystem and scheduler
access. If your app restricts `caps`, include both. Blood fetches `regex`
from the matching compiler release. The example is ready to run with
`blood run`.

Commit your app’s `package.blood` and the generated `package.lock`.
In a workspace, the lock file lives at its root. On a fresh checkout,
run `blood pkg fetch` to populate the cache. To upgrade, repeat
`blood pkg add` with the full commit ID you’ve chosen, review the lock
file and test your app.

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
