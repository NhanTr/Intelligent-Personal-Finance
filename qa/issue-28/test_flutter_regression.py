"""Compatibility entry point; current requirements and tests live in qa/e2e."""

from qa.e2e.conftest import browser  # noqa: F401
from qa.e2e.test_flutter_regression import *  # noqa: F401,F403
