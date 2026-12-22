# Adds two pinned release downloads to the Wolfi image. ARK itself is not part of
# the image: each server downloads it from Steam into its own /data.
FROM squab-ark-ascended:verify-amd64 AS downloads
USER 0
WORKDIR /build
ADD --checksum=sha256:84f8a906b3bf0597489050ddc709f205ba13668debeb412e26c921675b877f9f https://github.com/GloriousEggroll/proton-ge-custom/releases/download/GE-Proton11-19/GE-Proton11-19-x86_64.tar.gz proton.tar.gz
ADD --checksum=sha256:a999dec66b4850fc961bd50366696d23c2d0fad7b18790e6a5647b2f19097a53 https://github.com/SteamRE/DepotDownloader/releases/download/DepotDownloader_3.4.0/DepotDownloader-linux-x64.zip depotdownloader.zip
# Keep only the 64-bit Wine files a headless server uses: no 32-bit, graphics
# translation, browser or .NET components.
RUN mkdir proton && tar -xzf proton.tar.gz -C proton --strip-components=1 && cd proton/files && \
    mkdir -p /out/proton/bin /out/proton/lib/wine /out/proton/share/wine /out/depotdownloader && \
    cp -a bin/wine bin/wineserver /out/proton/bin/ && \
    cp -a lib/wine/x86_64-unix lib/wine/x86_64-windows /out/proton/lib/wine/ && \
    cp -a share/default_pfx /out/proton/share/ && \
    rm -rf share/wine/mono share/wine/gecko && cp -a share/wine/. /out/proton/share/wine/ && \
    cp ../version ../LICENSE ../LICENSE.OFL ../PATENTS.AV1 /out/proton/ && \
    unzip -q /build/depotdownloader.zip -d /out/depotdownloader && \
    chmod 0555 /out/depotdownloader/DepotDownloader && chown -R 0:0 /out && chmod -R a+rX /out
FROM squab-ark-ascended:verify-amd64
COPY --from=downloads /out/ /opt/
HEALTHCHECK --interval=15s --timeout=15s --start-period=900s --retries=4 CMD ["/usr/local/bin/squab-ark-ascended-launcher", "--healthcheck"]
