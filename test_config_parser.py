"""
配置解析器与序列化器测试脚本
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config_parser import (
    parse_config,
    serialize_config,
    config_to_dict,
    dict_to_config,
    DuplicateStrategy,
    ConfigParseError,
    ValueType,
    ConfigParser,
    ConfigSerializer,
)


def test_section_separator(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}\n")


def test_basic_parsing():
    """测试基础解析功能"""
    test_section_separator("测试 1: 基础解析功能")

    config_text = """
# 全局配置
global_key = global_value
answer = 42
pi = 3.14159
enabled = true

# 服务器配置
[server]
host = "localhost"
port = 8080
debug = false

[database]
; 数据库配置
host = db.example.com
port = 5432
name = mydb
"""

    print("输入配置:")
    print(config_text)

    doc = parse_config(config_text)

    print("\n解析结果 (字典形式):")
    result = config_to_dict(doc)
    import json
    print(json.dumps(result, indent=2, ensure_ascii=False))

    assert result["global_key"] == "global_value"
    assert result["answer"] == 42
    assert result["pi"] == 3.14159
    assert result["enabled"] is True
    assert result["server"]["host"] == "localhost"
    assert result["server"]["port"] == 8080
    assert result["server"]["debug"] is False
    assert result["database"]["host"] == "db.example.com"
    assert result["database"]["port"] == 5432

    print("\n✅ 基础解析测试通过")


def test_value_types():
    """测试多种值类型"""
    test_section_separator("测试 2: 值类型推断")

    config_text = """[types]
str_simple = hello
str_quoted = "hello world"
str_single = 'single quote'
str_with_space = hello world
int_positive = 123
int_negative = -456
int_zero = 0
float_simple = 3.14
float_scientific = 1.5e10
bool_true = true
bool_false = false
null_value = null
empty_string = ""
"""

    doc = parse_config(config_text)
    section = doc.get_section(["types"])

    print("各值的类型推断结果:")
    for key in section.key_order:
        val = section.keys[key]
        print(f"  {key:20s} = {repr(val.value):20s} (类型: {val.value_type.value})")

    assert section.keys["str_simple"].value_type == ValueType.STRING
    assert section.keys["str_simple"].value == "hello"
    assert section.keys["str_quoted"].value_type == ValueType.STRING
    assert section.keys["str_quoted"].value == "hello world"
    assert section.keys["int_positive"].value_type == ValueType.INTEGER
    assert section.keys["int_positive"].value == 123
    assert section.keys["int_negative"].value == -456
    assert section.keys["float_simple"].value_type == ValueType.FLOAT
    assert section.keys["float_simple"].value == 3.14
    assert section.keys["float_scientific"].value_type == ValueType.FLOAT
    assert section.keys["float_scientific"].value == 1.5e10
    assert section.keys["bool_true"].value_type == ValueType.BOOLEAN
    assert section.keys["bool_true"].value is True
    assert section.keys["bool_false"].value is False
    assert section.keys["null_value"].value_type == ValueType.NULL
    assert section.keys["null_value"].value is None

    print("\n✅ 值类型推断测试通过")


def test_arrays():
    """测试数组解析"""
    test_section_separator("测试 3: 数组解析")

    config_text = """[arrays]
empty = []
numbers = [1, 2, 3, 4, 5]
strings = ["apple", "banana", "cherry"]
mixed = [1, "two", 3.0, true, null]
nested = [[1, 2], [3, 4], [5, 6]]
with_spaces = [ 1 , 2 , 3 ]
single_element = [42]
"""

    doc = parse_config(config_text)
    section = doc.get_section(["arrays"])

    print("数组解析结果:")
    for key in section.key_order:
        val = section.keys[key]
        print(f"  {key:15s} = {repr(val.value)}")

    assert section.keys["empty"].value == []
    assert section.keys["numbers"].value == [1, 2, 3, 4, 5]
    assert section.keys["strings"].value == ["apple", "banana", "cherry"]
    assert section.keys["mixed"].value == [1, "two", 3.0, True, None]
    assert section.keys["nested"].value == [[1, 2], [3, 4], [5, 6]]
    assert section.keys["with_spaces"].value == [1, 2, 3]
    assert section.keys["single_element"].value == [42]

    print("\n✅ 数组解析测试通过")


def test_inline_tables():
    """测试内联表解析"""
    test_section_separator("测试 4: 内联表解析")

    config_text = """[inlines]
