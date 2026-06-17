"""
INI/TOML 风格配置文件解析与序列化引擎

支持特性:
- 小节 (section) 与嵌套小节
- 键值对与多种值类型推断 (字符串、数字、布尔、数组、内联表)
- 注释解析与可保留序列化
- 重复键/小节处理策略 (报错/覆盖/合并)
- 智能引号包裹与格式化输出
"""

import re
from typing import Any, Dict, List, Optional, Tuple, Union
from enum import Enum
from dataclasses import dataclass, field


class DuplicateStrategy(Enum):
    """重复键/小节的处理策略"""
    ERROR = "error"
    OVERWRITE = "overwrite"
    MERGE = "merge"


class ValueType(Enum):
    """值类型枚举"""
    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    ARRAY = "array"
    INLINE_TABLE = "inline_table"
    NULL = "null"


@dataclass
class Comment:
    """注释信息"""
    text: str
    inline: bool = False


@dataclass
class ConfigValue:
    """配置值，携带类型和注释信息"""
    value: Any
    value_type: ValueType
    comment: Optional[Comment] = None
    raw_value: Optional[str] = None


@dataclass
class Section:
    """配置小节"""
    name: str
    keys: Dict[str, ConfigValue] = field(default_factory=dict)
    subsections: Dict[str, "Section"] = field(default_factory=dict)
    comment: Optional[Comment] = None
    key_order: List[str] = field(default_factory=list)
    subsection_order: List[str] = field(default_factory=list)


class ConfigParseError(Exception):
    """配置解析错误"""
    pass


class ConfigDocument:
    """配置文档根对象"""

    def __init__(self):
        self.root = Section(name="")
        self._global_keys: Dict[str, ConfigValue] = {}
        self._global_key_order: List[str] = []
        self._global_comment: Optional[Comment] = None

    def get_section(self, path: List[str]) -> Optional[Section]:
        """按路径获取小节"""
        current = self.root
        for name in path:
            if name not in current.subsections:
                return None
            current = current.subsections[name]
        return current

    def get_value(self, key: str, section_path: Optional[List[str]] = None) -> Optional[Any]:
        """获取配置值"""
        if section_path:
            section = self.get_section(section_path)
            if section and key in section.keys:
                return section.keys[key].value
            return None
        return self._global_keys.get(key, ConfigValue(None, ValueType.NULL)).value


