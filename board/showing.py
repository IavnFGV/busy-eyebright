"""Files that a chat speaks of, shown by a click: pages, pictures and texts, each in the program the person has chosen for it. Python 3.8+, no packages.

A path comes from the words of an agent, so nothing in it is trusted: never a program, never another computer.
"""
import ntpath
import os
import posixpath
import re

import mark
import texts

ODD = re.compile(r'[\x00-\x1f<>"|?*]')


def fixed(drive):
    """Whether a letter is a disk of this computer: a letter may also stand for a folder of another one."""
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(drive) in (2, 3, 5, 6)


def settled(path, near=fixed, link=os.readlink):
    """Where a path really leads, step by step, so that no link takes it to another computer. None when it does, or when it goes in a circle."""
    if not ntpath.splitdrive(path)[0]:
        return None
    turns = 0
    here, left = "", [path]
    while left:
        part = left.pop()
        if ntpath.isabs(part) or ntpath.splitdrive(part)[0] or part.startswith("\\"):
            part = ntpath.normpath(part)
            if not re.match(r"[A-Za-z]:\\", part) or not near(part[:3]):
                return None
            here = part[:3]
            left += [p for p in reversed(part[3:].split("\\")) if p]
            continue
        if ":" in part or ODD.search(part):         # a second stream of a file, or a name that cannot be
            return None
        step = ntpath.join(here, part)
        try:
            to = link(step)
        except (OSError, ValueError):       # not a link
            here = step
            continue
        to = re.sub(r"^\\\\\?\\(?=[A-Za-z]:\\)", "", to)
        if to.startswith("\\\\?\\Volume{"):         # a disk without a letter
            here = step
            continue
        turns += 1
        if turns > 30:
            return None
        # One absolute path is walked anew from its drive, the rest of the old one follows.
        left.append(ntpath.normpath(ntpath.join(here, to)))
    return here


def where(path, folder, place, near=fixed, link=os.readlink):
    """The file as this computer opens it, or None when it must not be asked for."""
    folder = str(folder or "")
    if path.startswith("~/"):
        path = (place.linux_home() if place.proc else str(place.home)) + path[1:]
    if place.proc:              # a Linux inside Windows
        if not folder.startswith("/"):
            folder = "/"
        path = "/" + posixpath.normpath(posixpath.join(folder, path)).lstrip("/")
        disk = re.match(r"/mnt/([a-z])/(.+)$", path)
        if "\\" in path or ":" in path or ODD.search(path):         # Windows would take these for steps of its own
            return None
        if not disk:
            return place.real(path.replace("/", "\\"))
        path = f"{disk[1].upper()}:\\{disk[2]}"
    else:
        path = re.sub(r"^/([A-Za-z])/", lambda m: m[1].upper() + ":/", path)          # as Git Bash writes it
    return settled(ntpath.normpath(ntpath.join(folder, path)), near, link)


def find(path, folders, place, there=os.path.isfile, **how):
    """The first of the folders that has the file, or a refusal in words."""
    if not mark.SHOWN.search(path):
        raise texts.Refusal("board.not_shown")
    for folder in folders:
        file = where(path, folder, place, **how)
        if file and mark.SHOWN.search(file) and there(file):
            return file
    raise texts.Refusal("board.no_file", file=path[:200])