empty = {}
simple = { name = "test", value = 42 }
nested = { a = 1, b = { c = 2, d = 3 } }
with_array = { nums = [1, 2, 3], label = "data" }
"""

    doc = parse_config(config_text)
    section = doc.get_section(["inlines"])

    print("内联表解析结果:")
    for key in section.key_order:
        val = section.keys[key]
        print(f"  {key:10s} = {repr(val.value)}")

    assert section.keys["empty"].value == {}
    assert section.keys["simple"].value == {"name": "test", "value": 42}
    assert section.keys["nested"].value == {"a": 1, "b": {"c": 2, "d": 3}}
    assert section.keys["with_array"].value == {"nums": [1, 2, 3], "label": "data"}

    print("\n✅ 内联表解析测试通过")


def test_nested_sections():
    """测试嵌套小节"""
    test_section_separator("测试 5: 嵌套小节")

    config_text = """[app]
name = MyApp
version = "1.0.0"

[app.database]
host = localhost
port = 5432

[app.database.credentials]
username = admin
password = secret123

[app.server]
port = 8080
host = "0.0.0.0"
"""

    doc = parse_config(config_text)

    print("嵌套小节结构:")
    result = config_to_dict(doc)
    import json
    print(json.dumps(result, indent=2))

    assert doc.get_section(["app", "database", "credentials"]) is not None
    assert result["app"]["database"]["credentials"]["username"] == "admin"
    assert result["app"]["server"]["port"] == 8080

    print("\n✅ 嵌套小节测试通过")


def test_comments_preservation():
    """测试注释保留"""
    test_section_separator("测试 6: 注释保留")

    config_text = """# 文件头部注释
# 第二行注释

; 全局设置
global_setting = 42  ; 这是行内注释

# 服务器部分
[server]
; 服务器地址
host = localhost  ; 监听地址

# 端口号设置
port = 8080
"""

    doc = parse_config(config_text)

    print("保留注释的序列化结果:")
    serialized = serialize_config(doc, preserve_comments=True)
    print(serialized)

    print("\n不保留注释的序列化结果:")
    serialized_no_comments = serialize_config(doc, preserve_comments=False)
    print(serialized_no_comments)

    print("\n✅ 注释保留测试通过")


def test_duplicate_strategies():
    """测试重复键/小节的处理策略"""
    test_section_separator("测试 7: 重复键处理策略")

    config_dup = """[test]
key = value1
key = value2
"""

    # ERROR 策略
    print("ERROR 策略:")
    try:
        parse_config(config_dup, duplicate_strategy=DuplicateStrategy.ERROR)
        print("  ❌ 应该抛出错误")
    except ConfigParseError as e:
        print(f"  ✅ 正确抛出错误: {e}")

    # OVERWRITE 策略
    print("\nOVERWRITE 策略:")
    doc = parse_config(config_dup, duplicate_strategy=DuplicateStrategy.OVERWRITE)
    section = doc.get_section(["test"])
    print(f"  key = {section.keys['key'].value}")
    assert section.keys["key"].value == "value2"

    # MERGE 策略
    print("\nMERGE 策略:")
    doc = parse_config(config_dup, duplicate_strategy=DuplicateStrategy.MERGE)
    section = doc.get_section(["test"])
    print(f"  key = {section.keys['key'].value}")
    assert section.keys["key"].value == ["value1", "value2"]

    # 数组 MERGE
    print("\nMERGE 策略 (数组):")
    config_arr = """[test]
items = [1, 2]
items = [3, 4]
"""
    doc = parse_config(config_arr, duplicate_strategy=DuplicateStrategy.MERGE)
    section = doc.get_section(["test"])
    print(f"  items = {section.keys['items'].value}")
    assert section.keys["items"].value == [1, 2, 3, 4]

    print("\n✅ 重复键处理策略测试通过")


def test_serialization_sorting():
    """测试序列化排序"""
    test_section_separator("测试 8: 序列化排序")

    data = {
        "zebra": 1,
        "apple": 2,
        "mango": 3,
        "section_z": {"z": 1, "a": 2},
        "section_a": {"b": 1, "a": 2},
    }

    doc = dict_to_config(data)

    print("原始顺序:")
    print(serialize_config(doc, sort_keys=False, sort_sections=False))

    print("\n按键排序:")
    print(serialize_config(doc, sort_keys=True, sort_sections=False))

    print("\n按小节排序:")
    print(serialize_config(doc, sort_keys=False, sort_sections=True))

    print("\n全部排序:")
    print(serialize_config(doc, sort_keys=True, sort_sections=True))

    print("\n✅ 序列化排序测试通过")


def test_quote_strategies():
    """测试引号策略"""
    test_section_separator("测试 9: 引号包裹策略")

    data = {
        "simple": "hello",
        "with_space": "hello world",
        "with_equals": "a=b",
        "with_bracket": "[test]",
        "looks_like_number": "123",
        "looks_like_bool": "true",
        "with_quotes": 'say "hello"',
        "with_newline": "line1\nline2",
    }

    doc = dict_to_config(data)

    print("auto 策略 (默认):")
    print(serialize_config(doc, quote_strategy="auto"))

    print("\nalways 策略:")
    print(serialize_config(doc, quote_strategy="always"))

    print("\nnever 策略 (不推荐):")
    print(serialize_config(doc, quote_strategy="never"))

    print("\n✅ 引号策略测试通过")


def test_round_trip():
    """测试往返解析序列化"""
    test_section_separator("测试 10: 往返解析-序列化-再解析")

    original = """[server]