class ConfigParser:
    """配置文件解析器"""

    def __init__(
        self,
        duplicate_strategy: DuplicateStrategy = DuplicateStrategy.ERROR,
        comment_prefixes: Tuple[str, ...] = ("#", ";"),
    ):
        self.duplicate_strategy = duplicate_strategy
        self.comment_prefixes = comment_prefixes
        self._doc: Optional[ConfigDocument] = None
        self._current_section_path: List[str] = []
        self._line_number: int = 0

    def parse(self, text: str) -> ConfigDocument:
        """解析配置文本为 ConfigDocument"""
        self._doc = ConfigDocument()
        self._current_section_path = []
        self._line_number = 0

        lines = text.split("\n")
        pending_comment: Optional[Comment] = None

        for line in lines:
            self._line_number += 1
            stripped = line.strip()

            if not stripped:
                pending_comment = None
                continue

            if self._is_comment(stripped):
                comment_text = self._extract_comment(stripped)
                pending_comment = Comment(text=comment_text, inline=False)
                continue

            section_match = re.match(r'^\[(.+?)\]\s*$', stripped)
            if section_match:
                section_path_str = section_match.group(1).strip()
                section_path = self._parse_section_path(section_path_str)
                self._current_section_path = section_path
                self._ensure_section(section_path, pending_comment)
                pending_comment = None
                continue

            key_value_match = re.match(r'^([^=]+?)\s*=\s*(.+?)\s*$', stripped)
            if key_value_match:
                key = key_value_match.group(1).strip()
                value_str = key_value_match.group(2).strip()

                inline_comment = None
                comment_pos = self._find_comment_position(value_str)
                if comment_pos is not None:
                    comment_text = value_str[comment_pos + 1:].strip()
                    value_str = value_str[:comment_pos].strip()
                    inline_comment = Comment(text=comment_text, inline=True)

                value, value_type = self._parse_value(value_str)

                config_value = ConfigValue(
                    value=value,
                    value_type=value_type,
                    comment=inline_comment if inline_comment else pending_comment,
                    raw_value=value_str,
                )

                self._add_key_value(key, config_value)
                pending_comment = None
                continue

            raise ConfigParseError(
                f"第 {self._line_number} 行无法解析: {line}"
            )

        return self._doc

    def _is_comment(self, line: str) -> bool:
        """判断是否为注释行"""
        return any(line.startswith(prefix) for prefix in self.comment_prefixes)

    def _extract_comment(self, line: str) -> str:
        """提取注释文本"""
        for prefix in self.comment_prefixes:
            if line.startswith(prefix):
                return line[len(prefix):].strip()
        return line

    def _find_comment_position(self, text: str) -> Optional[int]:
        """在行内查找注释起始位置，忽略引号内的注释符号"""
        in_single_quote = False
        in_double_quote = False
        in_bracket = 0
        in_brace = 0

        for i, ch in enumerate(text):
            if ch == "'" and not in_double_quote and not in_bracket and not in_brace:
                in_single_quote = not in_single_quote
            elif ch == '"' and not in_single_quote and not in_bracket and not in_brace:
                in_double_quote = not in_double_quote
            elif ch == '[' and not in_single_quote and not in_double_quote:
                in_bracket += 1
            elif ch == ']' and not in_single_quote and not in_double_quote:
                in_bracket -= 1
            elif ch == '{' and not in_single_quote and not in_double_quote:
                in_brace += 1
            elif ch == '}' and not in_single_quote and not in_double_quote:
                in_brace -= 1
            elif ch in self.comment_prefixes and not in_single_quote and not in_double_quote and in_bracket == 0 and in_brace == 0:
                return i
        return None

    def _parse_section_path(self, path_str: str) -> List[str]:
        """解析小节路径，支持点号分隔的嵌套小节"""
        parts = []
        current = ""
        in_quote = False
        quote_char = None

        for ch in path_str:
            if ch in ('"', "'") and not in_quote:
                in_quote = True
                quote_char = ch
                current += ch
            elif ch == quote_char and in_quote:
                in_quote = False
                quote_char = None
                current += ch
            elif ch == '.' and not in_quote:
                parts.append(self._unquote_section_name(current.strip()))
                current = ""
            else:
                current += ch

        if current.strip():
            parts.append(self._unquote_section_name(current.strip()))

        return parts

    def _unquote_section_name(self, name: str) -> str:
        """去除小节名两端的引号"""
        if len(name) >= 2 and name[0] == name[-1] and name[0] in ('"', "'"):
            return name[1:-1]
        return name

    def _ensure_section(self, path: List[str], comment: Optional[Comment] = None) -> Section:
        """确保指定路径的小节存在，不存在则创建"""
        current = self._doc.root

        for i, name in enumerate(path):
            if name not in current.subsections:
                section = Section(name=name)
                if i == len(path) - 1 and comment:
                    section.comment = comment
                current.subsections[name] = section
                current.subsection_order.append(name)
            elif i == len(path) - 1 and comment and not current.subsections[name].comment:
                current.subsections[name].comment = comment

            current = current.subsections[name]

        return current

    def _add_key_value(self, key: str, value: ConfigValue):
        """添加键值对到当前小节"""
        if not self._current_section_path:
            target = self._doc.root
            key_order = self._doc._global_key_order
            keys_dict = self._doc._global_keys
        else:
            target = self._ensure_section(self._current_section_path)
            key_order = target.key_order
            keys_dict = target.keys

        if key in keys_dict:
            if self.duplicate_strategy == DuplicateStrategy.ERROR:
                raise ConfigParseError(
                    f"第 {self._line_number} 行: 重复的键 '{key}'"
                )
            elif self.duplicate_strategy == DuplicateStrategy.OVERWRITE:
                keys_dict[key] = value
            elif self.duplicate_strategy == DuplicateStrategy.MERGE:
                self._merge_value(keys_dict, key, value)
        else:
            keys_dict[key] = value
            key_order.append(key)

    def _merge_value(self, keys_dict: Dict[str, ConfigValue], key: str, new_value: ConfigValue):
        """合并重复键的值"""
        existing = keys_dict[key]

        if existing.value_type == ValueType.ARRAY and new_value.value_type == ValueType.ARRAY:
            existing.value.extend(new_value.value)
        elif existing.value_type == ValueType.ARRAY:
            existing.value.append(new_value.value)
        elif new_value.value_type == ValueType.ARRAY:
            merged_list = [existing.value] + new_value.value
            existing.value = merged_list
            existing.value_type = ValueType.ARRAY
        else:
            existing.value = [existing.value, new_value.value]
            existing.value_type = ValueType.ARRAY

    def _parse_value(self, value_str: str) -> Tuple[Any, ValueType]:
        """解析值字符串，推断类型"""
        value_str = value_str.strip()

        if not value_str:
            return "", ValueType.STRING

        if value_str.startswith('{') and value_str.endswith('}'):
            return self._parse_inline_table(value_str)

        if value_str.startswith('[') and value_str.endswith(']'):
            return self._parse_array(value_str)

        if (value_str.startswith('"') and value_str.endswith('"')) or \
           (value_str.startswith("'") and value_str.endswith("'")):
            return self._parse_quoted_string(value_str)

        lower = value_str.lower()
        if lower in ("true", "false"):
            return lower == "true", ValueType.BOOLEAN

        if lower in ("null", "none", "nil"):
            return None, ValueType.NULL

        int_match = re.match(r'^[+-]?\d+$', value_str)
        if int_match:
            try:
                return int(value_str), ValueType.INTEGER
            except ValueError:
                pass

        float_match = re.match(r'^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$', value_str)
        if float_match:
            try:
                return float(value_str), ValueType.FLOAT
            except ValueError:
                pass

        return value_str, ValueType.STRING

    def _parse_quoted_string(self, value_str: str) -> Tuple[str, ValueType]:
        """解析带引号的字符串"""
        quote_char = value_str[0]
        content = value_str[1:-1]

        if quote_char == '"':
            result = []
            i = 0
            while i < len(content):
                if content[i] == '\\' and i + 1 < len(content):
                    next_char = content[i + 1]
                    if next_char == 'n':
                        result.append('\n')
                    elif next_char == 't':
                        result.append('\t')
                    elif next_char == 'r':
                        result.append('\r')
                    elif next_char == '"':
                        result.append('"')
                    elif next_char == '\\':
                        result.append('\\')
                    elif next_char == "'":
                        result.append("'")
                    elif next_char == '0':
                        result.append('\0')
                    else:
                        result.append('\\')
                        result.append(next_char)
                    i += 2
                else:
                    result.append(content[i])
                    i += 1
            content = ''.join(result)

        return content, ValueType.STRING

    def _parse_array(self, value_str: str) -> Tuple[List[Any], ValueType]:
        """解析数组"""
        inner = value_str[1:-1].strip()
        if not inner:
            return [], ValueType.ARRAY

        elements = []
        current = ""
        depth = 0
        in_single_quote = False
        in_double_quote = False

        for ch in inner:
            if ch == "'" and not in_double_quote:
                in_single_quote = not in_single_quote
                current += ch
            elif ch == '"' and not in_single_quote:
                in_double_quote = not in_double_quote
                current += ch
            elif ch in ('[', '{') and not in_single_quote and not in_double_quote:
                depth += 1
                current += ch
            elif ch in (']', '}') and not in_single_quote and not in_double_quote:
                depth -= 1
                current += ch
            elif ch == ',' and depth == 0 and not in_single_quote and not in_double_quote:
                elem_val, _ = self._parse_value(current.strip())
                elements.append(elem_val)
                current = ""
            else:
                current += ch

        if current.strip():
            elem_val, _ = self._parse_value(current.strip())
            elements.append(elem_val)

        return elements, ValueType.ARRAY

    def _parse_inline_table(self, value_str: str) -> Tuple[Dict[str, Any], ValueType]:
        """解析内联表"""
        inner = value_str[1:-1].strip()
        if not inner:
            return {}, ValueType.INLINE_TABLE

        result = {}
        current_key = ""
        current_value = ""
        state = "key"
        depth = 0
        in_single_quote = False
        in_double_quote = False

        for ch in inner:
            if state == "key":
                if ch == "'" and not in_double_quote:
                    in_single_quote = not in_single_quote
                    current_key += ch
                elif ch == '"' and not in_single_quote:
                    in_double_quote = not in_double_quote
                    current_key += ch
                elif ch == '=' and not in_single_quote and not in_double_quote and depth == 0:
                    state = "value"
                    current_key = current_key.strip()
                    if (current_key.startswith('"') and current_key.endswith('"')) or \
                       (current_key.startswith("'") and current_key.endswith("'")):
                        current_key = current_key[1:-1]
                else:
                    current_key += ch
            elif state == "value":
                if ch == "'" and not in_double_quote:
                    in_single_quote = not in_single_quote
                    current_value += ch
                elif ch == '"' and not in_single_quote:
                    in_double_quote = not in_double_quote
                    current_value += ch
                elif ch in ('[', '{') and not in_single_quote and not in_double_quote:
                    depth += 1
                    current_value += ch
                elif ch in (']', '}') and not in_single_quote and not in_double_quote:
                    depth -= 1
                    current_value += ch
                elif ch == ',' and depth == 0 and not in_single_quote and not in_double_quote:
                    val, _ = self._parse_value(current_value.strip())
                    result[current_key] = val
                    current_key = ""
                    current_value = ""
                    state = "key"
                else:
                    current_value += ch

        if state == "value" and current_key:
            val, _ = self._parse_value(current_value.strip())
            result[current_key] = val

        return result, ValueType.INLINE_TABLE


