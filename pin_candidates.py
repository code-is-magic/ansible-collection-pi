"""Review inputs only. Installers never read this file. See docs/operator.md O10."""

# renovate: datasource=github-releases depName=astral-sh/uv
UV = "0.14.0"
# renovate: datasource=github-tags depName=nodejs/node
NODE = "v26.15.1"
# renovate: datasource=github-releases depName=pnpm/pnpm
PNPM = "v12.31.0"
# renovate: datasource=github-tags depName=tailscale/tailscale
TAILSCALE = "v1.104.4"

# renovate: datasource=docker depName=mcr.microsoft.com/devcontainers/python
WORKSPACE = "mcr.microsoft.com/devcontainers/python:1-3.13-bookworm@sha256:0aa711e570b306c02946cdda67587ce8c65978dbb65691341cbcfd4854dfcfff"
# The lookup tag tracks new digests. Verification uses only the immutable digest.
# renovate: datasource=docker depName=hello-world
VERIFY = "hello-world:latest@sha256:8c1bdbe92e92a6c632bd8ece95b3547a40c7607df1e44fd91f649a030a4abdd1"

# Reviewed Linux ARM64 releases. Keep keys literal so a proposal cannot carry
# an old checksum to a new version. The Pi OS image date is reviewed manually.
APPROVED = {
    "uv-0.14.0": "8c02faed8eca1fba99194a9ee56c4795ff78d894bb28559cc2898257d7a88fef",
    "node-26.15.1": "47740c479c839dec174bfffccda8207540211c4d33031759fa168472f2fa6420",
    "pnpm-12.31.0": "5bc2b54b4840527a9490445953c73c15613042f90a17a046aa80d01ea7677327",
    "tailscale-1.104.4": "a1c249ce6bdebef62e1ae3b997595555bce2ae4709bf95a718e9ca7a129dad7e",
    "raspios-2026-12-24": "32c714792587ada27dc9fb56fce9fe6f5232705d2321635ee6866078427e8e34",
}
