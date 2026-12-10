"""Headless project redaction; manual confirmation remains in the local GUI."""
import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
sys.dont_write_bytecode = True


def deny_network(event, args):
    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.bind', 'socket.sendto'}:
        raise PermissionError('Local-only runner blocks Python network operations')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Local project redaction; no text or identity is printed.')
    parser.add_argument('action', choices=['create', 'import', 'recognize', 'redact', 'check', 'export'])
    parser.add_argument('--project', required=True)
    parser.add_argument('--input', nargs='+')
    parser.add_argument('--irreversible', action='store_true')
    args = parser.parse_args(argv)
    sys.addaudithook(deny_network)
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            from project_redaction import ProjectWorkspace
            if args.action == 'create':
                ws = ProjectWorkspace.create(args.project, '本地脱敏项目', reversible=not args.irreversible)
            else:
                ws = ProjectWorkspace.open(args.project)
            risk_count = None
            if args.action == 'import':
                if not args.input: raise ValueError('Input paths required')
                ws.import_files(args.input)
            elif args.action == 'recognize': ws.recognize()
            elif args.action == 'redact': ws.redact_files()
            elif args.action == 'check': risk_count = len(ws.check_project())
            elif args.action == 'export': ws.export_manifest()
            summary = ws.summary()
            payload = {'ok': risk_count in (None, 0), 'mode': 'local-only', 'action': args.action,
                       'files': len(ws.data.get('files', [])), 'entities': summary['entities'],
                       'pending': summary['pending']}
            if risk_count is not None: payload['risks'] = risk_count
        code = 0 if payload['ok'] else 2
    except Exception:
        payload = {'ok': False, 'mode': 'local-only', 'action': args.action,
                   'error': 'LOCAL_OPERATION_FAILED', 'action_required': 'Review in local GUI; do not upload diagnostics.'}
        code = 1
    print(json.dumps(payload, ensure_ascii=True))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
