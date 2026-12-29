# Dashboard operator guide

[Home](../README.md) · [Operation](operator.md)

Commands are read-only examples for an enrolled test system. Missing evidence is unknown.

## P4 Pi health checks

Checks SSH, Docker, Tailscale, Node Exporter, systemd, temperature, storage, recent backups, watchdog and power.

A failed check means the last sample found a problem. A missing or old timestamp means monitoring itself may have stopped.

Check the failed item first. Confirm the timer and last run before trusting a green result.

Latest result only

`sudo /usr/local/sbin/demo-report`

## N2 Connectivity history

Records the gateway, public reachability, DNS, Tailscale and system counters on the Pi.

An open event has no observed recovery. A gap or reboot makes the actual recovery time unknown. Brief disruptions can fall between samples.

Compare the event window with link changes, latency and power warnings.

90 days of samples and 365 days of closed events

`sudo /usr/local/sbin/demo-history events --limit 20`

## R28 Daily reliability report

Combines saved disk, file and drift checks with current health, backup and network evidence.

Learning needs more observations. Pending means the first run is still ahead. Stale or missing evidence cannot establish health.

Review the named issue and its last observation. A report exit code of 1 means findings and 2 means the report itself failed.

90 days of daily records

`sudo /usr/local/sbin/demo-report`

## R23 Local Ansible audit

Runs a scoped Ansible check on the Pi. Also starts other maintenance checks when due.

It checks selected local settings without applying changes. Passing does not verify every project file.

Compare a failed audit with the latest controller changes before reapplying anything.

Latest result only

`sudo /usr/local/sbin/demo-maintenance report`

## R24 Container usage

Samples CPU and memory use of running Docker containers without collecting commands or logs.

An empty inventory can be normal. A failed sample means usage is unknown.

Compare high usage with system memory and CPU before launching another build.

30 days of container measurements

`sudo /usr/local/sbin/demo-maintenance report`

## P5 Restic restore points

Backs up the code workspace, Docker and systemd settings, boot files, speed results and eligible local Docker volumes.

The repository and key share the SD card. This cannot recover card loss. Dependencies and caches are excluded. Running containers with local volumes can block a consistent snapshot.

Check the latest snapshot. Restore into a separate private directory and inspect files before copying anything back.

Seven daily and four weekly restore points on the Pi

`sudo /usr/local/sbin/demo-restic snapshots --compact`

## I13 Internet speed test

Runs one disposable ARM64 Docker container against Cloudflare, then publishes the latest validated result.

Best single-stream rates include the local link. A test transfers about 32 MB plus overhead. Opening the dashboard never starts a test.

Compare several days with gateway latency and Wi-Fi quality. Check for stale timestamps before diagnosing an outage.

Raw results stay local without automatic expiry. The dashboard shows recent results.

`systemctl show demo-speedtest.service -p Result -p ExecMainStatus`

## R1 Headscale DNS fallback

The Pi uses a local hosts entry for the Headscale control name. An independent audit compares public answers and HTTPS health.

OS lookup can succeed while DNS-only resolution fails. The local override can go stale and does not repair central DNS.

If the pin audit fails, verify the public address and HTTPS before any change. Keep an existing SSH session open and preserve the sole working link.

Latest audit plus 90 days of lookup observations

`sudo /usr/local/sbin/demo-report`

## R10 Docker build cache

Checks reclaimable build cache. Above 1 GiB it can prune eligible layers older than 30 days while retaining a storage floor.

Initial evidence is a simulation. Cleanup excludes containers, images and volumes. Older layers may need rebuilding.

Preview reclaimable space. Investigate excessive build churn before changing retention.

Initial simulation and latest scheduled result

`sudo /usr/local/sbin/demo-maintenance docker-cache --dry-run`

## R11 APT archive cleanup

Removes obsolete downloaded Debian archives through apt-get autoclean.

Installed packages and active archives are preserved. A busy package manager can cause the job to skip.

Preview obsolete downloads after other package tasks finish. Do not break an active package lock.

Initial simulation and latest scheduled result

`sudo /usr/local/sbin/demo-maintenance apt-cache --dry-run`

## I3 Remote SSH access

From the Mac, run fixture-pi to connect as fixture over the tailnet. Use sudo for administration.