class ConfigSerializer:
    """配置文件序列化器"""

    def __init__(
        self,
        preserve_comments: bool = True,
        sort_keys: bool = False,
        sort_sections: bool = False,
        indent: int = 2,
        quote_strategy: str = "auto",
        comment_prefix: str = "# ",
    ):
        self.preserve_comments = preserve_comments
        self.sort_keys = sort_keys
        self.sort_sections = sort_sections
        self.indent = indent
        self.quote_strategy = quote_strategy
        self.comment_prefix = comment_prefix

    def serialize(self, doc: ConfigDocument) -> str:
        """将 ConfigDocument 序列化为配置文本"""
        lines: List[str] = []

        if doc._global_comment and self.preserve_comments:
            lines.append(f"{self.comment_prefix}{doc._global_comment.text}")
            lines.append("")

        global_keys_order = self._get_ordered_keys(
            doc._global_keys, doc._global_key_order, self.sort_keys
        )
        for key in global_keys_order:
            value = doc._global_keys[key]
            self._serialize_key_value(lines, key, value, 0)

        if global_keys_order and doc.root.subsections:
            lines.append("")

        section_order = self._get_ordered_keys(
            doc.root.subsections, doc.root.subsection_order, self.sort_sections
        )
        for section_name in section_order:
            section = doc.root.subsections[section_name]
            self._serialize_section(lines, section, [section_name], 0)

        return "\n".join(lines)

    def _serialize_section(
        self, lines: List[str], section: Section, path: List[str], depth: int
    ):
        """序列化一个小节"""
        if section.comment and self.preserve_comments:
            lines.append(f"{self.comment_prefix}{section.comment.text}")

        section_path = ".".join(self._quote_section_name(p) for p in path)
        lines.append(f"[{section_path}]")

        key_order = self._get_ordered_keys(
            section.keys, section.key_order, self.sort_keys
        )
        for key in key_order:
            value = section.keys[key]
            self._serialize_key_value(lines, key, value, depth + self.indent)

        subsection_order = self._get_ordered_keys(
            section.subsections, section.subsection_order, self.sort_sections
        )
        for sub_name in subsection_order:
            if key_order or any(
                s.keys or s.subsections for s in section.subsections.values()
            ):
                lines.append("")
            subsection = section.subsections[sub_name]
            self._serialize_section(lines, subsection, path + [sub_name], depth + self.indent)

    def _quote_section_name(self, name: str) -> str:
        """对小节名称中的特殊字符进行引号包裹"""
        if re.match(r'^[a-zA-Z_][a-zA-Z0-9_\-]*$', name):
            return name
        return f'"{name}"'

    def _serialize_key_value(
        self, lines: List[str], key: str, value: ConfigValue, indent: int
    ):
        """序列化键值对"""
        indent_str = " " * indent

        if value.comment and self.preserve_comments and not value.comment.inline:
            lines.append(f"{indent_str}{self.comment_prefix}{value.comment.text}")

        serialized_value = self._serialize_value(value)

        if value.comment and self.preserve_comments and value.comment.inline:
            line = f"{indent_str}{key} = {serialized_value}  {self.comment_prefix}{value.comment.text}"
        else:
            line = f"{indent_str}{key} = {serialized_value}"

        lines.append(line)

    def _serialize_value(self, config_value: ConfigValue) -> str:
        """序列化单个值"""
        value = config_value.value
        value_type = config_value.value_type

        if value_type == ValueType.NULL or value is None:
            return "null"

        if value_type == ValueType.BOOLEAN:
            return "true" if value else "false"

        if value_type == ValueType.INTEGER:
            return str(value)

        if value_type == ValueType.FLOAT:
            return self._format_float(value)

        if value_type == ValueType.ARRAY:
            return self._serialize_array(value)

        if value_type == ValueType.INLINE_TABLE:
            return self._serialize_inline_table(value)

        return self._serialize_string(str(value))

    def _format_float(self, value: float) -> str:
        """格式化浮点数"""
        if value != value:
            return "nan"
        if value == float("inf"):
            return "inf"
        if value == float("-inf"):
            return "-inf"

        result = repr(value)
        if "e" not in result and "." not in result:
            result = f"{value:.1f}"
        return result

    def _serialize_array(self, arr: List[Any]) -> str:
        """序列化数组"""
        if not arr:
            return "[]"

        elements = []
        for item in arr:
            if isinstance(item, bool):
                elements.append("true" if item else "false")
            elif isinstance(item, int):
                elements.append(str(item))
            elif isinstance(item, float):
                elements.append(self._format_float(item))
            elif isinstance(item, list):
                elements.append(self._serialize_array(item))
            elif isinstance(item, dict):
                elements.append(self._serialize_inline_table(item))
            elif item is None:
                elements.append("null")
            else:
                elements.append(self._serialize_string(str(item)))

        return "[" + ", ".join(elements) + "]"

    def _serialize_inline_table(self, table: Dict[str, Any]) -> str:
        """序列化内联表"""
        if not table:
            return "{}"

        pairs = []
        for key, value in table.items():
            key_str = self._quote_key(key)
            if isinstance(value, bool):
                val_str = "true" if value else "false"
            elif isinstance(value, int):
                val_str = str(value)
            elif isinstance(value, float):
                val_str = self._format_float(value)
            elif isinstance(value, list):
                val_str = self._serialize_array(value)
            elif isinstance(value, dict):
                val_str = self._serialize_inline_table(value)
            elif value is None:
                val_str = "null"
            else:
                val_str = self._serialize_string(str(value))
            pairs.append(f"{key_str} = {val_str}")

        return "{ " + ", ".join(pairs) + " }"

    def _quote_key(self, key: str) -> str:
        """对键名进行必要的引号包裹"""
        if re.match(r'^[a-zA-Z_][a-zA-Z0-9_\-]*$', key):
            return key
        return f'"{key}"'

    def _serialize_string(self, value: str) -> str:
        """序列化字符串，根据策略决定是否添加引号"""
        if self.quote_strategy == "always":
            return self._double_quote(value)

        if self.quote_strategy == "never":
            return value

        if self._needs_quoting(value):
            return self._double_quote(value)

        return value

    def _needs_quoting(self, value: str) -> bool:
        """判断字符串是否需要引号包裹"""
        if not value:
            return True

        if value[0].isspace() or value[-1].isspace():
            return True

        special_chars = set('=[]{}#;,"\n\r\t\\')
        if any(ch in special_chars for ch in value):
            return True

        if value.lower() in ("true", "false", "null", "none", "nil"):
            return True

        if re.match(r'^[+-]?\d+$', value):
            return True
        if re.match(r'^[+-]?(\d+\.\d*|\.\d+)([eE][+-]?\d+)?$', value):
            return True

        if value.startswith('[') and value.endswith(']'):
            return True
        if value.startswith('{') and value.endswith('}'):
            return True

        return False

    def _double_quote(self, value: str) -> str:
        """使用双引号包裹字符串，处理转义字符"""
        escaped = (
            value.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\t", "\\t")
            .replace("\r", "\\r")
        )
        return f'"{escaped}"'

    def _get_ordered_keys(
        self,
        items: Dict[str, Any],
        order: List[str],
        sort: bool,
    ) -> List[str]:
        """获取排序后的键列表"""
        if sort:
            return sorted(items.keys())

        result = list(order)
        for key in items.keys():
            if key not in result:
                result.append(key)
        return result


