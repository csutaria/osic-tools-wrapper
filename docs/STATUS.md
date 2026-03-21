# osic-wrapper status

This document records both the intended workflow and the current implementation state of the wrapper.

## Target workflow

The target user experience is:

1. Put `osic` on `PATH`.
2. `cd` into any course or project directory, regardless of where it lives on disk.
3. Run `osic up`.
4. Run `osic enter`.
5. Use normal host-looking commands such as `make`, `ngspice`, or `klayout` from a native macOS terminal.
6. Let the wrapper route those commands into a detached `IIC-OSIC-TOOLS` container.
7. Only touch XQuartz when a GUI-capable tool actually needs it.

The wrapper is intentionally designed so course repos and lesson Makefiles do not need to be modified.

## Design plan

### Core model

- One detached container per project root by default.
- Optional shared-root mode via `--shared-root`.
- Native host shell remains the primary interface.
- Activated shells prepend shim commands to `PATH` rather than rewriting project files.

### Root resolution

The active project root is resolved in this order:

1. `--root` or `--shared-root`
2. Deepest already-managed root containing the current directory
3. Git top-level
4. Nearest ancestor with `.designinit`
5. Current directory

### Command forwarding

- `osic enter` starts a new local `zsh` and activates the wrapper there.
- Shimmed commands call `osic __shim ...`, which resolves the container and runs `docker exec`.
- CLI-capable tools stay attached to the invoking macOS terminal.
- GUI-capable tools ensure XQuartz is ready first, then launch through the same forwarding path.

### Environment fallback

- If the project already has `.designinit`, use it.
- Otherwise scan project files for known PDK markers.
- If detection is inconclusive, generate a fallback `sky130A` environment in wrapper-managed state.

## Implemented now

### CLI commands

- `osic doctor`
- `osic up`
- `osic down`
- `osic down --all`
- `osic ps`
- `osic activate`
- `osic deactivate`
- `osic enter`
- `osic shell`
- `osic term`
- `osic help`
- `osic man`
- `osic completion`

### Shimmed tools

The repo currently ships shims for:

- `make`
- `ngspice`
- `klayout`
- `magic`
- `xschem`
- `netgen`
- `gtkwave`
- `iverilog`
- `yosys`
- `openroad`
- `librelane`

### Docs and shell ergonomics

- Top-level argparse help and per-command help
- Bundled man page
- Bundled zsh completion
- Bundled bash completion
- README install and usage instructions

## Current verification

The following flows have been validated during implementation:

- `osic up` creates or reuses the detached per-project container
- `osic ps` lists the managed project container
- `osic activate` emits shell code for in-place activation
- an unchanged host `make -n check` forwards through the shim and resolves inside the container
- `osic help`, `osic man --path`, and `osic completion zsh --path` work

## Known gaps

- GUI launch paths are implemented but only lightly smoke-tested compared with the CLI path.
- Completion is currently provided for `zsh` and `bash`, not `fish`.
- The project is still macOS-first; Linux and Windows support are not the target right now.
- There is not yet an automated test suite around root detection, shell activation, or GUI heuristics.
- The `GUI vs headless` heuristic is intentionally simple and may need refinement as more Makefile patterns appear.

## Likely next steps

- Add repeatable CLI tests for parser, root resolution, and state handling.
- Add explicit overrides for GUI/headless command routing.
- Improve completion coverage for command-specific options and common path arguments.
- Add a small install helper or bootstrap script for shell integration.
