VERSION = "0.9.26"


def _commit() -> str:
    """The git commit this build came from: written into the update file by
    tools/release.py build (core/update.build) as BUILD. Empty when running
    from a source tree without one."""
    import os
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "BUILD")) as f:
            return f.read().strip()[:20]
    except OSError:
        return ""


COMMIT = _commit()