SSH uses approved public keys. Wi-Fi and Ethernet profiles use DHCP. Ethernet can be plugged in later.

If remote access fails, confirm the Mac and Pi are both online. Use fixture-pi.local from the same LAN as a fallback.

Current service state

`systemctl is-active ssh tailscaled`

## P6 Tailscale and Headscale

The Tailscale client joins the private Headscale network for remote access.

Running means the client is up. This alone does not prove another device can open SSH. Client upgrades are manually pinned.

Verify a fresh remote login before closing a known working session. Check DNS and the client version if peers can ping but SSH fails.

Current installed version

`tailscale version`

## H15e Traefik and private web access

An interface-bound systemd socket accepts tailnet HTTP traffic. Traefik routes requests through a private Docker bridge to nginx and local backends.

The dashboard and /api/status use a socket-activated backend. /metrics and /speedtest/latest.json require the full MagicDNS hostname.

Check the edge socket, proxy and Docker separately. An active unit alone does not prove the entire request path works.

Current service state

`systemctl is-active demo-edge.socket demo-proxy.service demo-ui-backend.socket demo-exporter-backend.socket`

## H15d Published speed result

A successful test runs a post-step that atomically publishes only completion time, latency, download and upload.

The last valid file survives bad input or a failed measurement. Its timestamp may predate today.

Compare the timestamp with the last timer trigger and inspect the test service result.

Latest result only

`cat /var/lib/demo-published/speedtest/latest.json`

## I19 Read-only dashboard

The dashboard reads bounded local observations on demand. The web process requests a filtered snapshot from a separate data socket.

The release identifies the installed front end. Chart points are sampled, and refreshing does not run measurements.

Check the age of each source and the status of its job. Reopen the page when a newer release is available.

Short-lived response cache. No extra monitoring database.

`systemctl is-active demo-ui-data.socket demo-ui-backend.socket`

## P11 Node Exporter

Provides host metrics and reads the Pi health and client textfiles.

Scrape success alone does not establish that the files are fresh. Compare the observation timestamps.

Check the exporter and its textfile scrape error if charts and metrics disagree.

Current exporter values

`systemctl is-active prometheus-node-exporter.service`

## H24 Tailscale client counters

The health service first sums traffic across client paths without retaining peer names, addresses or labels.

Bytes and packets are cumulative since the client started. Restarting the client can reset them. A stale sample survives a collection failure.

Check the timestamp before comparing counters. Missing health-message counts are not necessarily zero.

Latest result only

`cat /var/lib/prometheus/node-exporter/tailscaled.prom`

## I9 Docker Engine

Runs local Compose workloads including the web proxy, development containers and disposable speed tests.

The developer account can access the Docker socket, which grants root-equivalent control.

Check available memory and storage before builds. Avoid restarting Docker while relying on the dashboard.

Installed configuration

`docker version`

## I10 VS Code Remote SSH

Open fixture-pi in Remote SSH and work in /home/fixture/projects. The python-dev project can also open in a Dev Container.

VS Code manages its own ARM64 server. Remote SSH works without starting a development container.

After a client update, reconnect and let the remote server install. Inspect storage before retrying failed installations.

Projects remain on the Pi until explicitly removed

`df -h /`

## P8 Python and uv

Use uv and project virtual environments on top of Debian Python. Node and pnpm are separately managed development tools.

The versions panel reports installed tools. Weekly metadata checks do not install upgrades.

Use an isolated project environment and test dependency updates before changing a pin.

Pinned installations

`uv --version`

## P1 Container memory limits

The kernel memory controller permits Docker to enforce container memory limits.

Support for limits does not mean every workload sets one.

Check the memory controller and limit new workloads before increasing concurrency.

Boot configuration

`cat /sys/fs/cgroup/cgroup.controllers`

## P2 Docker log rotation

Uses Docker local logging with bounded rotation for new containers.

The defaults retain up to three 10 MB files per container. Applications can still write separate data files.

Check disk headroom and application file growth if space falls.

Up to three 10 MB files per container by default

`docker info --format "{{.LoggingDriver}}"`

## P3 Security updates

Debian timers check and install approved Debian security updates without automatic reboots.

