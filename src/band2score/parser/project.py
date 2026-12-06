"""Select one recognized binary ProjectData without extracting archive members."""

from contextlib import ExitStack
from pathlib import Path, PurePosixPath, PureWindowsPath
import stat
import zipfile

MAGIC = bytes.fromhex("2347c0ab")


def candidate(parts):
    return bool(parts) and parts[-1].lower() == "projectdata" and (
        len(parts) == 1 or (len(parts) == 3 and parts[0] == "Alternatives")
    )


def directory_entries(root):
    entries = {}
    for path in (*root.glob("*"), *root.glob("Alternatives/*/*")):
        relative = path.relative_to(root)
        if candidate(relative.parts):
            if not path.resolve().is_relative_to(root.resolve()):
                raise ValueError(f"ProjectData points outside package: {relative}")
            if path.is_file():
                entries[relative.as_posix()] = path
    return entries


def archive_entries(archive):
    entries = {}
    roots = set()
    for member in archive.infolist():
        name = member.orig_filename
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or "\\" in name
                or PureWindowsPath(name).drive or "\x00" in name
                or stat.S_ISLNK(member.external_attr >> 16)):
            raise ValueError(f"Unsafe ZIP member: {name!r}")
        if member.is_dir() or "__MACOSX" in path.parts:
            continue
        parts = path.parts
        package = next((i for i, part in enumerate(parts) if part.lower().endswith(".band")), None)
        root = parts[:package + 1] if package is not None else ()
        relative = parts[len(root):]
        if candidate(relative):
            key = "/".join(relative)
            roots.add(root)
            if len(roots) > 1:
                raise ValueError("Ambiguous ZIP: multiple project roots")
            if key in entries:
                raise ValueError(f"Duplicate ProjectData path: {key}")
            entries[key] = member
    return entries


def load_project(path, *, with_metadata=False):
    with ExitStack() as stack:
        if path.is_dir():
            entries = directory_entries(path)
            open_member = lambda entry: entry.open("rb")
        else:
            archive = stack.enter_context(zipfile.ZipFile(path))
            entries = archive_entries(archive)
            open_member = archive.open

        signatures = {}
        for name in sorted(entries):
            with open_member(entries[name]) as stream:
                signatures[name] = stream.read(4).hex()
        recognized = [name for name, prefix in signatures.items() if prefix == MAGIC.hex()]
        if len(recognized) != 1:
            raise ValueError(f"Expected one recognized binary ProjectData, found {recognized}; "
                             f"candidate signatures: {signatures}")
        selected = recognized[0]
        entry = entries[selected]
        with open_member(entry) as stream:
            result = selected, signatures, stream.read()
        if not with_metadata:
            return result
        plist_name = str(PurePosixPath(selected).with_name("MetaData.plist"))
        metadata = None
        if path.is_dir():
            sibling = path / plist_name
            if not sibling.resolve().is_relative_to(path.resolve()):
                raise ValueError("Metadata points outside package")
            if sibling.is_file():
                metadata = sibling.read_bytes()
        else:
            sibling = PurePosixPath(entry.filename).with_name("MetaData.plist")
            matches = [item for item in archive.infolist() if PurePosixPath(item.filename) == sibling]
            if len(matches) > 1:
                raise ValueError("Ambiguous metadata path in ZIP")
            if matches:
                metadata = archive.read(matches[0])
        return *result, plist_name, metadata
