# -*- coding: utf-8 -*-
"""测试公共设置：把运行时目录指到临时文件夹，避免碰到真实的 assets/。"""
import importlib.util
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix='boss-auto-greet-test-')
os.environ['BOSS_AUTO_ASSETS'] = TMP
for sub in ('core', 'scripts'):
    p = os.path.join(ROOT, sub)
    if p not in sys.path:
        sys.path.insert(0, p)


def load_script(name):
    """按文件路径加载 scripts/ 下的脚本（按文件路径加载，避免脚本名与标准库模块重名时走错 import）。"""
    path = os.path.join(ROOT, 'scripts', name + '.py')
    spec = importlib.util.spec_from_file_location('script_' + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
