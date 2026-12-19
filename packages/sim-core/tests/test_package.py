import sim_core


def test_version_is_exposed() -> None:
    assert sim_core.__version__ == "0.1.0"
