from pathlib import Path

from osic_wrapper.cli import (command_needs_gui, deepest_managed_root,
                              detect_pdk, nearest_designinit_ancestor)


def test_nearest_designinit_ancestor(tmp_path):
    # Setup test directory structure
    root = tmp_path / "project_root"
    nested = root / "src" / "deep"
    nested.mkdir(parents=True)

    # Should be None initially
    assert nearest_designinit_ancestor(nested) is None

    # Add .designinit at root
    (root / ".designinit").touch()
    assert nearest_designinit_ancestor(nested) == root
    assert nearest_designinit_ancestor(root) == root


def test_deepest_managed_root():
    registry = {
        "/tmp/eda/user": {"shared_root": False},
        "/tmp/eda/user/course": {"shared_root": False},
    }

    assert (
        str(deepest_managed_root(Path("/tmp/eda/user/course/lesson1"), registry))
        == "/tmp/eda/user/course"
    )
    assert deepest_managed_root(Path("/foo/bar"), registry) is None


def test_command_needs_gui():
    assert command_needs_gui("klayout", []) is True
    assert command_needs_gui("ngspice", []) is True
    assert command_needs_gui("ngspice", ["-b"]) is False
    assert command_needs_gui("ngspice", ["--batch"]) is False

    assert command_needs_gui("make", ["sim"]) is True
    assert command_needs_gui("make", ["check"]) is False
    assert command_needs_gui("make", []) is True


def test_detect_pdk(tmp_path):
    root = tmp_path / "course"
    root.mkdir()

    # No markers
    assert detect_pdk(root) is None

    # Add sky130 marker
    (root / "magic.rc").write_text("use sky130A magic files")
    assert detect_pdk(root) == "sky130A"

    # Add gf180 marker (should catch it because it's longer/higher priority or just present)
    # Actually detect_pdk stops at first find if it matches one of the files
    (root / "magic.rc").unlink()
    (root / "gf.sh").write_text("export PDK=gf180mcuD")
    assert detect_pdk(root) == "gf180mcuD"
