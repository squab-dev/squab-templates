# ARK: Survival Ascended image and catalog

Adds the ARK: Survival Ascended dedicated server (Steam app 2430930). The server
exists for Windows only, so the image runs it with 64-bit Wine files from
GE-Proton11-19. DepotDownloader 3.4.0 fetches the game anonymously into each
server's `/data`. Both downloads are pinned by SHA-256 and the image contains no
ARK files. Design and settings: `images/ark-ascended/README.md`.

Validation on 2026-12-22:

- Launcher and template tests passed, as did shell syntax checks.
- GitHub Actions built the complete image, ran `make check`, the default smoke
  test (identity, input validation, Wine, anonymous Steam access) and the Trivy
  scan successfully:
  https://github.com/squab-dev/squab-templates/actions/runs/51086633163. That run
  failed later, while uploading the image to the registry.
- The real server starts below ran on a machine without Docker. The payload stage
  was assembled by hand from the same pinned downloads and run in a sandbox with
  Wing's limits: UID 65532, read-only root, 64 MiB `/tmp`, no capabilities. **The
  image's own health check and the full smoke test (`ARK_SMOKE_FULL=1`) have not
  been run under Docker.**
- First start from an empty `/data`: download, then ready after 277 seconds. RCON
  health, world save and stop through stdin worked, with exit code 0 after 41
  seconds. The public-port relay and the game listened on their ports.
- Second start of the same world with 16 GiB memory, no swap, 2 CPUs and 512
  tasks: ready after 102 seconds, 10.8 GiB peak memory, 57 tasks at most, SIGTERM
  stop after 45 seconds with exit code 0.
- Third start with the final package versions and launcher: ready after 105 seconds,
  clean SIGTERM stop. The two earlier starts used older OpenSSL packages.
- Afterwards `/data` held no links or special files, and no passwords were found
  in ARK's settings or logs.
- Trivy 0.74.0 reported zero fixable HIGH/CRITICAL vulnerabilities in the
  assembled files.

Not verified: a real player joining, UDP through the gateway, the in-game server
list, mods, and maps other than The Island. BattlEye is switched off.

The catalog uses `container_health` (protocol 1.5) and sensitive fields (protocol
1.9). Merging to main releases the template and adds it to the catalog.

Memory minimum, 2026-12-28: lowered from 16 GiB to 13 GiB. A running Ragnarok
server without players or mods held 11.5 GiB of memory that cannot be reclaimed
(measured 2026-12-27 under a 16 GiB limit). Wing gives servers no swap, so a 10 GiB
limit would not be enough. A start under a 13 GiB limit has not been tested.

Backups without the game files, 2026-12-29 (specification 0.3.41): the `backup` block
names `Saved` and the three list files beside the server program. The files of a
Ragnarok server that had run for several days were listed: of 16.5 GB, `Saved` held
1.8 GB, and what the block covers was 70 MB. Steam's file list for app 2430930
(manifest 5486247206577626702) has nothing below `Saved` and none of the three lists.
The names of the lists are the ones the server program contains. That server had none
of them yet, which is allowed. A real ARK server has not been started from a restored
backup yet.

Download progress, 2026-12-29 (specification 0.3.43): while DepotDownloader runs, the
health check tells how much of the game is on the disk. Tried with the pinned
DepotDownloader 3.4.0 and Steam on a machine without Docker, limited to a part of the
game: the health checks counted 172, 365 and 559 MB of 572,468,832 bytes, which is
exactly the size of that part. `stop` during the download ended the launcher after 0.6
seconds, and the next start went on at 197 MB. According to Steam's file list the
whole server has 221 files with 14,746,704,597 bytes. Of 13 deliberate mistakes in this
code each was noticed by a test. Not verified: a complete download with these numbers,
and the image itself.