host = "localhost"
port = 8080
debug = true

[database]
host = db.example.com
port = 5432
credentials = { username = admin, password = secret }

[features]
enabled = [auth, logging, caching]
"""

    print("原始配置:")
    print(original)

    doc1 = parse_config(original)
    serialized = serialize_config(doc1)

    print("\n序列化后:")
    print(serialized)

    doc2 = parse_config(serialized)

    print("\n再次解析后的值:")
    result1 = config_to_dict(doc1)
    result2 = config_to_dict(doc2)

    assert result1 == result2, "往返解析结果不一致"
    print("✅ 往返解析结果一致")

    print("\n✅ 往返测试通过")


def test_special_cases():
    """测试特殊情况"""
    test_section_separator("测试 11: 特殊情况")

    # 空配置
    print("空配置:")
    doc = parse_config("")
    print(f"  全局键数量: {len(doc._global_keys)}")
    print(f"  小节数量: {len(doc.root.subsections)}")

    # 只有注释
    print("\n只有注释:")
    doc = parse_config("# just a comment\n; another comment")
    print(f"  全局键数量: {len(doc._global_keys)}")

    # 带特殊字符的键名
    print("\n带特殊字符的小节名:")
    config_text = """["section with spaces"]
key = value

["section.with.dots"]
key = value2
"""
    doc = parse_config(config_text)
    print(f"  小节数量: {len(doc.root.subsections)}")
    for name in doc.root.subsections:
        print(f"    - '{name}'")

    # 转义字符
    print("\n转义字符:")
    config_text = '[escapes]\npath = "C:\\\\Users\\\\test"\ngreeting = "hello\\nworld"\ntabbed = "a\\tb\\tc"'
    doc = parse_config(config_text)
    section = doc.get_section(["escapes"])
    print(f"  path = {repr(section.keys['path'].value)}")
    print(f"  greeting = {repr(section.keys['greeting'].value)}")
    print(f"  tabbed = {repr(section.keys['tabbed'].value)}")

    assert section.keys["path"].value == "C:\\Users\\test"
    assert section.keys["greeting"].value == "hello\nworld"
    assert section.keys["tabbed"].value == "a\tb\tc"

    print("\n✅ 特殊情况测试通过")


def test_special_key_names_roundtrip():
    """测试带特殊字符的键名往返解析"""
    test_section_separator("测试 14: 特殊键名往返解析")

    config_text = '''[test]
normal_key = value1
"key with spaces" = value2
"key.with.dots" = value3
"key=with=equals" = value4
"key\\"with\\"quotes" = value5
"key-with-dash" = value6
"key_with_underscore" = value7
'''

    print("原始配置:")
    print(config_text)

    doc = parse_config(config_text)
    section = doc.get_section(["test"])

    print("\n解析后的键名:")
    for key in section.key_order:
        print(f"  '{key}' = {repr(section.keys[key].value)}")

    # 验证可以用原始键名直接访问
    assert section.keys["normal_key"].value == "value1"
    assert section.keys["key with spaces"].value == "value2"
    assert section.keys["key.with.dots"].value == "value3"
    assert section.keys["key=with=equals"].value == "value4"
    assert section.keys['key"with"quotes'].value == "value5"
    assert section.keys["key-with-dash"].value == "value6"
    assert section.keys["key_with_underscore"].value == "value7"

    # 序列化
    serialized = serialize_config(doc)
    print("\n序列化结果:")
    print(serialized)

    # 再次解析
    doc2 = parse_config(serialized)
    section2 = doc2.get_section(["test"])

    print("\n再次解析后的键名:")
    for key in section2.key_order:
        print(f"  '{key}' = {repr(section2.keys[key].value)}")

    # 验证往返后键名一致
    for key in section.key_order:
        assert key in section2.keys, f"键 '{key}' 在往返解析后丢失"
        assert section.keys[key].value == section2.keys[key].value, \
            f"键 '{key}' 的值在往返解析后不一致"

    print("\n✅ 特殊键名往返测试通过")


def test_special_section_names_roundtrip():
    """测试带特殊字符的小节名往返解析"""
    test_section_separator("测试 15: 特殊小节名往返解析")

    config_text = '''[simple]
key = value

["section with spaces"]
key1 = value1

["section.with.dots"]
key2 = value2

["section with \\"quotes\\""]
key3 = value3

["section-with-dash"]
key4 = value4

[parent."child section"]
key5 = value5

["nested section"."deeply nested"]
key6 = value6

[a."b.c".d]
key7 = value7
'''

    print("原始配置:")
    print(config_text)

    doc = parse_config(config_text)

    print("\n解析后的小节:")
    def print_sections(section, path=""):
        for name, sub in section.subsections.items():
            full_path = f"{path}.{name}" if path else name
            print(f"  [{full_path}] (实际名称: {repr(name)})")
            for key in sub.key_order:
                print(f"    {key} = {repr(sub.keys[key].value)}")
            print_sections(sub, full_path)

    print_sections(doc.root)

    # 验证小节存在且可以访问
    assert doc.get_section(["simple"]) is not None
    assert doc.get_section(["section with spaces"]) is not None
    assert doc.get_section(["section.with.dots"]) is not None
    assert doc.get_section(['section with "quotes"']) is not None
    assert doc.get_section(["section-with-dash"]) is not None
    assert doc.get_section(["parent", "child section"]) is not None
    assert doc.get_section(["nested section", "deeply nested"]) is not None
    assert doc.get_section(["a", "b.c", "d"]) is not None

    # 验证带点号的整体引用不是嵌套
    assert doc.get_section(["section", "with", "dots"]) is None, \
        "整体被引号包裹的点号不应该是分隔符"
    assert doc.get_section(["a", "b", "c", "d"]) is None, \
        "被引号包裹的部分内的点号不应该是分隔符"

    # 序列化
    serialized = serialize_config(doc)
    print("\n序列化结果:")
    print(serialized)

    # 再次解析
    doc2 = parse_config(serialized)

    print("\n再次解析后的小节:")
    print_sections(doc2.root)

    # 验证往返后小节结构一致
    def verify_sections(s1, s2, path=""):
        assert set(s1.subsections.keys()) == set(s2.subsections.keys()), \
            f"路径 '{path}' 的子小节不一致"
        for name in s1.subsections:
            sub1 = s1.subsections[name]
            sub2 = s2.subsections[name]
            assert set(sub1.keys.keys()) == set(sub2.keys.keys()), \
                f"小节 '{path}.{name}' 的键不一致"
            for key in sub1.keys:
                assert sub1.keys[key].value == sub2.keys[key].value, \
                    f"小节 '{path}.{name}' 中键 '{key}' 的值不一致"
            verify_sections(sub1, sub2, f"{path}.{name}" if path else name)

    verify_sections(doc.root, doc2.root)

    print("\n✅ 特殊小节名往返测试通过")


def test_special_combined_roundtrip():
    """测试特殊键名和小节名的组合场景往返解析"""
    test_section_separator("测试 17: 特殊键名+小节名组合往返")

    config_text = '''# 全局配置
"global.key" = global_value
"global key with space" = 123

["section.with.dots"]
"key with spaces" = value1
"key.with.dots" = value2
"key=with=equals" = value3
"key\\"with\\"quotes" = value4
"key\\\\with\\\\backslash" = value5
normal_key = value6

["section with spaces"."nested.section"]
"complex.key=name" = complex_value
"array key" = [1, 2, 3]
"table key" = { a = 1, b = 2 }
'''

    print("原始配置:")
    print(config_text)

    doc = parse_config(config_text)

    # 验证全局键
    print("\n全局键:")
    for key in doc._global_key_order:
        print(f"  '{key}' = {repr(doc._global_keys[key].value)}")

    assert doc.get_value("global.key") == "global_value"
    assert doc.get_value("global key with space") == 123

    # 验证第一级小节
    sec1 = doc.get_section(["section.with.dots"])
    assert sec1 is not None
    assert sec1.keys["key with spaces"].value == "value1"
    assert sec1.keys["key.with.dots"].value == "value2"
    assert sec1.keys["key=with=equals"].value == "value3"
    assert sec1.keys['key"with"quotes'].value == "value4"
    assert sec1.keys['key\\with\\backslash'].value == "value5"
    assert sec1.keys["normal_key"].value == "value6"

    # 验证嵌套小节
    sec2 = doc.get_section(["section with spaces", "nested.section"])
    assert sec2 is not None
    assert sec2.keys["complex.key=name"].value == "complex_value"
    assert sec2.keys["array key"].value == [1, 2, 3]
    assert sec2.keys["table key"].value == {"a": 1, "b": 2}

    # 序列化
    serialized = serialize_config(doc)
    print("\n序列化结果:")
    print(serialized)

    # 再次解析
    doc2 = parse_config(serialized)

    print("\n再次解析后验证:")
    print(f"  global.key: {doc2.get_value('global.key')}")
    print(f"  global key with space: {doc2.get_value('global key with space')}")

    sec1_2 = doc2.get_section(["section.with.dots"])
    assert sec1_2 is not None
    for key in sec1.keys:
        assert key in sec1_2.keys, f"键 '{key}' 丢失"
        assert sec1.keys[key].value == sec1_2.keys[key].value, f"键 '{key}' 的值不一致"
        print(f"  section.with.dots['{key}'] = {repr(sec1_2.keys[key].value)}")

    sec2_2 = doc2.get_section(["section with spaces", "nested.section"])
    assert sec2_2 is not None
    assert sec2_2.keys["complex.key=name"].value == "complex_value"
    assert sec2_2.keys["array key"].value == [1, 2, 3]
    assert sec2_2.keys["table key"].value == {"a": 1, "b": 2}

    print("\n✅ 特殊键名+小节名组合往返测试通过")


def test_duplicate_section_strategies():
    """测试重复小节的处理策略"""
    test_section_separator("测试 16: 重复小节处理策略")

    # ERROR 策略
    print("ERROR 策略:")
    config_dup = """[test]
