# Automated Testing for osic-tools-wrapper

The automated testing setup spans isolated Python logic verification to end-to-end integration with the underlying Docker environment. The `Makefile` at the repository root orchestrates both.

## Test Structure

### 1. `make test-unit`
- **Runner**: `pytest`
- **Location**: `tests/test_cli.py`
- **Purpose**: Fast functional logic tests for wrapper path handling, parser features, and heuristics. Requires zero backend dependencies or active Docker daemons.

#### Tested Functions
- **`nearest_designinit_ancestor()`**: Validates scanning upwards from the project structure to detect `.designinit` properly.
- **`deepest_managed_root()`**: Validates reading the local `registry.json` and matching the deepest parent project accurately.
- **`command_needs_gui()`**: Validates the routing heuristics that decide if a command should enable XQuartz forwarding (e.g., `make check` is headless, while `make sim` requires GUI).
- **`detect_pdk()`**: Validates reading a subset of files in a directory to heuristicically map files to their implied PDK defaults (e.g., `sky130A`, `gf180mcu`).

### 2. `make test-e2e`
- **Runner**: Custom Bash Script
- **Location**: `tests/test_e2e.sh`
- **Purpose**: Exercises the physical container lifecycle, validating that shims correctly penetrate into the Docker image, map paths, map variables, and respect argument overrides.
- **Tested Workflows**:
  - Validates `osic up` starts a true Docker container mapped to a synthetic workspace.
  - Validates `osic ps` indexes the new dummy project correctly.
  - Validates `osic doctor` accurately surfaces the underlying Docker image metadata.
  - Verifies the `OSIC_TAG` override is capable of substituting parts of the container name safely.
  - Dispatches `osic __shim make check` down to the container namespace using bash injection and verifies local Makefile stdout is correctly returned to the host wrapper terminal.
  - Cleans up state appropriately via `osic down`.

### Running All Tests

To run the entire suite ensuring both pure-logic regression and backend-Docker compatibility:
```bash
make test
```
