# Logs from devices outside the cluster

| Way | For | Protection |
|---|---|---|
| `https://logs.luehr.dev` | Linux servers, laptops, VMs (Vector agent) | TLS and password |
| `syslog.luehr.dev`, port 514 UDP or TCP | NAS, ESP32, other small devices | none, home network only |

Both are reachable in the home network and VPN only. The dashboard *Devices* shows what arrives.

## Linux (VPS, laptops, VMs)

1. Install [Vector](https://vector.dev/docs/setup/installation/) (Arch: `pacman -S vector`).
2. Copy `vector-agent.yaml` to `/etc/vector/vector.yaml`.
3. Store the password in `/etc/vector/secrets/password`, readable by the user `vector` only.
   It is shown by:
   ```bash
   sops -d --extract '["stringData"]["password"]' infrastructure/monitoring/configs/log-gateway-secret.yaml
   ```
4. Allow reading of the journal and start it:
   ```bash
   sudo usermod -aG systemd-journal vector && sudo systemctl enable --now vector
   ```

The **VPS** reaches the gateway through the VPN. If it does not use Pi-hole for DNS, add the VPN
address of the Traefik node `traefik-vpn` (`tailscale status`) to `/etc/hosts`:
`<address> logs.luehr.dev`.

Without a connection an agent keeps up to 512 MB and delivers it later. Lines older than six days
get the time of arrival.

## NAS (QNAP)

QuLog Center → *QuLog Service* → *Log Sender*: server `192.168.178.227`, port `514`, UDP,
format RFC 3164. Send the system event log and the system access log; the second one contains the logins.

## ESP32

- **ESPHome:**
  ```yaml
  udp:
    addresses: 192.168.178.227
  time:
    - platform: sntp
  syslog:
    level: INFO
  ```
  Already using `udp` or `time`? Then only add what is missing.
- **Own firmware (ESP-IDF, Arduino):** one UDP packet per line to `192.168.178.227:514`:
  `<134>Jan  2 10:00:00 device-name app: message`. The first number is the severity
  (134 = info, 132 = warning, 131 = error). Plain text works too and then appears under the
  address of the device.

Never log Wi-Fi passwords or tokens: syslog is not encrypted.

## Router

A FRITZ!Box cannot send syslog. Its events are only available on the box itself or by its push e-mails.
Other routers: like the NAS.

## Limits

- Syslog senders are not verified: every device in the home network can send lines under any
  name. At most 3000 lines per minute and device are accepted, the rest is dropped.
- Syslog over UDP loses lines while the gateway restarts.
- There is no alert when a single device goes silent, because laptops do that every day.

## Alerts

### SEC-001
Many failed logins at a device. On a server on the internet that is ordinary noise; switch off
password logins there (`PasswordAuthentication no`) and consider fail2ban.

### SEC-002
Somebody logged in with a password after several failed attempts. That was not you? Cut the device
off the network, look at its dashboard, change the password and check `~/.ssh/authorized_keys`.
