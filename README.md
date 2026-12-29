# Demo Pi

A single-board computer lab for exploring Ansible roles, network observations and an on-demand Vite dashboard. The inventory is fictional. The supplied examples target Raspberry Pi OS Lite ARM64 on Debian 13. The test suite runs without access to a device.

## Try the local checks

Use Python 3.14, uv, Make, Git, curl, xz and Node 24 with npm. Dependency downloads require network access unless the packages are cached.

```sh
make setup-dev
make ci
```

**T1 Project checks.** `make check` resolves the synthetic inventory, parses playbooks, runs Python and JavaScript tests, builds the dashboard and validates the release tree. The build replaces ignored dependency and distribution directories. Synthetic media tests use temporary files.

**T2 Role tests.** `make molecule` exercises two local workspaces with distinct metadata and checks client release inputs. Three deliberately invalid inputs must be rejected. No external device is provisioned. The combined `make ci` target runs both T1 and T2.

**T3 Optional integration.** `make check-full` includes a private local ARM64 Docker Compose fixture. Preload the two exact images in [the proxy definition](roles/pi_proxy/files/compose.yml) and python:3.13-slim. The test uses no published ports and requests no image pulls. Run on a local Docker engine with no context override.

## Understand the system

**D1** [Architecture and scope index](docs/architecture.md) covers reusable roles, required services and play selection. **D2** [Operator guide](docs/guide.md) explains each observation and diagnostic. **D3** [Adapting the example](docs/operator.md) covers inventory, media handling, deployment and rollback. This is a lab example. Validate every hardware-specific setting before using any command that changes a machine.
