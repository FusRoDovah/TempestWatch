# Backup format

A backup is one JSON file in UTF-8.

```json
{
  "app": "TempestTrack",
  "format": 1,
  "version": "1.0.0",
  "exported_at": "2026-12-20T10:00:00Z",
  "tables": { "titles": [ {} ], "entries": [ {} ] }
}
```

`app` is `TempestWatch` in backups made before 1.9.0. Both names are read.

`format` rises only when older versions could no longer read the file. TempestTrack rejects files with a higher number than it knows,
unknown columns, and damaged links between the tables, before anything is changed.

`tables` contains the tables of the database, each as a list of rows with the column names as keys. The columns are described in
[migrations.py](../tempesttrack/storage/migrations.py).

| Table | Content |
|---|---|
| `titles` | Data of the title from its service: name, description, dates, length, addresses of the pictures |
| `title_names`, `title_genres` | Other names, genres |
| `external_ids` | The ids of the title at the services |
| `episodes`, `relations` | Episode lists, related titles |
| `entries` | What you recorded: status, progress, rating (1 to 100), notes, dates, your corrections |
| `history` | Watched episodes, read chapters and viewings. `at` is empty if the time is not known |
| `lists`, `list_items` | Collections and their order |
| `sync_links` | The state of both sides after the last sync |
| `video_links` | Video files that you chose for a title, by their name without the folder |
| `settings` | Settings |

Not included: keys and accounts, downloaded covers (they are loaded again), when related titles were last looked up, your own cover files, video folders, connected phones, and cached answers of the services.
