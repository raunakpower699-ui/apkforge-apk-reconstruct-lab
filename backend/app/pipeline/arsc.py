"""Android ``resources.arsc`` decoder.

The resource table is what lets a reconstruction turn ``@0x7f040000`` back into
``string/app_name`` and its actual value. This module parses the chunk tree:
global string pool -> packages -> type specs -> type chunks -> entries.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

from ..errors import ErrorCode, LabError
from .axml import StringPool, _Reader, format_value

RES_TABLE_TYPE = 0x0002
RES_TABLE_PACKAGE_TYPE = 0x0200
RES_TABLE_TYPE_TYPE = 0x0201
RES_TABLE_TYPE_SPEC_TYPE = 0x0202
RES_TABLE_LIBRARY_TYPE = 0x0203

FLAG_SPARSE = 0x01
FLAG_OFFSET16 = 0x02

ENTRY_FLAG_COMPLEX = 0x0001
ENTRY_FLAG_COMPACT = 0x0008


@dataclass
class ResValue:
    config: str
    value: str
    is_complex: bool = False
    data_type: int = 0
    data: int = 0
    children: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class ResEntry:
    res_id: int
    type_name: str
    name: str
    values: list[ResValue] = field(default_factory=list)

    @property
    def full_name(self) -> str:
        return f"{self.type_name}/{self.name}"

    @property
    def default_value(self) -> str | None:
        for v in self.values:
            if v.config == "":
                return v.value
        return self.values[0].value if self.values else None


@dataclass
class ResPackage:
    id: int
    name: str
    type_names: dict[int, str] = field(default_factory=dict)
    entries: dict[int, ResEntry] = field(default_factory=dict)

    @property
    def entry_count(self) -> int:
        return len(self.entries)


def _config_label(reader: _Reader, offset: int) -> str:
    """Short, human-readable config qualifier ("" means the default configuration)."""
    try:
        size = reader.u32(offset)
    except LabError:
        return ""
    if size < 4:
        return ""
    parts: list[str] = []
    try:
        mcc = reader.u16(offset + 4)
        mnc = reader.u16(offset + 6)
        lang = reader.data[offset + 8:offset + 10]
        country = reader.data[offset + 10:offset + 12]
        orientation = reader.u8(offset + 12)
        density = reader.u16(offset + 14)
        sdk = reader.u16(offset + 24) if size >= 26 else 0
        if mcc:
            parts.append(f"mcc{mcc}")
        if mnc:
            parts.append(f"mnc{mnc}")
        if lang and lang[0]:
            parts.append(lang.decode("ascii", "replace").strip("\x00"))
        if country and country[0]:
            parts.append(f"r{country.decode('ascii', 'replace').strip(chr(0))}")
        if orientation == 1:
            parts.append("port")
        elif orientation == 2:
            parts.append("land")
        density_names = {120: "ldpi", 160: "mdpi", 213: "tvdpi", 240: "hdpi", 320: "xhdpi", 480: "xxhdpi", 640: "xxxhdpi"}
        if density:
            parts.append(density_names.get(density, f"{density}dpi"))
        if sdk:
            parts.append(f"v{sdk}")
    except LabError:
        pass
    return "-".join(parts)


class ResourceTable:
    def __init__(self) -> None:
        self.global_pool: StringPool | None = None
        self.packages: list[ResPackage] = []
        self._by_name: dict[str, int] | None = None

    # ------------------------------------------------------------------ lookups
    def resolve(self, res_id: int) -> ResEntry | None:
        pkg_id = (res_id >> 24) & 0xFF
        for pkg in self.packages:
            if pkg.id == pkg_id:
                return pkg.entries.get(res_id)
        return None

    def resolve_name(self, res_id: int) -> str | None:
        entry = self.resolve(res_id)
        return entry.full_name if entry else None

    def resolve_by_name(self, full_name: str) -> str | None:
        """Look up ``string/app_name`` when only the rewritten name survives."""
        if self._by_name is None:
            index: dict[str, int] = {}
            for pkg in self.packages:
                for res_id, entry in pkg.entries.items():
                    index.setdefault(entry.full_name, res_id)
            self._by_name = index
        res_id = self._by_name.get(full_name)
        return None if res_id is None else self.resolve_value(res_id)

    def resolve_value(self, res_id: int, depth: int = 0) -> str | None:
        if depth > 8:
            return None
        entry = self.resolve(res_id)
        if entry is None:
            return None
        value = entry.default_value
        if value and value.startswith("@ref/0x"):
            try:
                inner = int(value[7:], 16)
            except ValueError:
                return value
            if inner == res_id:
                return value
            resolved = self.resolve_value(inner, depth + 1)
            return resolved if resolved is not None else value
        return value

    def to_dict(self, limit: int = 5000) -> dict:
        return {
            "packages": [
                {
                    "id": pkg.id,
                    "name": pkg.name,
                    "type_count": len(pkg.type_names),
                    "entry_count": pkg.entry_count,
                    "entries": [
                        {
                            "id": f"0x{rid:08x}",
                            "name": e.full_name,
                            "default": e.default_value,
                            "configs": [v.config for v in e.values],
                        }
                        for rid, e in list(sorted(pkg.entries.items()))[:limit]
                    ],
                }
                for pkg in self.packages
            ]
        }


def parse_arsc(data: bytes) -> ResourceTable:
    if len(data) < 12:
        raise LabError(ErrorCode.RESOURCES_UNPARSEABLE, "resources.arsc is shorter than its header.")
    reader = _Reader(data)
    ctype, header_size, total_size = reader.chunk_header(0)
    if ctype != RES_TABLE_TYPE:
        raise LabError(ErrorCode.RESOURCES_UNPARSEABLE, f"Not a resource table (type 0x{ctype:04x}).")
    table = ResourceTable()
    limit = min(total_size or len(data), len(data))
    offset = header_size if header_size >= 12 else 12
    while offset + 8 <= limit:
        try:
            ptype, pheader, psize = reader.chunk_header(offset)
        except LabError:
            break
        if psize <= 0 or offset + psize > limit:
            psize = max(8, min(limit - offset, psize if psize > 0 else limit - offset))
        if ptype == 0x0001:  # global string pool
            table.global_pool = StringPool(reader, offset)
        elif ptype == RES_TABLE_PACKAGE_TYPE:
            try:
                table.packages.append(_parse_package(reader, table, offset, pheader, psize))
            except LabError:
                continue
        offset += psize
    if not table.packages:
        raise LabError(ErrorCode.RESOURCES_UNPARSEABLE, "Resource table contains no packages.")
    return table


def _parse_package(reader: _Reader, table: ResourceTable, offset: int, header_size: int, chunk_size: int) -> ResPackage:
    pkg_id = reader.u32(offset + 8)
    raw_name = reader.data[offset + 12:offset + 12 + 256]
    name = raw_name.decode("utf-16-le", "replace").split("\x00")[0]
    type_strings_off = reader.u32(offset + 268)
    _last_type = reader.u32(offset + 272)
    key_strings_off = reader.u32(offset + 276)
    pkg = ResPackage(id=pkg_id, name=name)
    if type_strings_off:
        try:
            type_pool = StringPool(reader, offset + type_strings_off)
            # The canonical layout keeps an empty string at index 0 so that the pool
            # index equals the type id. Some packers (and apktool output) omit it, in
            # which case type ids are one-based into the pool.
            base = 0 if (type_pool.strings and type_pool.strings[0] == "") else 1
            for i, tn in enumerate(type_pool.strings):
                if tn:
                    pkg.type_names[i + base] = tn
        except LabError:
            pass
    key_pool = None
    if key_strings_off:
        try:
            key_pool = StringPool(reader, offset + key_strings_off)
        except LabError:
            key_pool = None

    end = offset + chunk_size
    child = offset + header_size
    while child + 8 <= end:
        try:
            ctype, chdr, csize = reader.chunk_header(child)
        except LabError:
            break
        if csize <= 0 or child + csize > end:
            csize = max(8, min(end - child, csize if csize > 0 else end - child))
        if ctype == RES_TABLE_TYPE_TYPE:
            try:
                _parse_type_chunk(reader, table, pkg, key_pool, child, chdr, csize)
            except LabError:
                pass
        child += csize
    return pkg


def _parse_type_chunk(reader: _Reader, table: ResourceTable, pkg: ResPackage, key_pool: StringPool | None,
                      offset: int, header_size: int, chunk_size: int) -> None:
    type_id = reader.u8(offset + 8)
    flags = reader.u8(offset + 9)
    entry_count = reader.u32(offset + 12)
    entries_start = reader.u32(offset + 16)
    config = _config_label(reader, offset + 20)
    type_name = pkg.type_names.get(type_id, f"type{type_id}")
    offsets_base = offset + header_size
    entries_base = offset + entries_start
    end = offset + chunk_size

    pairs: list[tuple[int, int]] = []
    if flags & FLAG_SPARSE:
        for i in range(entry_count):
            p = offsets_base + i * 4
            if p + 4 > end:
                break
            idx = reader.u16(p)
            off = reader.u16(p + 2) * 4
            pairs.append((idx, off))
    elif flags & FLAG_OFFSET16:
        for i in range(entry_count):
            p = offsets_base + i * 2
            if p + 2 > end:
                break
            raw = reader.u16(p)
            if raw == 0xFFFF:
                continue
            pairs.append((i, raw * 4))
    else:
        for i in range(entry_count):
            p = offsets_base + i * 4
            if p + 4 > end:
                break
            raw = reader.u32(p)
            if raw == 0xFFFFFFFF:
                continue
            pairs.append((i, raw))

    for entry_index, entry_offset in pairs:
        pos = entries_base + entry_offset
        if pos + 8 > end:
            continue
        try:
            entry_size = reader.u16(pos)
            entry_flags = reader.u16(pos + 2)
            key_index = reader.u32(pos + 4)
        except LabError:
            continue
        res_id = (pkg.id << 24) | (type_id << 16) | (entry_index & 0xFFFF)
        key_name = key_pool.get(key_index) if key_pool else None
        name = key_name or f"entry_{entry_index:04x}"
        entry = pkg.entries.get(res_id)
        if entry is None:
            entry = ResEntry(res_id=res_id, type_name=type_name, name=name)
            pkg.entries[res_id] = entry
        if entry_flags & ENTRY_FLAG_COMPACT:
            value_size = (entry_flags >> 8) & 0xFF
            data_type = entry_size & 0xFF
            data = reader.u32(pos + 4)
            entry.values.append(
                ResValue(config=config, value=format_value(data_type, data, table.global_pool),
                         data_type=data_type, data=data)
            )
            continue
        if entry_flags & ENTRY_FLAG_COMPLEX:
            if pos + entry_size + 8 > end:
                continue
            parent = reader.u32(pos + entry_size)
            count = reader.u32(pos + entry_size + 4)
            children: list[tuple[str, str]] = []
            map_pos = pos + entry_size + 8
            for _ in range(min(count, 4096)):
                if map_pos + 12 > end:
                    break
                map_name = reader.u32(map_pos)
                m_type = reader.u8(map_pos + 7)
                m_data = reader.u32(map_pos + 8)
                child_name = table.resolve_name(map_name) if map_name else None
                children.append((child_name or f"0x{map_name:08x}", format_value(m_type, m_data, table.global_pool)))
                map_pos += 12
            entry.values.append(
                ResValue(config=config, value=f"complex({parent:#x})", is_complex=True, children=children)
            )
            continue
        value_pos = pos + entry_size
        if value_pos + 8 > end:
            continue
        v_type = reader.u8(value_pos + 3)
        v_data = reader.u32(value_pos + 4)
        entry.values.append(
            ResValue(config=config, value=format_value(v_type, v_data, table.global_pool),
                     data_type=v_type, data=v_data)
        )


def parse_arsc_file(path) -> ResourceTable:
    with open(path, "rb") as fh:
        return parse_arsc(fh.read())


def parse_arsc_bytes(data: bytes) -> ResourceTable:
    return parse_arsc(data)
