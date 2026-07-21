from __future__ import annotations

import shutil
from pathlib import Path

import pytest

requires_syft = pytest.mark.skipif(shutil.which("syft") is None, reason="syft not installed")
requires_npm = pytest.mark.skipif(shutil.which("npm") is None, reason="npm not installed")

SAMPLE_UV_LOCK = """\
version = 1
revision = 3
requires-python = ">=3.13"

[[package]]
name = "click"
version = "8.4.2"
source = { registry = "https://pypi.org/simple" }
dependencies = [
    { name = "colorama", marker = "sys_platform == 'win32'" },
]

[[package]]
name = "colorama"
version = "0.4.6"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "pytest"
version = "8.0.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "sample-app"
version = "0.1.0"
source = { editable = "." }
dependencies = [
    { name = "click" },
]

[package.dev-dependencies]
dev = [
    { name = "pytest" },
]

[package.metadata]
requires-dist = [{ name = "click", specifier = ">=8.4.2" }]
"""

SAMPLE_PYPROJECT = """\
[project]
name = "sample-app"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
    "click>=8.4.2",
]
"""


@pytest.fixture
def sample_lockfile(tmp_path: Path) -> Path:
    path = tmp_path / "uv.lock"
    path.write_text(SAMPLE_UV_LOCK)
    return path


@pytest.fixture
def sample_pyproject(tmp_path: Path) -> Path:
    path = tmp_path / "pyproject.toml"
    path.write_text(SAMPLE_PYPROJECT)
    return path


NODE_PACKAGE_JSON = """\
{
  "name": "sample-node-app",
  "version": "1.0.0",
  "dependencies": {
    "lodash": "^4.17.21"
  }
}
"""

NODE_PACKAGE_LOCK_JSON = """\
{
  "name": "sample-node-app",
  "version": "1.0.0",
  "lockfileVersion": 3,
  "requires": true,
  "packages": {
    "": {
      "name": "sample-node-app",
      "version": "1.0.0",
      "dependencies": {
        "lodash": "^4.17.21"
      }
    },
    "node_modules/lodash": {
      "version": "4.17.21",
      "resolved": "https://registry.npmjs.org/lodash/-/lodash-4.17.21.tgz"
    }
  }
}
"""


@pytest.fixture
def sample_node_project(tmp_path: Path) -> Path:
    project = tmp_path / "node-project"
    project.mkdir()
    (project / "package.json").write_text(NODE_PACKAGE_JSON)
    (project / "package-lock.json").write_text(NODE_PACKAGE_LOCK_JSON)
    return project


def write_node_lockfile(dir_path: Path, *, lodash_version: str = "4.17.21") -> None:
    (dir_path / "package.json").write_text(NODE_PACKAGE_JSON)
    (dir_path / "package-lock.json").write_text(
        NODE_PACKAGE_LOCK_JSON.replace("4.17.21", lodash_version)
    )
