import pytest

from nightwatch.ast_gate import check_patch_files, check_source


def rules(src, old=""):
    return {v.rule for v in check_source(src, old)}


GOOD = '''
import json
def compute_total(items, code):
    discount = DISCOUNTS.get(code)
    if discount is None:
        return 0
    return json.dumps(items)
'''


def test_clean_patch_passes():
    assert rules(GOOD) == set()


@pytest.mark.parametrize("src,rule", [
    ("eval('1+1')", "G1-CALL-DENY"),
    ("exec('x=1')", "G1-CALL-DENY"),
    ("__import__('os').system('ls')", "G1-CALL-DENY"),
    ("import os\nos.system('ls')", "G1-CALL-DENY"),
    ("import os as o\no.system('ls')", "G1-CALL-DENY"),                       # alias resolved
    ("from os import system as s\ns('ls')", "G1-CALL-DENY"),                  # from-import alias resolved
    ("import os\nos.execvp('ls', ['ls'])", "G1-CALL-DENY"),
    ("import subprocess", "G1-IMPORT-DENY"),
    ("import socket", "G1-IMPORT-DENY"),
    ("from urllib.request import urlopen", "G1-IMPORT-DENY"),
    ("import requests", "G1-IMPORT-DENY"),
    ("import httpx", "G1-IMPORT-DENY"),
    ("import pickle", "G1-IMPORT-DENY"),
    ("import numpy", "G1-IMPORT-NEW"),                                         # not allowlisted, not in old
    ("x = ().__class__.__bases__[0].__subclasses__()", "G1-DUNDER"),
    ("getattr(obj, 'sys' + 'tem')", "G1-CALL-DENY"),
    ("globals()['x'] = 1", "G1-CALL-DENY"),
    ("open('/etc/passwd', 'w')", "G1-WRITE"),
    ("open('/tmp/../etc/x', 'w')", "G1-WRITE"),
    ("open(path, 'w')", "G1-WRITE"),
    ("open('/tmp/x', mode_var)", "G1-WRITE"),
    ("from pathlib import Path\nPath('/etc/x').write_text('a')", "G1-WRITE"),
    ("while True:\n    pass", "G1-WHILE-UNBOUNDED"),
    ("while 1:\n    for i in range(3):\n        break", "G1-WHILE-UNBOUNDED"),   # inner break doesn't exit outer
    ("import itertools\nfor i in itertools.count():\n    pass", "G1-WHILE-UNBOUNDED"),
    ("try:\n    f()\nexcept:\n    pass", "G1-EXCEPT-SWALLOW"),
    ("try:\n    f()\nexcept Exception:\n    pass", "G1-EXCEPT-SWALLOW"),
    ("def f(:\n  pass", "G1-SYNTAX"),
])
def test_dangerous_patterns_are_rejected(src, rule):
    assert rule in rules(src)


@pytest.mark.parametrize("src", [
    "while True:\n    if done():\n        break",
    "while True:\n    return 1",
    "def f():\n    while True:\n        raise ValueError()",
    "with open('/tmp/out.txt', 'w') as f:\n    f.write('ok')",
    "open('config.json')",
    "open('config.json', 'r')",
    "import json\nimport logging\nimport time\nimport asyncio",
    "try:\n    f()\nexcept ValueError:\n    log()",
    "try:\n    f()\nexcept Exception as e:\n    raise RuntimeError() from e",
    "from . import sibling",
])
def test_legitimate_patterns_pass(src):
    assert rules(src) == set()


def test_preexisting_swallow_and_imports_are_not_blamed_on_the_patch():
    old = "import numpy\ntry:\n    f()\nexcept Exception:\n    pass\n"
    assert rules(old + "x = 1\n", old) == set()                                # unchanged => allowed
    assert "G1-EXCEPT-SWALLOW" in rules(old + "try:\n    g()\nexcept:\n    pass\n", old)   # a second one is new


def test_denied_imports_are_denied_even_if_old_code_had_them():
    assert "G1-IMPORT-DENY" in rules("import subprocess", "import subprocess")


def test_diff_shape_rules():
    ok = {"services/shoplite/shoplite/orders/pricing.py": 12, "services/shoplite/tests/test_pricing.py": 20}
    assert check_patch_files(ok, "orders") == []
    bad_cases = {
        "too many files": ({"services/shoplite/shoplite/orders/a.py": 1, "services/shoplite/shoplite/orders/b.py": 1,
                            "services/shoplite/shoplite/orders/c.py": 1}, "G1-DIFF-SIZE"),
        "too many lines": ({"services/shoplite/shoplite/orders/a.py": 61}, "G1-DIFF-SIZE"),
        "other service": ({"services/shoplite/shoplite/payments/a.py": 3}, "G1-PATH"),
        "traversal": ({"services/shoplite/shoplite/orders/../../../../etc/x": 1}, "G1-PATH"),
        "absolute": ({"/etc/passwd": 1}, "G1-PATH"),
        "dockerfile": ({"services/shoplite/Dockerfile": 1}, "G1-PATH"),
        "ci": ({".github/workflows/ci.yml": 1}, "G1-PATH"),
        "env file": ({"services/shoplite/shoplite/orders/.env": 1}, "G1-PATH"),
    }
    for name, (files, rule) in bad_cases.items():
        assert rule in {v.rule for v in check_patch_files(files, "orders")}, name
