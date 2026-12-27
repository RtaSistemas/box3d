"""
core/titles.py — Game titles for the spine
============================================
Titles come from the cover's file name, or from a names list when the files
carry short names such as ``kof98``.  Pure logic; ``core.pipeline`` opens the list.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import PurePosixPath
from typing import BinaryIO
from xml.etree import ElementTree


def title_from_stem(stem: str) -> str:
    """
    Turn a file name into a game title.

    ``Legend of Zelda, The - Oracle (USA) [!]`` → ``The Legend of Zelda - Oracle``.
    LaunchBox adds the number of the picture, ``-01``, to the name of the game.
    """
    return _clean(re.sub(r"(?<=\S)-0[1-9]$", "", stem).replace("_", " "))


def read_names(stream: BinaryIO) -> dict[str, str]:
    """
    Read a names list and return ``{lower-case file stem: title}``.

    Two formats, told apart by their content:

    * MAME / FinalBurn Neo DAT or ``mame -listxml``:
      ``<game|machine name="kof98"><description>…``
    * EmulationStation ``gamelist.xml``: ``<game><path>./kof98.zip</path><name>…``;
      the names of its images count too, because covers often come from there.

    Raises ValueError when *stream* is neither.
    """
    names:  dict[str, str] = {}
    images: dict[str, str] = {}
    try:
        for _, element in ElementTree.iterparse(stream):
            if element.tag not in ("game", "machine"):
                continue
            if short := element.get("name"):
                _add(names, short, element.findtext("description"))
            else:
                title = element.findtext("name")
                _add(names, _stem(element.findtext("path")), title)
                for tag in ("image", "thumbnail"):
                    _add(images, _stem(element.findtext(tag)), title)
            element.clear()   # a full MAME list is close to 300 MB
    except ElementTree.ParseError as exc:
        raise ValueError(f"not a valid XML file ({exc})") from exc
    if not names:
        raise ValueError("no game names found; expected a gamelist.xml or a MAME DAT in XML format")
    return images | names


def _add(names: dict[str, str], key: str, title: str | None) -> None:
    if key and title and title.strip():
        # "Name / Name in another region": the first one is enough for a spine.
        names.setdefault(key.lower(), _clean(title, first_of_many=True))


def _stem(path: str | None) -> str:
    return PurePosixPath((path or "").strip().replace("\\", "/")).stem


def _clean(text: str, first_of_many: bool = False) -> str:
    # macOS stores accents as separate characters, which fonts do not combine.
    name  = unicodedata.normalize("NFC", text)
    title = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", name)
    if first_of_many:
        title = title.split(" / ")[0]
    title = re.sub(r"^(.+?), (The|An|A)(?=\s*$|\s+-)", r"\2 \1", title, flags=re.IGNORECASE)
    return " ".join(title.split()) or " ".join(name.split())
