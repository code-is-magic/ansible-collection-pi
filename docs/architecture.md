# Controller architecture

[Home](../README.md) · [Operation](operator.md)

The controller reads a single inventory and passes a validated target to the roles. A managed deployment records each successful changed scope separately after the local release helper has been installed. Direct bootstrap plays have no deployment log. The default site play checks health. Explicit component tags may change system settings.

## Collection inputs

**I1 Device settings.** [Synthetic host variables](../host_vars/demo-pi.yml) show the complete pi_target contract. `code_is_magic.pi.pi_validate_target` validates the platform, non-root developer account, workspace, network identifiers and timezone. `code_is_magic.pi.pi_render` substitutes named target tokens in service files. Use `ansible-doc -t filter` with either fully qualified name to see its signature. A malformed target or unresolved marker fails the render.

**I2 Controller inputs.** [Shared sources](../group_vars/all/sources.yml) identify the catalog, metadata, container definition and shared role programs. Set pi_controller_root to the absolute collection root for an installed controller. Pass the needed source variables explicitly when invoking individual roles. The [scheduler](../roles/pi_schedule/) requires pi_schedule and an accessible catalog, and the workspace role needs pi_target.workspace and pi_workspace_metadata_src.

**I3 Service naming.** The default service prefix is demo. [Namespace helpers](../tools/namespace.py) expose render_name and render_text for a verified archive staged separately for an existing deployment. They accept lowercase alphanumeric prefixes beginning with a letter, up to 31 characters. Only adapt reviewed runtime paths and text, keep the original archive and manifests unchanged, reject links and name collisions, and compare rendered output with the approved installation before applying anything. The helpers never install or run services.

## Roles

- **R01** [`code_is_magic.pi.development`](../roles/development/) Install build tools and Python development packages.

- **R02** [`code_is_magic.pi.docker_engine`](../roles/docker_engine/) Manage the Docker daemon, Compose and local group access. Docker group membership grants root-equivalent access.

- **R03** [`code_is_magic.pi.pi_backend`](../roles/pi_backend/) Prepare the socket-activated dashboard backend for a later proxy cutover.

- **R04** [`code_is_magic.pi.pi_client_metrics`](../roles/pi_client_metrics/) Project bounded aggregate client counters through the local exporter.

- **R05** [`code_is_magic.pi.pi_control_pin`](../roles/pi_control_pin/) Check a verified control endpoint and manage a reversible local override.

- **R06** [`code_is_magic.pi.pi_edge`](../roles/pi_edge/) Switch the private HTTP listener to the proxy with timed failback.

- **R07** [`code_is_magic.pi.pi_health`](../roles/pi_health/) Verify the enrolled system and exporter from a connected controller.

- **R08** [`code_is_magic.pi.pi_languages`](../roles/pi_languages/) Install pinned developer toolchains for the target architecture.

- **R09** [`code_is_magic.pi.pi_local`](../roles/pi_local/) Initialize protected on-device snapshots and health checks.

- **R10** [`code_is_magic.pi.pi_maintenance`](../roles/pi_maintenance/) Configure maintenance, restore verification and container observations.

- **R11** [`code_is_magic.pi.pi_ops`](../roles/pi_ops/) Configure system updates, monitoring, Docker logging and boot settings.

- **R12** [`code_is_magic.pi.pi_ops_evidence`](../roles/pi_ops_evidence/) Apply disk-space gates and collect power and integrity evidence.

- **R13** [`code_is_magic.pi.pi_proxy`](../roles/pi_proxy/) Configure the private reverse proxy and its backend relay.

- **R14** [`code_is_magic.pi.pi_publisher`](../roles/pi_publisher/) Expose only validated speed results through a local publication directory.

- **R15** [`code_is_magic.pi.pi_recovery_lock`](../roles/pi_recovery_lock/) Coordinate recovery tools that share a snapshot repository.

- **R16** [`code_is_magic.pi.pi_reliability`](../roles/pi_reliability/) Track boot, disk, service and configuration history.

- **R17** [`code_is_magic.pi.pi_resilience`](../roles/pi_resilience/) Observe storage faults, time synchronization and system updates.

- **R18** [`code_is_magic.pi.pi_schedule`](../roles/pi_schedule/) Reconcile selected jobs and calendars from the shared schedule.

- **R19** [`code_is_magic.pi.pi_tailscale`](../roles/pi_tailscale/) Validate client inputs and stage a versioned client with rollback. Changes may interrupt remote access.

- **R20** [`code_is_magic.pi.pi_telemetry`](../roles/pi_telemetry/) Measure storage use and timer execution.

- **R21** [`code_is_magic.pi.pi_trends`](../roles/pi_trends/) Summarize complete hours of network and device observations.

- **R22** [`code_is_magic.pi.pi_ui`](../roles/pi_ui/) Stage a checked dashboard and collector pair with rollback.

- **R23** [`code_is_magic.pi.pi_verify`](../roles/pi_verify/) Run development, container and optional remote-editor diagnostics.

- **R24** [`code_is_magic.pi.pi_workspace`](../roles/pi_workspace/) Create a development workspace from one supplied metadata file.

- **R25** [`code_is_magic.pi.remote_ssh`](../roles/remote_ssh/) Prepare a workspace and SSH forwarding for remote development.

- **R26** [`code_is_magic.pi.speedtest`](../roles/speedtest/) Build and schedule the isolated speed measurement container.

## Deployment scopes

- **C01** [`ui`](../playbooks/ui.yml)

- **C02** [`wave4`](../playbooks/wave4.yml)

- **C03** [`recovery_lock`](../playbooks/recovery_lock.yml)

- **C04** [`telemetry`](../playbooks/telemetry.yml)

- **C05** [`resilience`](../playbooks/resilience.yml)

- **C06** [`backend`](../playbooks/backend.yml)

- **C07** [`client_metrics`](../playbooks/client_metrics.yml)

- **C08** [`containers`](../playbooks/containers.yml)

- **C09** [`cutover`](../playbooks/cutover.yml)

- **C10** [`dev`](../playbooks/dev.yml)

- **C11** [`dns`](../playbooks/dns.yml)

- **C12** [`fleet`](../playbooks/fleet.yml)

- **C13** [`languages`](../playbooks/languages.yml)

- **C14** [`local`](../playbooks/local.yml)

- **C15** [`maintenance`](../playbooks/maintenance.yml)

- **C16** [`ops`](../playbooks/ops.yml)

- **C17** [`proxy`](../playbooks/proxy.yml)

- **C18** [`publisher`](../playbooks/publisher.yml)

- **C19** [`reliability`](../playbooks/reliability.yml)

- **C20** [`schedules`](../playbooks/schedules.yml)

- **C21** [`speedtest`](../playbooks/speedtest.yml)

- **C22** [`tailscale`](../playbooks/tailscale.yml)

## Schedules

Check installed timers against the [schedule source](../group_vars/all/schedules.yml). Delays can shift the actual start time. A timer trigger does not establish successful completion.

- **T01** health — `*-*-* *:00/5:00`

- **T02** snapshot — `*-*-* 03:15:00`

- **T03** speedtest — `*-*-* 08:00:00`

- **T04** history — `*-*-* *:*:00`

- **T05** reliability — `*-*-* 08:15:00`

- **T06** maintenance — `*-*-* 05:30:00`

- **T07** containers — `*-*-* *:00/15:00`

- **T08** docker-cache — `Sun *-*-* 04:30:00`

- **T09** apt-cache — `*-*-01 05:00:00`

- **T10** control-pin — `*-*-* 08:05:00`
