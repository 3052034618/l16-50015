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
        """解析配置文本为 ConfigDocument

        支持多行数组和多行内联表，当检测到不完整的括号结构时会自动续行。
        """
        self._doc = ConfigDocument()
        self._current_section_path = []
        self._line_number = 0

        lines = text.split("\n")
        total_lines = len(lines)
        pending_comment: Optional[Comment] = None
        line_index = 0

        while line_index < total_lines:
            self._line_number = line_index + 1
            line = lines[line_index]
            stripped = line.strip()

            if not stripped:
                pending_comment = None
                line_index += 1
                continue

            if self._is_comment(stripped):
                comment_text = self._extract_comment(stripped)
                pending_comment = Comment(text=comment_text, inline=False)
                line_index += 1
                continue

            section_match = re.match(r'^\[(.+?)\]\s*$', stripped)
            if section_match:
                section_path_str = section_match.group(1).strip()
                section_path = self._parse_section_path(section_path_str)
                self._current_section_path = section_path
                self._handle_section(section_path, pending_comment)
                pending_comment = None
                line_index += 1
                continue

            if '=' in stripped:
                raw_key, value_part = self._split_key_value(stripped)

                value_str, end_line, inline_comment = self._read_value(
                    lines, line_index, value_part.strip()
                )

                self._line_number = end_line

                try:
                    value, value_type = self._parse_value(value_str)
                except ConfigParseError as e:
                    raise ConfigParseError(
                        f"第 {line_index + 1} 行开始的值解析错误: {e}"
                    ) from e

                comment = inline_comment if inline_comment else pending_comment

                config_value = ConfigValue(
                    value=value,
                    value_type=value_type,
                    comment=comment,
                    raw_value=value_str,
                )

                self._add_key_value(raw_key, config_value)
                pending_comment = None
                line_index = end_line
                continue

            raise ConfigParseError(
                f"第 {self._line_number} 行无法解析: {line}"
            )

        return self._doc

    def _read_value(
        self,
        lines: List[str],
        start_line_index: int,
        first_line_value: str,
    ) -> Tuple[str, int, Optional[Comment]]:
        """读取值，支持多行数组和多行内联表

        返回: (完整值字符串, 结束行号(1-based), 行内注释)
        """
        value_str = first_line_value
        end_line = start_line_index
        inline_comment = None

        bracket_level = self._count_bracket_level(value_str)
        if bracket_level <= 0:
            comment_pos = self._find_comment_position(value_str)
            if comment_pos is not None:
                comment_text = value_str[comment_pos + 1:].strip()
                value_str = value_str[:comment_pos].strip()
                inline_comment = Comment(text=comment_text, inline=True)
            return value_str, start_line_index + 1, inline_comment

        current_line_index = start_line_index + 1
        total_lines = len(lines)

        while current_line_index < total_lines and bracket_level > 0:
            end_line = current_line_index
            line = lines[current_line_index].strip()

            if not line:
                current_line_index += 1
                continue

            if self._is_comment(line):
                current_line_index += 1
                continue

            comment_pos_in_line = self._find_comment_position_in_line(line)
            line_without_comment = line[:comment_pos_in_line].strip() if comment_pos_in_line is not None else line

            new_bracket_level = self._count_bracket_level(value_str + " " + line_without_comment)

            if new_bracket_level <= 0:
                bracket_level = new_bracket_level
                comment_pos = self._find_comment_position_from_end(value_str + " " + line)
                if comment_pos is not None:
                    comment_text = (value_str + " " + line)[comment_pos + 1:].strip()
                    value_str = (value_str + " " + line)[:comment_pos].strip()
                    inline_comment = Comment(text=comment_text, inline=True)
                else:
                    value_str += " " + line
                break
            else:
                value_str += " " + line_without_comment
                bracket_level = new_bracket_level

            current_line_index += 1

        if bracket_level > 0:
            open_char = '[' if value_str.lstrip().startswith('[') else '{'
            close_char = ']' if open_char == '[' else '}'
            raise ConfigParseError(
                f"第 {start_line_index + 1} 行开始的{'数组' if open_char == '[' else '内联表'} "
                f"缺少闭合的 '{close_char}'，到第 {end_line + 1} 行仍未匹配"
            )

        return value_str.strip(), end_line + 1, inline_comment

    def _find_comment_position_in_line(self, text: str) -> Optional[int]:
        """在单行中查找注释位置（用于多行结构的中间行）

        规则：只要不在引号内部的注释符号，就是注释开始。
        不考虑括号深度，因为在多行数组/表内部，注释应该被忽略。
        """
        in_single_quote = False
        in_double_quote = False

        for i, ch in enumerate(text):
            if ch == "'" and not in_double_quote:
                in_single_quote = not in_single_quote
            elif ch == '"' and not in_single_quote:
                if i == 0 or text[i - 1] != '\\':
                    in_double_quote = not in_double_quote
            elif ch in self.comment_prefixes and not in_single_quote and not in_double_quote:
                return i

        return None

    def _count_bracket_level(self, text: str) -> int:
        """计算括号层级（正数表示未闭合的左括号数）"""
        in_single_quote = False
        in_double_quote = False
        level = 0

        i = 0
        while i < len(text):
            ch = text[i]
            if ch == "'" and not in_double_quote:
                in_single_quote = not in_single_quote
            elif ch == '"' and not in_single_quote:
                in_double_quote = not in_double_quote
                if i > 0 and text[i - 1] == '\\':
                    pass
            elif ch == '\\' and in_double_quote:
                i += 1
                continue
            elif not in_single_quote and not in_double_quote:
                if ch in '[{':
                    level += 1
                elif ch in ']}':
                    level -= 1
            i += 1

        return level

    def _find_comment_position_from_end(self, text: str) -> Optional[int]:
        """从后往前查找注释位置，用于多行值的尾部注释"""
        in_single_quote = False
        in_double_quote = False
        bracket_level = 0

        for i, ch in enumerate(text):
            if ch == "'" and not in_double_quote:
                in_single_quote = not in_single_quote
            elif ch == '"' and not in_single_quote:
                if i == 0 or text[i - 1] != '\\':
                    in_double_quote = not in_double_quote
            elif ch == '[' and not in_single_quote and not in_double_quote:
                bracket_level += 1
            elif ch == ']' and not in_single_quote and not in_double_quote:
                bracket_level -= 1
            elif ch == '{' and not in_single_quote and not in_double_quote:
                bracket_level += 1
            elif ch == '}' and not in_single_quote and not in_double_quote:
                bracket_level -= 1
            elif ch in self.comment_prefixes and not in_single_quote and not in_double_quote and bracket_level == 0:
                return i

        return None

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
        """解析小节路径，严格遵循 TOML 引用规则

        TOML 引用规则:
        - 未被引号包裹的点号是层级分隔符
        - 双引号 "..." 支持转义字符 (\n, \t, \", \\, etc.)
        - 单引号 '...' 是字面量字符串，不支持转义
        - 每一级可以独立选择是否加引号
        - 只要被引号包裹，里面的点号就不是分隔符

        示例:
        [parent.child]              → ['parent', 'child']
        [parent."child section"]    → ['parent', 'child section']
        ["a.b.c"]                   → ['a.b.c']  (整体引用，点号不是分隔符)
        [a."b.c".d]                 → ['a', 'b.c', 'd']
        ["path.with \\backslash"]   → ['path.with \backslash']
        [''.key]                    → ['', 'key']  (空字符串小节名)
        """
        path_str = path_str.strip()
        parts = []
        current = ""
        in_single_quote = False
        in_double_quote = False
        current_has_quotes = False

        i = 0
        while i < len(path_str):
            ch = path_str[i]

            if ch == "'" and not in_double_quote:
                in_single_quote = not in_single_quote
                current_has_quotes = True
                current += ch
                i += 1
            elif ch == '"' and not in_single_quote:
                in_double_quote = not in_double_quote
                current_has_quotes = True
                current += ch
                i += 1
            elif ch == '\\' and in_double_quote and i + 1 < len(path_str):
                current += ch
                current += path_str[i + 1]
                i += 2
            elif ch == '.' and not in_single_quote and not in_double_quote:
                part = current.strip()
                if current_has_quotes:
                    part = self._unquote_section_name(part)
                parts.append(part)
                current = ""
                current_has_quotes = False
                i += 1
            else:
                current += ch
                i += 1

        if current.strip() or current_has_quotes:
            part = current.strip() if not current_has_quotes else current
            if current_has_quotes:
                part = self._unquote_section_name(part)
            elif part:
                part = part.strip()
            parts.append(part)

        return parts

    def _unquote_section_name(self, name: str) -> str:
        """去除小节名两端的引号"""
        if len(name) >= 2 and name[0] == name[-1] and name[0] in ('"', "'"):
            quote_char = name[0]
            content = name[1:-1]
            if quote_char == '"':
                content = self._unescape_string(content)
            return content
        return name

    def _unquote_key_name(self, name: str) -> str:
        """去除键名两端的引号，处理转义字符"""
        if len(name) >= 2 and name[0] == name[-1] and name[0] in ('"', "'"):
            quote_char = name[0]
            content = name[1:-1]
            if quote_char == '"':
                content = self._unescape_string(content)
            return content
        return name

    def _unescape_string(self, content: str) -> str:
        """处理字符串转义字符"""
        result = []
        i = 0
        while i < len(content):
            if content[i] == '\\' and i + 1 < len(content):
                next_char = content[i + 1]
                escape_map = {
                    'n': '\n', 't': '\t', 'r': '\r',
                    '"': '"', '\\': '\\', "'": "'", '0': '\0',
                }
                if next_char in escape_map:
                    result.append(escape_map[next_char])
                else:
                    result.append('\\')
                    result.append(next_char)
                i += 2
            else:
                result.append(content[i])
                i += 1
        return ''.join(result)

    def _split_key_value(self, line: str) -> Tuple[str, str]:
        """智能分割键值对，正确处理带引号的键名中的等号"""
        in_single_quote = False
        in_double_quote = False

        for i, ch in enumerate(line):
            if ch == "'" and not in_double_quote:
                in_single_quote = not in_single_quote
            elif ch == '"' and not in_single_quote:
                in_double_quote = not in_double_quote
            elif ch == '=' and not in_single_quote and not in_double_quote:
                return line[:i].rstrip(), line[i + 1:].lstrip()

        raise ConfigParseError(
            f"第 {self._line_number} 行: 键值对格式错误，缺少 '=': {line}"
        )

    def _handle_section(self, path: List[str], comment: Optional[Comment] = None) -> Section:
        """处理小节，根据重复策略处理已存在的小节"""
        existing = self._get_section_if_exists(path)
        if existing is not None:
            if self.duplicate_strategy == DuplicateStrategy.ERROR:
                raise ConfigParseError(
                    f"第 {self._line_number} 行: 重复的小节 '{'.'.join(path)}'"
                )
            elif self.duplicate_strategy == DuplicateStrategy.OVERWRITE:
                    parent = self._get_section_parent(path)
                    name = path[-1]
                    new_section = Section(name=name)
                    if comment:
                        new_section.comment = comment
                    parent.subsections[name] = new_section
                    return new_section
            elif self.duplicate_strategy == DuplicateStrategy.MERGE:
                if comment and not existing.comment:
                    existing.comment = comment
                return existing
        return self._ensure_section(path, comment)

    def _get_section_if_exists(self, path: List[str]) -> Optional[Section]:
        """检查小节是否存在，存在则返回"""
        current = self._doc.root
        for name in path:
            if name not in current.subsections:
                return None
            current = current.subsections[name]
        return current

    def _get_section_parent(self, path: List[str]) -> Section:
        """获取小节的父小节"""
        current = self._doc.root
        for name in path[:-1]:
            current = current.subsections[name]
        return current

    def _check_bracket_match(self, value_str: str) -> bool:
        """检查括号是否匹配"""
        in_single_quote = False
        in_double_quote = False
        bracket_stack = []

        bracket_pairs = {']': '[', '}': '{'}

        for ch in value_str:
            if ch == "'" and not in_double_quote:
                in_single_quote = not in_single_quote
            elif ch == '"' and not in_single_quote:
                in_double_quote = not in_double_quote
            elif not in_single_quote and not in_double_quote:
                if ch in '[{':
                    bracket_stack.append(ch)
                elif ch in ']}':
                    if not bracket_stack or bracket_stack[-1] != bracket_pairs[ch]:
                        return False
                    bracket_stack.pop()

        return len(bracket_stack) == 0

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
        """添加键值对到当前小节，支持 dotted key"""
        key_parts = self._parse_dotted_key_path(key)

        if len(key_parts) > 1:
            sub_section_path = self._current_section_path + key_parts[:-1]
            actual_key = key_parts[-1]
            target = self._ensure_section(sub_section_path)
            key_order = target.key_order
            keys_dict = target.keys
        else:
            actual_key = key_parts[0] if key_parts else key
            if not self._current_section_path:
                target = self._doc.root
                key_order = self._doc._global_key_order
                keys_dict = self._doc._global_keys
            else:
                target = self._ensure_section(self._current_section_path)
                key_order = target.key_order
                keys_dict = target.keys

        if actual_key in keys_dict:
            if self.duplicate_strategy == DuplicateStrategy.ERROR:
                raise ConfigParseError(
                    f"第 {self._line_number} 行: 重复的键 '{actual_key}'"
                )
            elif self.duplicate_strategy == DuplicateStrategy.OVERWRITE:
                keys_dict[actual_key] = value
            elif self.duplicate_strategy == DuplicateStrategy.MERGE:
                self._merge_value(keys_dict, actual_key, value)
        else:
            keys_dict[actual_key] = value
            key_order.append(actual_key)

    def _parse_dotted_key_path(self, key: str) -> List[str]:
        """解析 dotted key 路径，遵循 TOML 引用规则"""
        if len(key) >= 2:
            if key[0] == key[-1] and key[0] in ('"', "'"):
                quote_char = key[0]
                fully_quoted = True
                i = 1
                escaped = False
                while i < len(key) - 1:
                    ch = key[i]
                    if escaped:
                        escaped = False
                    elif ch == '\\' and quote_char == '"':
                        escaped = True
                    elif ch == quote_char:
                        fully_quoted = False
                        break
                    i += 1
                if fully_quoted and not escaped:
                    return [self._unquote_key_name(key)]

        parts: List[str] = []
        current = []
        i = 0
        in_double_quote = False
        in_single_quote = False
        escaped = False

        while i < len(key):
            ch = key[i]

            if escaped:
                current.append(ch)
                escaped = False
                i += 1
                continue

            if in_double_quote:
                if ch == '\\':
                    escaped = True
                    current.append(ch)
                elif ch == '"':
                    in_double_quote = False
                    current.append(ch)
                else:
                    current.append(ch)
                i += 1
                continue

            if in_single_quote:
                if ch == "'":
                    in_single_quote = False
                    current.append(ch)
                else:
                    current.append(ch)
                i += 1
                continue

            if ch == '"':
                in_double_quote = True
                current.append(ch)
                i += 1
                continue
            if ch == "'":
                in_single_quote = True
                current.append(ch)
                i += 1
                continue

            if ch == '.':
                if current:
                    parts.append(self._unquote_key_name(''.join(current)))
                    current = []
                i += 1
                continue

            current.append(ch)
            i += 1

        if current:
            parts.append(self._unquote_key_name(''.join(current)))

        if not parts:
            parts = [key]
        return parts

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

        if value_str.startswith('{'):
            if value_str.endswith('}') and self._check_bracket_match(value_str):
                return self._parse_inline_table(value_str)
            raise ConfigParseError(
                f"第 {self._line_number} 行: 内联表格式错误，缺少闭合的 '}}' 或括号不匹配: {value_str}"
            )

        if value_str.startswith('['):
            if value_str.endswith(']') and self._check_bracket_match(value_str):
                return self._parse_array(value_str)
            raise ConfigParseError(
                f"第 {self._line_number} 行: 数组格式错误，缺少闭合的 ']' 或括号不匹配: {value_str}"
            )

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
            content = self._unescape_string(content)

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
    """配置文件序列化器

    格式选项:
    - array_style: 数组格式
        - "single-line": 单行数组 (默认)
        - "multi-line": 多行数组，每个元素一行
        - "auto": 根据数组长度自动选择
    - array_multiline_threshold: 自动模式下转为多行的元素数量阈值
    - inline_table_style: 内联表格式
        - "single-line": 单行内联表 (默认)
        - "multi-line": 多行内联表
        - "expand": 展开为独立小节
    - indent: 缩进空格数 (默认 2)
    - preserve_comments: 是否保留注释
    - sort_keys: 是否对键排序
    - sort_sections: 是否对小节排序
    - quote_strategy: 字符串引号策略
    - comment_prefix: 注释前缀
    """

    def __init__(
        self,
        preserve_comments: bool = True,
        sort_keys: bool = False,
        sort_sections: bool = False,
        indent: int = 2,
        quote_strategy: str = "auto",
        comment_prefix: str = "# ",
        array_style: str = "single-line",
        array_multiline_threshold: int = 5,
        inline_table_style: str = "single-line",
        compact_arrays: bool = True,
        expand_subsection_threshold: int = 3,
    ):
        self.preserve_comments = preserve_comments
        self.sort_keys = sort_keys
        self.sort_sections = sort_sections
        self.indent = indent
        self.quote_strategy = quote_strategy
        self.comment_prefix = comment_prefix
        self.array_style = array_style
        self.array_multiline_threshold = array_multiline_threshold
        self.inline_table_style = inline_table_style
        self.compact_arrays = compact_arrays
        self.expand_subsection_threshold = expand_subsection_threshold

    def serialize(self, doc: ConfigDocument) -> str:
        """将 ConfigDocument 序列化为配置文本"""
        lines: List[str] = []

        if doc._global_comment and self.preserve_comments:
            lines.append(f"{self.comment_prefix}{doc._global_comment.text}")
            lines.append("")

        global_keys_order = self._get_ordered_keys(
            doc._global_keys, doc._global_key_order, self.sort_keys
        )

        expanded_global_sections = {}
        expanded_global_keys = {}

        if self.inline_table_style == "expand" or self.inline_table_style == "expand-dotted":
            for key in global_keys_order:
                value = doc._global_keys[key]
                if value.value_type == ValueType.INLINE_TABLE:
                    self._expand_inline_table(
                        expanded_global_sections,
                        expanded_global_keys,
                        [],
                        key,
                        value,
                    )
                else:
                    expanded_global_keys[key] = value

            flat_global_keys = list(expanded_global_keys.keys())
            for key in flat_global_keys:
                self._serialize_key_value(lines, key, expanded_global_keys[key], 0, [], allow_dotted_key=True)

            if flat_global_keys and (expanded_global_sections or doc.root.subsections):
                lines.append("")
        else:
            for key in global_keys_order:
                value = doc._global_keys[key]
                self._serialize_key_value(lines, key, value, 0, [])

            if global_keys_order and doc.root.subsections:
                lines.append("")

        if self.inline_table_style == "expand" or self.inline_table_style == "expand-dotted":
            for section_name, (section_data, subsections) in expanded_global_sections.items():
                temp_section = Section(name=section_name)
                temp_section.keys = section_data
                temp_section.subsections = subsections
                temp_section.key_order = list(section_data.keys())
                temp_section.subsection_order = list(subsections.keys())
                if lines and lines[-1] != "":
                    lines.append("")
                self._serialize_section(
                    lines, temp_section, [section_name], 0, expanded=True
                )

            section_order = self._get_ordered_keys(
                doc.root.subsections, doc.root.subsection_order, self.sort_sections
            )
            for section_name in section_order:
                section = doc.root.subsections[section_name]
                if lines and lines[-1] != "":
                    lines.append("")
                self._serialize_section(lines, section, [section_name], 0, expanded=True)
        else:
            section_order = self._get_ordered_keys(
                doc.root.subsections, doc.root.subsection_order, self.sort_sections
            )
            for section_name in section_order:
                section = doc.root.subsections[section_name]
                self._serialize_section(lines, section, [section_name], 0)

        return "\n".join(lines)

    def _expand_inline_table(
        self,
        sections_out: Dict[str, Tuple[Dict[str, ConfigValue], Dict[str, Any]]],
        keys_out: Dict[str, ConfigValue],
        base_path: List[str],
        current_key: str,
        config_value: ConfigValue,
    ):
        """将内联表展开为小节或 dotted key"""
        use_dotted = self.inline_table_style == "expand-dotted"
        table_data = config_value.value

        if use_dotted and len(table_data) <= self.expand_subsection_threshold:
            for sub_key, sub_val in table_data.items():
                full_key = f"{current_key}.{sub_key}" if current_key else sub_key
                if isinstance(sub_val, dict):
                    sub_config = ConfigValue(
                        value=sub_val, value_type=ValueType.INLINE_TABLE,
                        comment=None, raw_value=None,
                    )
                    self._expand_inline_table(
                        sections_out, keys_out, base_path, full_key, sub_config,
                    )
                else:
                    vt = self._infer_value_type(sub_val)
                    keys_out[full_key] = ConfigValue(
                        value=sub_val, value_type=vt, comment=None, raw_value=None,
                    )
        else:
            section_keys: Dict[str, ConfigValue] = {}
            section_subs: Dict[str, Any] = {}

            for sub_key, sub_val in table_data.items():
                if isinstance(sub_val, dict):
                    sub_config = ConfigValue(
                        value=sub_val, value_type=ValueType.INLINE_TABLE,
                        comment=None, raw_value=None,
                    )
                    sub_sections = {}
                    sub_keys = {}
                    self._expand_inline_table(
                        sub_sections, sub_keys, [], sub_key, sub_config,
                    )
                    if sub_keys:
                        for k, v in sub_keys.items():
                            if use_dotted:
                                full_key = f"{sub_key}.{k}"
                                section_keys[full_key] = v
                            else:
                                if sub_key not in section_subs:
                                    section_subs[sub_key] = ({}, {})
                                section_subs[sub_key][0][k] = v
                    if sub_sections:
                        for sk, (sv, ss) in sub_sections.items():
                            if sub_key not in section_subs:
                                section_subs[sub_key] = ({}, {})
                            section_subs[sub_key][1][sk] = (sv, ss)
                else:
                    vt = self._infer_value_type(sub_val)
                    section_keys[sub_key] = ConfigValue(
                        value=sub_val, value_type=vt, comment=None, raw_value=None,
                    )

            sections_out[current_key] = (section_keys, section_subs)

    def _infer_value_type(self, value: Any) -> ValueType:
        """根据值内容推断 ValueType"""
        if value is None:
            return ValueType.NULL
        if isinstance(value, bool):
            return ValueType.BOOLEAN
        if isinstance(value, int):
            return ValueType.INTEGER
        if isinstance(value, float):
            return ValueType.FLOAT
        if isinstance(value, list):
            return ValueType.ARRAY
        if isinstance(value, dict):
            return ValueType.INLINE_TABLE
        return ValueType.STRING

    def _serialize_section(
        self, lines: List[str], section: Section, path: List[str], depth: int,
        expanded: bool = False,
    ):
        """序列化一个小节"""
        if section.comment and self.preserve_comments:
            lines.append(f"{self.comment_prefix}{section.comment.text}")

        section_path = ".".join(self._quote_section_name(p) for p in path)
        lines.append(f"[{section_path}]")

        key_order = self._get_ordered_keys(
            section.keys, section.key_order, self.sort_keys
        )

        if expanded or self.inline_table_style in ("expand", "expand-dotted"):
            expanded_section_keys: Dict[str, ConfigValue] = {}
            expanded_subs: Dict[str, Section] = {}

            for key in key_order:
                value = section.keys[key]
                if value.value_type == ValueType.INLINE_TABLE:
                    use_dotted = self.inline_table_style == "expand-dotted"
                    if use_dotted and len(value.value) <= self.expand_subsection_threshold:
                        for sk, sv in value.value.items():
                            full_key = f"{key}.{sk}"
                            vt = self._infer_value_type(sv)
                            cv = ConfigValue(
                                value=sv, value_type=vt, comment=None, raw_value=None,
                            )
                            if vt == ValueType.INLINE_TABLE:
                                continue
                            expanded_section_keys[full_key] = cv
                    else:
                        new_section = Section(name=key)
                        for sk, sv in value.value.items():
                            vt = self._infer_value_type(sv)
                            cv = ConfigValue(
                                value=sv, value_type=vt, comment=None, raw_value=None,
                            )
                            new_section.keys[sk] = cv
                            new_section.key_order.append(sk)
                        expanded_subs[key] = new_section
                else:
                    expanded_section_keys[key] = value

            final_keys = self._get_ordered_keys(
                expanded_section_keys, list(expanded_section_keys.keys()), self.sort_keys
            )
            for key in final_keys:
                value = expanded_section_keys[key]
                self._serialize_key_value(
                    lines, key, value, depth + self.indent, path, allow_dotted_key=True,
                )

            if final_keys:
                lines.append("")

            subsection_order = self._get_ordered_keys(
                dict(list(section.subsections.items()) + list(expanded_subs.items())),
                section.subsection_order + list(expanded_subs.keys()),
                self.sort_sections,
            )
            for sub_name in subsection_order:
                if sub_name in expanded_subs:
                    subsection = expanded_subs[sub_name]
                else:
                    subsection = section.subsections[sub_name]
                self._serialize_section(
                    lines, subsection, path + [sub_name], depth + self.indent,
                    expanded=True,
                )
        else:
            for key in key_order:
                value = section.keys[key]
                self._serialize_key_value(
                    lines, key, value, depth + self.indent, path,
                )

            subsection_order = self._get_ordered_keys(
                section.subsections, section.subsection_order, self.sort_sections
            )
            for sub_name in subsection_order:
                if key_order or any(
                    s.keys or s.subsections for s in section.subsections.values()
                ):
                    lines.append("")
                subsection = section.subsections[sub_name]
                self._serialize_section(
                    lines, subsection, path + [sub_name], depth + self.indent,
                )

    def _quote_section_name(self, name: str) -> str:
        """对小节名称中的特殊字符进行引号包裹"""
        if re.match(r'^[a-zA-Z_][a-zA-Z0-9_\-]*$', name):
            return name
        return self._double_quote(name)

    def _serialize_key_value(
        self, lines: List[str], key: str, value: ConfigValue, indent: int,
        section_path: Optional[List[str]] = None,
        allow_dotted_key: bool = False,
    ):
        """序列化键值对，支持多行数组和多行内联表"""
        indent_str = " " * indent

        if value.comment and self.preserve_comments and not value.comment.inline:
            lines.append(f"{indent_str}{self.comment_prefix}{value.comment.text}")

        key_str = self._quote_key(key, allow_dotted=allow_dotted_key)

        is_multiline_array = (
            value.value_type == ValueType.ARRAY
            and self._should_use_multiline_array(value.value)
        )

        is_multiline_table = (
            value.value_type == ValueType.INLINE_TABLE
            and self.inline_table_style == "multi-line"
            and len(value.value) > 1
        )

        if is_multiline_array:
            self._serialize_multiline_array(lines, key_str, value, indent)
        elif is_multiline_table:
            self._serialize_multiline_inline_table(lines, key_str, value, indent)
        else:
            serialized_value = self._serialize_value(value)
            if value.comment and self.preserve_comments and value.comment.inline:
                line = f"{indent_str}{key_str} = {serialized_value}  {self.comment_prefix}{value.comment.text}"
            else:
                line = f"{indent_str}{key_str} = {serialized_value}"
            lines.append(line)

    def _should_use_multiline_array(self, arr: List[Any]) -> bool:
        """判断是否应该使用多行数组"""
        if self.array_style == "single-line":
            return False
        if self.array_style == "multi-line":
            return True
        if self.array_style == "auto":
            return len(arr) >= self.array_multiline_threshold
        return False

    def _serialize_multiline_array(
        self, lines: List[str], key_str: str, value: ConfigValue, indent: int
    ):
        """序列化多行数组，支持内联表多行嵌套"""
        indent_str = " " * indent
        inner_indent = " " * (indent + self.indent)
        table_inner_indent = " " * (indent + self.indent * 2)

        arr = value.value
        if not arr:
            lines.append(f"{indent_str}{key_str} = []")
            return

        lines.append(f"{indent_str}{key_str} = [")

        for i, item in enumerate(arr):
            comma = "," if i < len(arr) - 1 else ""

            if isinstance(item, dict) and (
                self.inline_table_style in ("multi-line", "expand", "expand-dotted")
                or len(item) > 2
            ):
                self._serialize_multiline_table_in_array(
                    lines, item, indent + self.indent, table_inner_indent, comma
                )
            elif isinstance(item, list) and (
                self.array_style in ("multi-line", "auto")
                or len(item) > 3
            ):
                self._serialize_multiline_nested_array(
                    lines, item, indent + self.indent, table_inner_indent, comma
                )
            else:
                item_str = self._serialize_array_element(item)
                lines.append(f"{inner_indent}{item_str}{comma}")

        if value.comment and self.preserve_comments and value.comment.inline:
            lines.append(f"{indent_str}]  {self.comment_prefix}{value.comment.text}")
        else:
            lines.append(f"{indent_str}]")

    def _serialize_multiline_table_in_array(
        self, lines: List[str], table: Dict, indent: int, inner_indent: str, comma: str
    ):
        """在多行数组中序列化多行内联表"""
        indent_str = " " * indent
        ordered_keys = list(table.keys())
        if self.sort_keys:
            ordered_keys = sorted(ordered_keys)

        open_brace_line = f"{indent_str}{{"
        lines.append(open_brace_line)
        for j, k in enumerate(ordered_keys):
            v = table[k]
            key_str = self._quote_key(k)
            val_str = self._serialize_array_element(v)
            sep = "," if j < len(ordered_keys) - 1 else ""
            lines.append(f"{inner_indent}{key_str} = {val_str}{sep}")
        close_brace_line = f"{indent_str}}}{comma}"
        lines.append(close_brace_line)

    def _serialize_multiline_nested_array(
        self, lines: List[str], arr: List, indent: int, inner_indent: str, comma: str
    ):
        """在多行数组中序列化多行嵌套数组"""
        indent_str = " " * indent
        table_inner_indent = " " * (indent + self.indent)

        lines.append(f"{indent_str}[")
        for j, sub_item in enumerate(arr):
            sep = "," if j < len(arr) - 1 else ""
            if isinstance(sub_item, dict) and len(sub_item) > 2:
                self._serialize_multiline_table_in_array(
                    lines, sub_item, indent + self.indent, table_inner_indent, sep
                )
            elif isinstance(sub_item, list) and len(sub_item) > 2:
                self._serialize_multiline_nested_array(
                    lines, sub_item, indent + self.indent, table_inner_indent, sep
                )
            else:
                item_str = self._serialize_array_element(sub_item)
                lines.append(f"{inner_indent}{item_str}{sep}")
        lines.append(f"{indent_str}]{comma}")

    def _serialize_array_element(self, item: Any) -> str:
        """序列化数组的单个元素"""
        if isinstance(item, bool):
            return "true" if item else "false"
        elif isinstance(item, int):
            return str(item)
        elif isinstance(item, float):
            return self._format_float(item)
        elif isinstance(item, list):
            return self._serialize_array(item)
        elif isinstance(item, dict):
            return self._serialize_inline_table(item)
        elif item is None:
            return "null"
        else:
            return self._serialize_string(str(item))

    def _serialize_multiline_inline_table(
        self, lines: List[str], key_str: str, value: ConfigValue, indent: int
    ):
        """序列化多行内联表"""
        indent_str = " " * indent
        inner_indent = " " * (indent + self.indent)

        table = value.value
        if not table:
            lines.append(f"{indent_str}{key_str} = {{}}")
            return

        lines.append(f"{indent_str}{key_str} = {{")

        items = list(table.items())
        for i, (k, v) in enumerate(items):
            key_str_item = self._quote_key(k)
            val_str = self._serialize_raw_value(v)
            comma = "," if i < len(items) - 1 else ""
            lines.append(f"{inner_indent}{key_str_item} = {val_str}{comma}")

        if value.comment and self.preserve_comments and value.comment.inline:
            lines.append(f"{indent_str}}}  {self.comment_prefix}{value.comment.text}")
        else:
            lines.append(f"{indent_str}}}")

    def _serialize_raw_value(self, value: Any) -> str:
        """序列化原始值（不带 ConfigValue 包装）"""
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, int):
            return str(value)
        if isinstance(value, float):
            return self._format_float(value)
        if isinstance(value, list):
            return self._serialize_array(value)
        if isinstance(value, dict):
            return self._serialize_inline_table(value)
        return self._serialize_string(str(value))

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

    def _quote_key(self, key: str, allow_dotted: bool = False) -> str:
        """对键名进行必要的引号包裹，TOML 标准转义"""
        if re.match(r'^[a-zA-Z_][a-zA-Z0-9_\-]*$', key):
            return key
        if allow_dotted and '.' in key:
            parts = self._parse_dotted_key_path_for_serialize(key)
            if len(parts) > 1:
                quoted_parts = []
                for p in parts:
                    if re.match(r'^[a-zA-Z_][a-zA-Z0-9_\-]*$', p):
                        quoted_parts.append(p)
                    else:
                        quoted_parts.append(self._double_quote(p))
                return '.'.join(quoted_parts)
        return self._double_quote(key)

    def _parse_dotted_key_path_for_serialize(self, key: str) -> List[str]:
        """解析 dotted key 路径用于序列化"""
        def simple_unquote(name: str) -> str:
            if len(name) >= 2 and name[0] == name[-1] and name[0] in ('"', "'"):
                quote_char = name[0]
                result = []
                escaped = False
                for i in range(1, len(name) - 1):
                    ch = name[i]
                    if escaped:
                        result.append(ch)
                        escaped = False
                    elif ch == '\\' and quote_char == '"':
                        escaped = True
                        result.append(ch)
                    else:
                        result.append(ch)
                if escaped:
                    result.append('\\')
                return ''.join(result)
            return name

        if len(key) >= 2:
            if key[0] == key[-1] and key[0] in ('"', "'"):
                quote_char = key[0]
                fully_quoted = True
                i = 1
                escaped = False
                while i < len(key) - 1:
                    ch = key[i]
                    if escaped:
                        escaped = False
                    elif ch == '\\' and quote_char == '"':
                        escaped = True
                    elif ch == quote_char:
                        fully_quoted = False
                        break
                    i += 1
                if fully_quoted and not escaped:
                    return [simple_unquote(key)]

        parts: List[str] = []
        current = []
        i = 0
        in_double_quote = False
        in_single_quote = False
        escaped = False

        while i < len(key):
            ch = key[i]

            if escaped:
                current.append(ch)
                escaped = False
                i += 1
                continue

            if in_double_quote:
                if ch == '\\':
                    escaped = True
                    current.append(ch)
                elif ch == '"':
                    in_double_quote = False
                    current.append(ch)
                else:
                    current.append(ch)
                i += 1
                continue

            if in_single_quote:
                if ch == "'":
                    in_single_quote = False
                    current.append(ch)
                else:
                    current.append(ch)
                i += 1
                continue

            if ch == '"':
                in_double_quote = True
                current.append(ch)
                i += 1
                continue
            if ch == "'":
                in_single_quote = True
                current.append(ch)
                i += 1
                continue

            if ch == '.':
                if current:
                    parts.append(simple_unquote(''.join(current)))
                    current = []
                i += 1
                continue

            current.append(ch)
            i += 1

        if current:
            parts.append(simple_unquote(''.join(current)))

        if not parts:
            parts = [key]
        return parts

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
    indent: int = 2,
    array_style: str = "single-line",
    array_multiline_threshold: int = 5,
    inline_table_style: str = "single-line",
    expand_subsection_threshold: int = 3,
) -> str:
    """便捷函数：序列化配置文档

    Args:
        doc: 配置文档对象
        preserve_comments: 是否保留注释
        sort_keys: 是否对键排序
        sort_sections: 是否对小节排序
        quote_strategy: 字符串引号策略 (auto/always/never)
        indent: 缩进空格数
        array_style: 数组格式 (single-line/multi-line/auto)
        array_multiline_threshold: 自动模式下多行数组的元素数量阈值
        inline_table_style: 内联表格式 (single-line/multi-line/expand/expand-dotted)
        expand_subsection_threshold: expand-dotted 模式下使用小节的阈值
    """
    serializer = ConfigSerializer(
        preserve_comments=preserve_comments,
        sort_keys=sort_keys,
        sort_sections=sort_sections,
        quote_strategy=quote_strategy,
        indent=indent,
        array_style=array_style,
        array_multiline_threshold=array_multiline_threshold,
        inline_table_style=inline_table_style,
        expand_subsection_threshold=expand_subsection_threshold,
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
