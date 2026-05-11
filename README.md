# osic-tools-wrapper

Host-native-like wrapper for [`IIC-OSIC-TOOLS`](https://github.com/iic-jku/iic-osic-tools) on macOS.

`osic-tools-wrapper` is meant to hide the brittle parts of the stock `IIC-OSIC-TOOLS` macOS workflow:

- fixed `~/eda` assumptions
- manual container lifecycle
- GUI sessions tied to a Linux shell window
- the friction of switching between host-native editing and containerized tools

The wrapper keeps the upstream container image, but changes how you use it:

- one detached container per project root by default
- native macOS terminal and editor as the primary interface
- explicit activation with `osic enter`
- unchanged host-side `make` and selected EDA tool names forwarded through Docker shims
- XQuartz only when a GUI-capable command is launched

*Vibe-coded so far*

## Current status

The wrapper is usable now for the main workflow:

- `osic up`, `osic down`, `osic ps`
- `osic enter`, `osic activate`, `osic deactivate`
- `osic help`, `osic man`, `osic completion`
- shimmed `make`, `ngspice`, `klayout`, `magic`, `xschem`, and several other tools inside an activated shell

See [docs/STATUS.md](docs/STATUS.md) for the implementation plan, current state, verification notes, and open gaps.

## Install

```zsh
export PATH="$HOME/repositories/osic-wrapper/bin:$PATH"
```

The repo ships additional shell assets:

- zsh completion: [share/zsh/site-functions/_osic](share/zsh/site-functions/_osic)
- bash completion: [share/bash-completion/completions/osic](share/bash-completion/completions/osic)
- man page: [share/man/man1/osic.1](share/man/man1/osic.1)

## Quick start

From a project directory:

```zsh
osic up
osic enter
make check
```

From that activated shell, run host-looking commands normally:

```zsh
make sim
ngspice ci.spice
klayout -e
```

The wrapper resolves the project root, starts or reuses the detached container, activates the local shell, and forwards shimmed tools into the container.

## Intended workflow

1. `cd` into a lesson or project directory anywhere on disk.
2. Run `osic up`.
3. Run `osic enter`.
4. Use `make`, `ngspice`, `klayout`, and other shimmed commands as if they were local.
5. Exit the subshell when done.
6. Stop the project container later with `osic down`.

`osic enter` is the default explicit activation path. It starts a new local `zsh` with shimmed commands active for the current project. `exit` returns you to the normal host shell.

If you want in-place activation instead, use:

```zsh
eval "$(osic activate)"
```

and later:

```zsh
eval "$(osic deactivate)"
```

## Project root resolution

The wrapper resolves the active root in this order:

1. `--root` or `--shared-root`
2. deepest already-managed root containing the current directory
3. git top-level
4. nearest ancestor containing `.designinit`
5. current directory

That lets you unzip course content anywhere and still use the same wrapper flow.

## Customizing the Container Image

By default, the wrapper uses the upstream `hpretl/iic-osic-tools:latest` image. You can override this per-project when running `osic up`, `osic enter`, or `osic activate`:

```zsh
osic up --tag 2025.07
osic up --image custom/my-osic-tools:experimental
```

You can also use environment variables (`OSIC_IMAGE` or `OSIC_TAG`). The wrapper will remember your choice for the project and seamlessly recreate the container if you decide to change it later.

## Main commands

```text
osic doctor
osic up
osic down
osic ps
osic enter
osic activate
osic help enter
osic completion zsh
osic man
```

Short command guide:

- `osic doctor`: inspect resolved root, Docker state, fallback `.designinit`, and GUI prerequisites
- `osic up`: create or reuse the detached project container
- `osic down`: stop the current project container
- `osic down --all`: stop every managed project container
- `osic ps`: list managed projects and current status
- `osic enter`: open a new activated local shell
- `osic shell`: open a shell directly inside the container
- `osic term`: open a new macOS Terminal window and run `osic enter` there
- `osic help <command>`: show help for one command
- `osic man`: open the bundled man page
- `osic completion zsh|bash`: print completion text or use `--path` to get the installed file path

## Completion

### zsh

The wrapper ships with a static zsh completion file at [share/zsh/site-functions/_osic](share/zsh/site-functions/_osic).

```zsh
fpath=("$HOME/repositories/osic-wrapper/share/zsh/site-functions" $fpath)
autoload -Uz compinit
compinit
```

You can also inspect the generated text directly:

```zsh
osic completion zsh
osic completion zsh --path
```

### bash

The wrapper also ships with a bash completion file at [share/bash-completion/completions/osic](share/bash-completion/completions/osic).

```bash
source "$HOME/repositories/osic-wrapper/share/bash-completion/completions/osic"
```

## Man page

The bundled man page lives at [share/man/man1/osic.1](share/man/man1/osic.1).

```zsh
osic man
osic man --path
```

If you prefer to wire it into your shell environment permanently, add the repo man directory to `MANPATH`.

## Repo layout

```text
bin/osic                         entry point
src/osic_wrapper/cli.py         main command logic
src/osic_wrapper/shims/         shimmed tool names used inside activated shells
src/osic_wrapper/templates/     fallback .designinit templates
share/zsh/site-functions/_osic  zsh completion
share/bash-completion/...       bash completion
share/man/man1/osic.1           man page
docs/STATUS.md                  implementation plan and current-state notes
```

## Notes

- The current implementation is macOS-oriented and assumes Docker Desktop plus XQuartz.
- GUI commands are inferred heuristically. For example, `make check` stays headless, while `make sim` is treated as GUI-capable.
- A generated fallback `.designinit` is used when a project does not provide one.
