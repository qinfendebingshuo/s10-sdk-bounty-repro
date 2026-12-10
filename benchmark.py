from pathlib import Path
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import time

ROOT = Path('/work')
VARIANTS = ('baseline-tree', 'ref19-tree', 's10-c-tree')
EDIT = json.loads((ROOT / 'increment.json').read_text())['incremental']
ENV = {**os.environ, 'CMAKE_BUILD_PARALLEL_LEVEL': '4', 'MAKEFLAGS': '-j4'}
OBJECT_LINE = re.compile(r'Building (?:CXX|C) object (\S+)')
PARSE_LINE = re.compile(r'drdds shared C/C\+\+ generation: (\d+) IDLs parsed, (\d+) outputs')


def sha(path):
    return hashlib.file_digest(path.open('rb'), 'sha256').hexdigest() if hasattr(
        hashlib, 'file_digest') else hashlib.sha256(path.read_bytes()).hexdigest()


def build(run, variant, stage):
    workspace = run / variant
    source = ROOT / variant / 'src'
    if stage == 'incremental':
        edit = EDIT['baseline' if variant == 'baseline-tree' else 'candidate']
        changed = workspace / edit['file']
        changed.parent.mkdir(parents=True, exist_ok=True)
        target = source.parent / edit['file']
        data = target.read_text()
        for before, after in edit['replacements']:
            assert data.count(before) == 1, target
            data = data.replace(before, after)
        target.write_text(data)
    output = workspace / stage
    output.mkdir(parents=True)
    log = output / 'build.log'
    command = [
        'colcon', '--log-base', str(output / 'colcon'), 'build',
        '--base-paths', str(source / 'drdds'), str(source / 'S10_sdk_deploy'),
        '--build-base', str(workspace / 'build'), '--install-base', str(workspace / 'install'),
        '--packages-up-to', 's10_sdk_deploy', '--executor', 'sequential',
        '--event-handlers', 'console_direct+', '--cmake-args', '-DBUILD_PLATFORM=arm',
        '-DCMAKE_VERBOSE_MAKEFILE=ON', '-DCMAKE_BUILD_TYPE=Release', '-DDRDDS_S10_C_PROFILE=ON',
    ]
    with log.open('wb') as stream:
        started = time.monotonic()
        result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, env=ENV, cwd=run)
        seconds = round(time.monotonic() - started, 6)
    print(f'{run.name} {variant} {stage}: {seconds:.3f}s (exit {result.returncode})', flush=True)
    if result.returncode:
        print('\n'.join(log.read_text(errors='replace').splitlines()[-45:]), flush=True)
    result.check_returncode()
    text = log.read_text(errors='replace')
    objects = OBJECT_LINE.findall(text)
    parses = [[int(count), int(outputs)] for count, outputs in PARSE_LINE.findall(text)]
    if stage == 'incremental':
        expected = ['CMakeFiles/rl_deploy.dir/main.cpp.o'] if variant == 'baseline-tree' else EDIT[
            'expected_candidate_objects']
        assert objects == expected, (variant, objects)
        assert not parses, (variant, parses)
    artifact = workspace / 'install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy'
    stamp = workspace / 'build/drdds/_drdds_batch_codegen.stamp'
    worker_stamp = stamp.read_text().strip() if stamp.is_file() else None
    if variant == 's10-c-tree':
        assert worker_stamp and worker_stamp.startswith('ok '), worker_stamp
        assert 'idls=21' in worker_stamp and 'limit=4' in worker_stamp, worker_stamp
        assert int(re.search(r'peak_workers=(\d+)', worker_stamp)[1]) <= 4, worker_stamp
    return {'worker_stamp': worker_stamp, 'variant': variant, 'stage': stage, 'seconds': seconds, 'command': command,
            'compiled_objects': objects, 'shared_parse_invocations': parses,
            'log': str(log.relative_to(ROOT)), 'log_sha256': sha(log),
            'artifact_sha256': sha(artifact),
            'sdk_compiler_flags': (workspace/'build/s10_sdk_deploy/CMakeFiles/rl_deploy.dir/flags.make').read_text().split('CXX_FLAGS = ')[1].splitlines()[0],
            'packages': {name: float(seconds) for name, seconds in re.findall(
                r'Finished <<< (\S+) \[([\d.]+)s\]', text)}}


