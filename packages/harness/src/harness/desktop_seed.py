"""Write a desktop task's starting files, while its image is built."""

import subprocess
import sys

from harness.desktop_files import tree_archive
from harness.desktop_tasks import FILE_TASKS

if __name__ == "__main__":
    task, folder = sys.argv[1:]
    subprocess.run(
        ["tar", "-xpf", "-", "-C", folder],
        input=tree_archive(FILE_TASKS[task].start),
        check=True,
    )
