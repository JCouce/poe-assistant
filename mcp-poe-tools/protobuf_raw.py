"""Minimal protobuf wire-format decoder without a .proto schema.

The returned structure keeps data keyed by field number. Length-delimited
fields (wire type 2) are represented as {"str": ...} when the payload is
valid UTF-8 printable text, as {"msg": {...}} when it looks like another
protobuf message, and as {"bytes": ...} otherwise. Repeated fields become
lists in field order.
"""

from __future__ import annotations

from typing import Any


class DecodeError(ValueError):
    pass


def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if i >= len(buf):
            raise DecodeError("truncated varint")
        byte = buf[i]
        i += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result, i
        shift += 7
        if shift > 70:
            raise DecodeError("varint too long")


def _looks_like_printable_text(payload: bytes) -> bool:
    if not payload:
        return False
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return all(c.isprintable() or c in "\n\t\r" for c in text)


def _looks_like_submessage(payload: bytes) -> bool:
    if not payload:
        return False
    first = payload[0]
    wire = first & 0x07
    field = first >> 3
    if field == 0 or wire in (3, 4, 6, 7):
        return False
    try:
        decoded = decode(payload)
    except DecodeError:
        return False
    if not decoded:
        return False
    return all(0 < k < 1024 for k in decoded.keys())


def _classify_length_delimited(payload: bytes) -> dict[str, Any]:
    if not payload:
        return {"bytes": payload}
    # A protobuf tag byte that starts a submessage is almost always a control
    # char (<0x20) because typical field numbers are small and wire types use
    # the low 3 bits. If the first byte is plain ASCII it is far more likely
    # a string payload whose length just happens to also parse as protobuf.
    first_is_control = payload[0] < 0x20 or payload[0] == 0x7F
    if first_is_control:
        if _looks_like_submessage(payload):
            return {"msg": decode(payload)}
        if _looks_like_printable_text(payload):
            return {"str": payload.decode("utf-8")}
        return {"bytes": payload}
    if _looks_like_printable_text(payload):
        return {"str": payload.decode("utf-8")}
    if _looks_like_submessage(payload):
        return {"msg": decode(payload)}
    return {"bytes": payload}


def decode(buf: bytes) -> dict[int, Any]:
    result: dict[int, Any] = {}
    i = 0
    while i < len(buf):
        tag, i = _read_varint(buf, i)
        field_number = tag >> 3
        wire_type = tag & 0x7

        if wire_type == 0:
            value, i = _read_varint(buf, i)
        elif wire_type == 2:
            length, i = _read_varint(buf, i)
            end = i + length
            if end > len(buf):
                raise DecodeError("length-delimited overflows buffer")
            payload = buf[i:end]
            i = end
            value = _classify_length_delimited(payload)
        elif wire_type == 1:
            if i + 8 > len(buf):
                raise DecodeError("truncated fixed64")
            value = int.from_bytes(buf[i : i + 8], "little")
            i += 8
        elif wire_type == 5:
            if i + 4 > len(buf):
                raise DecodeError("truncated fixed32")
            value = int.from_bytes(buf[i : i + 4], "little")
            i += 4
        else:
            raise DecodeError(f"unsupported wire type {wire_type}")

        existing = result.get(field_number)
        if existing is None:
            result[field_number] = value
        elif isinstance(existing, list):
            existing.append(value)
        else:
            result[field_number] = [existing, value]

    return result


def as_list(field_value: Any) -> list[Any]:
    """Normalize a field value that may be a single item or a repeated list."""
    if field_value is None:
        return []
    if isinstance(field_value, list):
        return field_value
    return [field_value]
