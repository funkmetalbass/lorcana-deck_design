"""pytest support: each test/test_*.py runs as one pytest item.

The suites are scripts (module-level code, a done() that exits 0 or 1), so
pytest must not import them. pyproject.toml sets python_files so pytest's own
collector skips them, and this hook collects each file as a single item that
runs it in a subprocess and passes when it exits 0:

    pytest test/                 # every suite
    pytest test/ -k set1         # some of them
    pytest test/ -n 4            # in parallel, with pytest-xdist

For everything (the suites plus the golden checks) use tools/run_tests.py.
"""
import os
import subprocess
import sys

import pytest


def pytest_collect_file(parent, file_path):
    if file_path.suffix == ".py" and file_path.name.startswith("test_"):
        return SuiteFile.from_parent(parent, path=file_path)
    return None


class SuiteFile(pytest.File):
    def collect(self):
        yield SuiteItem.from_parent(self, name=self.path.stem)


class SuiteFailed(Exception):
    pass


class SuiteItem(pytest.Item):
    def runtest(self):
        env = dict(os.environ)
        p = subprocess.run([sys.executable, str(self.path)], capture_output=True,
                           text=True, env=env)
        self.add_report_section("call", "output", p.stdout + p.stderr)
        if p.returncode != 0:
            raise SuiteFailed(p.stdout[-4000:] + p.stderr[-4000:])

    def repr_failure(self, excinfo):
        if isinstance(excinfo.value, SuiteFailed):
            return f"{self.path.name} exited non-zero:\n{excinfo.value}"
        return super().repr_failure(excinfo)

    def reportinfo(self):
        return self.path, 0, f"suite {self.path.name}"
