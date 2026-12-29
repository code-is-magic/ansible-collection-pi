# code_is_magic.pi

An Ansible collection for a Raspberry Pi 4 running Debian 13 on ARM64. Its 26 roles cover administrator workspaces, container tooling, device health, network observations, maintenance and a read-only dashboard. The included controller lab uses synthetic settings and a disabled inventory transport. The default site play checks identity and health on a configured system.

## Project and template checks

**T0 Fleet tooling.** This project uses template-core v2.8.0 with its Ansible stack and existing root collection layout. [REPO.md](REPO.md) indexes project directories. [Template documentation](docs/template/README.md) covers its tooling. The [project overlay](project.mk) keeps the Ansible and controller checks separate. See [adoption notes](docs/collection-layout.md) before running the template gate.

## Build and test

Use Git, Python 3.14, uv, Make, curl, xz and Node 24 with npm. Run these commands from a Git checkout. Dependency installation needs registry access unless project caches are warm.

```sh
make setup-dev
make ci
make collection-release
```

**T1 Project gate.** `make ci` builds the collection from tracked source files, installs it locally under .collections and checks its installed contents. It loads all 26 roles by fully qualified name outside the project, executes the two filters, runs the Ansible compile sanity check, parses the example playbooks and runs the Python, dashboard, release and Molecule tests. The component targets are `make controller-check` and `make molecule`. The latter runs two offline scenarios covering two workspace targets and a client release preflight.

**T2 Routing integration.** `make check-full` includes a local ARM64 Docker Compose test with no published ports. It requires the two exact images in [the proxy definition](roles/pi_proxy/files/compose.yml) and python:3.13-slim already present on the local Docker engine. The standard hosted job explicitly skips this machine-specific fixture.

**T3 Release build.** `make collection-release` refuses a dirty checkout. It reads the reviewed Git revision and produces a Galaxy-compatible archive and a SHA-256 sidecar under dist. It does not upload a package, update a remote or deploy to a host. See the [change log](CHANGELOG.md) and [rights notice](LICENSE).

## Install an approved archive

Verify the digest against an independently trusted release record before installation. Use `--force` only with the project-local `-p .collections` destination shown below. It replaces the installed copy of `code_is_magic.pi` even when the version number is unchanged, so an older build cannot be silently reused. Run these commands from the repository root.

```sh
(cd dist && shasum -a 256 -c code_is_magic-pi-1.0.0.tar.gz.sha256)
.venv/bin/ansible-galaxy collection install --offline --no-deps --force \
  -p .collections dist/code_is_magic-pi-1.0.0.tar.gz
export ANSIBLE_COLLECTIONS_PATH="$PWD/.collections"
.venv/bin/ansible-doc -t filter code_is_magic.pi.pi_render
```

The distribution includes its playbooks, helpers, dashboard source, guide checks and controller input examples. The example inventory and dev dependencies are for a lab. Keep live settings and authentication material in a separate private controller. Building and testing the repository requires the Git checkout. Installing a verified archive for consumption does not.

## Use a role independently

This local example writes only a development workspace in a temporary directory. Save it as a playbook and run it with the collection path above and an explicit localhost inventory. It requires the installed metadata template and no elevated privileges.

```yaml
---
- name: Exercise an isolated workspace
  hosts: localhost
  connection: local
  gather_facts: false
  vars:
    pi_target:
      workspace: "{{ scratch.path }}"
    pi_workspace_metadata_src: >-
      {{ lookup('env', 'ANSIBLE_COLLECTIONS_PATH') }}/ansible_collections/code_is_magic/pi/templates/python-dev/.devcontainer/devcontainer.json
  tasks:
    - name: Allocate disposable storage
      ansible.builtin.tempfile:
        state: directory
      register: scratch
    - name: Stage metadata and clean up
      block:
        - name: Prepare this project's workspace
          ansible.builtin.include_role:
            name: code_is_magic.pi.pi_workspace
      always:
        - name: Remove only this temporary directory
          ansible.builtin.file:
            path: "{{ scratch.path }}"
            state: absent
```

## Find the right setting

**D1** [Architecture](docs/architecture.md) lists each role, the shared inputs and the deployment order. **D2** [Operator guide](docs/guide.md) explains monitored conditions and diagnostics. **D3** [Private adaptation](docs/operator.md) covers the example configuration, media preparation, bootstrap and recovery.