A pending restart may still require a maintenance window. Pinned tools have separate update checks.

Review reboot evidence and confirm remote recovery before scheduling downtime.

System package state

`systemctl list-timers apt-daily.timer apt-daily-upgrade.timer`

## P7 Watchdog and power

The hardware watchdog can recover a stalled system. Health checks also inspect voltage and thermal throttling.

A throttle flag can indicate current or prior trouble. The watchdog cannot repair a failed card or power supply.

Check power and cooling before attributing repeated restarts to software.

Current state and 90 days of sampled throttle flags

`sudo vcgencmd get_throttled`

## R2 Reboot request

Checks Debian's reboot marker and package count.

No marker does not prove that every update is active.

Review the request manually. The check never restarts the Pi.

Live marker

`sudo /usr/local/sbin/demo-report`

## R3 Reboot history

Records boot changes and evidence of orderly shutdown.

Missing shutdown evidence means the cause is unknown.

Compare the time with power warnings and observation gaps.

365 days plus latest boot

`sudo /usr/local/sbin/demo-report events`

## R4 Failed services

Records transitions into and out of a failed service state.

Repeated failed samples count as one incident. A gap leaves recovery uncertain.

Use the failed service name to inspect systemd status.

90 days of closed failures

`sudo /usr/local/sbin/demo-report events`

## R5 Boot duration

Records systemd startup time for each observed boot.

An unfinished startup is unavailable rather than instantaneous.

Compare slow starts with recent package and workload changes.

365 days plus latest boot

`sudo /usr/local/sbin/demo-report events`

## R6 Configuration drift

Compares selected deployed helpers and unit files with fingerprints from the approved checkout.

A difference may indicate a manual edit or a deployment awaiting a manifest refresh.

Compare the deployed revision with the controller before reconciling it.

90 days of daily records

`sudo /usr/local/sbin/demo-report`

## R7 SD writes

Sums recorded SD write counter changes over the last day.

A pass needs 90% coverage. Gaps and reboots limit coverage. This cannot predict card life.

Check busy containers, build caches and logs when the daily budget is exceeded.

90 days of daily records

`sudo /usr/local/sbin/demo-report`

## R8 Free-space forecast

Estimates days until free space reaches 8 GiB.

Needs three daily points spanning at least 1.9 days. A projection within 14 days warrants review.

Check large files and snapshot sizes. Verify backups before removing anything.

90 days of daily records

`df -h /`

## R9 Journal limits

Checks configured journal caps for runtime and persistent storage.

The settings allow 32 MiB in runtime storage and 128 MiB on disk. Configured caps do not prove current usage.

Check the actual journal size before investigating excess writes.

90 days of daily records

`journalctl --disk-usage`

## R13 Large file growth

Compares sizes in selected log, package cache, history and container directories.

A new or growing file at the 64 MiB threshold warrants review. Only metadata is stored.

Check application write patterns before changing retention.

90 days of daily records

`sudo /usr/local/sbin/demo-report`

## R14 Free inodes

Checks how many filesystem entries can still be created.

Below 10% free can prevent writes even with ample free bytes.

Look for large collections of small files and caches.

90 days of daily records

`df -i /`

## R15/R16 Packet loss and outage clues

Compares gateway and public probes with general DNS over the last day.

Gateway failures suggest local trouble. Public-only loss can be upstream. Control-host DNS has its own check.

Compare actual lost replies, link events and DNS before blaming the provider.

90 days of samples and 365 days of closed events

`sudo /usr/local/sbin/demo-history summary --hours 24`

## R17 Resolver diagnostics

Times general name resolution, the Headscale system lookup and DNS-only resolution.

Retry time is included. A working system lookup alongside a failed DNS-only lookup can mean the local override is in use.

Check the fallback audit before changing any resolver settings.

90 days of samples and 365 days of closed events

`sudo /usr/local/sbin/demo-history summary --hours 24`

## R18 Latency distribution

Calculates response-time percentiles for gateway and public probes separately.

The median describes typical replies. The 95th and 99th percentiles reveal slower replies. Lost packets are counted separately.

Use the reply count to judge a spike before comparing periods.

90 days of samples and 365 days of closed events

`sudo /usr/local/sbin/demo-history summary --hours 24`

## R20 Ethernet link changes

