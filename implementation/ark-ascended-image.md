# ARK: Survival Ascended image and catalog

Adds the ARK: Survival Ascended dedicated server (Steam app 2430930). The server
exists for Windows only, so the image runs it with 64-bit Wine files from
GE-Proton11-19. DepotDownloader 3.4.0 fetches the game anonymously into each
server's `/data`. Both downloads are pinned by SHA-256 and the image contains no
ARK files. Design and settings: `images/ark-ascended/README.md`.

Validation on 2026-12-22:

- Launcher and template tests passed, as did shell syntax checks.
- The apko/melange packages built locally. The machine has no Docker, so the
  payload stage was assembled by hand from the same pinned downloads and run in
  a sandbox with Wing's limits: UID 65532, read-only root, 64 MiB `/tmp`, no
  capabilities. **`docker build`, the image's own health check, `make smoke` and
  CI have not been run.**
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
