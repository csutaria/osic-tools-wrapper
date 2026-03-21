# osic-wrapper

Host-native wrapper for `IIC-OSIC-TOOLS` on macOS.

## Install

Add [bin/osic](/Users/cyrus/repositories/osic-wrapper/bin/osic) to your `PATH`.

```zsh
export PATH="$HOME/repositories/osic-wrapper/bin:$PATH"
```

## Intended workflow

1. From a project directory, run `osic up`.
2. Enter an activated shell with `osic enter`.
3. Run `make`, `ngspice`, `klayout`, and other shimmed tools as if they were local.

The wrapper keeps one detached container per project root by default and only uses XQuartz for commands that are likely to need GUI support.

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

`osic enter` is the main explicit activation path. It starts a new local `zsh` with shimmed commands active for the current project. `exit` returns you to the normal host shell.

If you want in-place activation instead, use:

```zsh
eval "$(osic activate)"
```

and later:

```zsh
eval "$(osic deactivate)"
```

## Completion

### zsh

The wrapper ships with a static zsh completion file at [share/zsh/site-functions/_osic](/Users/cyrus/repositories/osic-wrapper/share/zsh/site-functions/_osic).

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

The wrapper also ships with a bash completion file at [share/bash-completion/completions/osic](/Users/cyrus/repositories/osic-wrapper/share/bash-completion/completions/osic).

```bash
source "$HOME/repositories/osic-wrapper/share/bash-completion/completions/osic"
```

## Man page

The bundled man page lives at [share/man/man1/osic.1](/Users/cyrus/repositories/osic-wrapper/share/man/man1/osic.1).

```zsh
osic man
osic man --path
```

If you prefer to wire it into your shell environment permanently, add the repo man directory to `MANPATH`.
