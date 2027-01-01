# CurseForge modpack image and template

Adds `images/curseforge`: one Wolfi image with OpenJDK 8.504, 17.0.20.1, 21.0.12.1
and 25.0.4.1 JREs, Python 3.14 and the `squab-curseforge-launcher`. The owner's
CurseForge API key is the sensitive field `CF_API_KEY` (specification 0.3.25,
D18). The template requires Core 0.15.0 and Wing 0.8.0 (protocol 1.9,
`config.secrets.v1`). Status: Early, until the operator tests it with their own key
and real players. Behaviour and configuration: [README](../images/curseforge/README.md).

The vendored template contract moves to specification 0.3.25 so the per-field
sensitive rules are validated here as Core will validate them (release tooling
change only; no image rebuild).

## Validation on 2026-10-06

- `make check` (with `requirements-dev.txt` installed): 71 tests pass, including
  20 CurseForge launcher tests and the release tests, which now derive the game
  list from `images/*/apko.yaml`.
- Local build with the pinned apko 1.4.6 / melange 0.61.2 using the same steps as
  `tools/build.sh` (see "Shared build tooling" below). `wolfi.lock.json` is the
  reviewed apko lock without the local launcher package.
- `make smoke GAME=curseforge`: UID 65532; all four `java -version`; exit 64 without
  the trusted EULA signal, without the key file, with the key in the environment and
  with `JAVA_TOOL_OPTIONS`; writable `/data` on a read-only root.
- Trivy 0.74.0: 0 HIGH/CRITICAL findings, fixable or not.
- Image: 1.36 GB uncompressed, 367 MB apko layer archive, about 362 MB gzip. The
  Java 8 JRE alone is 330 MB of that (17: 144 MB, 21: 167 MB, 25: 190 MB).

### Launcher tests against a CurseForge double

`tests/test_curseforge.py` runs the launcher against `tests/curseforge_mock.py`,
which follows the response shapes of the official REST API (`{"data": …}`, mod
`classId`/`allowModDistribution`, file `hashes` with algo 1 = SHA-1 and 2 = MD5,
`fileLength`, `downloadUrl`, `isServerPack`, `serverPackFileId`,
`parentProjectFileId`) and records every request's host and `x-api-key`. Covered:
project by slug, ID and URL; newest release with a server pack (a newer beta and a
newer release without server pack are skipped and logged); explicit file ID and a
restart with no API call; update keeping world, ops, owner-added mods and owner
`server.properties`, backing up an owner-edited config and deleting dropped files;
refused modpack change; loader detection from installer names, `variables.txt`,
NeoForge versions and the client manifest fallback; Java table and override;
missing key, key in env, wrong key path, malformed key, missing EULA signal,
customer Java options; 403 invalid key; 404 by ID and slug; non-modpack project;
no server pack (one version and whole project); `allowModDistribution=false` and a
file without a download location (403); 429 retried, then the installed version
starts, then a clear failure without an installation; SHA-1 mismatch and missing
SHA-1; zip-slip (`..`, absolute, backslash) and symlink entries; declared size over
2 GiB, a 1000:1 zip bomb, unpacked size limit and a body longer than declared.
After every test, all captured output and every file in `/data` are checked for the
key, and every request carrying it went to `api.curseforge.com`.

### Real boots (`python3 tools/boot-curseforge.py`)

An HTTPS double of `api.curseforge.com` and `edge.forgecdn.net` (throw-away CA)
served server packs built from official files: the loader from its official maven
or meta service and one real mod from Modrinth, verified by SHA-512. Loader
installers, libraries and Mojang jars came from the real internet. Containers ran
like Wing runs them: UID 65532, read-only root, all capabilities dropped,
`no-new-privileges`, 64 MiB exec `/tmp`, 6 GiB memory = swap, 2 CPUs, 512 PIDs, the
key as `/run/squab/secrets/CF_API_KEY` (0400, UID 65532, read-only mount) with only
`CF_API_KEY_FILE` in the environment. Each case: boot to a Minecraft status ping,
the template's snapshot commands with a copy of `/data` while saving was off,
console `stop` (exit 0), then a recreated container booting again from the same
volume.

| Java | Pack | Loader hint | First ready | Flush line | Second boot |
| --- | --- | --- | --- | --- | --- |
| 8 | Forge 1.12.2-14.23.5.2860 + JEI 4.22.0 | installer file name | 16 s | `Saved the world` | 8 s, no download |
| 17 | Forge 1.20.1-47.4.0 + JEI 15.62.0 | `variables.txt` | 50 s | `Saved the game` | 16 s, no download |
| 21 | NeoForge 21.1.256 (1.21.1) + JEI 19.57.0 | client manifest | 34 s | `Saved the game` | 14 s, no download |
| 25 | Fabric 0.19.5 (26.2) + Fabric API 0.161.0 | pack `manifest.json` | 16 s | `Saved the game` | 8 s, no download |

