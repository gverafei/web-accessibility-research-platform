"""A11yHarness experimental workflow. No provider or acquisition on import."""

VERSION = '1.0.0'

from .drawing_markup import install as _keep_drawings

_keep_drawings()