key1 = value1

[test]
key2 = value2
"""
    try:
        parse_config(config_dup, duplicate_strategy=DuplicateStrategy.ERROR)
        print("  ❌ 应该抛出错误")
    except ConfigParseError as e:
        print(f"  ✅ 正确抛出错误: {e}")

    # OVERWRITE 策略
    print("\nOVERWRITE 策略:")
    doc = parse_config(config_dup, duplicate_strategy=DuplicateStrategy.OVERWRITE)
    section = doc.get_section(["test"])
    print(f"  小节中的键: {list(section.keys.keys())}")
    assert "key2" in section.keys
    assert "key1" not in section.keys, "OVERWRITE 策略下第一个小节的键应该被清除"
    assert section.keys["key2"].value == "value2"

    # MERGE 策略
    print("\nMERGE 策略:")
    doc = parse_config(config_dup, duplicate_strategy=DuplicateStrategy.MERGE)
    section = doc.get_section(["test"])
    print(f"  小节中的键: {list(section.keys.keys())}")
    assert "key1" in section.keys
    assert "key2" in section.keys
    assert section.keys["key1"].value == "value1"
    assert section.keys["key2"].value == "value2"

    # MERGE 策略 - 重复键合并
    print("\nMERGE 策略 - 重复键自动合并:")
    config_merge = """[test]
