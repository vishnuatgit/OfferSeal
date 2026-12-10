"""HireProof: proof that a job or internship offer is real.

import hireproof
report = hireproof.check_text("...")    # also check_file(...) and verify(...); see hireproof.api
shortlist = hireproof.screen_cvs(["cv1.pdf", "cv2.docx"], jd="...")    # for employers
"""

__version__ = "0.1.0.dev0"
__all__ = ["__version__", "check_file", "check_text", "screen_cvs", "verify"]


def __getattr__(name: str):
    # Loaded on first use, so `import hireproof` stays light for the CLI and the web app.
    if name in ("check_text", "check_file", "verify", "screen_cvs"):
        from hireproof import api

        return getattr(api, name)
    raise AttributeError(f"module 'hireproof' has no attribute {name!r}")