Observes wired carrier state without changing connection profiles.

Link up means a physical connection. It does not prove internet access.

Compare carrier events with the selected route and gateway replies.

90 days of samples and 365 days of closed events

`sudo /usr/local/sbin/demo-history events --limit 20`

## R21 Default route changes

Tracks changes to the Pi's selected interface and route.

A cable connection can shift traffic without changing the tailnet identity.

Check route changes around a gap before diagnosing an outage.

90 days of samples and 365 days of closed events

`sudo /usr/local/sbin/demo-history events --limit 20`

## R22 Congestion clues

Compares gateway delay with the Pi's traffic and Wi-Fi retry discards.

Correlation is not proof of congestion. Other household devices are not measured.

Compare busy and quiet periods with the same interface.

90 days of samples and 365 days of closed events

`sudo /usr/local/sbin/demo-history summary --hours 24`

## R19 Speed baseline

Compares the latest pair of daily tests against earlier daily medians.

Needs seven baseline days and two consecutive comparison days. Several tests on one day still count as one day.

Wait for normal tests to accumulate. Compare sustained changes with route and loss history.

Up to 34 recent UTC days for comparison

`sudo /usr/local/sbin/demo-history summary --hours 24`

## R12 Restore verification

Checks stored Restic data and restores the latest snapshot into a private temporary directory.

A successful check demonstrates local readability. It does not protect against losing the Pi.

Check for a fresh backup and adequate free space if verification is skipped or fails.

Latest result only. The daily maintenance job runs this check when due weekly.

`sudo /usr/local/sbin/demo-maintenance report`

## R25 Container image updates

Compares approved public image pins with upstream metadata.

A changed digest can warrant review. The check does not pull or deploy anything.

Review the upstream change and test a new pin before deployment.

Latest result only. The daily maintenance job runs this check when due weekly.

`sudo /usr/local/sbin/demo-maintenance report`

## R26 VS Code storage

Counts older inactive server builds and downloaded archives.

This inventory never removes files. An inactive build may still be needed after reconnecting.

Confirm the editor reconnects before considering manual removal.

Latest result only. The daily maintenance job runs this check when due weekly.

`sudo /usr/local/sbin/demo-maintenance report`

## R27 Toolchain updates

Checks public release metadata for Node LTS, pnpm and uv.

The Node comparison stays within the installed major version. Projects and private packages are excluded.

Check release notes and compatibility before updating the managed pins.

Latest result only. The daily maintenance job runs this check when due weekly.

`sudo /usr/local/sbin/demo-maintenance report`

## S01 Snapshot and restore lock

Serializes snapshots, restore checks and direct project Restic commands on the Pi.

A contending job waits up to ten seconds. A busy snapshot defers with exit 75. A busy restore check is marked skipped.

Let the active job finish. Check the next scheduled run. Use the project wrapper for manual recovery.

Held for one recovery operation. Existing snapshot retention still applies.

`systemctl status demo-snapshot.service demo-maintenance.service`

## S02 Dashboard rollback

Keeps the previous verified dashboard assets and data collector together.

A failed upgrade can fall back to the previous pair. This protects the dashboard only.

Inspect release status before a manual rollback. Check the loaded version and live status again after recovery.

One previous verified pair until replaced.

`sudo /usr/local/sbin/demo-release status`

## F01 Changes since your last visit

Shows events, recoveries, deployment records and the latest successful completion per job after your previous visit.

The cutoff stays fixed through automatic refreshes and reloads. A new visit or 15 minutes in a hidden tab starts a fresh comparison.

Use Activity for all records. A missing interval can hide changes. Browser storage is specific to this URL.

Only timestamps are saved in browser storage. Clearing site data resets comparisons.

`sudo /usr/local/sbin/demo-history events --limit 20`

## F02 Deployment history

Shows the time, short version, scope and related work for recorded successful deployments.

The timeline covers tracked changes only. Changes close to an interruption may be unrelated.

Compare nearby entries in Activity with the incident window before planning a rollback.

Up to 40 recent records on the dashboard.

`sudo /usr/local/sbin/demo-release history`

## F03 Incident replay

Aligns gateway, internet, control DNS, CPU and memory readings around an event start.