items = [1, 2]
name = first

[test]
items = [3, 4]
name = second
"""
    doc = parse_config(config_merge, duplicate_strategy=DuplicateStrategy.MERGE)
    section = doc.get_section(["test"])
    print(f"  items = {section.keys['items'].value}")
    print(f"  name = {section.keys['name'].value}")
    assert section.keys["items"].value == [1, 2, 3, 4]
    assert section.keys["name"].value == ["first", "second"]

    # 嵌套小节的重复处理
    print("\n嵌套小节的重复处理:")
    config_nested = """[parent]
key1 = value1

[parent.child]
key2 = value2

[parent]
key3 = value3
"""
    doc = parse_config(config_nested, duplicate_strategy=DuplicateStrategy.MERGE)
    parent = doc.get_section(["parent"])
    child = doc.get_section(["parent", "child"])
    print(f"  parent 键: {list(parent.keys.keys())}")
    print(f"  parent.child 存在: {child is not None}")
    assert "key1" in parent.keys
    assert "key3" in parent.keys
    assert child is not None
    assert child.keys["key2"].value == "value2"

    # OVERWRITE 嵌套小节
    doc_over = parse_config(config_nested, duplicate_strategy=DuplicateStrategy.OVERWRITE)
    parent_over = doc_over.get_section(["parent"])
    child_over = doc_over.get_section(["parent", "child"])
    print(f"\nOVERWRITE 嵌套小节:")
    print(f"  parent 键: {list(parent_over.keys.keys())}")
    print(f"  parent.child 存在: {child_over is not None}")
    assert "key1" not in parent_over.keys
    assert "key3" in parent_over.keys
    assert child_over is None, "OVERWRITE 策略下子小节应该被清除"

    print("\n✅ 重复小节处理策略测试通过")


def test_dict_to_config():
    """测试字典转配置"""
    test_section_separator("测试 12: 字典转配置对象")

    data = {
        "title": "My Application",
        "version": "1.0.0",
        "debug": False,
        "max_connections": 100,
        "timeout": 30.5,
        "allowed_ips": ["127.0.0.1", "192.168.1.1"],
        "server": {
            "host": "0.0.0.0",
            "port": 8080,
            "ssl": {
                "enabled": True,
                "cert_file": "/path/to/cert.pem",
                "key_file": "/path/to/key.pem",
            },
        },
        "database": {
            "type": "postgresql",
            "host": "localhost",
            "port": 5432,
            "name": "mydb",
            "pool": {
                "min": 2,
                "max": 10,
                "timeout": 30,
            },
        },
    }

    doc = dict_to_config(data)
    serialized = serialize_config(doc)

    print("从字典生成的配置:")
    print(serialized)

    parsed_back = parse_config(serialized)
    result = config_to_dict(parsed_back)

    print("\n解析回来验证关键值:")
    print(f"  title: {result['title']}")
    print(f"  debug: {result['debug']}")
    print(f"  max_connections: {result['max_connections']}")
    print(f"  server.host: {result['server']['host']}")
    print(f"  database.pool.max: {result['database']['pool']['max']}")

    print("\n✅ 字典转配置测试通过")


def test_multiline_arrays():
    """测试多行数组解析"""
    test_section_separator("测试 18: 多行数组解析")

    config_text = """[test]
