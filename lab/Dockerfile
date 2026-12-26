# XLibre 25.3.0 Xvfb and Xsixel, built from the release tag, in a container.
# Your desktop's X server is not touched. Build once (2 to 20 minutes), then use it from the labs:
#   docker build -t xlibre-lab lab
#   docker run --rm -i xlibre-lab < your_test.sh      (Xnamespace lab)
#   docker run --rm -it xlibre-lab xsixel-demo        (Xsixel lab, from a SIXEL terminal)
# Ref: https://github.com/X11Libre/xserver/tree/xlibre-xserver-25.3.0
FROM debian:trixie-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential ca-certificates git meson ninja-build pkg-config \
      x11proto-dev xtrans-dev libfontenc-dev libmd-dev libncurses-dev libpixman-1-dev libsixel-dev \
      libx11-dev libxau-dev libxdmcp-dev libxext-dev libxfont-dev libxkbfile-dev x11-xkb-utils xfonts-utils \
      libx11-xcb-dev libxcb-icccm4-dev libxcb-image0-dev libxcb-keysyms1-dev libxcb-randr0-dev \
      libxcb-render-util0-dev libxcb-shape0-dev libxcb-shm0-dev libxcb-util-dev libxcb-xkb-dev libxcb-xv0-dev
# A git commit id is a hash of the content, so this cannot fetch anything but the tagged source.
RUN git init -q /src && cd /src \
 && git fetch -q --depth 1 https://github.com/X11Libre/xserver b8d1e1174d00f99c01db89e16a464c9928fec558 \
 && git checkout -q FETCH_HEAD
# OpenGL, so that programs such as Blender can start. A step of its own keeps the downloads above.
RUN apt-get update && apt-get install -y --no-install-recommends \
      libdrm-dev libgl-dev libxcb-glx0-dev mesa-common-dev
RUN cd /src && meson setup /build --prefix=/opt/xlibre --buildtype=release \
      -Dxkb_bin_dir=/usr/bin -Dxkb_dir=/usr/share/X11/xkb -Dxkb_output_dir=/tmp \
      -Dxorg=false -Dxvfb=true -Dxsixel=true -Dxnest=false -Dxephyr=true \
      -Dglamor=false -Dglx=true -Dglx_dri=true -Ddri1=false -Ddri2=false -Ddri3=false -Ddrm=false \
      -Dudev=false -Dudev_kms=false -Dsystemd_logind=false -Dsystemd_notify=false -Dhal=false \
      -Dnamespace=true -Dtests=false -Ddocs=false -Ddevel-docs=false \
 && ninja -C /build install

FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      libmd0 libncursesw6 libpixman-1-0 libsixel1 libxau6 libxdmcp6 libxfont2 libxkbfile1 \
      libx11-xcb1 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 \
      libxcb-shape0 libxcb-shm0 libxcb-util1 libxcb-xkb1 libxcb-xv0 openbox \
      x11-apps x11-utils x11-xkb-utils xauth xfonts-base xinit xkb-data xterm \
 && rm -rf /var/lib/apt/lists/*
# Mesa draws OpenGL with the processor here; the graphics card is not used.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libgl1-mesa-dri libxcb-glx0 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=build /opt/xlibre /opt/xlibre
ENV PATH=/opt/xlibre/bin:/usr/local/bin:/usr/bin:/bin HOME=/tmp
COPY xsixel-demo /usr/local/bin/xsixel-demo
RUN ! ldd /opt/xlibre/bin/Xvfb /opt/xlibre/bin/Xephyr /opt/xlibre/bin/Xsixel | grep 'not found' \
 && install -d -m 1777 /tmp/.X11-unix
USER nobody
WORKDIR /tmp
CMD ["bash", "-s"]
