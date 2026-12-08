# fbforge/fbforge/fingerprint.py
from .persona import build as _build
from .persona import summary_text as _summary_text


def build_fingerprint(cfg, account=None):
    return _build(cfg, account)


def summary(fp):
    return _summary_text(fp)
