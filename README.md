# Warped Pinball Software Website

This repo powers `software.warpedpinball.com`, the update endpoints that Vector
boards check when they look for new firmware. The site is a set of static JSON
files under `docs/`, generated from the GitHub Releases in
[`warped-pinball/vector`](https://github.com/warped-pinball/vector) and served by
GitHub Pages.

Nothing here is edited by hand. A release becomes visible to boards only after
the generated JSON in this repo is regenerated and merged to `main`.

## Deploying a new Vector version

Quick links, in the order you will need them:

| Step | Link |
| --- | --- |
| Draft the release | [vector → Releases → Draft a new release](https://github.com/warped-pinball/vector/releases/new) |
| Watch the firmware build | [vector → Actions → Build and Deploy](https://github.com/warped-pinball/vector/actions/workflows/build_release.yml) |
| Grab the built assets | [vector → Releases](https://github.com/warped-pinball/vector/releases) |
| Create the branch here | [this repo → Branches](https://github.com/warped-pinball/software.warpedpinball.com/branches) |
| Run the sync | [this repo → Actions → Sync Releases](https://github.com/warped-pinball/software.warpedpinball.com/actions/workflows/sync-releases.yml) |
| Open the PR | [this repo → Pull requests](https://github.com/warped-pinball/software.warpedpinball.com/compare) |
| Confirm it published | [this repo → Deployments](https://github.com/warped-pinball/software.warpedpinball.com/deployments) |

### 1. Cut the release in `vector`

Go to **[github.com/warped-pinball/vector/releases/new](https://github.com/warped-pinball/vector/releases/new)**.
(The long way round: open the [`vector` repo](https://github.com/warped-pinball/vector),
click **Releases** in the right-hand sidebar of the main page, then the green
**Draft a new release** button at the top right.)

On that page:

1. **Create the tag.** Click the **Choose a tag** dropdown at the top left, type
   the new version number, and pick **+ Create new tag: `x.y.z` on publish** from
   the dropdown. Leave the **Target** dropdown next to it set to `main`.

   The tag must match `VectorVersion` in
   [`src/common/SharedState.py`](https://github.com/warped-pinball/vector/blob/main/src/common/SharedState.py)
   exactly. For example, tag `1.12.4` when that file reads
   `VectorVersion = "1.12.4"`.

   This matters because the build workflow reads the version out of
   `SharedState.py`, not out of the tag. On a published release it builds with
   no suffix, so a mismatch ships a release tagged one version whose firmware
   reports another. If the number in `SharedState.py` is not the one you want to
   release, bump it in a normal PR to `main` first, then come back here.

2. **Generate release notes.** Click the **Generate release notes** button at
   the top right of the description box, then edit what it produces to taste.
   These notes get pulled into this site and shown to board owners inside the
   update UI, so write them for owners rather than for developers. Boards show
   only about the first 1,000 characters, so put what matters most first.

3. **Publish as the latest release.** Below the description box, leave
   **Set as the latest release** checked, and leave **Set as a pre-release**
   unchecked. Then click the green **Publish release** button at the bottom.

Publishing kicks off the **Build and Deploy** workflow, which builds each
product, signs the updates, and attaches the `update*.json` assets to the
release. Watch it at
**[vector → Actions → Build and Deploy](https://github.com/warped-pinball/vector/actions/workflows/build_release.yml)**
and wait for a green check before moving on. It will not be instant.

### Checkpoint: available, but not yet published

At this point the release exists and its assets are downloadable, but this site
has not been regenerated. Boards will **not** find the update automatically.

That gap is deliberate. Use it to try the build out first:

1. Open the release on
   **[vector → Releases](https://github.com/warped-pinball/vector/releases)**.
2. Expand the **Assets** section at the bottom of the release entry and download
   the `update*.json` file for your product (see
   [Published endpoints](#published-endpoints) for which file is which).
3. Load that file onto a board through its manual update flow, the same one used
   for dev builds.

If something is wrong, you can fix it before any board in the field sees the
version. Move on once you are happy with the build.

### 2. Create a branch in this repo

Branch off `main`, named exactly after the release tag.

From the command line:

```bash
git fetch origin main
git checkout -b 1.12.4 origin/main
git push -u origin 1.12.4
```

Or in the browser: go to
**[this repo → Branches](https://github.com/warped-pinball/software.warpedpinball.com/branches)**
and click the grey **New branch** button at the top right. Name it after the
release tag and leave the source set to `main`.

### 3. Run the Sync Releases workflow against that branch

Go to
**[Actions → Sync Releases](https://github.com/warped-pinball/software.warpedpinball.com/actions/workflows/sync-releases.yml)**.
(The long way round: the **Actions** tab at the top of this repo, then
**Sync Releases** in the left-hand workflow list.)

A blue banner reading "This workflow has a workflow_dispatch event trigger"
sits above the run list. Click the **Run workflow** dropdown button at its right
end, set **Branch to run the sync on** to your new branch, and click the green
**Run workflow** button in the dropdown.

The workflow runs `scripts/generate.py` against `warped-pinball/vector`, adds the
new releases to everything under `docs/vector/` plus `docs/builds.json`, and commits the result straight to your branch.
Refresh the page to see the run appear, and wait for it to go green.

Leave **Rebuild every release from scratch** unticked for a normal release. See
[Incremental syncs and full rebuilds](#incremental-syncs-and-full-rebuilds) for
when to tick it.

### 4. Open a PR

GitHub usually shows a yellow "your-branch had recent pushes" banner with a
**Compare & pull request** button on the repo's
[main page](https://github.com/warped-pinball/software.warpedpinball.com) and
[Pull requests tab](https://github.com/warped-pinball/software.warpedpinball.com/pulls).
If it is not there, go to
**[New pull request](https://github.com/warped-pinball/software.warpedpinball.com/compare)**
and set **base: `main`** on the left and **compare: your branch** on the right.

The description box is pre-filled from the repo's PR template, which carries a
release checklist. Fill it in, then click **Create pull request**.

### 5. Review the diff, then merge

Open the **Files changed** tab of the PR and check that the generated JSON is
what you expect:

- `docs/vector/<product>/latest.json` names the new version for every product
  the release covers.
- `docs/vector/<product>/prod.json` gained the new entry, and not `beta.json` or
  `dev.json`, which would mean the version string picked up a suffix.
- The release notes rendered into the `notes` field read the way you intended.
- Each new entry carries a `sha256` and a `signature`, copied from the end of
  its update file. A production entry whose `signature` is `NOT_ENCRYPTED` was
  built unsigned, and boards will refuse it.
- Nothing unrelated changed. A normal sync only adds releases, so anything else
  in the diff means someone ran a full rebuild.

Once the checks at the bottom of the **Conversation** tab are green and the diff
looks right, click **Merge pull request**, then **Confirm merge**.

### 6. Wait for Pages to publish

Merging to `main` triggers the GitHub Pages build. Watch it at
**[this repo → Deployments](https://github.com/warped-pinball/software.warpedpinball.com/deployments)**
(also linked as **Deployments** in the right-hand sidebar of the repo's main
page). Give it a few moments, then confirm the new version is live:

- In a browser: <https://software.warpedpinball.com/vector/sys11/latest.json>
- Or from a terminal:

  ```bash
  curl https://software.warpedpinball.com/vector/sys11/latest.json
  ```

Boards will pick it up on their next update check.

## How releases are classified

`scripts/generate.py` sorts every release asset into one of three buckets based
on the version string, and boards only auto-update to production builds:

| Version string ends in | Bucket | Published to |
| --- | --- | --- |
| `-dev<N>` | dev | `dev.json` |
| `-beta<N>` or `-beta-<N>` | beta | `beta.json` |
| anything else | production | `prod.json`, and `latest.json` |

The suffixes come from the `vector` build workflow: pull requests build `-dev<PR>`,
pushes to `main` build `-beta<run>`, and a published release builds with no suffix
at all. So a clean tag is what makes a release production.

## Published endpoints

There are six products. Each has its own release asset in `vector` and its own
directory of JSON on this site:

| Product | Release asset in `vector` | Endpoint directory |
| --- | --- | --- |
| System 11 | `update.json` | `/vector/sys11/` |
| WPC | `update_wpc.json` | `/vector/wpc/` |
| EM | `update_em.json` | `/vector/em/` |
| Data East | `update_data_east.json` | `/vector/data_east/` |
| Whitestar | `update_whitestar.json` | `/vector/whitestar/` |
| Classics | `update_classic.json` | `/vector/classic/` |

Each product directory publishes these five files:

```
https://software.warpedpinball.com/vector/<product>/latest.json   most recent production release
https://software.warpedpinball.com/vector/<product>/prod.json     all production releases
https://software.warpedpinball.com/vector/<product>/beta.json     all beta releases
https://software.warpedpinball.com/vector/<product>/dev.json      all dev releases
https://software.warpedpinball.com/vector/<product>/all.json      everything, combined
```

Newer releases also carry the same update in a smaller compressed format,
`update.bin` (update file format 2). Each of the five files has a twin for it,
named with `-v2`: `latest-v2.json`, `prod-v2.json`, `beta-v2.json`,
`dev-v2.json` and `all-v2.json`. A twin has the same shape as its original,
lists only the releases that have a `.bin`, and its `url`, `sha256` and
`signature` name the `.bin`. `latest-v2.json` is always there: when the latest
release has no `.bin` it is the same as `latest.json`, because the boards that
read it install either file. The original files are unchanged, so a board
reads one file or the other and never both.

The `notes` of an entry are the release notes as HTML, without the
`## Versions` section of the GitHub release. The versions are already the
entry's `version` (what that board type reports) and `tag` (the release).
The `latest` files are what a board loads into memory, so their notes are cut to
about 1,000 characters plus a link to the full ones (`BOARD_NOTES_LIMIT` in
`scripts/generate.py`). Long notes can leave a System 11 board without the
memory to check for updates.

The page at <https://software.warpedpinball.com> is `docs/index.html`, a single
file with no dependencies that reads these same files. It lists releases with
the beta builds that led up to each one, and its JSON view shows any of the
files above. Dev builds are published in `dev.json` and `all.json` but are not
listed on the page.

One site-wide file sits alongside them:

```
https://software.warpedpinball.com/builds.json  every update file, with its sha256 and signature
```

The latest production update file for each product is also copied onto this
site, and `latest.json` points its `url` at that copy:

```
http://software.warpedpinball.com/vector/<product>/updates/<tag>/update.json
```

That URL is plain HTTP on purpose, and "Enforce HTTPS" must stay off in the
repository's Pages settings. A Pico W does not have the memory for a TLS
handshake once Vector is running, so it cannot download the file from GitHub.
The board checks the file's sha256 and signature before applying it, so the
transport does not need to be trusted. Only the latest release's file is kept,
along with `update.bin` for the five newest beta builds of each product
(`MIRRORED_BETAS` in `scripts/generate.py`).
If the copy cannot be made, `latest.json` keeps the GitHub URL.

`vector/<product>/mirrored.json` maps the GitHub URL of each of those files to
its HTTP copy. The page uses it so that every link it copies is the HTTP one
where there is one; a build that is only on GitHub is marked `https`. The
release lists keep the GitHub URLs.

Every release entry, `latest.json` and `builds.json` carry `sha256` and
`signature`, copied from the last line of the update file itself
(`{"sha256": ..., "signature": ...}`). That signature is vector's release key
signing the sha256. The sha256 is not the digest GitHub shows for the release
asset.

`latest.json` is also signed as a whole, with the same Warped Pinball key. Its
`signed.payload` is the release record (every field above plus `product`) as a
JSON string, and `signed.signature` is the RSA (PKCS#1 v1.5, SHA-256)
signature of that string. A current board verifies `signed` with the public key
built into vector, the same one it checks update files with, and reads
everything from the payload. It then checks the file
it downloads hashes to the payload's sha256 and carries vector's signature, and
refuses the update if any check fails. The plain fields are kept for boards from
before signed releases.

The key is the `WARPED_PINBALL_PRIVATE_KEY` organization secret, which this
repository needs access to. Without it the sync still runs but writes no
`signed` block, and current boards will refuse to update.
`builds.json` also has `metadata_sha256`, a hash of only the file's first line,
which the generator uses to spot a production build identical to the previous
one.

## Incremental syncs and full rebuilds

Getting each checksum means downloading every update file, so a sync does not
redo releases it already has. It walks `vector`'s releases from newest to oldest
and stops at the first one already in `builds.json`, so it only downloads what
is new since the last sync.

The flip side is that a normal sync never looks at older releases again. Run a
full rebuild (tick **Rebuild every release from scratch** on the workflow, or
pass `--full` locally) when:

- the generator gained a new field and older entries need it too;
- the notes of an already published release were edited;
- a release was deleted or unpublished in `vector` and should disappear here.

A full rebuild wipes `docs/vector/` and `builds.json` and
regenerates them from every release, which takes a while. If the existing
`builds.json` is missing a field the generator now writes, a normal sync does a
full rebuild by itself.

## Troubleshooting

**The new version landed in `beta.json` instead of `prod.json`.**
The version string carried a `-beta<N>` suffix, which means the assets were built
by a push to `main` rather than by the published release. Check the
[Build and Deploy runs](https://github.com/warped-pinball/vector/actions/workflows/build_release.yml)
to confirm a run was triggered by the release itself and attached fresh assets,
then re-run the sync.

**A release is missing even though the sync ran.**
A normal sync stops at the newest release it already has, so an older release
that failed to download, or was published after a newer one, is never retried.
Run a full rebuild.

**`latest.json` did not change.**
The generator skips a production build whose update file is byte-identical to the
previous production build for that product. If a product genuinely did not change,
this is expected.

**A product is missing from the release entirely.**
`scripts/generate.py` only picks up the five asset names in the table above. If
one is absent from the release's **Assets** list, the `vector` build did not
produce it. Check the run log under
[Build and Deploy](https://github.com/warped-pinball/vector/actions/workflows/build_release.yml).

**The sync workflow committed nothing.**
That means the regenerated JSON matched what was already on the branch. Check
that you pointed the workflow at the right branch, and that the `vector` release
is actually published rather than still a draft. Drafts do not appear on
[the releases page](https://github.com/warped-pinball/vector/releases) to the
generator.

**The site still serves the old version after merging.**
Check the Pages build under
[Deployments](https://github.com/warped-pinball/software.warpedpinball.com/deployments).
If it is green, you may be seeing a cached response; retry with a cache-busting
query string, for example
`https://software.warpedpinball.com/vector/sys11/latest.json?t=1`.

## Running the generator locally

You should not normally need this, but it is useful for debugging a bad sync:

```bash
python3 -m pip install -r requirements.txt
GITHUB_TOKEN=<token> python3 scripts/generate.py \
  --owner warped-pinball --repo vector --out-dir docs
```

The script updates `docs/` in place, so run it on a scratch branch. Add `--full`
to rebuild every release from scratch.

## Tests

```bash
python3 -m pip install -r requirements.txt pytest
pytest -v
```
