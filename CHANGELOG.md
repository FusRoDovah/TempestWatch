# Changelog

## 1.10.0

**New**

- TempestTrack for Android phones (Android 8 or newer): the same library, lists, search, statistics, AniList sync and
  notifications, with a layout for small screens. Download the APK from this release
- Sync between the phone and the computer, directly over your own Wi-Fi, encrypted, without a cloud or an account. In the
  settings on the computer, under “Phone Sync”, choose “Connect a phone” and enter the code on the phone. From then on the
  phone syncs by itself while TempestTrack runs on the computer. Windows may ask once whether TempestTrack may be reached
  in your network

**Fixed**

- Pictures or parts of a page could now and then fail to load when many were asked for at once

## 1.9.1

**Fixed**

- Titles imported from AniList were missing their related titles. They are filled in by themselves within a minute or so
  after the start, and looked up again every 30 days, so new sequels show up on finished titles too

**New**

- Movies show the other movies of their series

## 1.9.0

**Changed**

- TempestWatch is now called TempestTrack. The program is `TempestTrack.exe`, so shortcuts to the old one have to be made
  again. Close TempestWatch before you start it
- Your library, settings and accounts stay as they are, and older backups can still be restored. The data folder keeps its
  name `TempestWatch`, because TempestPlayer and TempestRead look for it there. “Start with Windows” is carried over

## 1.8.0

**New**

- Tempest theme: corners and border widths follow the theme too, also on buttons and fields. The Dark and Light looks
  stay as they were

## 1.7.0

**New**

- Manga, manhwa, manhua, webtoons and light novels: what is read is shown in these categories, each with its own page under
  Manga. Light novels are found by their format, manhwa and manhua by their country of origin. Choose another category with
  “Edit title”, also when adding a title by hand
- Sync with TempestRead: titles you follow online in TempestRead that AniList does not know are added with the chapters you
  read. Progress is never taken back. Switch it off with “Sync with TempestRead” in the settings

## 1.6.0

**New**

- Tempest themes: “Tempest theme” is a new choice next to Dark, Light and Like Windows. It uses the themes shared by every
  Tempest app, chosen here or in TempestHome. Watch's own looks are unchanged, and TempestHome is not needed
- Shows and films played in TempestPlayer that are not in your library are added by themselves when exactly one title of
  that name is found. Everything unclear still waits for you. Switch it off with “Add new shows and films” in the
  TempestPlayer settings
- TempestHome shows your upcoming episode, chapter and film releases in its calendar, and what you are watching on its
  dashboard. Switch it off with “Share with TempestHome” in the privacy settings

## 1.5.0

**New**

- Sync with TempestPlayer: switch on “Sync with TempestWatch” in its settings. Episodes and films you finish there, also
  streamed ones, are counted here, and what is watched here is marked there. Progress is never taken back
- What TempestPlayer played that is not in your library waits on the dashboard. You choose the title, find and add it, or
  say that it is not for your library. Nothing is added without you
- The question “Finished …?” after playing no longer appears when the episode was already counted

## 1.4.1

**Fixed**

- 1.4.0 contained an unfinished part of the coming sync with TempestPlayer by mistake. It is taken out again until it is
  ready. Your library is not affected.

## 1.4.0

**New**

- The people of every title, on its page and in Discover: characters with their voice actors in every language the
  service knows, the cast of shows and movies, and authors, directors, writers and the rest of the staff
- If the first service knows no people for a title, the next one that knows the title is asked, for example AniList if it
  is connected

The people are kept on this computer and asked again after a week, so they also show without internet.

## 1.3.0

**New**

- Windows tells you when a new episode or chapter of something you watch or read is out. A click opens the title. In the
  settings under “Notifications” you can add planned titles, or switch it off
- “Keep running when closed”: the window closes, and TempestWatch stays as an icon next to the clock
- “Start with Windows”: starts without a window

The last two are off until you switch them on. The library is updated at the first start. A safety copy is made before.

## 1.2.0

**New**

- Play the videos on your computer: choose their folders in the settings under “Video Files”. Anime, shows and movies of your
  library then get a play button for the next episode, also on the dashboard and for every episode in the checklist
- Choose the program that plays, for example TempestPlayer. Without a choice, Windows opens its usual player
- When you come back after an episode, TempestWatch asks whether to mark it as watched
- Files with other names, or with numbers that count on from an earlier season, can be chosen by hand: “More actions”,
  “Choose video files”

Your files are only read, never changed. The library is updated at the first start. A safety copy is made before.

## 1.1.1

**Fixed**

- The search field of the libraries lost the focus after every letter
- Text that was being typed could get lost when the library was updated in the background

## 1.1.0

**Better**

- Connecting AniList is much simpler: choose “Connect AniList”, log in in your browser and allow the access. You no longer
  have to register anything at AniList first. Your own client ID still works, under “Use your own client ID”
- TempestWatch is now free software under the GNU General Public License, version 3

Existing connections stay as they are. To update, close TempestWatch and replace its folder with the one from the ZIP file.
Your library is stored somewhere else and is not touched.

## 1.0.0

The first version of TempestWatch, a tracker for anime, manga, TV shows and movies. The library is stored on your own
computer.

**What it does**

- Four libraries with real covers, status, progress, ratings, dates, notes, favorites, filters and sorting
- Episode checklists for shows, chapter and volume counters for manga, and several viewings for movies
- Search and Discover with data from Kitsu, TVmaze and TMDB
- Two-way sync of anime and manga lists with AniList. You see all changes before the first one
- Import and export of MyAnimeList files, JSON backups and CSV tables
- Your own collections, statistics, upcoming releases, recommendations and a dashboard that you arrange yourself
- A dark and a light theme

**How to start**

Download the ZIP file, unpack it and start `TempestWatch.exe`. Nothing has to be installed.

**Good to know**

- Windows may warn about an unknown publisher, because the program is not signed: “More info”, then “Run anyway”.
- Movies need a free key from TMDB, and the AniList sync needs a free client ID. TempestWatch explains both on the page “Providers”.
- The AniList sync was tested against a simulated account, and the movie search without a real key. If something does not
  work there, please report it. A safety copy of the library is made before every sync.