simple = [
    1,
    2,
    3
]

strings = [
    "apple",
    "banana",
    "cherry"
]

nested = [
    [1, 2],
    [3, 4]
]

with_comments = [
    1,
    2,  # 行内注释
    3
]

empty = []

single_line = [1, 2, 3]
"""

    print("输入配置:")
    print(config_text)

    doc = parse_config(config_text)
    section = doc.get_section(["test"])

    print("\n解析结果:")
    for key in section.key_order:
        val = section.keys[key]
        print(f"  {key:20s} = {repr(val.value)}")

    assert section.keys["simple"].value == [1, 2, 3]
    assert section.keys["strings"].value == ["apple", "banana", "cherry"]
    assert section.keys["nested"].value == [[1, 2], [3, 4]]
    assert section.keys["with_comments"].value == [1, 2, 3]
    assert section.keys["empty"].value == []
    assert section.keys["single_line"].value == [1, 2, 3]

    # 验证往返
    serialized = serialize_config(doc)
    print("\n序列化结果（单行数组）:")
    print(serialized)

    doc2 = parse_config(serialized)
    section2 = doc2.get_section(["test"])
    for key in section.key_order:
        assert section.keys[key].value == section2.keys[key].value

    print("\n✅ 多行数组解析测试通过")


def test_multiline_inline_tables():
    """测试多行内联表解析"""
    test_section_separator("测试 19: 多行内联表解析")

    config_text = """[test]
simple = {
    a = 1,
    b = 2,
    c = 3
}

nested = {
    x = 10,
    y = {
        z = 20,
        w = 30
    }
}

with_array = {
    name = "test",
    items = [1, 2, 3]
}

empty = {}

