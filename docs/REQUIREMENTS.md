# osic-tools-wrapper requirements and decisions

This file captures the non-obvious requirements and product decisions that came out of the design conversation, so the repo can be reopened later without depending on chat history.

## Primary problem statement

The stock `IIC-OSIC-TOOLS` workflow on macOS is too disruptive because it assumes:

- projects live under `~/eda`
- Docker and XQuartz are started manually
- GUI sessions may depend on keeping a Linux-side shell window alive
- host-native editing and terminal use are secondary to the container environment

The wrapper exists to keep the upstream tool image, but make the day-to-day workflow feel host-native.

## Hard requirements

### User workflow

- The main workflow must be:
  1. `cd` into a project directory anywhere on disk
  2. `osic up`
  3. `osic enter`
  4. use normal commands like `make`, `ngspice`, `klayout`
- The happy path must not require modifying downloaded lesson repos or Makefiles.
- The wrapper must support projects outside `~/eda`.

### Shell and activation

- Explicit activation is the preferred model.
- `osic enter` is the primary activation entry point.
- `osic activate` exists as an optional advanced path for in-place activation.
- No permanent shell hook is required for the main workflow.
- No `direnv` dependency is required.
- The only expected shell-level installation step is adding `bin/osic` to `PATH`.

### Host-native behavior

- Native macOS terminal and editor remain the primary interface.
- CLI and batch tool usage should feel like local commands, even though execution happens in the container.
- Interactive CLI tools should remain attached to the invoking macOS terminal.
- GUI-capable tools should launch their windows through XQuartz, but keep their stdout and stderr attached to the terminal that launched them.
- If a GUI tool internally chooses to spawn a new terminal window on its own, that is out of scope. The wrapper should not try to intercept or rewrite that behavior.
- `osic term` is the preferred substitute when the user wants another native terminal already attached to the same project context.

### Container model

- One detached container per project root by default.
- Shared-root reuse is opt-in, not the default.
- `osic down` should only affect the current project container.
- The container lifecycle must be decoupled from any visible GUI shell window.
- The detached container should use a keepalive command such as `sleep infinity`, not rely on `top`, `htop`, or a user-held terminal session.

### Project mapping

- The wrapper resolves a project root and mounts it to `/foss/designs`.
- Root resolution order is:
  1. `--root` or `--shared-root`
  2. deepest already-managed root containing the current directory
  3. git top-level
  4. nearest ancestor with `.designinit`
  5. current directory
- This model must allow course zips or cloned repos to work from arbitrary locations on disk.

### Environment handling

- Existing project `.designinit` should be honored.
- If `.designinit` is missing, the wrapper should infer a PDK when possible.
- If inference is inconclusive, the wrapper should fall back to `sky130A` and warn.
- Generated fallback environment files must live in wrapper-managed state, not inside user course repos.

## Command-surface requirements

- Required top-level commands:
  - `doctor`
  - `up`
  - `down`
  - `down --all`
  - `ps`
  - `enter`
  - `activate`
  - `deactivate`
  - `shell`
  - `term`
- The wrapper should also ship ergonomic help surfaces:
  - command help
  - man page
  - shell completion

## Shim behavior requirements

- Inside an activated shell, `make` must be shimmed so unmodified Makefiles work.
- Selected EDA tool names should also be shimmed.
- The implementation should prefer PATH-based shims over editing project files.

## Current implementation notes

- The repo is currently macOS-first.
- Docker Desktop and XQuartz are expected.
- GUI vs headless routing uses heuristics today and may need refinement later.
- The current implementation has been CLI-smoke-tested more thoroughly than GUI paths.