Replay covers 15 minutes either side of recent starts. A missing slot is unknown. Missing ping replies alone cannot identify a cause.

Open Activity → Events, choose Replay and use the slider or arrow keys to compare minutes.

Uses the existing 90-day reading history. The snapshot includes up to ten recent event windows.

`sudo /usr/local/sbin/demo-history events --limit 40`

## S06 Timer completion history

Compares observed runs with deadlines, allowing configured jitter and delayed catch-up.

Maintenance → Timers distinguishes late and missed runs, even after recovery. Triggers alone cannot prove success. Missing journal evidence can leave a run unknown.

Check the last success, expected time and recent exceptions before investigating an affected job.

Up to 120 exceptions over 30 days. Observer data older than 15 minutes is stale.

`sudo cat /var/lib/demo-telemetry/timers.json`

## F09 Long-range charts

Groups existing minute samples into one-, four- and eight-hour means for 7, 30 and 90 days respectively.

Only completed hours count. Empty or interrupted intervals break lines. Coverage reflects sample counts, not successful probes for every metric.

Check the latest completed hour and available samples. Allow time for earlier weeks to load.

Up to 90 days cached. Updated hourly via the health hook. Over two hours old is stale.

`systemctl status demo-trends.service --no-pager`

## F13 Storage breakdown

Surveys allocated root storage once per local day. See System → Storage.

Snapshots, dashboard releases, local history and APT archives and indexes are grouped separately. Other includes Docker and installed packages. The separate Docker estimate overlaps Other.

Review growth before considering cleanup. Missing size estimates are unknown.

Latest survey only. Over 36 hours old is stale.

`sudo cat /var/lib/demo-telemetry/storage.json`

## F15 Diagnostic summary

Builds a redacted support summary locally from the loaded dashboard. Open Diagnostic summary on Overview or Maintenance.

Only predefined check labels, UTC times, measured status, probe loss and numeric tool versions are included. Copying is optional.

Review the preview before sharing. If automatic copying is unavailable, select the text and use your device's copy command. The local terminal report is more detailed and should stay private.

No dashboard storage. Clipboard history is managed by your device.

`sudo /usr/local/sbin/demo-report`

## S03 Storage write protection

Checks the operating system root mount and SD read-only flags independently of the historical database.

Either read-only flag requires attention. Writable flags cannot prove that an actual write would succeed. No write test is performed.

Preserve access and inspect the last observation. Avoid starting updates or forcing writes on a damaged card.

Latest minute observation in volatile memory. Missing after reboot until collected.

`sudo cat /run/demo-resilience/status.json`

## S05 Clock confidence

Compares elapsed and wall time every minute and checks synchronisation every five minutes.

A jump of 30 seconds or more marks timestamps in the affected interval unreliable. A previously detected jump can remain visible after recovery.

Check the reported interval before interpreting events or expiry predictions. Verify clock synchronisation before trusting new comparisons.

Most recent jump for 24 elapsed hours in this boot. No clock changes.

`sudo cat /run/demo-resilience/status.json`

## S09 Security update delivery

Checks local security indexes and successful APT update and upgrade cycles hourly.

An active timer alone does not establish successful delivery. Evidence older than 36 hours or expired indexes are stale. A successful cycle can install nothing.

Check the last successful refresh and upgrade cycle. Review failures before scheduling manual work.

Latest evidence in volatile memory with a previous failed cycle visible for up to 24 hours after recovery.

`sudo cat /run/demo-resilience/status.json`

## S04 History integrity

Checks local monitoring databases weekly with SQLite quick checks. Incomplete or failed results retry daily.

Busy or unknown means integrity could not be confirmed. A failure identifies the affected database.

Preserve the affected files before any repair. Check storage mode and power first.

Latest local integrity result. No automatic repair.

`sudo cat /var/lib/demo-ops/integrity.json`

## S10 Space reserve

Defers optional speed tests, trends and restore checks when free space is at or below 8 GiB or 10% of capacity, whichever is larger.

The space decision and each job decision are separate. An earlier deferral can remain visible after space recovers.

Review System → Storage. Preserve backups and wait for the next scheduled attempt after recovery.

Latest space and job decisions in memory until reboot.

`sudo cat /run/demo-ops/space.json`

