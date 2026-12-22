"""Android binary XML (AXML) decoder.

Android ships ``AndroidManifest.xml`` and most ``res/**/*.xml`` files compiled into
the binary resource chunk format. This module decodes that format into a real DOM
and re-serialises readable XML. It is a from-scratch implementation of the
``ResChunk`` layout used by ``frameworks/base/libs/androidfw``.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

from ..errors import ErrorCode, LabError

# chunk types
RES_STRING_POOL_TYPE = 0x0001
RES_XML_TYPE = 0x0003
RES_XML_START_NAMESPACE_TYPE = 0x0100
RES_XML_END_NAMESPACE_TYPE = 0x0101
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_END_ELEMENT_TYPE = 0x0103
RES_XML_CDATA_TYPE = 0x0104
RES_XML_RESOURCE_MAP_TYPE = 0x0180

# Res_value data types
TYPE_NULL = 0x00
TYPE_REFERENCE = 0x01
TYPE_ATTRIBUTE = 0x02
TYPE_STRING = 0x03
TYPE_FLOAT = 0x04
TYPE_DIMENSION = 0x05
TYPE_FRACTION = 0x06
TYPE_DYNAMIC_REFERENCE = 0x07
TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11
TYPE_INT_BOOLEAN = 0x12
TYPE_INT_COLOR_ARGB8 = 0x1C
TYPE_INT_COLOR_RGB4 = 0x1D
TYPE_INT_COLOR_RGB8 = 0x1E
TYPE_INT_COLOR_ARGB4 = 0x1F

ANDROID_NS = "http://schemas.android.com/apk/res/android"

_DIMENSION_UNITS = ["px", "dip", "sp", "pt", "in", "mm"]
_FRACTION_UNITS = ["%", "%p"]


@dataclass
class XmlAttr:
    namespace: str | None
    name: str
    raw_value: str | None
    value_type: int
    data: int
    value: str
    resource_id: int = 0

    @property
    def qualified_name(self) -> str:
        if self.namespace == ANDROID_NS:
            return f"android:{self.name}"
        if self.namespace:
            return f"{self.namespace}:{self.name}"
        return self.name


@dataclass
class XmlNode:
    tag: str
    namespace: str | None = None
    attributes: list[XmlAttr] = field(default_factory=list)
    children: list["XmlNode"] = field(default_factory=list)
    text: str = ""
    line: int = 0

    def attr(self, name: str, namespace: str | None = ANDROID_NS) -> str | None:
        for a in self.attributes:
            if a.name == name and (namespace is None or a.namespace == namespace):
                return a.value
        return None

    def attr_obj(self, name: str, namespace: str | None = ANDROID_NS) -> XmlAttr | None:
        for a in self.attributes:
            if a.name == name and (namespace is None or a.namespace == namespace):
                return a
        return None

    def find(self, tag: str) -> "XmlNode | None":
        for c in self.children:
            if c.tag == tag:
                return c
        return None

    def findall(self, tag: str) -> list["XmlNode"]:
        return [c for c in self.children if c.tag == tag]

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.size = len(data)

    def u8(self, off: int) -> int:
        if off < 0 or off + 1 > self.size:
            raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Truncated binary XML.")
        return self.data[off]

    def u16(self, off: int) -> int:
        if off < 0 or off + 2 > self.size:
            raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Truncated binary XML.")
        return struct.unpack_from("<H", self.data, off)[0]

    def u32(self, off: int) -> int:
        if off < 0 or off + 4 > self.size:
            raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Truncated binary XML.")
        return struct.unpack_from("<I", self.data, off)[0]

    def i32(self, off: int) -> int:
        if off < 0 or off + 4 > self.size:
            raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Truncated binary XML.")
        return struct.unpack_from("<i", self.data, off)[0]

    def chunk_header(self, off: int) -> tuple[int, int, int]:
        return self.u16(off), self.u16(off + 2), self.u32(off + 4)


class StringPool:
    """RES_STRING_POOL_TYPE with UTF-8 and UTF-16 variants."""

    def __init__(self, reader: _Reader, offset: int):
        self.strings: list[str] = []
        _type, header_size, chunk_size = reader.chunk_header(offset)
        if header_size < 28:
            raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Malformed string pool header.")
        count = reader.u32(offset + 8)
        style_count = reader.u32(offset + 12)
        flags = reader.u32(offset + 16)
        strings_start = reader.u32(offset + 20)
        is_utf8 = bool(flags & 0x100)
        end = min(offset + chunk_size, reader.size)
        offsets_base = offset + header_size
        base = offset + strings_start
        for i in range(count):
            try:
                str_off = reader.u32(offsets_base + i * 4)
            except LabError:
                break
            pos = base + str_off
            if pos >= end:
                self.strings.append("")
                continue
            try:
                self.strings.append(self._read_string(reader, pos, end, is_utf8))
            except LabError:
                self.strings.append("")
        self.style_count = style_count

    @staticmethod
    def _read_string(reader: _Reader, pos: int, end: int, is_utf8: bool) -> str:
        if is_utf8:
            b0 = reader.u8(pos)
            if b0 & 0x80:
                _chars = ((b0 & 0x7F) << 8) | reader.u8(pos + 1)
                pos += 2
            else:
                _chars = b0
                pos += 1
            b0 = reader.u8(pos)
            if b0 & 0x80:
                byte_len = ((b0 & 0x7F) << 8) | reader.u8(pos + 1)
                pos += 2
            else:
                byte_len = b0
                pos += 1
            raw = reader.data[pos:min(pos + byte_len, end)]
            return raw.decode("utf-8", "replace")
        u0 = reader.u16(pos)
        if u0 & 0x8000:
            chars = ((u0 & 0x7FFF) << 16) | reader.u16(pos + 2)
            pos += 4
        else:
            chars = u0
            pos += 2
        raw = reader.data[pos:min(pos + chars * 2, end)]
        return raw.decode("utf-16-le", "replace")

    def get(self, index: int) -> str | None:
        if index == 0xFFFFFFFF or index < 0 or index >= len(self.strings):
            return None
        return self.strings[index]


def _format_dimension(value: int) -> str:
    unit = value & 0xF
    mantissa = value >> 4
    unit_name = _DIMENSION_UNITS[unit] if unit < len(_DIMENSION_UNITS) else "px"
    return f"{mantissa}{unit_name}"


def _format_fraction(value: int) -> str:
    unit = value & 0xF
    mantissa = value >> 4
    unit_name = _FRACTION_UNITS[unit] if unit < len(_FRACTION_UNITS) else "%"
    return f"{mantissa * 100 // 0x100 if False else mantissa}{unit_name}"


def format_value(value_type: int, data: int, pool: StringPool | None) -> str:
    if value_type == TYPE_NULL:
        return ""
    if value_type in (TYPE_REFERENCE, TYPE_DYNAMIC_REFERENCE):
        return f"@ref/0x{data:08x}"
    if value_type == TYPE_ATTRIBUTE:
        return f"?attr/0x{data:08x}"
    if value_type == TYPE_STRING:
        if pool is not None:
            s = pool.get(data)
            if s is not None:
                return s
        return f"@string_pool/{data}"
    if value_type == TYPE_FLOAT:
        return repr(struct.unpack("<f", struct.pack("<I", data))[0])
    if value_type == TYPE_DIMENSION:
        return _format_dimension(data)
    if value_type == TYPE_FRACTION:
        return _format_fraction(data)
    if value_type == TYPE_INT_DEC:
        return str(struct.unpack("<i", struct.pack("<I", data))[0])
    if value_type == TYPE_INT_HEX:
        return f"0x{data:x}"
    if value_type == TYPE_INT_BOOLEAN:
        return "true" if data else "false"
    if value_type in (TYPE_INT_COLOR_ARGB8, TYPE_INT_COLOR_RGB4, TYPE_INT_COLOR_RGB8, TYPE_INT_COLOR_ARGB4):
        return f"#{data:08x}"
    return str(data)


class AxmlDocument:
    def __init__(self) -> None:
        self.root: XmlNode | None = None
        self.namespaces: dict[str, str] = {}
        self.string_pool: StringPool | None = None
        self.resource_ids: list[int] = []

    # ---------------------------------------------------------------- serialising
    def to_xml(self) -> str:
        if self.root is None:
            return ""
        lines = ['<?xml version="1.0" encoding="utf-8"?>']
        if self.namespaces:
            for prefix, uri in self.namespaces.items():
                lines[0] = lines[0]
            attrs = " ".join(
                f'xmlns:{p}="{_escape_attr(u)}"' if p else f'xmlns="{_escape_attr(u)}"'
                for p, u in self.namespaces.items()
            )
            lines = ['<?xml version="1.0" encoding="utf-8"?>', f"<!-- namespaces: {attrs} -->"]
        self._emit(self.root, 0, lines)
        return "\n".join(lines) + "\n"

    def _emit(self, node: XmlNode, depth: int, out: list[str]) -> None:
        pad = "  " * depth
        attr_txt = "".join(f' {a.qualified_name}="{_escape_attr(a.value)}"' for a in node.attributes)
        if node.children or node.text:
            out.append(f"{pad}<{node.tag}{attr_txt}>")
            if node.text:
                out.append(f"{pad}  {_escape_text(node.text)}")
            for child in node.children:
                self._emit(child, depth + 1, out)
            out.append(f"{pad}</{node.tag}>")
        else:
            out.append(f"{pad}<{node.tag}{attr_txt}/>")


def _escape_text(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _escape_attr(s: str) -> str:
    return _escape_text(s).replace('"', "&quot;").replace("\n", "&#10;")


def is_binary_xml(data: bytes) -> bool:
    return len(data) >= 8 and struct.unpack_from("<H", data, 0)[0] == RES_XML_TYPE


def parse_axml(data: bytes) -> AxmlDocument:
    """Decode a binary XML document. Raises LabError(MANIFEST_UNPARSEABLE) on garbage."""
    if not data:
        raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Empty binary XML document.")
    if len(data) < 8:
        raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Binary XML shorter than its header.")
    reader = _Reader(data)
    doc = AxmlDocument()
    file_type, header_size, file_size = reader.chunk_header(0)
    if file_type != RES_XML_TYPE:
        raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, f"Not a binary XML file (type 0x{file_type:04x}).")
    limit = min(file_size, len(data)) if file_size else len(data)
    if header_size < 8:
        header_size = 8
    offset = header_size
    stack: list[XmlNode] = []
    ns_stack: list[tuple[str, str]] = []
    pending_text: str = ""
    guard = 0
    while offset + 8 <= limit:
        guard += 1
        if guard > 2_000_000:
            raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Binary XML has too many chunks.")
        try:
            ctype, chdr, csize = reader.chunk_header(offset)
        except LabError:
            break
        if csize <= 0 or offset + csize > limit:
            # Tolerate a wrong declared size by clamping to the file (seen in the wild).
            csize = max(8, min(limit - offset, csize if csize > 0 else limit - offset))
        if ctype == RES_STRING_POOL_TYPE:
            doc.string_pool = StringPool(reader, offset)
        elif ctype == RES_XML_RESOURCE_MAP_TYPE:
            n = (csize - chdr) // 4
            doc.resource_ids = [reader.u32(offset + chdr + i * 4) for i in range(max(0, n))]
        elif ctype in (RES_XML_START_NAMESPACE_TYPE, RES_XML_END_NAMESPACE_TYPE):
            ext = offset + chdr
            prefix_idx = reader.u32(ext)
            uri_idx = reader.u32(ext + 4)
            prefix = doc.string_pool.get(prefix_idx) if doc.string_pool else None
            uri = doc.string_pool.get(uri_idx) if doc.string_pool else None
            if ctype == RES_XML_START_NAMESPACE_TYPE and uri:
                doc.namespaces[prefix or ""] = uri
                ns_stack.append((prefix or "", uri))
            elif ns_stack:
                ns_stack.pop()
        elif ctype == RES_XML_START_ELEMENT_TYPE:
            node = _read_start_element(reader, doc, offset, chdr)
            if stack:
                stack[-1].children.append(node)
                if pending_text.strip():
                    stack[-1].text = pending_text.strip()
                    pending_text = ""
            else:
                doc.root = node
            stack.append(node)
        elif ctype == RES_XML_END_ELEMENT_TYPE:
            if stack:
                node = stack.pop()
                if pending_text.strip() and node is not None:
                    node.text = pending_text.strip()
                    pending_text = ""
        elif ctype == RES_XML_CDATA_TYPE:
            ext = offset + chdr
            idx = reader.u32(ext)
            if doc.string_pool:
                pending_text += doc.string_pool.get(idx) or ""
        offset += csize
    if doc.root is None:
        raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Binary XML contains no root element.")
    return doc


def _read_start_element(reader: _Reader, doc: AxmlDocument, offset: int, chdr: int) -> XmlNode:
    pool = doc.string_pool
    ext = offset + chdr
    line = reader.u32(offset + 8)
    ns_idx = reader.u32(ext)
    name_idx = reader.u32(ext + 4)
    attr_start = reader.u16(ext + 8)
    attr_size = reader.u16(ext + 10)
    attr_count = reader.u16(ext + 12)
    tag = (pool.get(name_idx) if pool else None) or "unknown"
    ns = pool.get(ns_idx) if pool else None
    node = XmlNode(tag=tag, namespace=ns, line=line)
    if attr_size <= 0:
        attr_size = 20
    base = ext + attr_start
    for i in range(attr_count):
        a_off = base + i * attr_size
        if a_off + 20 > reader.size:
            break
        a_ns_idx = reader.u32(a_off)
        a_name_idx = reader.u32(a_off + 4)
        raw_idx = reader.u32(a_off + 8)
        v_size = reader.u16(a_off + 12)
        v_type = reader.u8(a_off + 15)
        v_data = reader.u32(a_off + 16)
        a_ns = pool.get(a_ns_idx) if pool else None
        a_name = (pool.get(a_name_idx) if pool else None) or f"attr{i}"
        raw_value = pool.get(raw_idx) if pool else None
        res_id = doc.resource_ids[i] if i < len(doc.resource_ids) else 0
        if v_type == TYPE_STRING and raw_value is not None:
            value = raw_value
        else:
            value = format_value(v_type, v_data, pool)
        if raw_value is not None and v_type == TYPE_STRING:
            value = raw_value
        node.attributes.append(
            XmlAttr(
                namespace=a_ns,
                name=a_name,
                raw_value=raw_value,
                value_type=v_type,
                data=v_data,
                value=value,
                resource_id=res_id,
            )
        )
    return node


def parse_axml_file(path) -> AxmlDocument:
    with open(path, "rb") as fh:
        return parse_axml(fh.read())
