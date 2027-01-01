"""Explains why a Hailo-8, Hailo-10H or UGen300 does not work. Unofficial, not affiliated with ASUS or Hailo."""
__version__ = '0.3.1'

from .engine import Diagnosis, diagnose

__all__ = ['Diagnosis', '__version__', 'diagnose']
