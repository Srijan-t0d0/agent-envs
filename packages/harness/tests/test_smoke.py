import harness


# Catch packaging/import regressions without requiring a browser, container or model service.
def test_imports() -> None:
    assert harness.__doc__ is not None