Ready times include download and loader installation. All four resumed autosave
(`Automatic saving is now enabled`; 1.12.2 `Turned on world auto-saving`), loaded
the mod and reported the configured MOTD and 10 slots. `server.properties` kept the
pack's `view-distance` and had `online-mode=true`. The Java process environment was
`HOME`, `LANG`, `PATH`, `TMPDIR` only. The key was absent from all container logs,
all process command lines and every file in the volume, and only
`api.curseforge.com` received it (24 API requests, 5 CDN downloads: four server
packs and one client manifest).

The first run showed that 1.12.2 prints `Saved the world`, so the flush step awaits
`Saved the` (matches 1.12.2 and 1.13+; `Saving the game` does not match).

## The key for downloads, 1 January 2027

CurseForge [announced](https://blog.curseforge.com/introducing-api-key-authentication-for-curseforge-file-downloads/)
on 10 June 2026 that `edge.forgecdn.net` will answer 401 to a download without an API key
in `x-api-key`. On 1 January 2027 that was not in force yet: a public file arrived without a
key, and also with a made-up one.

The launcher now sends the owner's key with the first request of a download, if that goes
to `edge.forgecdn.net`. The key never follows the redirect to `mediafilez.forgecdn.net`, and
no other host gets it. A key that is refused there ends the start with code 64 and says what
to check. CurseForge answers 403 for a file it does not have; that is not blamed on the key.

- The double works as announced: it wants the key, redirects, and refuses a key that
  follows. After every test each request is checked: the API and `edge.forgecdn.net` got the
  key, no other host did. 28 launcher tests pass, and they notice all of 19 mistakes made in
  the launcher on purpose.
- Real boots in rootless Podman with the image 0.2.10 and this launcher, 3 GiB of memory,
  against the double: Fabric 26.2 ready after 18 s, NeoForge 1.21.1 after 37 s (two files,
  one of them for the loader), Forge 1.20.1 after 79 s. The second starts took 10, 14 and
  16 s and downloaded nothing. The key was in no log, command line, environment or file. The
  launcher of 0.2.10 ends there with `Server pack: download failed (HTTP 401)`.
- A public file from the real CurseForge arrived through this launcher.

Not verified: a real key and a real modpack.

## An installer that breaks off, 1 January 2027

Found during the boots above, when `maven.minecraftforge.net` took 5 to 13 seconds for a
library. Forge's installer gives up after 5 seconds and ends with an error, and the start
with it. By then it had written `forge-1.12.2-14.23.5.2860.jar`, so every later start took
the loader for complete and ended with "We appear to be missing one or more essential
library files". Such a server never came up again. A start that is cut off during the
installation, by a stop or by the readiness deadline, had the same effect.

Now a file `unfinished-<loader>-<Minecraft>-<version>` exists in `/data/.squab-curseforge`
while a loader is being installed, and a start that finds it installs again. An installer
that ends with an error runs again in the same start, up to six times and not after five
minutes, because it keeps what it has downloaded. When that is not enough, the message says
that the download server may be slow and that a later start goes on. Loaders that are
installed already, or come with the pack, are left alone.

- Six more launcher tests (34 in all). Five of them fail with the launcher from before. They
  notice all of 16 more mistakes made on purpose.
- Real boot of Forge 1.12.2, as above, while the server was that slow: the installer broke
  off four times, and the server was ready after 148 s in its first start. The second start
  took 6 s.

## Findings outside this repository

- Wing's `minecraft_status` probe accepts any JSON object. Forge and NeoForge
  answer a status request during world preparation with a bare text object
  ("Server is still starting"), so Wing may report a modded server ready a few
  seconds before it accepts players. The boot harness requires a `version` field.
- Mods run as the launcher's user and can read the key file; the README tells
  owners to run only packs they trust.

## Shared build tooling

`tools/build.sh` and `tools/merge-lock.py` enumerate the allowed images and
launchers, so CI's `make build GAME=curseforge` cannot build this image without
changing them. That change is not part of this branch; it re-versions Paper,
Hytale and Palworld at the next release because those files are shared build
inputs. Until it lands, the image verify job for `curseforge` fails at its build
step. Not verified here: a real CurseForge key, a real CurseForge modpack, a real
client joining.
