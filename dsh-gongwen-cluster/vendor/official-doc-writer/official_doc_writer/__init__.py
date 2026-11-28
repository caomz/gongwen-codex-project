"""Optimized from the user-supplied official-doc-writer v1.0.0."""
__version__ = "2.0.1+outcome.1"
from .model import InputError, prepare_document

def build_document(*args, **kwargs):
    from .generator import build_document as implementation
    return implementation(*args, **kwargs)

def generate_document(*args, **kwargs):
    from .generator import generate_document as implementation
    return implementation(*args, **kwargs)

__all__ = ["InputError", "prepare_document", "build_document", "generate_document", "__version__"]