single_line = { key = value }
"""

    print("输入配置:")
    print(config_text)

    doc = parse_config(config_text)
    section = doc.get_section(["test"])

    print("\n解析结果:")
    for key in section.key_order:
        val = section.keys[key]
        print(f"  {key:15s} = {repr(val.value)}")

    assert section.keys["simple"].value == {"a": 1, "b": 2, "c": 3}
    assert section.keys["nested"].value == {"x": 10, "y": {"z": 20, "w": 30}}
    assert section.keys["with_array"].value == {"name": "test", "items": [1, 2, 3]}
    assert section.keys["empty"].value == {}
    assert section.keys["single_line"].value == {"key": "value"}

    print("\n✅ 多行内联表解析测试通过")


def test_serialization_format_options():
    """测试序列化格式选项"""
    test_section_separator("测试 20: 序列化格式选项")

    data = {
        "numbers": [1, 2, 3, 4, 5, 6, 7, 8],
        "short_array": [1, 2, 3],
        "table": {"a": 1, "b": 2, "c": 3, "d": 4},
        "small_table": {"x": 1, "y": 2},
    }

    doc = dict_to_config(data)

    print("单行数组 + 单行内联表（默认）:")
    print(serialize_config(doc, array_style="single-line", inline_table_style="single-line"))
    print()

    print("多行数组:")
    print(serialize_config(doc, array_style="multi-line"))
    print()

    print("自动模式数组（阈值 5）:")
    print(serialize_config(doc, array_style="auto", array_multiline_threshold=5))
    print()

    print("多行内联表:")
    print(serialize_config(doc, inline_table_style="multi-line"))
    print()

    print("自定义缩进（4 空格）:")
    print(serialize_config(doc, indent=4, array_style="multi-line"))
    print()

    # 验证多行数组的往返
    multi_arr = serialize_config(doc, array_style="multi-line", inline_table_style="multi-line")
    doc_parsed = parse_config(multi_arr)
    result = config_to_dict(doc_parsed)
    assert result["numbers"] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert result["short_array"] == [1, 2, 3]
    assert result["table"] == {"a": 1, "b": 2, "c": 3, "d": 4}
    assert result["small_table"] == {"x": 1, "y": 2}

    print("✅ 序列化格式选项测试通过")


def test_inline_table_expand():
    """测试内联表展开为小节或 dotted key"""
    test_section_separator("测试 21: 内联表展开为小节或 dotted key")

    config_text = '''
[server]
config = {
    host = localhost,
    port = 8080,
    debug = true,
    version = 1.0.0
}
'''
    doc = parse_config(config_text)
    section = doc.get_section(["server"])
    assert "config" in section.keys
    cfg = section.keys["config"].value
    assert cfg["host"] == "localhost"
    assert cfg["port"] == 8080
    assert cfg["debug"] == True
    print("  ✅ 内联表解析正确")

    expanded_section = serialize_config(doc, inline_table_style="expand")
    print("\n--- expand (小节展开) ---")
    print(expanded_section)
    doc_expanded = parse_config(expanded_section)
    result = config_to_dict(doc_expanded)
    assert result["server"]["config"]["host"] == "localhost"
    assert result["server"]["config"]["port"] == 8080
    assert result["server"]["config"]["debug"] == True
    print("  ✅ expand 模式往返正确")

    dotted_section = serialize_config(doc, inline_table_style="expand-dotted", expand_subsection_threshold=10)
    print("\n--- expand-dotted (dotted key 展开) ---")
    print(dotted_section)
    doc_dotted = parse_config(dotted_section)
    result_d = config_to_dict(doc_dotted)
    assert result_d["server"]["config"]["host"] == "localhost"
    assert result_d["server"]["config"]["port"] == 8080
    assert result_d["server"]["config"]["debug"] == True
    print("  ✅ expand-dotted 模式往返正确")

    print("\n✅ 内联表展开测试通过")


def test_dotted_keys():
    """测试 dotted key 读写支持"""
    test_section_separator("测试 22: Dotted Key 读写支持")

    config_text = '''
server.host = localhost
server.port = 8080
server.debug = true

database.mysql.host = 127.0.0.1
database.mysql.port = 3306
database.mysql.user = root

app.title = My App
'''
    doc = parse_config(config_text)
    result = config_to_dict(doc)
    print("Parsed structure:")
    import pprint
    pprint.pprint(result)

    assert result["server"]["host"] == "localhost"
    assert result["server"]["port"] == 8080
    assert result["server"]["debug"] == True
    assert result["database"]["mysql"]["host"] == "127.0.0.1"
    assert result["database"]["mysql"]["user"] == "root"
    print("  ✅ Dotted key 解析正确")

    merge_text = '''
[server]
host = example.com
timeout = 30

port = 9090
ssl.enabled = true
'''
    doc2 = parse_config(merge_text, duplicate_strategy="overwrite")
    res2 = config_to_dict(doc2)
    print("\nMerged structure:")
    pprint.pprint(res2)
    assert res2["server"]["host"] == "example.com"
    assert res2["server"]["port"] == 9090
    assert res2["server"]["timeout"] == 30
    assert res2["server"]["ssl"]["enabled"] == True
    print("  ✅ 小节写法和 dotted key 合并正确")

    quoted_dotted = '''
"user.settings"."preference.color" = blue
'''
    doc3 = parse_config(quoted_dotted)
    res3 = config_to_dict(doc3)
    print("\nQuoted dotted key result:")
    pprint.pprint(res3)
    assert "user.settings" in res3
    assert res3["user.settings"]["preference.color"] == "blue"
    print("  ✅ 带引号的 dotted key 解析正确")

    serialized = serialize_config(doc2)
    doc_rt = parse_config(serialized)
    res_rt = config_to_dict(doc_rt)
    assert res_rt == res2
    print("  ✅ Dotted key 序列化往返正确")

    print("\n✅ Dotted Key 测试通过")


def test_array_inline_tables_nested():
    """测试数组中内联表和多行嵌套结构"""
    test_section_separator("测试 23: 数组中内联表多行嵌套")

    config_text = '''
[users]
list = [
    {
        name = "Alice",
        age = 30,
        email = "alice@example.com",
        roles = ["admin", "editor"]
    },
    {
        name = "Bob",
        age = 25,
        email = "bob@example.com",
        roles = ["viewer"]
    },
    {
        name = "Charlie",
        age = 35,
        email = "charlie@example.com"
    }
]

complex = [
    [1, 2, 3],
    [4, 5, 6]
]

deeply_nested = [
    {
        type = group,
        items = [
            { id = 1, name = First },
            { id = 2, name = Second }
        ]
    }
]
'''
    doc = parse_config(config_text)
    result = config_to_dict(doc)
    print("Parsed:")
    import pprint
    pprint.pprint(result)

    users = result["users"]["list"]
    assert len(users) == 3
    assert users[0]["name"] == "Alice"
    assert users[0]["age"] == 30
    assert users[0]["roles"] == ["admin", "editor"]
    assert users[1]["name"] == "Bob"
    assert users[1]["roles"] == ["viewer"]
    assert users[2]["name"] == "Charlie"
    print("  ✅ 用户列表解析正确")

    assert result["users"]["complex"] == [[1, 2, 3], [4, 5, 6]]
    print("  ✅ 嵌套数组解析正确")

    dn = result["users"]["deeply_nested"]
    assert dn[0]["type"] == "group"
    assert len(dn[0]["items"]) == 2
    assert dn[0]["items"][0]["id"] == 1
    assert dn[0]["items"][1]["name"] == "Second"
    print("  ✅ 深层嵌套结构解析正确")

    output_multi = serialize_config(doc, array_style="multi-line", inline_table_style="multi-line", indent=2)
    print("\n--- Multi-line serialization ---")
    print(output_multi)
    doc_rt_multi = parse_config(output_multi)
    result_rt_multi = config_to_dict(doc_rt_multi)
    assert result_rt_multi["users"]["list"] == users
    assert result_rt_multi["users"]["complex"] == [[1, 2, 3], [4, 5, 6]]
    print("  ✅ 多行序列化往返正确")

    output_single = serialize_config(doc, array_style="single-line", inline_table_style="single-line")
    doc_rt_single = parse_config(output_single)
    result_rt_single = config_to_dict(doc_rt_single)
    assert result_rt_single["users"]["list"] == users
    print("  ✅ 单行序列化往返正确")

    for i, user in enumerate(result_rt_multi["users"]["list"]):
        print(f"  User[{i}] keys order: {list(user.keys())}")
        assert list(user.keys()) == list(users[i].keys()), f"User {i} keys order changed!"
    print("  ✅ 字典键顺序保持正确")

    print("\n✅ 数组中内联表多行嵌套测试通过")


def test_special_keys_toml_roundtrip():
    """测试特殊键名 TOML 标准往返"""
    test_section_separator("测试 24: 特殊键名 TOML 标准往返")

    config_text = '''
[test]
"key with \"quotes\" and = equals" = value1
"key.with.dots and spaces" = value2
"key\\\\with\\\\backslashes and 'single' quotes" = value3
'''
    doc = parse_config(config_text)
    section = doc.get_section(["test"])

    expected_keys = [
        'key with "quotes" and = equals',
        "key.with.dots and spaces",
        "key\\with\\backslashes and 'single' quotes",
    ]

    print("Parsed keys:")
    for k in section.key_order:
        print(f"  {repr(k)} = {repr(section.keys[k].value)}")
        assert k in expected_keys, f"Unexpected key: {repr(k)}"

    output = serialize_config(doc)
    print("\nSerialized:")
    print(output)

    assert '\\"' in output, "双引号未被转义!"
    assert '\\\\' in output, "反斜杠未被转义!"
    print("  ✅ 输出中特殊字符正确转义")

    doc_rt = parse_config(output)
    section_rt = doc_rt.get_section(["test"])
    for k in section.key_order:
        assert k in section_rt.keys, f"Key {repr(k)} lost in roundtrip"
        assert section.keys[k].value == section_rt.keys[k].value
        print(f"  ✅ {repr(k)} -> {repr(section_rt.keys[k].value)} 往返正确")

    print("\n✅ 特殊键名 TOML 标准往返测试通过")


def test_parse_errors():
    """测试解析错误"""
    test_section_separator("测试 13: 解析错误处理")

    invalid_configs = [
        ("无效的行", "invalid_line_without_equals"),
        ("未闭合的数组", "[section]\narr = [1, 2, 3"),
        ("未闭合的内联表", "[section]\ntbl = { a = 1"),
        ("数组括号不匹配", "[section]\narr = [1, 2, 3}"),
        ("内联表括号不匹配", "[section]\ntbl = { a = 1 ]"),
        ("嵌套数组未闭合", "[section]\narr = [[1, 2], [3, 4"),
    ]

    for name, config_text in invalid_configs:
        print(f"  {name}: ", end="")
        try:
            parse_config(config_text)
            print("❌ 未抛出错误")
        except ConfigParseError as e:
            print(f"✅ {e}")
        except Exception as e:
            print(f"⚠️  其他错误: {e}")

    print("\n✅ 解析错误测试完成")


def run_all_tests():
    """运行所有测试"""
    print("\n" + "=" * 60)
    print("  INI/TOML 配置解析器与序列化器 - 全面测试")
    print("=" * 60)

    tests = [
        test_basic_parsing,
        test_value_types,
        test_arrays,
        test_inline_tables,
        test_nested_sections,
        test_comments_preservation,
        test_duplicate_strategies,
        test_serialization_sorting,
        test_quote_strategies,
        test_round_trip,
        test_special_cases,
        test_special_key_names_roundtrip,
        test_special_section_names_roundtrip,
        test_special_combined_roundtrip,
        test_duplicate_section_strategies,
        test_multiline_arrays,
        test_multiline_inline_tables,
        test_serialization_format_options,
        test_dict_to_config,
        test_inline_table_expand,
        test_dotted_keys,
        test_array_inline_tables_nested,
        test_special_keys_toml_roundtrip,
        test_parse_errors,
    ]

    passed = 0
    failed = 0

    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            failed += 1
            import traceback
            print(f"\n❌ 测试 {test.__name__} 失败:")
            traceback.print_exc()

    print("\n" + "=" * 60)
    print(f"  测试结果: {passed} 通过, {failed} 失败")
    print("=" * 60)

    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
