# ARK: Survival Ascended

ARK: Survival Ascended dedicated server, linux/amd64. Studio Wildcard publishes a
Windows server only, so the image runs it with Wine from a pinned
[GE-Proton](https://github.com/GloriousEggroll/proton-ge-custom) release. No GPU,
display, Steam account or game purchase is needed on the server.

The image contains Squab's launcher, Python, the 64-bit Wine files and
[DepotDownloader](https://github.com/SteamRE/DepotDownloader). It contains no ARK
files: each server downloads them from Steam (app 2430930, anonymous) into its own
`/data`. DepotDownloader is used because SteamCMD needs 32-bit libraries that Wolfi
does not have.

## Requirements

| Resource | Minimum | Measured |
| --- | --- | --- |
| Memory | 13 GiB | Without players: about 10.5 GiB on TheIsland, 11.5 GiB on Ragnarok. Players, mods and larger maps need more; 16 GiB is a safer choice for them |
| Disk | 40 GiB | 14 GiB installed (12 GB download); updates need temporary space |
| CPU | 4 cores | One busy core while loading, about half a core when idle |

A backup holds the worlds, levels, tribes, settings and the ban and join lists. The
game is left out, because it can be downloaded again, and so are logs and ARK's own
dated autosaves. That is about 70 MB for a young Ragnarok world. Restoring a backup
keeps the installed game and the autosaves. A Wing older than 0.16.0 copies
everything, which takes about 16 GB for each backup.

The first start downloads the game and may take as long as the download moves. A
Wing older than 0.17.0 ends the start after the 900-second readiness limit, so there
the download needs roughly 150 Mbit/s. A start that ended early or was cancelled is no
loss: the next one continues the download where it stopped.

## Settings

| Field | Meaning |
| --- | --- |
| `ARK_SERVER_NAME` | Name in the server list, up to 63 characters |
| `ARK_MAP` | Map to load. Each map keeps its own save |
| `ARK_MAX_PLAYERS` | 1 to 100, default 20 |
| `ARK_SERVER_PASSWORD` | Optional join password (write-only) |
| `ARK_ADMIN_PASSWORD` | Optional password for `enablecheats` in the game (write-only). When unset, a random one is used and nobody can become admin in the game |
| `ARK_MODS` | CurseForge project IDs separated by commas. ARK downloads them itself |
| `ARK_PUBLIC_PORT` | The server's public port, needed for the in-game server list (see below) |
| `ARK_UPDATE_ON_START` | Check Steam for a new version at every start, default on |

Every field can be changed while the server is stopped. All other ARK settings,
such as rates and PvE, are in
`/data/server/ShooterGame/Saved/Config/WindowsServer/GameUserSettings.ini` and
`Game.ini` next to it. Edit them while the server is stopped. The launcher only
manages the server name, passwords and RCON in that file and keeps everything else.

## Joining and the public port

Squab gives every server a public address such as `play.example.com:27001`. Players
on PC can connect directly from ARK's console with `open play.example.com:27001`.

ARK's own server list sends players to the port the game itself uses, which is 7777
inside the container and therefore wrong from outside. With `ARK_PUBLIC_PORT` ARK uses
the public port number, and the launcher relays traffic between it and the container's
port 7777. This also requires that the node reaches the Internet from the same public
IP that players connect to.

Squab writes the port of its own address there with every start. On a machine of your
own a router can be in between: copy the port that works from outside into the field
and restart, and change it again when that port changes.

Only the UDP game port is published. RCON (TCP 27020) stays inside the container.

## Console, readiness and stopping

`save` saves the world and `stop` saves and stops. Any other line is sent to ARK as an
admin command, for example `ListPlayers`, `ServerChat Hello` or `KickPlayer <id>`.

The health check asks the game for its player list over local RCON, so the server is
ready only when the map is running. It prints the number of players as
`{"players": 0}`, or nothing when ARK's answer is not recognised. A second line names
them with their EOS IDs, `{"player_list": [{"id": "0002…", "name": "Ben"}]}`. Docker keeps
4096 bytes, so not everybody is named when more than about 60 play. While Steam's files
are fetched it fails and prints how much is on the disk, for example
`{"download": {"bytes": 5476083302, "total_bytes": 14948421632}}`. DepotDownloader
creates all files at their full size first, so the total is known from the beginning.
An update counts the whole game, not only what changed. A new world is busy for about two minutes after
loading. `stop`, SIGTERM and SIGINT all use ARK's `DoExit`, which saves first and took
about 40 seconds on an empty world.

## Updates and data

At start the launcher compares the installed files with Steam and downloads only what
changed. When Steam is unreachable, it starts the installed version and says so. When
an update is interrupted, the server does not start with mixed files; the next start
finishes it. Players need the same version as the server, so restart it after ARK
updates. Existing servers keep their container image until a confirmed upgrade.

`/data` holds only regular files, as Wing's backups require. Wine's Windows prefix is
rebuilt in `/tmp` at each start. ARK writes the passwords into
`GameUserSettings.ini` while it runs, and the launcher removes them when the server
stops. After a forced stop they stay in that file until the next start, so a backup
made in between contains them.

There are no live snapshots: ARK has no command that pauses autosave.

## Build and test

```sh
make check build GAME=ark-ascended
make smoke GAME=ark-ascended
```

CI checks input validation, Wine and the Steam downloader under Wing's container
limits, because the game does not fit on a CI runner. Run the full test on a machine
with 16 GB of free memory and 40 GB of free disk:

```sh
ARK_SMOKE_FULL=1 make smoke GAME=ark-ascended
```

## Limits

- BattlEye is turned off (`-NoBattlEye`); it has not been tested under Wine.
- Clusters and transfers between servers are not supported.
- A real player joining through the Squab gateway, the in-game server list, mods and
  maps other than TheIsland still need an operator test.

## Sources

- [Dedicated server setup, ARK Official Community Wiki](https://ark.wiki.gg/wiki/Dedicated_server_setup)
- [GE-Proton 11-19](https://github.com/GloriousEggroll/proton-ge-custom/releases/tag/GE-Proton11-19)
- [DepotDownloader 3.4.0](https://github.com/SteamRE/DepotDownloader/releases/tag/DepotDownloader_3.4.0), GPL-2.0
