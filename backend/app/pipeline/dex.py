"""Dalvik Executable (DEX) parser.

Reads the header, string/type/proto/field/method tables and the class definitions
with their ``class_data_item`` payloads, so a reconstruction can list real class
names, supertypes, interfaces, method signatures and fields straight from bytecode
containers -- without needing a JVM on the host.
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field

from ..errors import ErrorCode, LabError

DEX_MAGIC_PREFIX = b"dex\n"
NO_INDEX = 0xFFFFFFFF

ACCESS_FLAGS = [
    (0x0001, "public"), (0x0002, "private"), (0x0004, "protected"), (0x0008, "static"),
    (0x0010, "final"), (0x0020, "synchronized"), (0x0040, "volatile"), (0x0080, "transient"),
    (0x0100, "native"), (0x0200, "interface"), (0x0400, "abstract"), (0x0800, "strictfp"),
    (0x1000, "synthetic"), (0x2000, "annotation"), (0x4000, "enum"),
]


@dataclass
class DexField:
    name: str
    type: str
    access_flags: int
    static: bool = False

    @property
    def modifiers(self) -> str:
        return " ".join(n for bit, n in ACCESS_FLAGS if self.access_flags & bit)


@dataclass
class DexMethod:
    name: str
    return_type: str
    parameters: list[str]
    access_flags: int
    has_code: bool = False
    direct: bool = True

    @property
    def modifiers(self) -> str:
        return " ".join(n for bit, n in ACCESS_FLAGS if self.access_flags & bit)

    @property
    def signature(self) -> str:
        params = ", ".join(java_type(p) for p in self.parameters) or ""
        return f"{java_type(self.return_type)} {self.name}({params})"


@dataclass
class DexClass:
    descriptor: str
    access_flags: int
    superclass: str | None
    interfaces: list[str] = field(default_factory=list)
    source_file: str | None = None
    fields: list[DexField] = field(default_factory=list)
    methods: list[DexMethod] = field(default_factory=list)
    annotations_off: int = 0

    @property
    def package(self) -> str:
        inner = self.descriptor
        if inner.startswith("L"):
            inner = inner[1:]
        if inner.endswith(";"):
            inner = inner[:-1]
        if "/" not in inner:
            return ""
        return inner.rsplit("/", 1)[0].replace("/", ".")

    @property
    def simple_name(self) -> str:
        return self.descriptor.rsplit("/", 1)[-1].rsplit(";", 1)[0].split("$")[-1]

    @property
    def binary_name(self) -> str:
        return self.descriptor.strip("L;").replace("/", ".")

    @property
    def modifiers(self) -> str:
        return " ".join(n for bit, n in ACCESS_FLAGS if self.access_flags & bit)

    @property
    def kind(self) -> str:
        if self.access_flags & 0x0200:
            return "interface"
        if self.access_flags & 0x4000:
            return "enum"
        if self.access_flags & 0x2000:
            return "annotation"
        return "class"


@dataclass
class DexFile:
    path: str
    sha256: str
    version: str
    size: int
    strings: list[str]
    classes: list[DexClass]

    @property
    def class_count(self) -> int:
        return len(self.classes)

    @property
    def method_count(self) -> int:
        return sum(len(c.methods) for c in self.classes)

    @property
    def field_count(self) -> int:
        return sum(len(c.fields) for c in self.classes)

    def packages(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for c in self.classes:
            out[c.package] = out.get(c.package, 0) + 1
        return out


PRIMITIVES = {
    "V": "void", "Z": "boolean", "B": "byte", "S": "short", "C": "char",
    "I": "int", "J": "long", "F": "float", "D": "double",
}


def java_type(descriptor: str) -> str:
    """Turn a DEX type descriptor into a Java-ish type name."""
    if not descriptor:
        return "void"
    dims = 0
    while descriptor.startswith("["):
        dims += 1
        descriptor = descriptor[1:]
    if descriptor in PRIMITIVES:
        base = PRIMITIVES[descriptor]
    elif descriptor.startswith("L") and descriptor.endswith(";"):
        base = descriptor[1:-1].replace("/", ".")
    else:
        base = descriptor
    return base + "[]" * dims


class _Buf:
    __slots__ = ("data", "size")

    def __init__(self, data: bytes):
        self.data = data
        self.size = len(data)

    def u8(self, off: int) -> int:
        if off + 1 > self.size:
            raise LabError(ErrorCode.DEX_UNPARSEABLE, "DEX read past end of file.")
        return self.data[off]

    def u16(self, off: int) -> int:
        if off + 2 > self.size:
            raise LabError(ErrorCode.DEX_UNPARSEABLE, "DEX read past end of file.")
        return struct.unpack_from("<H", self.data, off)[0]

    def u32(self, off: int) -> int:
        if off + 4 > self.size:
            raise LabError(ErrorCode.DEX_UNPARSEABLE, "DEX read past end of file.")
        return struct.unpack_from("<I", self.data, off)[0]

    def uleb(self, off: int) -> tuple[int, int]:
        result = 0
        shift = 0
        while True:
            if off >= self.size:
                raise LabError(ErrorCode.DEX_UNPARSEABLE, "Truncated ULEB128 in DEX.")
            b = self.data[off]
            off += 1
            result |= (b & 0x7F) << shift
            if not (b & 0x80):
                return result, off
            shift += 7
            if shift > 35:
                raise LabError(ErrorCode.DEX_UNPARSEABLE, "Invalid ULEB128 in DEX.")

    def string_at(self, off: int) -> str:
        _chars, pos = self.uleb(off)
        end = self.data.find(b"\x00", pos)
        if end < 0:
            end = self.size
        raw = self.data[pos:end]
        # DEX strings are Modified UTF-8: NUL is encoded as C0 80.
        return raw.replace(b"\xc0\x80", b"\x00").decode("utf-8", "replace")


def parse_dex(data: bytes, path: str = "classes.dex") -> DexFile:
    if len(data) < 0x70 or not data.startswith(DEX_MAGIC_PREFIX):
        raise LabError(ErrorCode.DEX_UNPARSEABLE, f"{path} is not a DEX file.")
    buf = _Buf(data)
    version = data[4:7].decode("ascii", "replace")
    declared_size = buf.u32(0x20)
    if declared_size and declared_size > len(data):
        raise LabError(ErrorCode.DEX_UNPARSEABLE, f"{path} is truncated ({declared_size} > {len(data)} bytes).")
    header_size = buf.u32(0x24)
    if header_size < 0x70:
        raise LabError(ErrorCode.DEX_UNPARSEABLE, f"{path} has an invalid header size.")

    string_ids_size = buf.u32(0x38)
    string_ids_off = buf.u32(0x3C)
    type_ids_size = buf.u32(0x40)
    type_ids_off = buf.u32(0x44)
    proto_ids_size = buf.u32(0x48)
    proto_ids_off = buf.u32(0x4C)
    field_ids_size = buf.u32(0x50)
    field_ids_off = buf.u32(0x54)
    method_ids_size = buf.u32(0x58)
    method_ids_off = buf.u32(0x5C)
    class_defs_size = buf.u32(0x60)
    class_defs_off = buf.u32(0x64)

    strings: list[str] = []
    for i in range(string_ids_size):
        strings.append(buf.string_at(buf.u32(string_ids_off + i * 4)))

    def string(idx: int) -> str:
        if idx == NO_INDEX or idx >= len(strings):
            return ""
        return strings[idx]

    types: list[str] = [string(buf.u32(type_ids_off + i * 4)) for i in range(type_ids_size)]

    def type_of(idx: int) -> str:
        if idx == NO_INDEX or idx >= len(types):
            return ""
        return types[idx]

    protos: list[tuple[str, str, list[str]]] = []
    for i in range(proto_ids_size):
        base = proto_ids_off + i * 12
        shorty = string(buf.u32(base))
        return_type = type_of(buf.u32(base + 4))
        params_off = buf.u32(base + 8)
        params: list[str] = []
        if params_off:
            n = buf.u32(params_off)
            for j in range(min(n, 255)):
                params.append(type_of(buf.u16(params_off + 4 + j * 2)))
        protos.append((shorty, return_type, params))

    methods: list[tuple[str, str, str, list[str]]] = []
    for i in range(method_ids_size):
        base = method_ids_off + i * 8
        class_desc = type_of(buf.u16(base))
        proto_idx = buf.u16(base + 2)
        name = string(buf.u32(base + 4))
        _shorty, ret, params = protos[proto_idx] if proto_idx < len(protos) else ("", "", [])
        methods.append((class_desc, name, ret, params))

    fields: list[tuple[str, str, str]] = []
    for i in range(field_ids_size):
        base = field_ids_off + i * 8
        fields.append((type_of(buf.u16(base)), type_of(buf.u16(base + 2)), string(buf.u32(base + 4))))

    classes: list[DexClass] = []
    for i in range(class_defs_size):
        base = class_defs_off + i * 32
        class_idx = buf.u32(base)
        access = buf.u32(base + 4)
        super_idx = buf.u32(base + 8)
        interfaces_off = buf.u32(base + 12)
        source_idx = buf.u32(base + 16)
        annotations_off = buf.u32(base + 20)
        class_data_off = buf.u32(base + 24)
        cls = DexClass(
            descriptor=type_of(class_idx),
            access_flags=access,
            superclass=java_type(type_of(super_idx)) if super_idx != NO_INDEX and type_of(super_idx) else None,
            source_file=string(source_idx) or None,
            annotations_off=annotations_off,
        )
        if interfaces_off:
            n = buf.u32(interfaces_off)
            for j in range(min(n, 256)):
                cls.interfaces.append(java_type(type_of(buf.u16(interfaces_off + 4 + j * 2))))
        if class_data_off:
            try:
                _read_class_data(buf, cls, class_data_off, fields, methods)
            except LabError:
                pass
        classes.append(cls)

    return DexFile(
        path=path,
        sha256=hashlib.sha256(data).hexdigest(),
        version=version,
        size=len(data),
        strings=strings,
        classes=classes,
    )


def _read_class_data(buf: _Buf, cls: DexClass, off: int,
                     fields: list[tuple[str, str, str]],
                     methods: list[tuple[str, str, str, list[str]]]) -> None:
    static_count, pos = buf.uleb(off)
    instance_count, pos = buf.uleb(pos)
    direct_count, pos = buf.uleb(pos)
    virtual_count, pos = buf.uleb(pos)

    def read_fields(count: int, pos: int, static: bool) -> int:
        idx = 0
        for _ in range(count):
            diff, pos = buf.uleb(pos)
            access, pos = buf.uleb(pos)
            idx += diff
            if idx < len(fields):
                _cls, ftype, fname = fields[idx]
                cls.fields.append(DexField(name=fname, type=java_type(ftype), access_flags=access, static=static))
        return pos

    pos = read_fields(static_count, pos, True)
    pos = read_fields(instance_count, pos, False)

    def read_methods(count: int, pos: int, direct: bool) -> int:
        idx = 0
        for _ in range(count):
            diff, pos = buf.uleb(pos)
            access, pos = buf.uleb(pos)
            code_off, pos = buf.uleb(pos)
            idx += diff
            if idx < len(methods):
                _cls, mname, ret, params = methods[idx]
                cls.methods.append(
                    DexMethod(name=mname, return_type=ret, parameters=params,
                              access_flags=access, has_code=code_off != 0, direct=direct)
                )
        return pos

    pos = read_methods(direct_count, pos, True)
    read_methods(virtual_count, pos, False)


def parse_dex_file(path, label: str | None = None) -> DexFile:
    with open(path, "rb") as fh:
        return parse_dex(fh.read(), label or str(path))