def manifest(path):
    return {str(file.relative_to(path)): sha(file) for file in sorted(path.rglob('*'))
            if file.is_file()}


def verify(run):
    full = run / 'baseline-tree/build/drdds/rosidl_generator_c/drdds'
    actual = run / 's10-c-tree/build/drdds/rosidl_generator_c/drdds'
    control = run / 'ref19-tree/build/drdds/rosidl_generator_c/drdds'
    source = manifest(full)
    assert len(source) == 106 and source == manifest(actual) == manifest(control)
    symbols = {}
    definitions = {}
    linked = {}
    libraries = ('generator_c', 'typesupport_c', 'typesupport_fastrtps_c',
                 'typesupport_introspection_c')
    for variant in VARIANTS:
        install = run / variant / 'install'
        definitions[variant] = manifest(install / 'drdds/share/drdds/msg')
        definitions[variant].update({'srv/' + k: v for k, v in
                                       manifest(install / 'drdds/share/drdds/srv').items()})
        shared = {}
        for name in libraries:
            path = install / 'drdds/lib' / f'libdrdds__rosidl_{name}.so'
            nm = subprocess.check_output(['nm', '-D', '--defined-only', str(path)], text=True)
            shared[name] = sorted(line.split()[-1] for line in nm.splitlines()
                                  if ('__drdds__' in line or ' drdds__msg__' in line or ' drdds__srv__' in line))
            assert shared[name], (variant, name)
        symbols[variant] = shared
        sdk = install / 's10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy'
        output = subprocess.check_output(
            ['bash', '-ec', 'source "$1/setup.bash"; exec ldd "$2"',
             'ldd', str(install), str(sdk)], text=True)
        assert 'not found' not in output and 'libonnxruntime.so' in output
        linked[variant] = output.splitlines()
    assert all(definitions[v] == definitions['baseline-tree'] for v in VARIANTS)
    assert all(symbols[v] == symbols['baseline-tree'] for v in VARIANTS)
    return {'messages': 20, 'services': 1, 'generated_c': source,
            'definitions': definitions['s10-c-tree'], 'sdk_ldd': linked,
            'c_type_support_symbols': symbols['s10-c-tree']}

result = {
    'arch': platform.machine(), 'ros': os.environ['ROS_DISTRO'],
    'compiler': subprocess.check_output(['gcc', '-dumpfullversion'], text=True).strip(),
    'cmake': subprocess.check_output(['cmake', '--version'], text=True).splitlines()[0],
    'jobs': 4, 'runs': [],
}
for index, order in enumerate((('s10-c-tree', 'baseline-tree', 'ref19-tree'),
                               ('baseline-tree', 'ref19-tree', 's10-c-tree'),
                               ('ref19-tree', 's10-c-tree', 'baseline-tree')), 1):
    run = ROOT / f'profile-run-{index}'
    run.mkdir()
    original_edits = {}
    for name in order:
        edit = EDIT['baseline' if name == 'baseline-tree' else 'candidate']
        target = ROOT / name / edit['file']
        original_edits[target] = target.read_bytes()
    data = {'order': order, 'measurements': []}
    try:
        for stage in ('clean', 'incremental'):
            for name in order:
                data['measurements'].append(build(run, name, stage))
        if index == 1:
            result['interfaces'] = verify(run)
    finally:
        for target, content in original_edits.items():
            if target.read_bytes() != content:
                target.write_bytes(content)
    result['runs'].append(data)
    (ROOT / 's10-profile-result.json').write_text(json.dumps(result, indent=2) + '\n')
