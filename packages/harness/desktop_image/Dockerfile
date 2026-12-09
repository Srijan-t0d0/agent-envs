FROM python@sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30

RUN rm -f /etc/apt/sources.list /etc/apt/sources.list.d/* \
    && printf 'Types: deb\nURIs: https://snapshot.debian.org/archive/debian/20261101T000000Z/\nSuites: trixie\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\nCheck-Valid-Until: no\n' > /etc/apt/sources.list.d/debian.sources \
    && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    xvfb openbox mousepad xdotool x11-utils scrot python3-pil x11vnc novnc websockify xclip openssl \
    && mkdir -p /opt/desktop /workspace /home/desktop \
    && useradd --uid 1000 --home-dir /home/desktop --no-create-home --shell /usr/sbin/nologin desktop \
    && chown desktop:desktop /workspace /home/desktop \
    && dpkg-query -W -f='${binary:Package}\t${Version}\n' | sort > /opt/desktop/dpkg-packages.txt \
    && /usr/bin/python3 -c 'import json,platform; p="/opt/desktop/"; json.dump({"base":"python@sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30","architecture":platform.machine(),"apt":"Debian snapshot 20261101T000000Z (trixie/main)","packages":dict(line.rstrip("\n").split("\t",1) for line in open(p+"dpkg-packages.txt"))},open(p+"versions.json","w"),sort_keys=True,indent=2)' \
    && rm -rf /var/lib/apt/lists/*
COPY guest.py /opt/desktop/guest.py
ENV HOME=/home/desktop DISPLAY=:99 XDG_RUNTIME_DIR=/home/desktop/.runtime
USER 1000:1000
WORKDIR /workspace
ENTRYPOINT ["/usr/bin/python3", "/opt/desktop/guest.py", "start"]
