"""Compares contracts/api.d.ts with what the platform says it returns (its OpenAPI description).

Both are turned into the same small form: ("string",), ("number",), ("boolean",), ("null",),
("any",), ("literal", values), ("union", parts), ("array", item), ("record", value) and
("object", {name: (optional, type)}). Only the TypeScript that file uses is understood, and
anything else stops the check instead of passing.
"""

import re
from collections.abc import Iterator
from typing import Any

Shape = tuple[Any, ...]

_TOKENS = re.compile(r'//[^\n]*|/\*.*?\*/|"[^"]*"|[A-Za-z_]\w*|\[\]|[{}()<>\[\]|&;:,?=]|\s+|.', re.S)


def _union(parts: list[Shape]) -> Shape:
    flat: list[Shape] = []
    for part in parts:
        flat += list(part[1]) if part[0] == "union" else [part]
    values = frozenset(v for p in flat if p[0] == "literal" for v in p[1])
    rest = [p for p in flat if p[0] != "literal"] + ([("literal", values)] if values else [])
    unique = {repr(p): p for p in rest}
    if len(unique) == 1:
        return next(iter(unique.values()))
    return ("union", tuple(unique[k] for k in sorted(unique)))


class Declarations:
    def __init__(self, source: str) -> None:
        self.types: dict[str, tuple[list[str], list[str], list[str]]] = {}  # name: (parameters, bases, body)
        tokens = self._tokens(source)
        at = 0
        while at < len(tokens):
            if tokens[at] != "export" or tokens[at + 1] not in ("interface", "type"):
                raise ValueError(f"api.d.ts: can't read {' '.join(tokens[at : at + 4])}")
            kind, name = tokens[at + 1], tokens[at + 2]
            at += 3
            parameters: list[str] = []
            bases: list[str] = []
            if tokens[at] == "<":
                parameters, at = [tokens[at + 1]], at + 3
            if tokens[at] == "extends":
                bases, at = [tokens[at + 1]], at + 2
            if tokens[at] == "=":
                at += 1
            start, depth = at, 0
            while at < len(tokens):
                depth += {"{": 1, "}": -1}.get(tokens[at], 0)
                at += 1
                if depth == 0 and (tokens[at - 1] == ("}" if kind == "interface" else ";")):
                    break
            end = at if kind == "interface" else at - 1
            if at < len(tokens) and tokens[at] == ";":
                at += 1
            self.types[name] = (parameters, bases, tokens[start:end])

    @staticmethod
    def _tokens(source: str) -> list[str]:
        return [t for t in _TOKENS.findall(source) if not t.isspace() and not t.startswith(("//", "/*"))]

    def shape(self, expression: str) -> Shape:
        return self._parse(self._tokens(expression), {})

    def _parse(self, tokens: list[str], bound: dict[str, Shape]) -> Shape:
        stream = list(tokens)
        found = self._either(stream, bound)
        if stream:
            raise ValueError(f"api.d.ts: unread {' '.join(stream)}")
        return found

    def _either(self, stream: list[str], bound: dict[str, Shape]) -> Shape:
        if stream[0] == "|":
            stream.pop(0)
        parts = [self._both(stream, bound)]
        while stream and stream[0] == "|":
            stream.pop(0)
            parts.append(self._both(stream, bound))
        return _union(parts)

    def _both(self, stream: list[str], bound: dict[str, Shape]) -> Shape:
        found = self._many(stream, bound)
        while stream and stream[0] == "&":
            stream.pop(0)
            other = self._many(stream, bound)
            found = ("object", found[1] | other[1])
        return found

    def _many(self, stream: list[str], bound: dict[str, Shape]) -> Shape:
        found = self._one(stream, bound)
        while stream and stream[0] == "[]":
            stream.pop(0)
            found = ("array", found)
        return found

    def _one(self, stream: list[str], bound: dict[str, Shape]) -> Shape:
        token = stream.pop(0)
        if token == "{":
            fields: dict[str, tuple[bool, Shape]] = {}
            while stream[0] != "}":
                name, optional = stream.pop(0), stream[0] == "?"
                if optional:
                    stream.pop(0)
                if stream[0] == ":":
                    stream.pop(0)
                    fields[name] = (optional, self._either(stream, bound))
                else:  # "a, b: T" is not TypeScript, so a bare name is a mistake in the file.
                    raise ValueError(f"api.d.ts: no type for {name}")
                if stream[0] in (";", ","):
                    stream.pop(0)
            stream.pop(0)
            return ("object", fields)
        if token == "(":
            found = self._either(stream, bound)
            stream.pop(0)
            return found
        if token.startswith('"'):
            return ("literal", frozenset([token[1:-1]]))
        if token in ("string", "number", "boolean", "null"):
            return (token,)
        if token == "unknown":
            return ("any",)
        if token in bound:
            return bound[token]
        arguments = []
        if stream and stream[0] == "<":
            stream.pop(0)
            arguments.append(self._either(stream, bound))
            while stream[0] == ",":
                stream.pop(0)
                arguments.append(self._either(stream, bound))
            stream.pop(0)
        if token == "Record":
            return ("record", arguments[1])
        parameters, bases, body = self.types[token]
        found = self._parse(body, dict(zip(parameters, arguments, strict=True)))
        for base in bases:
            found = ("object", self._parse([base], {})[1] | found[1])
        return found


def from_openapi(schema: dict[str, Any], components: dict[str, Any]) -> Shape:
    if "$ref" in schema:
        return from_openapi(components[schema["$ref"].rsplit("/", 1)[1]], components)
    if "anyOf" in schema:
        return _union([from_openapi(s, components) for s in schema["anyOf"]])
    if "enum" in schema or "const" in schema:
        return ("literal", frozenset(schema.get("enum", [schema.get("const")])))
    kind = schema.get("type")
    if kind in ("integer", "number"):
        return ("number",)
    if kind in ("string", "boolean", "null"):
        return (kind,)
    if kind == "array":
        return ("array", from_openapi(schema["items"], components))
    if kind == "object" and "properties" in schema:
        required = set(schema.get("required", []))
        return (
            "object",
            {n: (n not in required, from_openapi(s, components)) for n, s in schema["properties"].items()},
        )
    if kind == "object":
        values = schema.get("additionalProperties", True)
        return ("record", ("any",) if values is True else from_openapi(values, components))
    raise ValueError(f"the OpenAPI schema can't be read: {schema}")


def differences(wanted: Shape, found: Shape, path: str = "") -> Iterator[str]:
    if wanted[0] != found[0]:
        yield f"{path or 'the reply'}: api.d.ts says {wanted[0]}, the platform says {found[0]}"
    elif wanted[0] == "object":
        for name in sorted(wanted[1].keys() | found[1].keys()):
            where = f"{path}.{name}"
            if name not in found[1]:
                yield f"{where}: missing from the platform"
            elif name not in wanted[1]:
                yield f"{where}: not in api.d.ts"
            else:
                if wanted[1][name][0] != found[1][name][0]:
                    yield f"{where}: optional in one and not the other"
                yield from differences(wanted[1][name][1], found[1][name][1], where)
    elif wanted[0] in ("array", "record"):
        yield from differences(wanted[1], found[1], f"{path}[]")
    elif wanted[0] == "union":
        if len(wanted[1]) != len(found[1]):
            yield f"{path}: the alternatives differ: {wanted[1]} and {found[1]}"
        else:
            for a, b in zip(wanted[1], found[1], strict=True):
                yield from differences(a, b, path)
    elif wanted != found:
        yield f"{path}: api.d.ts says {sorted(wanted[1])}, the platform says {sorted(found[1])}"
