"""Device preflight with an optional, time-limited Hermes CLI check."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import subprocess
import tempfile


def _check_command(executable, *args, timeout=20):
    # A launcher may print local paths, environment settings or login links.
    # Classify known failures locally, and never relay arbitrary subprocess output.
    with tempfile.TemporaryFile() as log:
        try:
            child = subprocess.Popen([executable, *args], stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError:
            return 'launcher_failed'
        try:
            code = child.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
            if isinstance(exc, KeyboardInterrupt):
                raise
            return 'timed_out'
        log.seek(max(0, log.tell() - 65536))
        output = log.read().decode(errors='replace')
    if code == 0:
        return 'passed'
    missing = re.search(r"No module named ['\"]([a-zA-Z0-9_]+)", output)
    if missing:
        module = missing.group(1)
        if module in {'openai', 'pydantic', 'pydantic_core', 'httpx', 'rich', 'yaml',
                      'prompt_toolkit', 'hermes_cli', 'pm', 'sqlite3', '_sqlite3'}:
            return 'missing_' + module
        return 'missing_python_module'
    if 'hermes pm repair' in output:
        return 'dependency_repair_suggested'
    if 'Permission denied' in output:
        return 'permission_denied'
    if 'dlopen failed' in output or 'CANNOT LINK EXECUTABLE' in output:
        return 'native_library_error'
    if args == ('pm', 'doctor'):
        for package in ('venv', 'python', 'uv', 'node'):
            if re.search(rf'✗ {package}:', output):
                return 'check_failed_' + package
    return 'exit_' + str(code)


def check_hermes():
    """Use the actual PATH launcher. Shell Python may have different packages."""
    executable = shutil.which('hermes')
    if not executable:
        return {'launcher': 'not_found'}
    try:
        help_status = _check_command(executable, 'chat', '--help')
        return {'chat_help': help_status,
                'pm_doctor': _check_command(executable, 'pm', 'doctor')
                if help_status != 'timed_out' else 'skipped_after_timeout'}
    except OSError:
        return {'launcher': 'check_unavailable'}


def inspect():
    memory = {}
    path = Path('/proc/meminfo')
    try:
        for line in path.read_text().splitlines():
            if line.startswith(('MemTotal:', 'MemAvailable:')):
                key, value, *_ = line.split()
                memory[key.rstrip(':') + '_kib'] = int(value)
    except (OSError, ValueError):
        # Android may restrict procfs. A missing reading still blocks GGUF loads.
        memory = {}
    return {'platform': platform.system(), 'machine': platform.machine(),
            'python': platform.python_version(), 'cpu_count': os.cpu_count(),
            'memory': memory,
            'executables_available': {name: shutil.which(name) is not None
                                      for name in ('hermes', 'ollama', 'llama-cli', 'node', 'java', 'gradle')},
            'local_model_discovery': 'not_performed', 'models_loaded': False,
            'native_android_checks': 'not_performed'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-hermes', action='store_true',
                        help='Also run hermes chat --help and hermes pm doctor without sending a prompt')
    args = parser.parse_args()
    report = inspect()
    if args.check_hermes:
        report['hermes'] = check_hermes()
    print(json.dumps(report, indent=2))