def parse_config(
    text: str,
    duplicate_strategy: DuplicateStrategy = DuplicateStrategy.ERROR,
) -> ConfigDocument:
    """便捷函数：解析配置文本"""
    parser = ConfigParser(duplicate_strategy=duplicate_strategy)
    return parser.parse(text)


def serialize_config(
    doc: ConfigDocument,
    preserve_comments: bool = True,
    sort_keys: bool = False,
    sort_sections: bool = False,
    quote_strategy: str = "auto",
) -> str:
    """便捷函数：序列化配置文档"""
    serializer = ConfigSerializer(
        preserve_comments=preserve_comments,
        sort_keys=sort_keys,
        sort_sections=sort_sections,
        quote_strategy=quote_strategy,
    )
    return serializer.serialize(doc)


def config_to_dict(doc: ConfigDocument) -> Dict[str, Any]:
    """将 ConfigDocument 转换为普通字典"""
    result: Dict[str, Any] = {}

    for key, config_value in doc._global_keys.items():
        result[key] = config_value.value

    def _section_to_dict(section: Section) -> Dict[str, Any]:
        d: Dict[str, Any] = {}
        for key, config_value in section.keys.items():
            d[key] = config_value.value
        for sub_name, subsection in section.subsections.items():
            d[sub_name] = _section_to_dict(subsection)
        return d

    for name, section in doc.root.subsections.items():
        result[name] = _section_to_dict(section)

    return result


