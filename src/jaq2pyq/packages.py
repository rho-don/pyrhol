"""JAQ packages become PYQ package directories.

JAQ has flat Java packages: a ``package a.b.c;`` declaration and one top-level
type per file. PYQ follows Python: the package is the directory tree and a
class is a module file, so ``a.b.c.Foo`` is ``a/b/c/Foo.py`` imported with
``from a.b.c.Foo import Foo``. This module maps one to the other and derives
the imports that Java makes implicit.

The mapping is deliberately small, matching the JAQ subset:

- a ``package`` declaration selects the output directory; PYQ has no package
  statement of its own;
- an explicit ``import a.b.C;`` becomes ``from a.b.C import C`` (with the
  access-encoded PYQ name of ``C``);
- a wildcard ``import a.b.*;`` expands to the workspace types of ``a.b`` that
  the source mentions;
- a same-package reference (implicit in Java) becomes an explicit import of
  the sibling module when its declared type appears in the source;
- cross-file type and member references are renamed to their emitted PYQ
  spelling, so ``Helper.bump()`` matches ``from ... import _Helper`` and the
  package-private ``_bump``;
- ``java.*``/``javax.*`` imports are platform names, not workspace modules,
  and are dropped. Static imports are also dropped: PYQ lowers Java members to
  class members, which a module-level import cannot express.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from antlr4 import CommonTokenStream, FileStream

from pyq_common import JAQ_RESERVED, Access, escape_identifier, normalize_jaq_name

from .lang.JavaLexer import JavaLexer
from .lang.JavaParser import JavaParser
from .transpiler import Transpiler

# Java platform namespaces never name a workspace package.
PLATFORM_PREFIXES = ("java.", "javax.")


@dataclass(frozen=True)
class Import:
    """One Java import declaration."""

    module: str  # dotted name as written, without a trailing ".*"
    name: str  # the imported type, or "*"
    static: bool


@dataclass(frozen=True)
class Source:
    """Package, declared types, members, and imports of one JAQ file."""

    path: Path
    package: str  # dotted; "" is the default package
    types: tuple[tuple[str, Access], ...]  # declared top-level types
    members: tuple[tuple[str, tuple[tuple[str, Access], ...]], ...]
    imports: tuple[Import, ...]
    text: str


@dataclass(frozen=True)
class Output:
    """A planned PYQ file: path, imports, and cross-file renames."""

    source: Source
    path: Path
    imports: tuple[str, ...]
    renames: tuple[tuple[str, str], ...]  # Java type -> emitted PYQ name
    members: tuple[tuple[str, tuple[tuple[str, str], ...]], ...]


def parse_stream(stream):
    """Parse an ANTLR input stream into a compilation unit."""
    lexer = JavaLexer(stream)
    return JavaParser(CommonTokenStream(lexer)).compilationUnit()


def parse(path: Path):
    """Parse one JAQ source file into a compilation unit."""
    return parse_stream(FileStream(str(path)))


def _access(modifiers: Iterable[str]) -> Access:
    mods = set(modifiers)
    if "private" in mods:
        return Access.PRIVATE
    if "public" in mods:
        return Access.PUBLIC
    # JAQ has no inheritance, so protected is package-private here.
    return Access.INTERNAL


def _declaration_modifiers(declaration) -> list[str]:
    return [m.getText() for m in declaration.classOrInterfaceModifier()]


def _declared_types(tree) -> tuple[tuple[str, Access], ...]:
    declared = []
    for declaration in tree.typeDeclaration():
        name = _type_name(declaration)
        if name is not None:
            declared.append((name, _access(_declaration_modifiers(declaration))))
    return tuple(declared)


def _type_name(declaration) -> str | None:
    for getter in (
        declaration.classDeclaration,
        declaration.enumDeclaration,
        declaration.interfaceDeclaration,
    ):
        inner = getter()
        if inner is not None:
            return inner.IDENTIFIER().getText()
    return None  # annotation type or empty declaration


def _type_members(declaration) -> tuple[tuple[str, Access], ...]:
    """Members of one type, for cross-file access renaming.

    Interfaces and enums are skipped: their members are emitted without an
    access prefix, so their names already match the Java spelling.
    """
    class_ctx = declaration.classDeclaration()
    if class_ctx is None:
        return ()
    members = []
    for body_declaration in class_ctx.classBody().classBodyDeclaration():
        access = _access([m.getText() for m in body_declaration.modifier()])
        member = body_declaration.memberDeclaration()
        if member is None:
            continue
        method = member.methodDeclaration()
        if method is not None:
            members.append((method.IDENTIFIER().getText(), access))
        field = member.fieldDeclaration()
        if field is not None:
            for declarator in field.variableDeclarators().variableDeclarator():
                name = declarator.variableDeclaratorId().getText()
                members.append((name, access))
    return tuple(members)


def _imports(tree) -> tuple[Import, ...]:
    imports = []
    for ctx in tree.importDeclaration():
        wildcard = ctx.getText().endswith(".*;")
        module = ctx.qualifiedName().getText()
        imports.append(
            Import(
                module=module,
                name="*" if wildcard else module.rsplit(".", 1)[-1],
                static=ctx.STATIC() is not None,
            )
        )
    return tuple(imports)


def scan(path: Path) -> Source:
    """Read the package, declared types, members, and imports of a file."""
    tree = parse(path)
    package_ctx = tree.packageDeclaration()
    package = "" if package_ctx is None else package_ctx.qualifiedName().getText()
    return Source(
        path=path,
        package=package,
        types=_declared_types(tree),
        members=tuple(
            (name, _type_members(declaration))
            for declaration in tree.typeDeclaration()
            if (name := _type_name(declaration)) is not None
        ),
        imports=_imports(tree),
        text=path.read_text(),
    )


def _symbol(raw: str, access: Access) -> str:
    """The PYQ identifier a name is emitted under (access prefix + escape)."""
    encoded, _ = normalize_jaq_name(raw, access)
    return escape_identifier(encoded, JAQ_RESERVED, trailing_underscore=True)


def _module(package: str, stem: str) -> str:
    return f"{package}.{stem}" if package else stem


def _mentions(text: str, name: str) -> bool:
    return re.search(rf"\b{re.escape(name)}\b", text) is not None


def _is_platform(module: str) -> bool:
    return module.startswith(PLATFORM_PREFIXES)


def _package_dir(package: str) -> tuple[str, ...]:
    return tuple(package.split(".")) if package else ()


def plan(paths: Sequence[Path], outdir: Path) -> list[Output]:
    """Plan PYQ output paths, imports, and renames for a batch of JAQ files.

    All files of a workspace must be planned together: Java hides same-package
    dependencies, so a single-file scan cannot know its siblings.
    """
    sources = [scan(Path(path)) for path in paths]
    by_package: dict[str, list[Source]] = defaultdict(list)
    # (package, declared type) -> (module stem, access) for workspace types.
    declared: dict[tuple[str, str], tuple[str, Access]] = {}
    # (package, declared type) -> {member: access}
    members: dict[tuple[str, str], dict[str, Access]] = {}
    for source in sources:
        by_package[source.package].append(source)
        for raw, access in source.types:
            declared[(source.package, raw)] = (source.path.stem, access)
        for raw_type, type_members in source.members:
            members[(source.package, raw_type)] = dict(type_members)

    outputs = []
    for source in sources:
        path = Path(outdir).joinpath(*_package_dir(source.package))
        path = path / f"{source.path.stem}.py"
        imports, renames, member_renames = _resolve(
            source, by_package, declared, members
        )
        outputs.append(
            Output(
                source=source,
                path=path,
                imports=imports,
                renames=renames,
                members=member_renames,
            )
        )

    collisions: dict[Path, list[Source]] = defaultdict(list)
    for output in outputs:
        collisions[output.path].append(output.source)
    clashes = {path: srcs for path, srcs in collisions.items() if len(srcs) > 1}
    if clashes:
        detail = "; ".join(
            f"{path}: {', '.join(str(src.path) for src in srcs)}"
            for path, srcs in sorted(clashes.items())
        )
        raise ValueError(f"Java sources collide in one PYQ package: {detail}")
    return outputs


def _resolve(
    source: Source,
    by_package: dict[str, list[Source]],
    declared: dict[tuple[str, str], tuple[str, Access]],
    members: dict[tuple[str, str], dict[str, Access]],
) -> tuple[
    tuple[str, ...],
    tuple[tuple[str, str], ...],
    tuple[tuple[str, tuple[tuple[str, str], ...]], ...],
]:
    """Return imports, type renames, and member renames for one file."""
    lines: set[str] = set()
    renames: dict[str, str] = {}
    # raw type -> (declaring package, emitted name)
    externals: dict[str, tuple[str, str]] = {}
    own = {raw for raw, _ in source.types}
    siblings = [s for s in by_package[source.package] if s.path != source.path]

    def imported(package: str, stem: str, raw: str, access: Access) -> None:
        symbol = _symbol(raw, access)
        lines.add(f"from {_module(package, stem)} import {symbol}")
        renames[raw] = symbol
        externals[raw] = (package, symbol)

    for imp in source.imports:
        if imp.static or _is_platform(imp.module):
            continue
        if imp.name == "*":
            for sibling in by_package.get(imp.module, []):
                for raw, access in sibling.types:
                    if _mentions(source.text, raw):
                        imported(imp.module, sibling.path.stem, raw, access)
            continue
        # ``import a.b.C;`` names a type, so its module is ``a.b.C`` and the
        # imported symbol is the type, not the package.
        package, _, name = imp.module.rpartition(".")
        if package == source.package and name in own:
            continue  # the type is declared right here; no import needed
        stem, access = declared.get((package, name), (name, Access.PUBLIC))
        imported(package, stem, name, access)

    for sibling in siblings:
        for raw, access in sibling.types:
            if raw in own or not _mentions(source.text, raw):
                continue
            imported(source.package, sibling.path.stem, raw, access)

    member_renames = {}
    for raw, (package, symbol) in externals.items():
        members_of_type = members.get((package, raw))
        if not members_of_type:
            continue
        encoded = {
            name: _symbol(name, access) for name, access in members_of_type.items()
        }
        # Keys match both the Java spelling (receiver type inference) and the
        # emitted PYQ spelling (static access through the imported name).
        member_renames[symbol] = encoded
        member_renames[raw] = encoded

    return (
        tuple(sorted(lines)),
        tuple(sorted(renames.items())),
        tuple(
            (name, tuple(sorted(fields.items())))
            for name, fields in sorted(member_renames.items())
        ),
    )


def emit(output: Output) -> str:
    """Render one planned PYQ file."""
    transpiler = Transpiler(
        imports=output.imports, renames=output.renames, members=output.members
    )
    return transpiler.visit(parse(output.source.path))


def write(output: Output) -> Path:
    """Render one planned file and write it, creating package directories."""
    text = emit(output)
    output.path.parent.mkdir(parents=True, exist_ok=True)
    output.path.write_text(text)
    return output.path


def write_all(paths: Sequence[Path], outdir: Path) -> list[Path]:
    """Plan and write a batch of JAQ files; returns the PYQ paths."""
    return [write(output) for output in plan(paths, outdir)]
