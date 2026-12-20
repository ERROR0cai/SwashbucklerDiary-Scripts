"""兼容原来的安装命令。"""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).with_name('install.py')), run_name='__main__')
