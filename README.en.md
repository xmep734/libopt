# libopt — Library Optimizer

*[Version française](README.md)*

Finds smaller releases for what is already in your Plex library, to save disk
space without losing what matters to you: resolution, audio languages,
subtitles and release groups.

libopt reads your Plex libraries (movies, TV and anime), searches Torznab
indexers for each item, file, season or complete series, and lists the releases
that would save space while still matching your criteria. Results are shown in
a web UI; nothing is downloaded or deleted automatically.

## Features

- **Plex is the source.** Sign in with Plex (plex.tv PIN login), pick a server,
  and choose which libraries to scan. No Radarr or Sonarr needed.
- **Torznab search** by TMDB / TVDB / IMDb ID (plus season for TV), with a
  primary indexer and an ordered list of backup indexers, searched when the
  primary has no valid release, or on demand per item.
- **Profiles** with your criteria, assigned per Plex library:
  - preferred resolutions, in order, and "never lower than the current file"
  - minimum size to search, minimum saving (% and GB), minimum seeders
  - required audio languages, MULTI, VOSTFR
  - wanted subtitles (flagged when the current file lacks them)
  - preferred / banned release groups and keywords
  - season packs and complete series for TV
- **Audio languages** come from Plex's tracks; if there are none, from the
  file name (MULTI, VFF, VOSTFR…); if none, from the profile's
  "assumed language".
- **Results UI**: savings per item, alternatives, links to the releases,
  copy selected links, hide items you have dealt with, re-apply rules after
  changing a profile without searching again.
- Plain Python standard library, no dependencies. Read-only access to your
  media.

## Requirements

- Docker with Docker Compose
- A Plex Media Server
- At least one Torznab indexer (URL and API key)
- Your media folder, readable by the container

## Install

```sh
git clone https://github.com/xmep734/libopt.git
cd libopt
cp .env.example .env
# edit .env: port, user/group, config folder, media folder
docker compose up -d --build
```

Then open `http://<your-server>:34444/`.

### .env settings

| Variable | Meaning |
|---|---|
| `LIBOPT_PORT` | Port of the web UI on the host (default 34444) |
| `LIBOPT_PUID` / `LIBOPT_PGID` | User and group that own the config folder (Unraid: 99 / 100) |
| `LIBOPT_CONFIG` | Host folder for settings and results, mounted as `/config` (default `./config`) |
| `LIBOPT_DATA` | Host folder containing your media (mounted read-only as `/data`) |

## First run

1. **Settings → Plex**: click *Sign in with Plex*, then choose your server
   (or type its URL, e.g. `http://192.168.1.10:32400`).
2. **Settings → Paths → Library path**: the folder, inside the container, that holds
   your media. The default is `/data/media/video` (TRaSH Guides layout).
   libopt finds Plex's file paths under `/data` automatically, so no path
   mapping is needed when your media folder is mounted there.
3. **Settings → V3X**: enter the Torznab URL and API key of your main
   indexer, then *Test*. Under **Backup trackers**, add other indexers if you
   have any (name, URL, API key, delay, and whether
   the indexer supports TVDB ID search).
4. **Profiles**: adjust the default profile or create new ones. Then, in
   **Settings → Plex libraries → profile**, assign a profile to each library
   you want scanned.
5. **Results → Start scan.**

## Notes

- The settings screen calls the primary indexer "V3X", the tracker libopt was
  first written for; any Torznab indexer works.
- Torznab results do not list subtitles, so subtitle requirements are checked
  on your current files only and shown as flags.
- Items that Plex matched without an agent (no ID, no year) are searched by
  name and flagged, since name matches are less reliable.
- Some indexers carry releases with wrong IDs; check a release before you
  replace a file.

## License

MIT — see [LICENSE](LICENSE).