## S11 Low voltage incidents

Uses minute observations to count low-voltage episodes across boots.

An active flag or at least two incidents in 24 hours deserve review. A latched flag alone cannot tell how many times voltage dropped.

Inspect the power supply and cable. Check for gaps before trusting a quiet period.

Cumulative counts and boot totals since tracking began, plus a rolling day of incidents.

`sudo cat /var/lib/demo-ops/voltage.json`

## F05 Failure impact

Groups related symptoms into possible consequences on Overview and in Maintenance.

These are dependency hints. A failed prerequisite does not prove each dependent feature is down.

Inspect the highlighted upstream check first. Confirm recovery in the individual checks.

Calculated in this browser from the current snapshot.

`systemctl --failed --no-pager`

## F08 Compare periods

Compares complete windows ending on the hour with matching periods earlier.

Change requires 80% of expected samples for each window and metric. Loss compares lost packets as a fraction of packets sent. Timing is elapsed, even across clock changes.

Use the shortest window after installation. Check clock confidence and coverage before interpreting changes.

Latest comparison from the hourly summary. No browser history retained.

`systemctl status demo-trends.service --no-pager`

## F12 Workload trends

Separates CPU and memory for the reverse proxy and static server.

CPU uses one core as 100%. Memory is a percentage of each container limit. Hourly means exclude missing samples.

Use System → Workloads to compare activity. Check Docker and the container schedule for gaps.

30 days on the Pi. Charts show one day of quarter-hour readings or one week of hourly means. Older unlabelled samples are excluded.

`systemctl status demo-containers.service --no-pager`

## O03 Dashboard appearance

Select the monitor, sun, moon or contrast control next to Refresh to change the colours on this browser.

System follows the device preference. Day and Night lock a palette. High contrast uses bright labels and boundaries on black. The choice applies to charts and dialogs too.

Pick System to follow your device again. If the choice resets, check whether browser storage is available. The terminal command checks the dashboard socket only.

One colour preference per browser origin. Nothing is sent to the Pi.

`systemctl status demo-ui-backend.socket --no-pager`

## O10 Collector capacity benchmark

Checks the dashboard collector against synthetic full-retention data and maximum supported file counts on demand.

The local check compares runtime, peak memory and response size against 8 seconds, 128 MiB and 512 KiB. This is a capacity test, not a live service measurement.

Review benchmark results before expanding retention. The command below inspects service limits only. It does not start a benchmark.

Temporary synthetic inputs are discarded after the run. No dashboard action or scheduled job.

`systemctl show demo-ui-data@sample.service -p RuntimeMaxUSec -p MemoryMax`

## D07 Broadband report

Open Network → Broadband report to print or save a 7-day or 30-day summary.

Packet tests use complete UTC hours. Daily speed results include today so far. No reply to a test is not proof of an outage. Gaps can reflect the monitor itself.

Review the report before sharing and disable browser print headers and footers to exclude the page address. The command checks the local summary service.

Uses existing hourly totals, up to 30 test dates and recent event examples. Saved files are yours to manage.

`systemctl status demo-trends.service --no-pager`

## D09 Help at home

When someone texts about the internet, open Overview → Help at home. Only you need the dashboard.

Now uses a check at most three minutes old. The other choices look for a reading within four minutes of the requested time. This cannot diagnose someone else's device.

Choose a time, read the result and adapt the suggested question. Nothing is sent. The command checks the history timer only.

No message history. Edits survive status refreshes in this view only. Leaving clears your reply.

`systemctl status demo-history.timer --no-pager`

## R15a Review findings

Edit a review from Overview or Maintenance. Select findings in Maintenance to apply a state to several at once. Undo reverses the last saved change in this tab.

Open, Investigating, Deferred and Resolved describe your review. Active or uncertain evidence stays in attention. An isolated recovered packet miss can move to Reviewed for the rest of its 24-hour measurement window. New exceptions reopen.

Review the measurement before marking it. Clear a comment and save to delete it. Use the Pi command to check the original report. Never put secrets in comments.

Up to 96 local records with one editable note of 500 characters each. Data stays in this browser for this address. IP and MagicDNS have separate storage. Clearing site storage removes reviews.

`sudo /usr/local/sbin/demo-report`
