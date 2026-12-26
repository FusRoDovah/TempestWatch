# TempestTrack

Known as TempestWatch until version 1.8.

Windows and Android app to track anime, manga, TV shows and movies. Your library is a file on your own computer or phone
and also works without internet. Both can be [kept the same](#phone-and-computer).

## Start

Download the ZIP file of the [latest release](https://github.com/FusRoDovah/TempestTrack/releases/latest), unpack it and start
`TempestTrack.exe`. Windows may warn about an unknown publisher, because the program is not signed: “More info”, then “Run anyway”.

On Android: see [Phone and computer](#phone-and-computer).

From source, with Python 3.13 or newer: start `TempestTrack.bat`.

## What works

- Separate libraries for anime, manga, shows and movies, as a grid or a list, with filters, sorting and search
- Status, progress, rating, dates, notes, favorites, and rewatching with its own progress
- Characters and voice actors, the cast, and the people who made each title
- Episode checklists by season, chapter and volume counters, and a list of viewings for movies
- Add titles from a service or by hand, correct any detail, and use your own covers
- Your own collections across all categories, next to the watchlist, reading list and favorites
- Discover: what is popular, new and coming up. Recommendations from your own genres and ratings
- A dashboard with sections that you switch on, off and arrange
- Statistics. Counted numbers and estimates are marked as such
- [Play your own video files](#video-files), for example with TempestPlayer
- [Sync with TempestPlayer](#tempestplayer): what you watch there is counted here
- Manga, manhwa, manhua, webtoons and light novels, each with its own page, and [TempestRead](#tempestread): titles you
  follow online there that AniList does not know are added here
- [Notifications](#notifications) when a new episode or chapter is out
- [An Android app](#phone-and-computer), and a direct sync between it and the computer
- [Sync with AniList](#anilist), and [import and export](#import-and-export)

## Where the data comes from

| Category | Service | What you need |
|---|---|---|
| Anime, manga | [Kitsu](https://kitsu.app) | Nothing |
| Anime, manga | [AniList](https://anilist.co) | A connected account |
| TV shows | [TVmaze](https://www.tvmaze.com) | Nothing |
| Movies | [TMDB](https://www.themoviedb.org) | A free key of your own, entered on the page “Providers” |

TV data from TVmaze is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
This product uses the TMDB API but is not endorsed or certified by TMDB.

Without a TMDB key you can still add movies by hand.

## AniList

TempestTrack keeps status, progress, volumes, ratings, repeats and dates of your anime and manga the same on both sides.

1. Open “Providers”, choose “Connect AniList”, then “Open AniList”.
2. Log in at AniList in your browser and allow the access.
3. Back in TempestTrack, choose “Sync now”. You see every change before anything happens.

After the first sync you can switch on automatic syncing.

- Nothing is ever deleted, neither here nor on AniList. A title that you remove on one side stays on the other.
- If both sides changed, the newest change wins. You can choose a side instead.
- Your notes are not sent, because AniList shows them publicly.
- AniList renews the access only once a year, so you have to connect again then.
- If the normal login does not work, you can use your own client ID. Create a client in the
  [developer settings of AniList](https://anilist.co/settings/developer) with the redirect URL `http://localhost:48127/anilist`,
  and enter its ID under “Use your own client ID”. The secret is not needed.
- You can also bring over a public list once by its user name, without connecting.

AniList is free for non-commercial use, but its [terms](https://docs.anilist.co/guide/terms-of-use) do not allow the data to be used
for trackers that compete with it. This is why TempestTrack contacts AniList only for your own account, or when you import a
public list, and takes its normal anime and manga data from Kitsu.

## Phone and computer

The app for Android (8 or newer, 64 bit) is the same program with a layout for phones and its own library.

1. On the phone, download the APK from the [releases](https://github.com/FusRoDovah/TempestTrack/releases) and open it. Android
   asks once whether that app may install others.
2. On the computer, open “Settings”, “Phone Sync”, and choose “Connect a phone”. It shows a code. Windows may ask whether
   TempestTrack may be reached in your network; allow it for private networks.
3. On the phone, open “More”, “Sync with your computer”, “Connect a computer”, and enter the code.

After that the phone syncs by itself: when you open or leave the app, shortly after changes, every five minutes while it is open,
and about every hour while it is closed. TempestTrack has to be running on the computer, in the same network.

- Synced are titles with their data, status, progress, history, ratings, notes, dates, favorites and collections. Not synced are
  settings, accounts, keys, covers you chose yourself and video files.
- Changes on both sides are put together. If both changed the same thing of a title, the higher progress stays, and otherwise
  the newest change. A title you remove on one side is removed on the other.
- A safety copy of both libraries is made before the first sync.
- The devices talk directly to each other over port 48133, encrypted with a key that only they know. Nothing goes through a server
  on the internet. The computer listens only while a phone is connected or a code is shown.
- Uninstalling the app deletes its library. Updates keep it.
- Not on the phone: video files, and the connections to TempestPlayer, TempestRead and TempestHome. What they bring to the
  computer reaches the phone with the sync.

Notifications come from the phone itself. While the app is closed it looks about once an hour, so they can be a little late.

## Video files

In the settings, under “Video Files”, choose the folders with your videos. TempestTrack recognises episodes and movies by their
names, with the same rules as TempestPlayer:

- `Show S01E02 - Title.mkv`, `Show 1x02.mkv`, `[Group] Show - 02.mkv`, `Show/Season 1/02 - Title.mkv`
- `Movie (1927).mkv`, or a video in a folder named `Movies` or `Films`

Titles of your library with files get a play button. It opens the program you choose, such as `TempestPlayer.exe` or any other player
that takes a file, or else the one that Windows uses. Only names that are the same count as a match. For everything else, open the
title and use “More actions”, “Choose video files”. There you can also say that the files count on from an earlier season.

- Files are only read. Nothing is renamed, moved or uploaded.
- The folders are looked through at the start and every 10 minutes. Files of a drive that is not connected stay known.
- Other players do not report what you watched. When you come back after at least three minutes, TempestTrack asks whether to mark
  the episode. TempestPlayer reports it by itself, see below.
- Folders and player are stored in `videos.json` on this computer and are not part of a backup.

## TempestPlayer

If [TempestPlayer](https://github.com/FusRoDovah/TempestPlayer) is installed on the same computer, switch on “Sync with TempestTrack”
in its settings (older versions still say TempestWatch). Then:

- Episodes and films you finish in TempestPlayer are counted here: files of its video library, and episodes streamed from its
  plugins. The first time, this includes everything it already counts as watched, without a date.
- What TempestTrack counts as watched is marked in the video library of TempestPlayer.
- Progress is never taken back on either side, and a movie only gets another viewing when it was really played again.
- A title that is not in your library is never added by itself. The dashboard says that TempestPlayer played something, and you
  choose the title, find and add it, or say that it is not for your library. Later episodes then go there by themselves.
- Neither program needs the other to run. They leave files for each other in the folder `TempestPlayer` in the data folder.
  The settings of TempestTrack can switch the sync off here as well.

## TempestRead

[TempestRead](https://github.com/FusRoDovah/TempestRead) sends progress to AniList for titles that AniList knows, and those
reach TempestTrack through your AniList account. Titles that you follow online in TempestRead and that AniList does not know
(or that you keep away from AniList there) come here directly:

- They are added once, as manga, manhwa, manhua, webtoon or light novel, and their chapter progress moves forward as you read.
  Progress is never taken back. A title of the same name that is already in your library is used instead of adding another.
- Neither program needs the other to run. TempestRead leaves files in the folder `TempestRead` in the data folder; switch it
  off with “Sync with TempestRead” in the settings here, or with “Send to TempestTrack” in TempestRead (older versions: “Send to TempestWatch”).

Everything that is read is one category for AniList and MyAnimeList, “Manga”. TempestTrack shows it in categories: light
novels by their format, manhwa and manhua by their country of origin. Change the category of a title with “Edit title”, for
example to Webtoon. Each category with titles gets its own page under Manga.

## Notifications

Windows tells you when a new episode or chapter of a title with the status “watching” or “reading” is out. In the settings, under
“Notifications”, you can add planned titles or switch it off.

- TempestTrack has to be running. “Keep running when closed” keeps it as an icon next to the clock when you close the window, and
  “Start with Windows” starts it that way. To quit, right-click the icon.
- The times come from the services. If only the day is known, you are told at 9 in the morning.
- Releases from the last two days are told later if the computer was off. What you have marked as watched is left out.
- Windows does not show notifications while “Do not disturb” is on.

## Import and export

On the page “Settings”. You see what a file contains before anything is changed.

- **JSON**: the whole library. Can be restored completely, or only add what is missing. The format is described in
  [docs/backup-format.md](docs/backup-format.md). Keys, accounts and own cover files are not included.
- **MyAnimeList**: reads and writes its list files (`.xml`, `.xml.gz`). On MyAnimeList, use its export and import pages.
  There is no live sync with MyAnimeList yet.
- **CSV**: for spreadsheets, export only.

## Your files

Everything is in `%LOCALAPPDATA%\TempestWatch`, still with the former name, so that older libraries, TempestPlayer and TempestRead keep working:

| File | Content |
|---|---|
| `library.db` | The library, an SQLite database |
| `covers` | Downloaded covers and your own |
| `backups` | Safety copies, made daily and before every sync, import and update of the database |
| `videos.json` | Your video folders and the player |
| `TempestPlayer` | What TempestPlayer and TempestTrack tell each other |
| `keys.dat` | Keys and accounts, encrypted by Windows for your user account |
| `tempesttrack.log` | Problems, for bug reports |

TempestTrack has no telemetry. Search words and looked-up titles go to the services above, covers are loaded from them, and list
entries go to AniList if you connect it. “Settings”, “Privacy” switches all of this off.

For TempestHome, Track keeps `%APPDATA%\Tempest\activity\tempestwatch.json` up to date: what you are watching, and the
releases of the titles you watch or plan from two weeks back to eight weeks ahead. TempestHome shows them on its dashboard
and in its calendar. The file stays on this computer; “Share with TempestHome” in “Settings”, “Privacy” switches it off and
removes it. TempestTrack works the same without TempestHome.

## Not there yet

- Live sync with MyAnimeList and other list services
- Sync between several computers
- Languages other than English

## Development

```
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
node --test "tests/*.mjs"
.venv\Scripts\python tools\dev.py build\data 48200     (the interface in a normal browser, with its own data)
.venv\Scripts\python tools\build.py                    (dist\TempestTrack-…-windows-x64.zip)
```

| Folder | Content |
|---|---|
| `tempesttrack/core` | Models, checks, paths |
| `tempesttrack/storage` | Database and migrations |
| `tempesttrack/services` | Library, lists, statistics, metadata, covers, import and export |
| `tempesttrack/providers` | One file for each metadata service. A new one is a subclass of `Provider` |
| `tempesttrack/sync` | Sync with list services. A new one is a subclass of `Account` |
| `tempesttrack/devices` | Sync between phone and computer |
| `tempesttrack/ui` | The interface, plain JavaScript without a build step |
| `android` | The Android app around the same code: a WebView and Python by [Chaquopy](https://chaquo.com/chaquopy/) |

The APK needs JDK 17, the Android SDK (platform 36) and Python 3.14: `gradlew assembleDebug` in `android/`, with
`-Pabi=x86_64` for an emulator. `assembleRelease` signs with
the key named in `~/.tempest/tempesttrack-android-signing/signing.properties` (`storeFile`, `storePassword`, `keyAlias`), or leaves the
APK unsigned. `tools\dev.py <folder> --phone` shows the phone version in a browser.

A release is made by a tag: raise `__version__` in `tempesttrack/__init__.py`, describe it in `CHANGELOG.md`, and push a tag such
as `v1.1.0`.

## License

TempestTrack is free software under the [GNU General Public License, version 3](LICENSE). The licenses of the parts it contains
are in the folder `licenses` of every release.

Interface fonts: Space Grotesk, Space Mono (SIL Open Font License), Ubuntu (Ubuntu Font Licence), Material Symbols (Apache License 2.0).
