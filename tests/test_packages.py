import os

import pytest
from test_asink import calls_into, home  # noqa: F401, home is a fixture

from asink import paths, source


def error_of(run, *args):
    with pytest.raises(ValueError) as error:
        run(*args)
    return "\n".join(source.problems_in(error.value))


# Where a package may be: paths.py.


NETWORK = [
    r"\\server\share", "//server/share", r"\/server/share", r"/\server\share", r"\\?\C:\x", r"\\.\pipe\x", "//?/C:/x", "//./pipe/x", r"\??\C:\x", "/??/C:/x", r"\\?\UNC\server\share",
    "C:name", "c:", "C:..\\x",
]


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("path", NETWORK)
def test_a_network_path_is_refused_by_its_text_on_every_system(tmp_path, path, windows):
    # A project is shared, so what's refused on one system is refused on all. Only the text is looked at: S3.
    with calls_into(tmp_path) as opened:
        assert "is a network or device path" in error_of(paths.folder_outside, tmp_path / "project", path, windows)
    assert opened == []


@pytest.mark.parametrize("path", ["../one:x", "~/one:two/x", "../a/b:$DATA"])
def test_a_colon_in_a_name_is_refused_on_windows_which_can_read_the_name_without_it(tmp_path, path):
    assert "is a network or device path" in error_of(paths.folder_outside, tmp_path, path, True)
    assert paths.folder_outside(tmp_path, path, False).name == path.rpartition("/")[2]


def test_a_path_is_from_the_projects_folder_or_your_home_folder(home):
    root = home / "dev/shop"
    assert paths.folder_outside(root, "../my-agents") == home / "dev/my-agents"
    assert paths.folder_outside(root, "~/my-agents") == home / "my-agents"
    assert paths.folder_outside(root, "~") == home
    assert paths.folder_outside(root, str(home / "x")) == home / "x"


@pytest.mark.skipif(os.name != "nt", reason="needs Windows' own paths")
def test_a_drive_is_fine_on_windows(tmp_path):
    assert str(paths.folder_outside(tmp_path, r"D:\agents")) == r"D:\agents"
    assert str(paths.folder_outside(tmp_path, "D:/agents")) == r"D:\agents"
