import glob
import os
import shutil
from typing import Literal

import nox

# Define common tags for session organization
TEST_TAG = "test"
LINT_TAG = "lint"
FORMAT_TAG = "format"
DOCS_TAG = "docs"
CLEAN_TAG = "clean"

# The docs dependencies (Sphinx 9.2+ and Docutils 0.23+) require Python 3.13+,
# so every session that installs the docs group runs on Python 3.13.
DOCS_PYTHON = "3.13"

nox.options.sessions = ["lint", "format", "types", "test"]

# ==================== CHECKS ====================


@nox.session(venv_backend="uv", tags=[LINT_TAG, FORMAT_TAG, TEST_TAG])
def check(session: nox.Session) -> None:
    """Run all checks (lint, formatting, type checking)."""
    session.run("uv", "run", "pre-commit", "run", "--all-files", *session.posargs)


@nox.session(venv_backend="uv", tags=[LINT_TAG])
def lint(session: nox.Session) -> None:
    """Check code with ruff linter."""
    session.notify("check", posargs=["lint"])


@nox.session(venv_backend="uv", tags=[FORMAT_TAG])
def format(session: nox.Session) -> None:
    """Format code with ruff."""
    session.notify("check", posargs=["format"])


@nox.session(venv_backend="uv", tags=[TEST_TAG])
def types(session: nox.Session) -> None:
    """Run static type checking."""
    session.notify("check", posargs=["types"])


@nox.session(venv_backend="uv")
def fix(session: nox.Session) -> None:
    """Fix formatting and linting"""
    _run_install(session, groups=["dev"])
    session.run("ruff", "check", "--fix")
    session.run("ruff", "format")


# ==================== TESTS ====================


@nox.session(
    venv_backend="uv",
    tags=[TEST_TAG],
    python=["3.11", "3.12", "3.13", "3.14", "3.15"],
)
def test(session: nox.Session) -> None:
    """Run tests with pytest across Python 3.11-3.15."""
    _run_install(session)
    session.run("pytest", *session.posargs)


@nox.session(venv_backend="uv", tags=[TEST_TAG])
def doctest(session: nox.Session) -> None:
    """Run both doctests in Python modules and documentation files."""
    session.notify("doctest_docstrings")
    session.notify("doctest_docs")


@nox.session(venv_backend="uv", tags=[TEST_TAG], python=DOCS_PYTHON)
def doctest_docstrings(session: nox.Session) -> None:
    """Run doctests in Python modules (docstrings)."""
    _run_install(session, groups=["main", "dev", "docs"])
    session.run("pytest", "--doctest-modules", "src/tagkit/", *session.posargs)


@nox.session(venv_backend="uv", tags=[TEST_TAG], python=DOCS_PYTHON)
def doctest_docs(session: nox.Session) -> None:
    """Run doctests in documentation files."""
    _run_install(session, groups=["main", "dev", "docs"])
    session.run(
        "sphinx-build",
        "-b",
        "doctest",
        "docs/source",
        "docs/build/doctest",
        *session.posargs,
    )


@nox.session(
    venv_backend="uv",
    tags=[TEST_TAG],
    python=["3.11", "3.12", "3.13", "3.14", "3.15"],
)
def coverage(session: nox.Session) -> None:
    """Run tests with coverage reporting."""
    _run_install(session)
    session.run(
        "pytest",
        "--cov=src/tagkit",
        "--cov-branch",
        *session.posargs,
    )
    print("Coverage HTML report: file://htmlcov/index.html")


# Fail-under matches the Codecov patch target in codecov.yml.
DIFF_COVER_FAIL_UNDER = 90


@nox.session(name="diff-coverage", venv_backend="uv", tags=[TEST_TAG])
def diff_coverage(session: nox.Session) -> None:
    """Run tests with coverage and fail if the diff is under the patch target.

    Skipped in CI, where Codecov is the gate. Locally, compare against
    ``origin/main`` by default, or ``DIFF_COVER_COMPARE_BRANCH``. Posargs
    are forwarded to pytest.
    """
    if os.environ.get("CI"):
        session.skip("Codecov enforces the patch target in CI")
    _run_install(session)
    compare_branch = os.environ.get("DIFF_COVER_COMPARE_BRANCH", "origin/main")
    session.run(
        "pytest",
        "--cov=src/tagkit",
        "--cov-branch",
        "--cov-report=xml:coverage.xml",
        *session.posargs,
    )
    session.run(
        "diff-cover",
        "coverage.xml",
        f"--compare-branch={compare_branch}",
        f"--fail-under={DIFF_COVER_FAIL_UNDER}",
    )


# ==================== DOCUMENTATION ====================


@nox.session(venv_backend="uv", tags=[DOCS_TAG], python=DOCS_PYTHON)
def docs(session: nox.Session) -> None:
    """Build the documentation."""
    _run_install(session, groups=["main", "docs"])
    session.chdir("docs")
    session.run("sphinx-build", "-b", "html", "source", "build/html", *session.posargs)
    print("Documentation built.")


@nox.session(venv_backend="uv", tags=[DOCS_TAG], python=DOCS_PYTHON)
def livedocs(session: nox.Session) -> None:
    """Sphinx autobuild"""
    _run_install(session, groups=["docs"])
    session.run(
        "sphinx-autobuild",
        "docs/source",
        "docs/build/html",
        *session.posargs,
    )


# ==================== CLEAN ====================


@nox.session(venv_backend="uv", python=False, tags=[CLEAN_TAG])
def clean(session: nox.Session) -> None:
    """Clean up build artifacts."""
    patterns = [
        ".pytest_cache",
        ".ruff_cache",
        "htmlcov",
        "*.egg-info",
        "dist",
        "build",
        ".coverage",
        "coverage.xml",
    ]

    for pattern in patterns:
        for path in (
            p
            for p in [*glob.glob(pattern), *glob.glob(f"**/{pattern}", recursive=True)]
            if os.path.exists(p)
        ):
            try:
                if os.path.isfile(path):
                    os.unlink(path)
                else:
                    shutil.rmtree(path)
                session.log(f"Removed: {path}")
            except Exception as e:
                session.error(f"Error removing {path}: {e}")

    # Clean docs build directory
    docs_build = os.path.join("docs", "build")
    if os.path.exists(docs_build):
        shutil.rmtree(docs_build)
        session.log(f"Removed: {docs_build}")


def _run_install(
    session: nox.Session, groups: list[Literal["main", "dev", "docs"]] = ["main", "dev"]
) -> None:
    cmd = ["uv", "sync"]
    if isinstance(session.python, str):
        cmd.extend(["--python", session.python])
    group_arg = "--group" if "main" in groups else "--only-group"
    if "dev" in groups:
        cmd.append(f"{group_arg}=dev")
    if "docs" in groups:
        cmd.append(f"{group_arg}=docs")
    session.run_install(
        *cmd,
        env={"UV_PROJECT_ENVIRONMENT": session.virtualenv.location},
    )
