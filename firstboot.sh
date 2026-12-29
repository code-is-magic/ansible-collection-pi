#!/bin/sh
set -eu
systemctl enable --now ssh
if ! rfkill unblock wifi; then echo "Wi-Fi unblock failed" >&2; fi
work=$(mktemp -d)
cd "$work"
tar -xzf /boot/firmware/ts.tgz --strip-components=1
install -m755 tailscale /usr/bin/
install -m755 tailscaled /usr/sbin/
install -m644 systemd/tailscaled.service /etc/systemd/system/
install -m644 systemd/tailscaled.defaults /etc/default/tailscaled
systemctl daemon-reload
systemctl enable --now tailscaled
cat > /etc/systemd/system/demo-enroll.service <<'UNIT'
[Unit]
Description=Enroll @@pi.hostname@@ in Headscale once
After=tailscaled.service network-online.target
Wants=tailscaled.service network-online.target
ConditionPathExists=/boot/firmware/join.key

[Service]
Type=oneshot
ExecStart=/usr/bin/tailscale up --login-server=https://@@pi.control_hostname@@:@@pi.control_port@@ --hostname=@@pi.hostname@@ --accept-routes=false --auth-key=file:/boot/firmware/join.key --timeout=45s
ExecStartPost=/usr/bin/rm -f /boot/firmware/join.key
Restart=on-failure
RestartSec=30
StandardOutput=null
StandardError=null

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now --no-block demo-enroll.service
