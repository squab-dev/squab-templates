# Settings and updates

- **The next version fits the servers of the last one.** Since Core 0.43.0 a server takes a
  version with other settings and keeps its own values, and is not offered one that it cannot
  take. `tests/test_updates.py` compares each `template.json` with the last release of its image:
  the same template, game, user, ports, data folder and stop policy, no setting renamed, no value
  taken away, nothing required without a default. A setting that goes on purpose is named in the
  test.
- **Palworld 0.2.16 to 0.2.17** changed settings that were fixed at creation. Servers from before
  can take it with Core 0.43.0 and Wing 0.23.0.
- **Paper's `server.properties`.** The launcher adds `online-mode=true` at the end of the file. A
  last line without a line end, or with a backslash there, became one with it. An empty line ends
  it now.

## Evidence

Run on 2026-12-31. All 111 tests pass. Every release of every image fits the one before. The part of
the launcher that writes the file ran with the shell and `sed` of the published image
`paper:0.2.10`, and with the shell of the test machine. The new launcher then started Paper 26.2 in
that image. The game read every line that was written by hand, also a last one without a line end.

Not verified: the built image.
