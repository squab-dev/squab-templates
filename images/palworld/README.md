# Palworld

Palworld **1.0.5.102999**, linux/amd64. The official Pocketpair game payload is
pinned by digest in [runtime.Dockerfile](runtime.Dockerfile); Wolfi libraries and
Python are locked in [wolfi.lock.json](wolfi.lock.json). No Steam account,
SteamCMD installation or download-on-start is required. The image runs as
UID/GID 65532 with a read-only root filesystem and persistent saves in `/data`.

## Build and test

```sh
make check build GAME=palworld
make smoke GAME=palworld
```

Docker is required during this build. The final image is loaded as
`squab-palworld:verify-amd64`; unlike the runtime-only images, no duplicate large
image archive is retained. Allow at least 30 GiB free build space for the
upstream image, intermediate layers and final image. The smoke test boots a
real empty world, checks the authenticated game API, sends `stop` through stdin,
recreates the container and verifies the same world identifier. Its temporary
6 GiB memory limit is for the empty-world test, not the hosting recommendation.

## Squab catalog

Release automation fills [template.json](template.json) with the verified image
digest and adds it to `catalog.json`. Deploy the Core/Wing implementation of
**protocol 1.5** and selected `game.container-health.v1` before releasing this
template. Core refuses placement on older agents. Ordinary later image changes
need only a catalog release.

The template reserves UDP 8211, 16 GiB RAM, 16 GiB persistent storage and four
CPU cores. The shared image also consumes space in Docker's node-wide image
store, outside the server's save quota. Larger worlds may need more than 32 GiB
RAM. Only gameplay is exposed; do not publish management port 8212 or RCON.

The server name, the player limit and an optional join password are settings,
which take effect with the next start. Other game settings can be edited in
`/data/Config/LinuxServer/PalWorldSettings.ini` while stopped; the Panel sets the
most important ones there. The launcher preserves gameplay options and always
manages the server name, player limit, authenticated mode and management API
settings. It rotates the internal API password at startup. Passwords are not
printed or passed in process arguments; the launcher's copy is kept in temporary
storage.

The join password (`PALWORLD_SERVER_PASSWORD`, up to 64 letters, digits or symbols
without spaces, `?`, `"`, `;` or `\`) is read only from its Squab secret file.
Palworld takes it only from its settings file, so the launcher writes it there for
the run and removes it on stop. After a forced stop it stays until the next start.
A `ServerPassword` that the owner wrote into the file stays as long as the setting
is empty.

Console commands: `save`, `stop`, `announce` with a text that everybody who plays
sees, and `kick`, `ban` and `unban` with the ID of a player, for example
`kick steam_76561198000000000`. The adapter calls the authenticated
REST endpoints. For `stop` it waits for the actual game process to exit. Docker
SIGTERM/SIGINT request the same shutdown. Wing's timeout remains responsible
for forced termination. Backups must be made while stopped.

The health check prints the number of connected players as `{"players": 0}`, or
nothing when the count is unknown. A second line names them with their IDs,
`{"player_list": [{"id": "steam_76561198000000000", "name": "Ben"}]}`. Nothing else that
Palworld knows about them, such as their address, is printed.

There are no live snapshots. Palworld has no way to pause autosave, and its
REST `save` returns before the save is known to be on disk (about 0.1 seconds
on an empty world), so nothing can be awaited before copying `/data`.

## Local Compose

Set `PALWORLD_IMAGE` to the published digest reference, then:

```sh
docker compose up -d
docker compose logs -f
docker compose stop
```

The named volume retains saves across container recreation. Back it up before
selecting a new image digest; older game versions may not read upgraded worlds.

## Sources and verification boundary

- [Pocketpair's official image](https://github.com/pocketpairjp/palworld-dedicated-server-docker)
- [Server requirements](https://docs.palworldgame.com/getting-started/requirements/)
- [Startup arguments](https://docs.palworldgame.com/settings-and-operation/arguments/)
- [REST API](https://docs.palworldgame.com/api/rest-api/palwold-rest-api/)

Local testing proves server boot, API readiness, persistence and graceful stop.
A real player joining through a deployed Squab UDP gateway remains a separate
operator acceptance check.

## Updating

This Wolfi image contains a pinned official Palworld payload. SteamCMD requires
32-bit libraries unavailable in this runtime, so Palworld does not self-update on
restart in this release. Publish a newer game image and use Squab's confirmed
image-upgrade button; its existing `/data` world and configuration are retained.
