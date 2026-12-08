"""Blixo: open-source 2D thermal bridge and heat transfer analysis."""

__version__ = "0.2.0"

try:  # the installer build writes _build.py with its run number, so every installer has its own version
    from ._build import BUILD as _BUILD
    __version__ = f"{__version__}.{_BUILD}"
except ImportError:
    pass