def dict_to_config(data: Dict[str, Any]) -> ConfigDocument:
    """将普通字典转换为 ConfigDocument"""
    doc = ConfigDocument()

    def _infer_type(value: Any) -> Tuple[Any, ValueType]:
        if value is None:
            return None, ValueType.NULL
        if isinstance(value, bool):
            return value, ValueType.BOOLEAN
        if isinstance(value, int):
            return value, ValueType.INTEGER
        if isinstance(value, float):
            return value, ValueType.FLOAT
        if isinstance(value, list):
            return value, ValueType.ARRAY
        if isinstance(value, dict):
            return value, ValueType.INLINE_TABLE
        return str(value), ValueType.STRING

    section_keys = {}
    for key, value in data.items():
        if isinstance(value, dict) and not any(
            isinstance(v, (dict, list)) for v in value.values()
        ) and len(value) <= 5:
            is_nested = any(isinstance(v, dict) for v in value.values())
            if is_nested:
                section_keys[key] = value
            else:
                section_keys[key] = value
        elif isinstance(value, dict):
            section_keys[key] = value
        else:
            val, vtype = _infer_type(value)
            doc._global_keys[key] = ConfigValue(value=val, value_type=vtype)
            doc._global_key_order.append(key)

    def _build_section(section: Section, data: Dict[str, Any]):
        for key, value in data.items():
            if isinstance(value, dict):
                has_nested = any(isinstance(v, dict) for v in value.values())
                if has_nested or len(value) > 5:
                    subsection = Section(name=key)
                    _build_section(subsection, value)
                    section.subsections[key] = subsection
                    section.subsection_order.append(key)
                else:
                    section.keys[key] = ConfigValue(
                        value=value, value_type=ValueType.INLINE_TABLE
                    )
                    section.key_order.append(key)
            else:
                val, vtype = _infer_type(value)
                section.keys[key] = ConfigValue(value=val, value_type=vtype)
                section.key_order.append(key)

    for key, value in section_keys.items():
        section = Section(name=key)
        _build_section(section, value)
        doc.root.subsections[key] = section
        doc.root.subsection_order.append(key)

    return doc
