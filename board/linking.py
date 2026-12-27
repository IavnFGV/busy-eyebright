"""Folders of projects: a project is known by the name of its folder inside `projects`, and the person may link others to it or move it.

A link says only where a project lies. Nothing on the disk is moved or deleted, and what was spent is not written anew:
a folder the project has left stays its second name, so its chats and their money stay with it. Python 3.8+, no packages.
"""
import ntpath
import os
import posixpath
import re
import threading
import time
from functools import lru_cache

import keeping
import mark
import showing
import starting
import texts

MISTAKE = 3600          # seconds: a folder left so soon was a wrong one, and the project does not keep it as its second name


@lru_cache(8192)
def flat(path):
    """One spelling of a folder, with a separator at the end: what lies inside begins with it."""
    way = ntpath if re.match(r"[A-Za-z]:", path) else posixpath
    return way.normcase(way.normpath(path)).rstrip("\\/") + way.sep


def whole(folder):
    """The name of the project whose main folder this is, or None."""
    main = starting.root(folder)
    return mark.folder(folder) if main and flat(main) == flat(folder) else None


def settle(path, places, near=showing.settled, make=False):
    """The place and the folder the person has written, or a refusal. Only a folder that is there, on this computer or in its Linux.
    make: the last folder of the path may be missing, then it is made."""
    path = path.strip().strip('"').strip()
    inside = re.match(r"[\\/]{2}wsl(?:\$|\.localhost)[\\/]+([^\\/]+)(.*)$", path, re.I)
    if inside:                  # as Windows shows a folder of Linux
        path = "/" + inside[2].replace("\\", "/").lstrip("/")
    if re.search(r"[\x00-\x1f]", path) or path.startswith(("//", "\\\\")):
        raise texts.Refusal("board.folder_wrong")
    for place in places:
        if place.proc:
            if not path.startswith("/") or "\\" in path or ":" in path or inside and place.name.lower() != inside[1].lower():
                continue
            folder, home = posixpath.normpath(path), place.linux_home()
        elif os.name == "nt":
            if not re.match(r"[A-Za-z]:[\\/]", path):
                continue
            folder, home = ntpath.normpath(path[0].upper() + path[1:]), str(place.home)
            if not near(folder):        # a disk of another computer, or a link to it
                continue
        elif os.path.isabs(path):
            folder, home = os.path.normpath(path), str(place.home)
        else:
            continue
        real = place.real(folder)
        fresh = make and not os.path.exists(real)
        if fresh and not os.path.isdir(os.path.dirname(real)):
            raise texts.Refusal("board.folder_no_parent", folder=(posixpath if place.proc else os.path).dirname(folder))
        if fresh or os.path.isdir(real):
            if flat(home).startswith(flat(folder)) or re.fullmatch(r"[A-Za-z]:\\|/", folder):
                raise texts.Refusal("board.folder_wide")
            if fresh:
                try:
                    if os.name == "nt" and re.search(r'[<>:"|?*]|[. ]$', os.path.basename(real)):       # a colon would make a hidden stream of a file
                        raise OSError(os.path.basename(real))
                    os.mkdir(real)
                except OSError as error:
                    raise texts.Refusal("board.folder_not_made", error=error) from None
            return place, folder
    raise texts.Refusal("board.folder_wrong")


class Links:
    """{project: [{place, folder, at, old}]}; at: when it was linked, old: the project has moved away from there.
    The project "" holds folders without a project: chats may begin there, and any project may take them."""

    def __init__(self, file):
        self.file, self.lock, self.lost = file, threading.Lock(), None
        try:
            kept = keeping.read(file, dict)
        except OSError as error:
            kept, self.lost = {}, error         # nothing is written over what could not be read
        good = lambda link: isinstance(link, dict) and isinstance(link.get("place"), str) and isinstance(link.get("folder"), str)
        self.set({key: [link for link in links if good(link)] for key, links in kept.items() if isinstance(links, list)})

    def set(self, all):
        self.all = {key: links for key, links in all.items() if links}
        self.names = {whole(link["folder"]): key for key, links in self.all.items() for link in links if whole(link["folder"]) not in (None, key)}

    def keep(self, all):
        if self.lost:
            raise texts.Refusal("board.not_saved", error=self.lost)
        keeping.write(self.file, {key: links for key, links in all.items() if links})
        self.set(all)

    def at(self, place, folder):
        """(project, link) of this very folder."""
        return next(((key, link) for key, links in self.all.items() for link in links if link["place"] == place and flat(link["folder"]) == flat(folder)), (None, None))

    def find(self, place, path):
        """(project, link) of the closest linked folder around a path."""
        if not self.all or not path:
            return None, None
        main, best = starting.root(path), (None, None)
        least = len(flat(main)) if main else 0          # a folder with many projects in it does not take them all
        for key, links in self.all.items():
            for link in links:
                size = len(flat(link["folder"]))
                if link["place"] == place and size >= least and flat(path).startswith(flat(link["folder"])):
                    best, least = (key, link), size
        return best

    def whose(self, place, path, name):
        """The project of a path; name: what it is called without the links."""
        return self.find(place, path)[0] or self.names.get(name, name)

    def counted(self, place, path, name):
        """The name for the history of spending. A main folder keeps its own one there and is read as a second name, so a link can be taken back."""
        key, link = self.find(place, path)
        return key if key and not whole(link["folder"]) else name

    def add(self, key, place, folder, instead=None, title=lambda name: name):
        """instead: (place, folder) the project leaves."""
        owner, link = self.at(place, folder)
        name = whole(folder)
        if owner and owner != key or name not in (None, key) and (name in self.all or self.names.get(name, key) != key):
            raise texts.Refusal("board.folder_taken", project=title(owner or self.names.get(name, name)))
        links = [x for x in self.all.get(key, []) if x is not link]
        if instead and (instead[0] != place or flat(instead[1]) != flat(folder)):
            left = self.at(*instead)[1]
            links = [x for x in links if x is not left]
            if not left or time.time() - left.get("at", 0) > MISTAKE:
                links.append({"place": instead[0], "folder": instead[1], "old": True})
        links.append({"place": place, "folder": folder, "at": link["at"] if link and not link.get("old") and "at" in link else time.time()})
        free = [x for x in self.all.get("", []) if x is not link]
        self.keep({**self.all, "": free, key: links})

    def drop(self, key, place, folder):
        self.keep({**self.all, key: [x for x in self.all.get(key, []) if not (x["place"] == place and flat(x["folder"]) == flat(folder))]})
