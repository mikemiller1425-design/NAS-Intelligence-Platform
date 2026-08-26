# NAS Consolidation — engine + console

Consolidates every file from the shares you choose into one destination root, grouped by file format. Duplicates are detected by content hash, the original is placed in its bucket, and the extra copies are archived rather than deleted.

**Nothing here has been run against your NAS.** Everything below runs locally on the Mac mini, under your control.

## The safety model, in one paragraph

Every file is **copied** to its bucket, the destination bytes are **re-read and SHA-256 verified**, and only then is the **source deleted**. A verification failure aborts that one file and leaves its source untouched. Every step is appended to a journal and fsynced, so an interrupted run resumes without redoing or double-deleting work. The destination is never scanned as a source. Symlinks are never followed or moved. Synology and OS system material (`@eaDir`, `#recycle`, `@tmp`, `@sharebin`, `.git`, `.DS_Store`, AppleDouble sidecars) is excluded, never moved and never deleted.

Nothing runs live unless you pass **both** `--execute` and `--i-understand`, or type the confirmation phrase in the console. Every other invocation is a dry run.

## Buckets

| Bucket | Holds |
| --- | --- |
| `ZIP` | zip, 7z, rar, tar, gz, xz, zst, … |
| `MARKDOWN` | md, markdown, mdx, … |
| `CSV` | csv, tsv, tab |
| `JSON` | json, jsonl, ndjson, geojson |
| `PYTHON_SH` | py, sh, bash, ipynb, ps1, … |
| `IMAGES` | jpg, png, heic, gif, tiff, raw/dng, svg, … |
| `VIDEOS` | mp4, mov, mkv, avi, m2ts, braw, … |
| `DOCUMENTS` | pdf, docx, xlsx, pptx, txt, epub, … |
| `AUDIO` | mp3, wav, flac, m4a, aac, opus, … |
| `OTHER_REVIEW` | everything else, subfoldered by extension |
| `_DUPLICATES` | archived extra copies, mirroring their original share path |

## Order of operations

```bash
cd ~/Desktop/Development/nas-foundation/nas-census-tooling/tools/nas-consolidate

# 0. Prove the engine on a synthetic fixture first. Expect SELFTEST = FULL_PASS.
python3 nas_consolidate_selftest.py

# 1. DISCOVER — read-only. Walks and hashes; writes only to --state-dir.
python3 nas_consolidate.py discover \
  --source /Volumes/<SHARE_A> --source /Volumes/<SHARE_B> \
  --dest /Volumes/<DEST_SHARE>/<DEST_ROOT> \
  --state-dir ~/Desktop/Development/nas-foundation/consolidate-state

# 2. PLAN — elects originals, routes duplicates. Pure computation.
python3 nas_consolidate.py plan \
  --dest /Volumes/<DEST_SHARE>/<DEST_ROOT> \
  --state-dir ~/Desktop/Development/nas-foundation/consolidate-state

# 3. DRY RUN — walks the whole plan, changes nothing.
python3 nas_consolidate.py execute \
  --dest /Volumes/<DEST_SHARE>/<DEST_ROOT> \
  --state-dir ~/Desktop/Development/nas-foundation/consolidate-state

# 4. LIVE — copies, verifies, then removes sources.
python3 nas_consolidate.py execute --execute --i-understand \
  --dest /Volumes/<DEST_SHARE>/<DEST_ROOT> \
  --state-dir ~/Desktop/Development/nas-foundation/consolidate-state

# 5. VERIFY — re-hash placed files against the journal.
python3 nas_consolidate.py verify \
  --dest /Volumes/<DEST_SHARE>/<DEST_ROOT> \
  --state-dir ~/Desktop/Development/nas-foundation/consolidate-state
```

`--only BUCKET` restricts any phase to one bucket, repeatable.

## The console

```bash
python3 nas_control_server.py \
  --state-dir ~/Desktop/Development/nas-foundation/consolidate-state \
  --dest /Volumes/<DEST_SHARE>/<DEST_ROOT> \
  --source /Volumes/<SHARE_A> --source /Volumes/<SHARE_B>
```

Open **http://127.0.0.1:8787**. Loopback only — never reachable from the network.

The buttons drive the real engine, not a mock: **DISCOVER**, **PLAN**, **DRY RUN**, **EXECUTE LIVE**, **PAUSE**, **RESUME**, **STOP**, **VERIFY** globally, plus **DRY / RUN / SKIP** per bucket. Live execution opens a confirmation modal that requires typing `MOVE MY FILES`; the server refuses the request without that exact phrase.

Pause and stop are honoured between files — never mid-copy — so the journal is always consistent.

## Before you run it live

1. **Confirm snapshot coverage in DSM.** Copy-verify-delete is careful, but a snapshot is the only true undo.
2. **Create the destination root yourself.** The engine refuses live execution if the destination root does not already exist, so a typo in `--dest` cannot silently conjure a folder tree and move real files into it. On a Synology, a folder at the *NAS root* means a **shared folder**, created in DSM → Control Panel → Shared Folder — not a `mkdir`, which SMB will not permit at the volume root.
3. **Check free space** — the destination needs room for the consolidated corpus. `50_MEDIA` reports ~20 MiB free (OBS-001) and cannot host it.
4. **Do not run as root.** Unprivileged means the OS itself limits the blast radius.
5. **Run DISCOVER across everything first**, read the numbers, then choose your in-scope shares.

## Files

| File | Role |
| --- | --- |
| `nas_consolidate.py` | The engine. Standard library only |
| `nas_control_server.py` | Loopback control server; shells out to the engine |
| `dashboard.html` | The 3D console. Self-contained, no CDN, works offline |
| `nas_consolidate_selftest.py` | 22 assertions over a synthetic fixture |

## What this does not do

It does not classify shares as legacy or active, read file contents, interpret Python or databases, or decide what is worth keeping. It moves bytes by format and records exactly what it did.
