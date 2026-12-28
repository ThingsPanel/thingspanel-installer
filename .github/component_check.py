"""Inspect the committed diff and read the PR description from stdin."""
import re
import subprocess
import sys

SCOPE = re.compile('^(niginx\\.conf|nginx\\.conf|(?:docker-)?compose(?:[.-][^/]*)?\\.ya?ml|VERSION|(?:un)?install(?:\\.[^/]*)?|upgrade(?:\\.[^/]*)?|plugins/.*|packaging/.*)$', re.I)
DEPENDENCIES = re.compile('^(?:docker-)?compose(?:[.-][^/]*)?\\.ya?ml$', re.I)
FORBIDDEN = re.compile('^\\s*image\\s*:.*:latest\\b', re.I)


def check(paths, additions, body):
    relevant = [p for p in paths if SCOPE.search(p) or p in {
        '.github/component_check.py', '.github/workflows/component-check.yml'
    }]
    if not relevant:
        print('未涉及本仓组件检查范围')
        return
    if any(FORBIDDEN.search(line) for line in additions):
        raise ValueError('安装脚本和镜像变更须说明来源、升级与回退验证。禁止在 Compose 新增 latest 镜像。')
    for key in ('组件', '来源', '验证', '回退'):
        match = re.search(r'^[ \t]*' + key + r'[：:][ \t]*([^\r\n]+)', body, re.M)
        if not match or match[1].strip().lower() in {
            '', '-', 'todo', '待补充', '名称', '仓内路径或固定版本', '实际结果', '具体办法'
        }:
            raise ValueError('请填写 PR 正文的 ' + key)
    print('组件检查通过，涉及文件数', len(relevant))


def diff(*args, files=()):
    return subprocess.check_output(['git', 'diff', '--no-ext-diff', '--no-renames',
                                    *args, sys.argv[1], 'HEAD', '--', *files]).decode('utf8', 'replace')


if __name__ == '__main__':
    if len(sys.argv) != 2 or not re.fullmatch('[a-fA-F0-9]{7,40}', sys.argv[1]):
        sys.exit('请传入基线提交 SHA')
    paths = diff('--name-only', '-z').split('\0')
    files = [':(literal)' + p for p in paths if DEPENDENCIES.search(p)]
    patch = diff('--unified=0', files=files).splitlines() if files else []
    additions = (line[1:] for line in patch if line.startswith('+') and not line.startswith('+++ '))
    try:
        check(paths, additions, sys.stdin.read())
    except ValueError as error:
        sys.exit(str(error))
