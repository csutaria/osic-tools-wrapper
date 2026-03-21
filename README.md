# osic-wrapper

Host-native wrapper for `IIC-OSIC-TOOLS` on macOS.

## Intended workflow

1. Put `bin` on your `PATH`.
2. From a project directory, run `osic up`.
3. Enter an activated shell with `osic enter`.
4. Run `make`, `ngspice`, `klayout`, and other shimmed tools as if they were local.

The wrapper keeps one detached container per project root by default and only uses XQuartz for commands that are likely to need GUI support.
