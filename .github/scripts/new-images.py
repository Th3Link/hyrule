#!/usr/bin/env python3
"""Print the images that are in the new rendering but not in the old one."""
import pathlib
import re
import sys


def images(directory):
    text = "\n".join(f.read_text() for f in pathlib.Path(directory).glob("*.yaml"))
    return set(re.findall(r"^\s*(?:- )?image: ['\"]?([^\s'\"{]+[:@][^\s'\"]+)['\"]?$", text, re.M))


print("\n".join(sorted(images(sys.argv[2]) - images(sys.argv[1]))))
