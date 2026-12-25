"""A package on purpose.

Without this file, pytest's importlib mode names these modules `platform.tests.*`,
and the empty `platform` package it creates shadows Python's own `platform` module.
"""
