# Controller architecture

[Home](../README.md) · [Operation](operator.md)

The controller reads a single inventory and passes a validated target to the roles. A managed deployment records each successful changed scope separately after the local release helper has been installed. Direct bootstrap plays have no deployment log. The default site play checks health. Explicit component tags may change system settings.

## Roles

- **R01** [development](../roles/development/)

- **R02** [docker_engine](../roles/docker_engine/)

- **R03** [pi_backend](../roles/pi_backend/)

- **R04** [pi_client_metrics](../roles/pi_client_metrics/)

- **R05** [pi_control_pin](../roles/pi_control_pin/)

- **R06** [pi_edge](../roles/pi_edge/)

- **R07** [pi_health](../roles/pi_health/)

- **R08** [pi_languages](../roles/pi_languages/)

- **R09** [pi_local](../roles/pi_local/)

- **R10** [pi_maintenance](../roles/pi_maintenance/)

- **R11** [pi_ops](../roles/pi_ops/)

- **R12** [pi_ops_evidence](../roles/pi_ops_evidence/)

- **R13** [pi_proxy](../roles/pi_proxy/)

- **R14** [pi_publisher](../roles/pi_publisher/)

- **R15** [pi_recovery_lock](../roles/pi_recovery_lock/)

- **R16** [pi_reliability](../roles/pi_reliability/)

- **R17** [pi_resilience](../roles/pi_resilience/)

- **R18** [pi_schedule](../roles/pi_schedule/)

- **R19** [pi_tailscale](../roles/pi_tailscale/)

- **R20** [pi_telemetry](../roles/pi_telemetry/)

- **R21** [pi_trends](../roles/pi_trends/)

- **R22** [pi_ui](../roles/pi_ui/)

- **R23** [pi_verify](../roles/pi_verify/)

- **R24** [pi_workspace](../roles/pi_workspace/)

- **R25** [remote_ssh](../roles/remote_ssh/)

- **R26** [speedtest](../roles/speedtest/)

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
