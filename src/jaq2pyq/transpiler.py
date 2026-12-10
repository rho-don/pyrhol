"""JAQ -> PYQ emitter, forked from decaf2many."""

import re
import textwrap
from contextlib import contextmanager

from pyq_common import JAQ_RESERVED, Access, escape_identifier, normalize_jaq_name

from .lang.JavaParser import JavaParser
from .lang.JavaParserVisitor import JavaParserVisitor


class Transpiler(JavaParserVisitor):
    DISPATCH_MAP = {"System.out.println": "print"}
    INDENT = " " * 4
    THIS = "self"
    ADDS_SELF_PARAM = True
    ENCODE_ACCESS_NAMES = True
    TYPE_MAP = {
        "String": "str",
        "Integer": "i32",
        "int": "i32",
        "Boolean": "bool",
        "boolean": "bool",
        "Double": "float",
        "double": "float",
        "char": "u16",
        "Long": "i64",
        "long": "i64",
        "byte": "i8",
        "Object": "Any",
    }
    BINARY_OPS = {
        # Arithmetic
        JavaParser.ADD,
        JavaParser.SUB,
        JavaParser.MUL,
        JavaParser.DIV,
        JavaParser.MOD,
        # Bitwise
        JavaParser.BITAND,
        JavaParser.BITOR,
        JavaParser.CARET,
        # Logical
        JavaParser.GT,
        JavaParser.LT,
        JavaParser.GE,
        JavaParser.LE,
        JavaParser.EQUAL,
        JavaParser.NOTEQUAL,
        JavaParser.AND,
        JavaParser.OR,
    }
    ASSIGNMENT_OPS = {
        JavaParser.ASSIGN,
        JavaParser.ADD_ASSIGN,
        JavaParser.SUB_ASSIGN,
        JavaParser.MUL_ASSIGN,
        JavaParser.DIV_ASSIGN,
        JavaParser.MOD_ASSIGN,
        JavaParser.AND_ASSIGN,
        JavaParser.OR_ASSIGN,
        JavaParser.XOR_ASSIGN,
        JavaParser.LSHIFT_ASSIGN,
        JavaParser.RSHIFT_ASSIGN,
        JavaParser.URSHIFT_ASSIGN,
    }
    OPERATOR_TYPES = BINARY_OPS | ASSIGNMENT_OPS
    # The grammar spells shifts as adjacent terminals (`'<' '<'`) instead of a
    # `bop=` operator, so these are matched textually rather than by token type.
    SHIFT_OPS = {"<<", ">>", ">>>"}
    SHIFT_ASSIGN_OPS = {"<<=", ">>=", ">>>="}
    BINARY_OP_TEXT = {
        JavaParser.AND: "and",
        JavaParser.OR: "or",
    }

    FIXED_WIDTH_TYPES = {
        "i8",
        "i16",
        "i32",
        "i64",
        "u8",
        "u16",
        "u32",
        "u64",
    }

    def __init__(
        self,
        imports: tuple[str, ...] = (),
        renames: tuple[tuple[str, str], ...] = (),
        members: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (),
    ) -> None:
        super().__init__()
        # Package imports and cross-file names come from ``packages.plan``:
        # Java hides same-package dependencies, so the single-file visitor
        # cannot derive any of them itself.
        self._package_imports = tuple(imports)
        self._external_names = dict(renames)
        self._external_members = {
            type_name: dict(type_members) for type_name, type_members in members
        }
        self._current_fields: set[str] = set()
        self._instance_context = False
        self._local_scopes: list[set[str]] = []
        self._final_scopes: list[set[str]] = []
        self._java_local_types: list[dict[str, str]] = []
        self._java_field_types: dict[str, str] = {}
        self._enum_names: set[str] = set()
        self._enum_value_fields: dict[str, list[tuple[str, str]]] = {}
        self._uses_dataclass = False
        self._uses_enum_bases: set[str] = set()
        self._uses_typing: set[str] = set()
        self._uses_fixed_width: set[str] = set()
        # Java-name -> encoded PYQ name for declarations visible in current unit.
        self._member_name_map: dict[str, str] = {}
        self._type_name_map: dict[str, str] = {}
        # Types from other files keep their access-encoded PYQ spelling too,
        # so ``Helper.bump()`` follows ``from ... import _Helper``.
        for raw, name in self._external_names.items():
            self._member_name_map[raw] = name
            self._type_name_map[raw] = name
        self._break_targets: list[str] = []

    def _push_scope(self, names=(), final_names=(), types=None) -> None:
        self._local_scopes.append(set(names))
        self._final_scopes.append(set(final_names))
        self._java_local_types.append(dict(types or {}))

    def _pop_scope(self) -> None:
        self._local_scopes.pop()
        self._final_scopes.pop()
        if self._java_local_types:
            self._java_local_types.pop()

    @contextmanager
    def _break_target(self, kind: str):
        self._break_targets.append(kind)
        try:
            yield
        finally:
            self._break_targets.pop()

    def _add_local(self, name: str, java_type: str | None = None) -> None:
        if self._local_scopes:
            self._local_scopes[-1].add(name)
        if java_type is not None and self._java_local_types:
            self._java_local_types[-1][name] = java_type

    def _add_final(self, name: str) -> None:
        if self._final_scopes:
            self._final_scopes[-1].add(name)

    def _is_local(self, name: str) -> bool:
        return any(name in scope for scope in self._local_scopes)

    def _is_final(self, name: str) -> bool:
        return any(name in scope for scope in self._final_scopes)

    def _reject_final_assignment(self, target: str) -> None:
        root = target.split("[", 1)[0].split(".", 1)[0].strip()
        if root and self._is_final(root):
            raise ValueError(f"cannot assign to final variable '{root}'")

    def _expression_java_type(self, ctx):
        if ctx is None:
            return None
        if ctx.primary() and ctx.primary().IDENTIFIER():
            name = ctx.primary().IDENTIFIER().getText()
            # local type tracking not present in base; use simple inference for literals/exprs
            return self._lookup_java_local(name)
        if ctx.bop is not None and ctx.bop.type == JavaParser.DOT:
            left = ctx.expression(0)
            member = ctx.getChild(2)
            symbol = getattr(member, "symbol", None)
            if getattr(symbol, "type", None) == JavaParser.IDENTIFIER:
                member_name = member.getText()
                # EnumName.CONST -> enum type
                if left.primary() and left.primary().IDENTIFIER() and left.bop is None:
                    left_name = left.primary().IDENTIFIER().getText()
                    if left_name in self._enum_names:
                        return left_name
                return self._lookup_java_local(member_name)
        if ctx.primary() and ctx.primary().literal():
            lit = ctx.primary().literal()
            if lit.integerLiteral():
                text = lit.getText()
                return "long" if text and text[-1] in "Ll" else "int"
            if lit.floatLiteral():
                text = lit.getText()
                if text and text[-1] in "Ff":
                    return "float"
                return "double"
            if lit.CHAR_LITERAL():
                return "char"
            if lit.BOOL_LITERAL():
                return "boolean"
        if self._is_cast_expression(ctx):
            return ctx.typeType(0).getText()
        if ctx.LBRACK() and ctx.RBRACK() and ctx.expression():
            array_type = self._expression_java_type(ctx.expression(0))
            if isinstance(array_type, str) and array_type.endswith("[]"):
                return array_type[:-2]
        shift = self._shift_operator(ctx)
        if shift is not None:
            if shift in self.SHIFT_ASSIGN_OPS:
                return self._expression_java_type(ctx.expression(0))
            left_type = self._expression_java_type(ctx.expression(0))
            return "long" if left_type == "long" else "int"
        if ctx.bop is not None and ctx.bop.type == JavaParser.QUESTION:
            a = self._expression_java_type(ctx.expression(1))
            b = self._expression_java_type(ctx.expression(2))
            return a if a == b else None
        return None

    def _lookup_java_local(self, name: str):
        name = self._name(name)
        for scope in reversed(getattr(self, "_java_local_types", [])):
            if name in scope:
                return scope[name]
        return getattr(self, "_java_field_types", {}).get(name)

    def _is_user_type(self, java_type: str) -> bool:
        return (
            java_type not in self.TYPE_MAP.values()
            and not java_type.startswith("List[")
            and not java_type.startswith("Tuple[")
        )

    def _parameter_names(self, formal_parameters) -> list[str]:
        formal_list = formal_parameters.formalParameterList()
        if formal_list is None:
            return []
        return [
            self.visit(p.variableDeclaratorId()) for p in formal_list.formalParameter()
        ]

    def _parameter_binding(
        self, formal_parameters
    ) -> tuple[list[str], list[str], dict[str, str]]:
        names = self._parameter_names(formal_parameters)
        formal_list = formal_parameters.formalParameterList()
        if formal_list is None:
            return names, [], {}
        final_names = []
        types = {}
        for p in formal_list.formalParameter():
            name = self.visit(p.variableDeclaratorId())
            types[name] = p.typeType().getText()
            if self._has_final_modifier(p):
                final_names.append(name)
        return names, final_names, types

    def _final_parameter_names(self, formal_parameters) -> list[str]:
        _, final_names, _ = self._parameter_binding(formal_parameters)
        return final_names

    @staticmethod
    def _has_final_modifier(ctx) -> bool:
        return any(modifier.FINAL() is not None for modifier in ctx.variableModifier())

    def _field_names(self, class_body) -> set[str]:
        names = set()
        for declaration in class_body.classBodyDeclaration():
            member = declaration.memberDeclaration()
            field = None if member is None else member.fieldDeclaration()
            if field is None:
                continue
            modifiers = self._field_modifiers(declaration)
            if "static" in modifiers:
                continue
            access = self._access_from_modifiers(modifiers)
            for declarator in field.variableDeclarators().variableDeclarator():
                raw = declarator.variableDeclaratorId().getText()
                if self.ENCODE_ACCESS_NAMES:
                    encoded, _ = normalize_jaq_name(raw, access)
                    names.add(self._name(encoded))
                else:
                    names.add(self._name(raw))
        return names

    def _field_java_types(self, class_body) -> dict[str, str]:
        types = {}
        for declaration in class_body.classBodyDeclaration():
            member = declaration.memberDeclaration()
            field = None if member is None else member.fieldDeclaration()
            if field is None:
                continue
            modifiers = self._field_modifiers(declaration)
            if "static" in modifiers:
                continue
            access = self._access_from_modifiers(modifiers)
            java_type = field.typeType().getText()
            for declarator in field.variableDeclarators().variableDeclarator():
                raw = declarator.variableDeclaratorId().getText()
                if self.ENCODE_ACCESS_NAMES:
                    encoded, _ = normalize_jaq_name(raw, access)
                    name = self._name(encoded)
                else:
                    name = self._name(raw)
                types[name] = java_type
                # also map raw for lookups
                self._member_name_map.setdefault(raw, name)
        return types

    def _pyq_type_name(self, java_type: str) -> str:
        """Map a Java type spelling from the parse tree to emitted PYQ."""
        if java_type in self.TYPE_MAP:
            return self.TYPE_MAP[java_type]
        return ".".join(self._name(part) for part in java_type.split("."))

    def indent(self, text):
        return textwrap.indent(text, self.INDENT)

    def defaultResult(self):
        return ""

    def aggregateResult(self, aggregate, nextResult):
        return aggregate + nextResult

    def _dispatch(self, fname):
        if fname in self.DISPATCH_MAP:
            return self.DISPATCH_MAP[fname]
        return fname

    @staticmethod
    def _name(name: str) -> str:
        """Escape a Java identifier for every supported PYQ target.

        The JAQ boundary is the only place that knows all original names, so
        it also moves names ending in ``_`` out of the way.  That keeps
        ``match`` and ``match_`` from both becoming ``match_``.
        """

        return escape_identifier(name, JAQ_RESERVED, trailing_underscore=True)

    def _access_from_modifiers(self, modifiers) -> Access:
        mods = set(modifiers)
        if "private" in mods:
            return Access.PRIVATE
        if "public" in mods:
            return Access.PUBLIC
        # protected is treated as package-private in JAQ (no inheritance)
        return Access.INTERNAL

    def _name_with_access(self, name: str, access: Access) -> str:
        encoded, warning = normalize_jaq_name(name, access)
        if warning:
            import warnings

            warnings.warn(warning, stacklevel=2)
        mapped = (
            self._name(encoded)
            if self.ENCODE_ACCESS_NAMES
            else self._name(
                name.lstrip("_")
                if name.startswith("_") and not name.startswith("__")
                else name
            )
        )
        if self.ENCODE_ACCESS_NAMES:
            # record both raw and normalized-base lookups
            self._member_name_map.setdefault(name, mapped)
            base = name[1:] if name.startswith("_") else name
            self._member_name_map.setdefault(base, mapped)
            self._type_name_map.setdefault(name, mapped)
            self._type_name_map.setdefault(base, mapped)
        else:
            # Keep raw-name lookups stable for direct emitters.
            self._member_name_map.setdefault(name, mapped)
            self._type_name_map.setdefault(name, mapped)
        return mapped

    def _lookup_member(self, name: str) -> str:
        if name in self._member_name_map:
            return self._member_name_map[name]
        return self._name(name)

    def _lookup_type(self, name: str) -> str:
        if name in self._type_name_map:
            return self._type_name_map[name]
        return ".".join(self._name(part) for part in name.split("."))

    def _map_external_member(self, receiver_ctx, receiver: str, raw: str):
        """Map a member accessed through a type declared in another file."""
        for key in (receiver, self._expression_java_type(receiver_ctx)):
            if key is not None and key in self._external_members:
                mapped = self._external_members[key].get(raw)
                if mapped is not None:
                    return mapped
        return None

    def visitComment(self, comment, parser):
        if comment.type == parser.LINE_COMMENT:
            return comment.text.replace("//", "#")
        return comment.text

    def visitComments(self, ctx):
        pos = ctx.getSourceInterval()[0]
        comments = ctx.parser.getTokenStream().getHiddenTokensToLeft(pos)
        if comments is None:
            return ""
        comments_str = [self.visitComment(c, ctx.parser) for c in comments]
        return "\n".join(comments_str)

    def _note_type(self, type_text: str) -> str:
        for t in self.FIXED_WIDTH_TYPES:
            if re.search(rf"\b{re.escape(t)}\b", type_text):
                self._uses_fixed_width.add(t)
        return type_text

    def _typing_imports(self) -> str:
        need = sorted(self._uses_typing)
        if not need:
            return ""
        return f"from typing import {', '.join(need)}\n\n"

    def _ctypes_imports(self) -> str:
        used = sorted(self._uses_fixed_width)
        if not used:
            return ""
        signed = [t for t in used if t.startswith("i")]
        unsigned = [t for t in used if t.startswith("u")]
        lines = []
        if signed:
            lines.append(
                "from ctypes import "
                + ", ".join(f"c_int{t[1:]} as {t}" for t in signed)
            )
        if unsigned:
            lines.append(
                "from ctypes import "
                + ", ".join(f"c_uint{t[1:]} as {t}" for t in unsigned)
            )
        return "\n".join(lines) + "\n"

    def visitCompilationUnit(self, ctx: JavaParser.CompilationUnitContext):
        c = self.visitComments(ctx)
        self._uses_dataclass = False
        self._uses_enum_bases = set()
        self._uses_typing = set()
        self._uses_fixed_width = set()
        self._enum_names = {
            declaration.enumDeclaration().IDENTIFIER().getText()
            for declaration in ctx.typeDeclaration()
            if declaration.enumDeclaration() is not None
        }
        self._enum_value_fields = {}
        declarations = [self.visit(t) for t in ctx.typeDeclaration()]
        imports = self._typing_imports() + self._ctypes_imports()
        if self._uses_enum_bases:
            enum_imports = []
            if "IntEnum" in self._uses_enum_bases:
                enum_imports.append("IntEnum")
            if "Enum" in self._uses_enum_bases:
                enum_imports.append("Enum")
            imports += f"from enum import {', '.join(enum_imports)}\n\n"
        if self._uses_dataclass:
            imports += "from dataclasses import dataclass\n\n"
        if self._package_imports:
            # Keep a blank line between the synthetic headers and the
            # package imports, as `_ctypes_imports` ends with a single newline.
            if imports and not imports.endswith("\n\n"):
                imports += "\n"
            imports += "\n".join(self._package_imports) + "\n\n"
        prefix = c + imports
        self._uses_enum_bases.clear()
        self._uses_fixed_width.clear()
        self._uses_typing.clear()
        return prefix + "\n".join(declarations) + "\n"

    def _field_modifiers(self, declaration) -> list[str]:
        modifiers = []
        for modifier in declaration.modifier():
            class_modifier = modifier.classOrInterfaceModifier()
            if class_modifier is not None:
                text = class_modifier.getText()
                if text in {
                    "public",
                    "protected",
                    "private",
                    "static",
                    "final",
                    "abstract",
                }:
                    modifiers.append(text)
        return modifiers

    def _class_fields(self, class_body):
        """Split class fields into module constants and instance fields."""
        constants, fields = [], []
        for declaration in class_body.classBodyDeclaration():
            member = declaration.memberDeclaration()
            field = None if member is None else member.fieldDeclaration()
            if field is None:
                continue
            modifiers = self._field_modifiers(declaration)
            access = self._access_from_modifiers(modifiers)
            target = (
                constants if "static" in modifiers and "final" in modifiers else fields
            )
            target.append(self.visitFieldDeclaration(field, access=access))
        return constants, fields

    def visitFieldDeclaration(
        self, ctx: JavaParser.FieldDeclarationContext, access: Access = Access.PUBLIC
    ):
        java_type = self.visit(ctx.typeType())
        lines = []
        for declarator in ctx.variableDeclarators().variableDeclarator():
            raw = declarator.variableDeclaratorId().getText()
            name = self._name_with_access(raw, access)
            initializer = declarator.variableInitializer()
            value = "" if initializer is None else f" = {self.visit(initializer)}"
            lines.append(f"{name}: {java_type}{value}")
        return "\n".join(lines)

    def _implemented_interfaces(self, ctx) -> list[str]:
        if ctx.IMPLEMENTS() is None:
            return []
        type_list = ctx.typeList()
        if type_list is None:
            return []
        return [self.visit(type_type) for type_type in type_list.typeType()]

    @staticmethod
    def _declaration_modifiers(ctx) -> list[str]:
        """Modifiers of a top-level type declaration (``public`` et al.).

        A top-level type sits in a ``typeDeclaration``, whose modifiers are
        ``classOrInterfaceModifier`` nodes -- not the ``modifier`` nodes used
        by members. Reading the wrong one silently made every public class
        package-private.
        """
        getter = getattr(ctx.parentCtx, "classOrInterfaceModifier", None)
        return [] if getter is None else [m.getText() for m in getter()]

    def visitClassDeclaration(self, ctx: JavaParser.ClassDeclarationContext):
        raw = ctx.IDENTIFIER().getText()
        access = self._access_from_modifiers(self._declaration_modifiers(ctx))
        name = self._name_with_access(raw, access)
        previous_fields = self._current_fields
        previous_field_types = self._java_field_types
        self._current_fields = self._field_names(ctx.classBody())
        self._java_field_types = self._field_java_types(ctx.classBody())
        try:
            constants, fields = self._class_fields(ctx.classBody())
            body = self.visit(ctx.classBody())
            if fields:
                body = "\n".join(fields + [body])
            # Method declarations start with a newline to separate them from the
            # preceding member. Drop that newline on the first member so we don't
            # emit a blank line directly after the class header.
            body = self.indent(body).lstrip("\n")
            decorator = ""
            if self._current_fields:
                self._uses_dataclass = True
                decorator = "@dataclass\n"
            bases = self._implemented_interfaces(ctx)
            base_suffix = f"({', '.join(bases)})" if bases else ""
            result = decorator + (
                textwrap.dedent(
                    f"""\
                class {name}{base_suffix}:
            """
                )
                + body
            )
            if constants:
                result = "\n".join(constants) + "\n\n" + result
            return result
        finally:
            self._current_fields = previous_fields
            self._java_field_types = previous_field_types

    def visitInterfaceDeclaration(self, ctx: JavaParser.InterfaceDeclarationContext):
        """Lower a simple interface to a typing ``Protocol``.

        JAQ interfaces are intentionally narrow: no inheritance, fields, nested
        types, or default/static methods. Every member is a method signature
        without a body, which ``pyq2x`` can lower to a Rust trait.
        """
        if ctx.EXTENDS() is not None:
            raise ValueError("interface inheritance is not supported in JAQ")
        if ctx.typeParameters() is not None:
            raise ValueError("generic interfaces are not supported in JAQ")
        raw_name = ctx.IDENTIFIER().getText()
        modifiers = self._declaration_modifiers(ctx)
        access = self._access_from_modifiers(modifiers)
        name = self._name_with_access(raw_name, access)
        methods = []
        for declaration in ctx.interfaceBody().interfaceBodyDeclaration():
            member = declaration.interfaceMemberDeclaration()
            if member is None:
                continue
            method = member.interfaceMethodDeclaration()
            if method is None or member.genericInterfaceMethodDeclaration() is not None:
                raise ValueError("interfaces may only contain method signatures in JAQ")
            modifiers = {modifier.getText() for modifier in declaration.modifier()} | {
                modifier.getText() for modifier in method.interfaceMethodModifier()
            }
            if modifiers.intersection({"default", "static"}):
                raise ValueError(
                    "interface default and static methods are not supported in JAQ"
                )
            if method.methodBody().getText().strip() != ";":
                raise ValueError("interfaces may only contain method signatures in JAQ")
            fname = self._name(method.IDENTIFIER().getText())
            params_ctx = method.formalParameters()
            params = self.visit(params_ctx).strip()
            inner = params[1:-1].strip() if params.startswith("(") else params
            receiver = f"{self.THIS}, {inner}" if inner else self.THIS
            return_ctx = method.typeTypeOrVoid()
            if return_ctx.VOID():
                ret_annotation = " -> None"
            else:
                ret_annotation = f" -> {self.visit(return_ctx.typeType())}"
            methods.append(f"def {fname}({receiver}){ret_annotation}:\n    ...\n")
        self._uses_typing.add("Protocol")
        body = "\n".join(methods) if methods else "pass"
        return f"class {name}(Protocol):\n" + self.indent(body).rstrip() + "\n"

    @staticmethod
    def _is_simple_enum_literal_expression(ctx) -> bool:
        if ctx is None:
            return False
        if ctx.primary() and ctx.primary().literal():
            lit = ctx.primary().literal()
            return bool(
                lit.integerLiteral()
                or lit.floatLiteral()
                or lit.CHAR_LITERAL()
                or lit.STRING_LITERAL()
                or lit.BOOL_LITERAL()
            )
        if ctx.prefix is not None and ctx.prefix.text in {"-", "+"}:
            return Transpiler._is_simple_enum_literal_expression(ctx.expression(0))
        return False

    def _enum_literal_value(self, ctx):
        if not self._is_simple_enum_literal_expression(ctx):
            raise ValueError(
                "enum constructors only support literal arguments (string, char, numeric primitives)"
            )
        if ctx.prefix is not None and ctx.prefix.text in {"-", "+"}:
            value = self._enum_literal_value(ctx.expression(0))
            if ctx.prefix.text == "-":
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError("unsupported unary enum literal")
                return -value
            return value
        lit = ctx.primary().literal()
        if lit.integerLiteral():
            text = lit.getText()
            if text and text[-1] in "Ll":
                text = text[:-1]
            base = 10
            if text.lower().startswith("0x"):
                base = 16
            elif text.lower().startswith("0b"):
                base = 2
            elif len(text) > 1 and text.startswith("0"):
                raise ValueError("octal literals are not supported in JAQ")
            return int(text, base)
        if lit.floatLiteral():
            text = lit.getText()
            if text and text[-1] in "FfDd":
                text = text[:-1]
            return float(text)
        if lit.CHAR_LITERAL():
            raw = lit.getText()
            # Java char literal like 'a' or '\n'
            char = bytes(raw[1:-1], "utf-8").decode("unicode_escape")
            return ord(char[0])
        if lit.STRING_LITERAL():
            raw = lit.getText()
            return bytes(raw[1:-1], "utf-8").decode("unicode_escape")
        if lit.BOOL_LITERAL():
            return lit.getText() == "true"
        raise ValueError("unsupported enum literal")

    def _enum_constant_args(self, constant):
        arguments = constant.arguments()
        if arguments is None:
            return []
        expr_list = arguments.expressionList()
        if expr_list is None:
            return []
        return [self._enum_literal_value(expr) for expr in expr_list.expression()]

    def _simple_enum_body(self, ctx: JavaParser.EnumDeclarationContext):
        body_ctx = ctx.enumBodyDeclarations()
        if body_ctx is None:
            return [], None
        declarations = list(body_ctx.classBodyDeclaration())
        if not declarations:
            return [], None
        fields = []
        constructors = []
        methods = []
        for declaration in declarations:
            member = declaration.memberDeclaration()
            if member is None:
                raise ValueError(
                    "enum bodies beyond simple literal constructors are not supported"
                )
            if member.fieldDeclaration() is not None:
                field = member.fieldDeclaration()
                modifiers = self._field_modifiers(declaration)
                if "static" in modifiers:
                    raise ValueError("enum static fields are not supported in JAQ")
                java_type = field.typeType().getText()
                for declarator in field.variableDeclarators().variableDeclarator():
                    if declarator.variableInitializer() is not None:
                        raise ValueError(
                            "enum field initializers are not supported in JAQ"
                        )
                    fields.append(
                        (
                            self._name(declarator.variableDeclaratorId().getText()),
                            java_type,
                        )
                    )
                continue
            if member.constructorDeclaration() is not None:
                constructors.append(member.constructorDeclaration())
                continue
            if (
                member.methodDeclaration() is not None
                or member.genericMethodDeclaration() is not None
            ):
                methods.append(member)
                continue
            raise ValueError(
                "enum bodies with fields, constructors, or methods beyond simple literal constructors are not supported"
            )
        if not fields and not constructors and not methods:
            return [], None
        if methods:
            raise ValueError("enum methods are not supported in JAQ")
        if len(constructors) != 1:
            raise ValueError("simple enums support at most one constructor")
        return fields, constructors[0]

    def _validate_simple_enum_constructor(self, fields, constructor_ctx):
        params = constructor_ctx.formalParameters().formalParameterList()
        param_names = []
        param_types = []
        if params is not None:
            for p in params.formalParameter():
                param_names.append(self._name(p.variableDeclaratorId().getText()))
                param_types.append(p.typeType().getText())
        if len(param_names) != len(fields):
            raise ValueError(
                "simple enum constructors must assign each enum field from a parameter"
            )
        block = constructor_ctx.block()
        statements = list(block.blockStatement()) if block is not None else []
        assigned = set()
        for stmt in statements:
            s = stmt.statement()
            if s is None or s.statementExpression is None:
                raise ValueError(
                    "simple enum constructors may only assign parameters to fields"
                )
            expr = s.statementExpression
            if not (
                expr.bop is not None
                and expr.bop.type == JavaParser.ASSIGN
                and expr.expression(0) is not None
                and expr.expression(1) is not None
            ):
                raise ValueError(
                    "simple enum constructors may only assign parameters to fields"
                )
            left = expr.expression(0)
            right = expr.expression(1)
            # left should be this.field or field
            field_name = None
            if (
                left.bop is not None
                and left.bop.type == JavaParser.DOT
                and left.expression(0).getText() == "this"
            ):
                member = left.getChild(2)
                field_name = self._name(member.getText())
            elif left.primary() and left.primary().IDENTIFIER():
                field_name = self._name(left.primary().IDENTIFIER().getText())
            if field_name is None:
                raise ValueError(
                    "simple enum constructors may only assign parameters to fields"
                )
            if not (right.primary() and right.primary().IDENTIFIER()):
                raise ValueError(
                    "simple enum constructors may only assign parameters to fields"
                )
            param_name = self._name(right.primary().IDENTIFIER().getText())
            try:
                field_index = [f for f, _ in fields].index(field_name)
            except ValueError as exc:
                raise ValueError(
                    f"simple enum constructor assigns unknown field '{field_name}'"
                ) from exc
            if param_name != param_names[field_index]:
                # allow any param mapping? simple subset: direct assignment by position/name
                if param_name not in param_names:
                    raise ValueError(
                        "simple enum constructors may only assign parameters to fields"
                    )
            assigned.add(field_name)
        if set(f for f, _ in fields) != assigned:
            raise ValueError(
                "simple enum constructors must assign each enum field exactly once"
            )
        return param_names

    def visitEnumDeclaration(self, ctx: JavaParser.EnumDeclarationContext):
        """Lower a simple Java enum to a PYQ enum.

        Supports fieldless constants and simple literal-valued constructors where
        each constant provides literal arguments and the constructor assigns
        parameters to enum fields.
        """
        raw = ctx.IDENTIFIER().getText()
        modifiers = self._declaration_modifiers(ctx)
        access = self._access_from_modifiers(modifiers)
        name = self._name_with_access(raw, access)
        fields, constructor_ctx = self._simple_enum_body(ctx)
        if constructor_ctx is not None:
            self._validate_simple_enum_constructor(fields, constructor_ctx)

        constants = []
        values = []
        constants_ctx = ctx.enumConstants()
        if constants_ctx is not None:
            for constant in constants_ctx.enumConstant():
                if constant.classBody() is not None:
                    raise ValueError("enum constant bodies are not supported in JAQ")
                constant_name = self._name(constant.IDENTIFIER().getText())
                args = self._enum_constant_args(constant)
                if args and not fields:
                    raise ValueError(
                        "enum constant arguments require a simple enum constructor"
                    )
                if fields and len(args) != len(fields):
                    raise ValueError(
                        "enum constant arguments must match enum constructor fields"
                    )
                constants.append(constant_name)
                values.append(args)

        # Determine enum base type
        if len(fields) > 1:
            raise ValueError(
                "simple enums with multiple constructor fields are not supported yet"
            )
        enum_base = "IntEnum"
        if not fields:
            enum_base = "IntEnum"
        else:
            _, java_type = fields[0]
            sample = [v[0] for v in values if v]
            if java_type == "String" or any(isinstance(v, str) for v in sample):
                enum_base = "str_enum"
            elif java_type in {"double", "float", "Double", "Float"} or any(
                isinstance(v, float) and not isinstance(v, bool) for v in sample
            ):
                raise ValueError(
                    "simple enum float constructor fields are not supported yet"
                )
            else:
                enum_base = "IntEnum"

        lines = []
        if not constants:
            lines.append("pass")
        else:
            for i, constant_name in enumerate(constants):
                args = values[i]
                if not args:
                    lines.append(f"{constant_name} = {i}")
                elif len(args) == 1:
                    v = args[0]
                    if isinstance(v, str):
                        lines.append(f"{constant_name} = {v!r}")
                    elif isinstance(v, bool):
                        lines.append(f"{constant_name} = {1 if v else 0}")
                    elif isinstance(v, float):
                        lines.append(f"{constant_name} = {v!r}")
                    else:
                        lines.append(f"{constant_name} = {int(v)}")
                else:
                    rendered = []
                    for v in args:
                        if isinstance(v, str):
                            rendered.append(repr(v))
                        elif isinstance(v, bool):
                            rendered.append(str(1 if v else 0))
                        elif isinstance(v, float):
                            rendered.append(repr(v))
                        else:
                            rendered.append(str(int(v)))
                    lines.append(f"{constant_name} = ({', '.join(rendered)})")

        if enum_base == "str_enum":
            base_decl = "(str, Enum)"
            self._uses_enum_bases.add("Enum")
        elif enum_base == "Enum":
            base_decl = "(Enum)"
            self._uses_enum_bases.add("Enum")
        else:
            base_decl = "(IntEnum)"
            self._uses_enum_bases.add("IntEnum")
        self._enum_value_fields[name] = list(fields)
        body = "\n".join(lines)

        return (
            textwrap.dedent(
                f"""\
            class {name}{base_decl}:
            """
            )
            + self.indent(body)
            + "\n"
        )

    def getDecorator(self, m: str) -> str:
        if m == "static":
            return "@staticmethod"
        return ""

    EXCEPTION_TYPES = {
        "Exception",
        "RuntimeException",
        "java.lang.Exception",
        "java.lang.RuntimeException",
    }

    def _throws_result(self, ctx) -> bool:
        """Validate a ``throws`` clause.

        Exceptions are represented with Python's native exception semantics in
        PYQ.  ``pyq2x`` is responsible for lowering them to ``Result`` checks
        in targets without exceptions.
        """
        if ctx is None or ctx.THROWS() is None:
            return False
        names = []
        qlist = ctx.qualifiedNameList()
        if qlist is not None:
            names = [q.getText() for q in qlist.qualifiedName()]
        if not names:
            return False
        bad = [n for n in names if n not in self.EXCEPTION_TYPES]
        if bad:
            raise ValueError(f"Unsupported throws type(s): {', '.join(bad)}")
        return True

    def visitMethodDeclaration(self, ctx: JavaParser.MethodDeclarationContext):
        raw = ctx.IDENTIFIER().getText()
        member_modifiers = ctx.parentCtx.parentCtx.modifiers
        access = self._access_from_modifiers(member_modifiers)
        fname = self._name_with_access(raw, access)
        params_ctx = ctx.formalParameters()
        is_static = "static" in member_modifiers
        self._throws_result(ctx)
        params = self.visit(params_ctx).strip()
        if self.ADDS_SELF_PARAM and not is_static:
            inner = params[1:-1].strip() if params.startswith("(") else params
            receiver = f"{self.THIS}, {inner}" if inner else self.THIS
            params = f"({receiver})"
        previous_instance = self._instance_context
        self._instance_context = not is_static
        names, final_names, types = self._parameter_binding(params_ctx)
        self._push_scope(names, final_names, types)
        try:
            body = self.visit(ctx.methodBody())
        finally:
            self._pop_scope()
            self._instance_context = previous_instance
        return_type = ctx.typeTypeOrVoid()
        body = self.indent(body or "pass")
        modifiers = "\n".join([self.getDecorator(m) for m in member_modifiers])
        if return_type.VOID():
            ret_annotation = " -> None"
        else:
            ret_annotation = f" -> {self.visit(return_type.typeType())}"
        return (
            modifiers
            + "\n"
            + textwrap.dedent(
                f"""\
            def {fname}{params}{ret_annotation}:
        """
            )
            + body
            + "\n"
        )

    def visitConstructorDeclaration(
        self, ctx: JavaParser.ConstructorDeclarationContext
    ):
        """Lower the supported constructor form to ``__init__``.

        JAQ constructors are limited to direct field assignments, so no return
        type or ``super()`` call is needed here.
        """
        params_ctx = ctx.formalParameters()
        params = self.visit(params_ctx).strip()
        inner_params = params[1:-1].strip() if params.startswith("(") else params
        receiver = f"{self.THIS}, {inner_params}" if inner_params else self.THIS
        self._throws_result(ctx)
        previous_instance = self._instance_context
        self._instance_context = True
        names, final_names, types = self._parameter_binding(params_ctx)
        self._push_scope(names, final_names, types)
        try:
            body = self.visit(ctx.constructorBody) if ctx.constructorBody else ""
        finally:
            self._pop_scope()
            self._instance_context = previous_instance
        return f"def __init__({receiver}):\n{self.indent(body or 'pass')}\n"

    def visitClassBodyDeclaration(self, ctx: JavaParser.ClassBodyDeclarationContext):
        ctx.modifiers = []
        member = ctx.memberDeclaration()
        if member is not None and member.fieldDeclaration() is not None:
            # Fields are emitted once by _class_fields, above the methods.
            return ""
        return super().visitClassBodyDeclaration(ctx)

    def visitClassOrInterfaceModifier(
        self, ctx: JavaParser.ClassOrInterfaceModifierContext
    ):
        owner = getattr(ctx.parentCtx, "parentCtx", None)
        modifiers = getattr(owner, "modifiers", None)
        if isinstance(modifiers, list):
            modifiers.append(ctx.getText())
        return ""

    def visitMethodCall(self, ctx: JavaParser.MethodCallContext):
        raw = ctx.IDENTIFIER().getText()
        fname = self._lookup_member(raw)
        args_ctx = ctx.expressionList()
        args = [] if args_ctx is None else list(args_ctx.expression())
        args_str = ",".join([self.visit(a) for a in args])
        return f"{fname}({args_str})"

    def visitLiteral(self, ctx: JavaParser.LiteralContext):
        if ctx.NULL_LITERAL():
            return "None"
        if ctx.BOOL_LITERAL():
            return "True" if ctx.getText() == "true" else "False"
        if ctx.STRING_LITERAL():
            return ctx.getText()
        text = ctx.getText()
        # Python 3 rejects Java-style integer and floating suffixes.
        if ctx.integerLiteral() and text and text[-1] in "Ll":
            return text[:-1]
        if ctx.floatLiteral() and text and text[-1] in "FfDd":
            return text[:-1]
        return text

    def visitFormalParameterList(self, ctx: JavaParser.FormalParameterListContext):
        params = [ctx.formalParameter(i) for i in range(ctx.getChildCount())]
        return ", ".join([self.visit(a) for a in params if a is not None])

    def visitFormalParameter(self, ctx: JavaParser.FormalParameterContext):
        name = self.visit(ctx.variableDeclaratorId())
        is_final = self._has_final_modifier(ctx)
        # ``Final`` is not valid on Python function parameters. JAQ enforces
        # parameter immutability while emitting the plain target type. Frozen
        # arrays are already expressed as ``Tuple[...]``/``bytes``.
        ptype = self._type_text(ctx.typeType(), immutable_array=is_final)
        return f"{name}: {ptype}"

    def visitVariableDeclaratorId(self, ctx: JavaParser.VariableDeclaratorIdContext):
        return self._name(ctx.getText())

    def visitClassOrInterfaceType(self, ctx: JavaParser.ClassOrInterfaceTypeContext):
        java_type = ctx.getText()
        if java_type in self.TYPE_MAP:
            return self.TYPE_MAP[java_type]
        # A user type is referenced by its (possibly escaped) class name.
        parts = java_type.split(".")
        out = []
        for i, part in enumerate(parts):
            if i == len(parts) - 1:
                out.append(self._lookup_type(part))
            else:
                out.append(
                    self._lookup_type(part)
                    if part in self._type_name_map
                    else self._name(part)
                )
        return ".".join(out)

    def visitPrimitiveType(self, ctx: JavaParser.PrimitiveTypeContext):
        java_type = ctx.getText()
        return self.TYPE_MAP[java_type]

    def visitTypeType(self, ctx: JavaParser.TypeTypeContext):
        return self._type_text(ctx)

    def _type_text(self, ctx: JavaParser.TypeTypeContext, immutable_array=False) -> str:
        base = "UnknownType"
        if ctx.classOrInterfaceType():
            base = self.visit(ctx.classOrInterfaceType())
        elif ctx.primitiveType():
            base = self.visit(ctx.primitiveType())
        if len(ctx.LBRACK()):
            if immutable_array:
                # JAQ ``final`` arrays are deeply immutable. ``bytes`` is the
                # one array type Python can make truly immutable; other frozen
                # arrays become variadic tuples.
                if base == "i8":
                    return "bytes"
                self._uses_typing.update(
                    {"Tuple", base if base == "Any" else ""} - {""}
                )
                self._note_type(base)
                return f"Tuple[{base}, ...]"
            self._uses_typing.update({"List", base if base == "Any" else ""} - {""})
            self._note_type(base)
            return f"List[{base}]"
        if base == "Any":
            self._uses_typing.add("Any")
        self._note_type(base)
        return base

    def visitPrimary(self, ctx: JavaParser.PrimaryContext):
        if ctx.LPAREN():
            return f"({self.visit(ctx.expression())})"
        if ctx.literal() is not None:
            # Literals need language mapping (`true` -> `True`, `null` ->
            # `None`) and suffix stripping; raw text would leak Java syntax.
            return self.visit(ctx.literal())
        text = ctx.getText()
        if text == "this":
            return self.THIS
        if ctx.IDENTIFIER() is not None:
            raw = text
            escaped_raw = self._name(raw)
            # If this is a known field in current class, use encoded name.
            encoded = self._lookup_member(raw)
            is_local = (
                self._is_local(raw)
                or self._is_local(encoded)
                or self._is_local(escaped_raw)
            )
            if (
                self._instance_context
                and encoded in self._current_fields
                and not is_local
            ):
                return f"{self.THIS}.{encoded}"
            # locals/params keep their raw escaped name
            if is_local:
                text = escaped_raw
            else:
                # could be a field reference outside implicit-this context or static const; prefer lookup when known
                if raw in self._member_name_map:
                    text = encoded
                else:
                    text = escaped_raw
        return text

    def visitParExpression(self, ctx: JavaParser.ParExpressionContext):
        return self.visit(ctx.expression())

    def visitTerminal(self, ctx):
        if ctx.getText() in {"{", "}"}:
            return ""
        return ctx.getText()

    @staticmethod
    def _is_cast_expression(ctx) -> bool:
        return bool(
            isinstance(ctx, JavaParser.ExpressionContext)
            and ctx.typeType()
            and ctx.LPAREN()
            and ctx.RPAREN()
            and ctx.expression()
            and ctx.bop is None
            and ctx.prefix is None
            and ctx.postfix is None
        )

    def visitExpression(self, ctx: JavaParser.ExpressionContext):
        if ctx.NEW() is not None and ctx.creator() is not None:
            return self.visit(ctx.creator())
        # Java cast: (Type) expr. JAQ allows a narrow checked-cast subset for
        # making Object[] elements usable and numeric primitive conversions.
        if self._is_cast_expression(ctx):
            type_ctx = ctx.typeType(0)
            raw = type_ctx.getText()
            boxed = {
                "Integer",
                "Long",
                "Short",
                "Byte",
                "Character",
                "Boolean",
                "Double",
                "Float",
            }
            primitives = {
                "int",
                "long",
                "short",
                "byte",
                "char",
                "boolean",
                "double",
                "float",
            }
            numeric_primitives = {"int", "long", "byte", "char", "double"}
            if raw in boxed:
                raise ValueError(
                    f"Java boxing/unboxing casts are not supported in JAQ: ({raw})"
                )
            if raw in primitives and raw not in numeric_primitives:
                raise ValueError(f"Unsupported JAQ cast: ({raw})")
            if raw in numeric_primitives:
                src_t = self._expression_java_type(ctx.expression(0))
                if src_t in numeric_primitives:
                    pair = {src_t, raw}
                    if "double" in pair and pair.intersection({"byte", "char"}):
                        raise ValueError(
                            f"Unsupported JAQ numeric cast: ({raw}) from {src_t}"
                        )
            target_type = self._type_text(type_ctx)
            self._uses_typing.add("cast")
            return f"cast({target_type}, {self.visit(ctx.expression(0))})"
        if ctx.bop and ctx.bop.type == JavaParser.QUESTION:
            # Java's `cond ? a : b` becomes Python's `a if cond else b`.
            condition = self.visit(ctx.expression(0))
            when_true = self.visit(ctx.expression(1))
            when_false = self.visit(ctx.expression(2))
            return self._ternary(condition, when_true, when_false)
        if ctx.prefix is not None:
            operand = self.visit(ctx.expression(0))
            op = ctx.prefix.text
            if op == "!":
                return f"not {operand}"
            if op in ("++", "--"):
                self._reject_final_assignment(operand)
                return f"{operand} {'+=' if op == '++' else '-='} 1"
            return f"{op}{operand}"
        if ctx.postfix is not None:
            operand = self.visit(ctx.expression(0))
            self._reject_final_assignment(operand)
            op = "+=" if ctx.postfix.text == "++" else "-="
            return f"{operand} {op} 1"
        shift = self._shift_operator(ctx)
        if shift is not None:
            return self._shift_expression(ctx, shift)
        if ctx.bop and ctx.bop.type in self.OPERATOR_TYPES:
            left = self.visit(ctx.expression(0))
            right = self.visit(ctx.expression(1))
            if ctx.bop.type in self.ASSIGNMENT_OPS:
                self._reject_final_assignment(left)
            op = self.BINARY_OP_TEXT.get(ctx.bop.type, ctx.bop.text)
            return f"{left} {op} {right}"
        elif ctx.bop and ctx.bop.type == JavaParser.DOT:
            left = self.visit(ctx.getChild(0))
            right_ctx = ctx.getChild(2)
            if isinstance(right_ctx, JavaParser.MethodCallContext):
                raw_method = right_ctx.IDENTIFIER().getText()
                expression_list = right_ctx.expressionList()
                arg_ctxs = (
                    list(expression_list.expression())
                    if expression_list is not None
                    else []
                )
                args = [self.visit(a) for a in arg_ctxs]
                mapped = self._map_array_copy(
                    left, raw_method, args, ctx.getChild(0), arg_ctxs
                )
                if mapped is not None:
                    return mapped
                mapped = self._map_method(left, raw_method, args)
                if mapped is not None:
                    return mapped
                method_fq = f"{left}.{raw_method}"
                if method_fq in self.DISPATCH_MAP:
                    return f"{self._dispatch(method_fq)}({', '.join(args)})"
                mapped = self._map_external_member(ctx.getChild(0), left, raw_method)
                method = (
                    mapped if mapped is not None else self._lookup_member(raw_method)
                )
                return f"{left}.{method}({', '.join(args)})"
            if getattr(getattr(right_ctx, "symbol", None), "type", None) == (
                JavaParser.IDENTIFIER
            ):
                raw_right = right_ctx.getText()
                # ``System.out``/``System.in`` are JDK member names, not JAQ
                # identifiers. Keep the receiver spelling so dispatch/mapping
                # still recognises it even if ``out`` is reserved elsewhere.
                mapped = self._map_external_member(ctx.getChild(0), left, raw_right)
                if left == "System":
                    right = raw_right
                elif mapped is not None:
                    right = mapped
                else:
                    # enum constant / field / type member: prefer known mapping
                    right = (
                        self._lookup_member(raw_right)
                        if raw_right in self._member_name_map
                        else self._name(raw_right)
                    )
            else:
                right = self.visit(right_ctx)
            if right == "length":
                return self._length_expression(left)
            # Java enum single-value field access: emit .value for PYQ Enum.
            left_ctx = ctx.getChild(0)
            left_type = self._expression_java_type(left_ctx)
            if left_type in getattr(self, "_enum_value_fields", {}):
                fields = self._enum_value_fields[left_type]
                if len(fields) == 1 and right == self._name(fields[0][0]):
                    return f"{left}.value"
            return f"{left}.{right}"
        return super().visitExpression(ctx)

    @staticmethod
    def _shift_operator(ctx) -> str | None:
        """Return the shift operator written in ``ctx``, if any.

        The grammar tokenizes shifts as adjacent terminals (`'<' '<'`, `'>' '>'`,
        `'>' '>' '>'`) with no ``bop=`` label, so a shift expression has four or
        five children where ordinary binary expressions have three.
        """
        bop = getattr(ctx, "bop", None)
        if bop is not None:
            return {
                JavaParser.LSHIFT_ASSIGN: "<<=",
                JavaParser.RSHIFT_ASSIGN: ">>=",
                JavaParser.URSHIFT_ASSIGN: ">>>=",
            }.get(bop.type)
        children = list(ctx.getChildren())
        if len(children) == 4:
            text = "".join(child.getText() for child in children[1:3])
            return text if text in ("<<", ">>") else None
        if len(children) == 5:
            text = "".join(child.getText() for child in children[1:4])
            return text if text == ">>>" else None
        return None

    def _shift_expression(self, ctx, operator: str) -> str:
        """Lower a Java shift, preserving Java's integer semantics.

        ``byte``/``char`` operands are promoted to ``int``, the shift distance
        is masked to 5 bits (``int``) or 6 (``long``), and ``>>>`` reinterprets
        the value as unsigned. Compound assignments narrow the result back to
        the target's declared type, as Java requires.
        """
        left_ctx = ctx.expression(0)
        right_ctx = ctx.expression(1)
        java_type = self._expression_java_type(left_ctx)
        if java_type in {"double", "float", "boolean"}:
            raise ValueError(f"shift operands must be integral, got {java_type}")
        signed, unsigned, mask = (
            ("i64", "u64", 63) if java_type == "long" else ("i32", "u32", 31)
        )
        left = self.visit(left_ctx)
        count = f"({self.visit(right_ctx)} & {mask})"
        if operator in ("<<", "<<="):
            value = f"cast({signed}, {left}) << {count}"
        elif operator in (">>", ">>="):
            value = f"cast({signed}, {left}) >> {count}"
        else:
            value = f"cast({signed}, cast({unsigned}, {left}) >> {count})"
        self._uses_typing.add("cast")
        if operator not in self.SHIFT_ASSIGN_OPS:
            return self._note_type(value)
        self._reject_final_assignment(left)
        narrow = {"byte": "i8", "char": "u16"}.get(java_type)
        if narrow is not None:
            value = f"cast({narrow}, {value})"
        return f"{left} = {self._note_type(value)}"

    def _length_expression(self, receiver):
        return f"len({receiver})"

    def _map_array_copy(self, receiver, method, args, receiver_ctx, arg_ctxs):
        """Lower the restricted JAQ array-copy surface to PYQ slices.

        ``clone`` and ``copyOfRange`` produce new, independent arrays.  PYQ
        represents those with restricted read slices; the bounds contract is
        documented in ``specs/pyq.md`` and ``specs/jaq.md``.
        """
        if method == "clone" and not args:
            receiver_type = self._expression_java_type(receiver_ctx)
            if isinstance(receiver_type, str) and receiver_type.endswith("[]"):
                return f"{receiver}[:]"
            raise ValueError("clone() is only supported on arrays in JAQ")
        if method == "copyOfRange" and receiver in ("Arrays", "java.util.Arrays"):
            if len(args) != 3:
                raise ValueError(
                    "Arrays.copyOfRange expects exactly three arguments in JAQ"
                )
            source_type = self._expression_java_type(arg_ctxs[0]) if arg_ctxs else None
            if not (isinstance(source_type, str) and source_type.endswith("[]")):
                raise ValueError("Arrays.copyOfRange requires an array source in JAQ")
            return f"{args[0]}[{args[1]}:{args[2]}]"
        if method == "arraycopy" and receiver == "System":
            raise ValueError(
                "System.arraycopy is not supported by JAQ; use array.clone() "
                "or Arrays.copyOfRange()"
            )
        return None

    def _map_method(self, receiver, method, args):
        """Map common Java library calls onto langspec expressions."""
        if method in ("length", "size") and not args:
            return f"len({receiver})"
        if method == "name" and not args:
            # Java enum name(); for simple enums we emit .name attribute.
            return f"{receiver}.name"
        if method == "equals" and len(args) == 1:
            return f"{receiver} == {args[0]}"
        if method == "contains" and len(args) == 1:
            return f"{args[0]} in {receiver}"
        string_methods = {
            "toLowerCase": "lower",
            "toUpperCase": "upper",
            "trim": "strip",
            "startsWith": "startswith",
            "endsWith": "endswith",
            "replace": "replace",
            "split": "split",
        }
        if method in string_methods:
            return f"{receiver}.{string_methods[method]}({', '.join(args)})"
        if receiver == "Math" and method == "abs" and len(args) == 1:
            # py2many has no Rust mapping for the `abs` builtin; a ternary
            # keeps the emitted Python inside the supported dialect.
            value = args[0]
            return f"({value} if {value} >= 0 else -({value}))"
        return None

    def _throw_message(self, expr_ctx):
        # Accept only: throw new Exception("msg") / new RuntimeException("msg")
        if expr_ctx is None:
            return '"error"'
        if expr_ctx.getChildCount() == 2 and expr_ctx.getChild(0).getText() == "new":
            creator = expr_ctx.getChild(1)
            if hasattr(creator, "createdName") and creator.createdName() is not None:
                name = creator.createdName().getText()
                if name in {
                    "Exception",
                    "RuntimeException",
                    "java.lang.Exception",
                    "java.lang.RuntimeException",
                }:
                    class_rest = creator.classCreatorRest()
                    args = (
                        self._creator_args(class_rest) if class_rest is not None else []
                    )
                    if len(args) == 1:
                        return args[0]
                    if len(args) == 0:
                        return '"error"'
        raise ValueError(
            "Only throw new Exception/RuntimeException(string-literal?) is supported"
        )

    def _ternary(self, condition, when_true, when_false):
        return f"{when_true} if {condition} else {when_false}"

    def visitCreatedName(self, ctx: JavaParser.CreatedNameContext):
        if ctx.primitiveType() is not None:
            return self.visit(ctx.primitiveType())
        parts = [token.getText() for token in ctx.IDENTIFIER()]
        out = []
        for i, part in enumerate(parts):
            if i == len(parts) - 1:
                out.append(self._lookup_type(part))
            else:
                out.append(
                    self._lookup_type(part)
                    if part in self._type_name_map
                    else self._name(part)
                )
        return ".".join(out)

    def _creator_args(self, class_rest) -> list[str]:
        arguments = class_rest.arguments()
        if arguments is None:
            return []
        expression_list = arguments.expressionList()
        if expression_list is None:
            return []
        return [self.visit(expression) for expression in expression_list.expression()]

    def visitArrayInitializer(self, ctx: JavaParser.ArrayInitializerContext):
        values = ", ".join(self.visit(e) for e in ctx.variableInitializer())
        return f"[{values}]"

    def visitCreator(self, ctx: JavaParser.CreatorContext):
        rest = ctx.arrayCreatorRest()
        if rest is None:
            class_rest = ctx.classCreatorRest()
            if class_rest is None:
                return ctx.getText()
            name = self.visit(ctx.createdName())
            args = ", ".join(self._creator_args(class_rest))
            return f"{name}({args})"
        initializer = rest.arrayInitializer()
        if initializer is not None:
            return self.visit(initializer)
        if rest.expression():
            # `new int[n]` maps to a langspec `List[int]` of zeroed elements.
            # py2many emits invalid Rust for `[0] * n`, but handles the
            # equivalent comprehension.
            return f"[0 for _ in range({self.visit(rest.expression(0))})]"
        return ctx.getText()

    def _try_statement(self, ctx: JavaParser.StatementContext) -> str:
        if ctx.resourceSpecification() is not None:
            raise ValueError("try-with-resources is not supported")
        for handler in ctx.catchClause():
            for part in handler.catchType().getText().split("|"):
                if part not in self.EXCEPTION_TYPES:
                    raise ValueError(f"Unsupported catch type: {part}")
        if not ctx.catchClause() and ctx.finallyBlock() is None:
            raise ValueError("try must have a catch or finally clause")
        lines = ["try:", self.indent(self.visit(ctx.block()) or "pass")]
        for handler in ctx.catchClause():
            raw_name = handler.IDENTIFIER().getText()
            name = self._name(raw_name)
            self._push_scope([name])
            self._add_final(name)
            try:
                body = self.visit(handler.block()) or "pass"
            finally:
                self._pop_scope()
            lines.append(f"except Exception as {name}:")
            lines.append(self.indent(body))
        finally_block = ctx.finallyBlock()
        if finally_block is not None:
            lines.append("finally:")
            lines.append(self.indent(self.visit(finally_block.block()) or "pass"))
        return "\n".join(lines)

    def visitStatement(self, ctx: JavaParser.StatementContext):
        if ctx.RETURN():
            value = ctx.expression(0)
            if value is not None:
                return f"return {self.visit(value)}"
            return "return"
        if ctx.THROW():
            expr = ctx.expression(0)
            msg = self._throw_message(expr)
            return f"raise Exception({msg})"
        if ctx.TRY():
            return self._try_statement(ctx)
        if ctx.statementExpression is not None:
            return self.visit(ctx.statementExpression)
        if ctx.IF():
            condition = self.visit(ctx.parExpression())
            result = f"if {condition}:\n{self.indent(self.visit(ctx.statement(0)))}"
            if ctx.ELSE():
                result += f"\nelse:\n{self.indent(self.visit(ctx.statement(1)))}"
            return result
        if ctx.WHILE():
            condition = self.visit(ctx.parExpression())
            with self._break_target("loop"):
                body = self.visit(ctx.statement(0))
            return f"while {condition}:\n{self.indent(body)}"
        if ctx.FOR():
            control = ctx.forControl()
            if control.enhancedForControl() is not None:
                return self._enhanced_for(control, ctx.statement(0))
            with self._break_target("loop"):
                body = self.visit(ctx.statement(0)) if ctx.statement(0) else "pass"
            return self._classic_for(control, body)
        if ctx.SWITCH():
            return self._switch_statement(ctx)
        if ctx.CONTINUE():
            raise ValueError("continue is not supported in JAQ")
        if ctx.BREAK():
            if ctx.IDENTIFIER() is not None:
                raise ValueError("labeled break is not supported in JAQ")
            if self._break_targets and self._break_targets[-1] == "loop":
                return "break"
            raise ValueError(
                "break is only supported in loops and as the final statement "
                "of a switch case"
            )
        if ctx.SEMI():
            return ""
        return super().visitStatement(ctx)

    def _switch_enum_type(self, subject_ctx) -> str | None:
        java_type = self._expression_java_type(subject_ctx)
        if java_type in self._enum_names:
            return self._lookup_type(java_type)
        return None

    @staticmethod
    def _bare_identifier_expression(ctx) -> bool:
        return bool(
            isinstance(ctx, JavaParser.ExpressionContext)
            and ctx.primary() is not None
            and ctx.primary().IDENTIFIER() is not None
            and ctx.bop is None
            and ctx.prefix is None
            and ctx.postfix is None
        )

    def _switch_label(self, subject: str, enum_type: str | None, label) -> str:
        if label.enumConstantName is not None:
            constant = self._name(label.enumConstantName.getText())
            if enum_type is not None:
                constant = f"{enum_type}.{constant}"
            return f"{subject} == {constant}"
        expression = label.constantExpression
        if enum_type is not None and self._bare_identifier_expression(expression):
            constant = f"{enum_type}.{self._name(expression.getText())}"
            return f"{subject} == {constant}"
        return f"{subject} == {self.visit(expression)}"

    @staticmethod
    def _switch_group_terminates(statements) -> bool:
        for block_statement in reversed(statements):
            statement = block_statement.statement()
            if statement is None:
                return False
            if statement.BREAK() is not None:
                return statement.IDENTIFIER() is None
            return any(
                token is not None
                for token in (
                    statement.RETURN(),
                    statement.THROW(),
                    statement.CONTINUE(),
                )
            )
        return False

    def _switch_body(self, group, is_last: bool) -> str:
        statements = list(group.blockStatement())
        texts = []
        terminated = False
        for index, block_statement in enumerate(statements):
            statement = block_statement.statement()
            if statement is not None and statement.BREAK() is not None:
                if statement.IDENTIFIER() is not None:
                    raise ValueError("labeled break is not supported in JAQ")
                if index != len(statements) - 1:
                    raise ValueError(
                        "statements after break in a switch case are not supported"
                    )
                terminated = True
                continue
            text = self.visit(block_statement)
            if text.strip():
                texts.append(text)
        if not terminated:
            terminated = self._switch_group_terminates(statements)
        if not is_last and not terminated:
            raise ValueError(
                "switch fallthrough is not supported; end each case with break"
            )
        return "\n".join(texts) if texts else "pass"

    def _switch_statement(self, ctx):
        """Lower a simple Java switch to an if/elif/else chain.

        Each case group must be disjoint: a non-final group has to end in
        ``break`` (or return/throw/continue) so Java fallthrough cannot occur.
        Enum labels are qualified with the switched enum type, which lets
        ``pyq2x`` resolve them as ``Enum::Member`` in Rust and similar targets.
        """
        subject_ctx = ctx.parExpression().expression()
        subject = self.visit(subject_ctx)
        enum_type = self._switch_enum_type(subject_ctx)
        groups = list(ctx.switchBlockStatementGroup())
        branches = []
        default_body = None
        for index, group in enumerate(groups):
            with self._break_target("switch"):
                body = self._switch_body(group, index == len(groups) - 1)
            conditions = []
            has_default = False
            for label in group.switchLabel():
                if label.DEFAULT() is not None:
                    has_default = True
                else:
                    conditions.append(self._switch_label(subject, enum_type, label))
            if has_default:
                if conditions:
                    raise ValueError(
                        "a switch case cannot combine default with other labels"
                    )
                default_body = body
            else:
                branches.append((conditions, body))
        lines = []
        for index, (conditions, body) in enumerate(branches):
            keyword = "if" if index == 0 else "elif"
            lines.append(f"{keyword} {' or '.join(conditions)}:\n{self.indent(body)}")
        if default_body is not None:
            if lines:
                lines.append(f"else:\n{self.indent(default_body)}")
            else:
                lines.append(default_body)
        return "\n".join(lines) if lines else "pass"

    def _classic_for(self, control, body):
        """Emit a classic Java `for` as an init plus an explicit `while`.

        Keeping the update at the end of the body preserves Java control flow
        (including `return` skipping it) without relying on `range` support.
        """
        lines = []
        if control.forInit() is not None:
            lines.append(self.visit(control.forInit()))
        condition = control.expression()
        condition_text = "True" if condition is None else self.visit(condition)
        updates = control.forUpdate
        if updates is not None:
            body += "\n" + "\n".join(self.visit(e) for e in updates.expression())
        lines.append(f"while {condition_text}:\n{self.indent(body)}")
        return "\n".join(lines)

    def _enhanced_for(self, control, body_ctx):
        enhanced = control.enhancedForControl()
        name = self.visit(enhanced.variableDeclaratorId())
        iterable = self.visit(enhanced.expression())
        self._add_local(name)
        if self._has_final_modifier(enhanced):
            self._add_final(name)
        with self._break_target("loop"):
            body = self.visit(body_ctx) if body_ctx else "pass"
        return f"for {name} in {iterable}:\n{self.indent(body)}"

    def visitBlock(self, ctx: JavaParser.BlockContext):
        # minus 2 because of the terminals {, }
        stmts = [ctx.blockStatement(i) for i in range(ctx.getChildCount() - 2)]
        return "\n".join([self.visit(s) for s in stmts])

    def visitLocalVariableDeclaration(
        self, ctx: JavaParser.LocalVariableDeclarationContext
    ):
        decls = ctx.variableDeclarators()
        type_ctx = ctx.typeType()
        final = self._has_final_modifier(ctx)
        java_type = self._type_text(type_ctx, immutable_array=final)
        is_array = len(type_ctx.LBRACK()) > 0
        needs_annotation = final or java_type not in self.TYPE_MAP.values()
        lines = []
        names = []
        for declarator in decls.variableDeclarator():
            name = self.visit(declarator.variableDeclaratorId())
            names.append(name)
            initializer = declarator.variableInitializer()
            value = None
            if initializer is not None:
                value = self.visit(initializer)
                if final and is_array:
                    value = self._freeze_array_value(value, java_type)
            if needs_annotation and (value is not None or final):
                if final:
                    self._uses_typing.add("Final")
                declared_type = f"Final[{java_type}]" if final else java_type
                if value is None:
                    text = f"{name}: {declared_type}"
                else:
                    text = f"{name}: {declared_type} = {value}"
            elif value is not None and self._is_cast_expression(initializer):
                text = f"{name}: {java_type} = {value}"
            elif value is None:
                text = name
            else:
                text = f"{name} = {value}"
            lines.append(text)
        for name in names:
            self._add_local(name, type_ctx.getText())
            if final:
                self._add_final(name)
        return "\n".join(lines)

    @staticmethod
    def _freeze_array_value(value: str, frozen_type: str) -> str:
        """Turn a mutable array initializer into a frozen ``bytes``/tuple value."""
        if frozen_type == "bytes":
            return f"bytes({value})"
        if value == "[]":
            return "()"
        if value.startswith("[0 for "):
            # ``new T[n]`` is emitted as a zero-filled comprehension.
            return f"tuple({value})"
        if value.startswith("[") and value.endswith("]"):
            elements = Transpiler._split_top_level(value[1:-1])
            if not elements:
                return "()"
            if len(elements) == 1:
                return f"({elements[0]},)"
            return f"({', '.join(elements)})"
        return f"tuple({value})"

    @staticmethod
    def _split_top_level(value: str) -> list[str]:
        """Split comma-separated array elements without splitting nested calls."""
        parts = []
        start = 0
        depth = 0
        quote = None
        escaped = False
        for index, char in enumerate(value):
            if quote is not None:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
                continue
            if char in "'\"":
                quote = char
            elif char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1
            elif char == "," and depth == 0:
                element = value[start:index].strip()
                if element:
                    parts.append(element)
                start = index + 1
        element = value[start:].strip()
        if element:
            parts.append(element)
        return parts

    def visitVariableDeclarator(self, ctx: JavaParser.VariableDeclaratorContext):
        return " ".join([self.visit(c) for c in ctx.getChildren()])

    def visitBlockStatement(self, ctx: JavaParser.BlockStatementContext):
        children = list(ctx.getChildren())
        if children[-1] == ctx.SEMI():
            children = children[:-1]
        return " ".join([self.visit(c) for c in children])
