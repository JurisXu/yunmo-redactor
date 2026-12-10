# 全部名称、项目、联系方式和编号均为程序构造的虚构测试数据，不对应真实案件或个人。
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from project_redaction import ProjectWorkspace
RUNNER = ROOT / 'tools' / 'local_runner.py'


class LocalRunnerTests(unittest.TestCase):
    def test_pending_refused_and_confirmed_project_runs_without_exposing_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / '虚构甲测试有限公司.txt'
            source.write_text('投资方：虚构甲测试有限公司。联系人：虚构甲。金额100万元。', encoding='utf-8')
            ws = ProjectWorkspace.create(root / 'project', '高度保密项目')
            ws.import_files([source]); ws.recognize()
            def call(action):
                r = subprocess.run([sys.executable, '-B', str(RUNNER), action, '--project', str(ws.root)],
                                   capture_output=True, text=True, encoding='utf-8')
                for secret in ['虚构甲测试', '虚构甲', '高度保密']:
                    self.assertNotIn(secret, r.stdout + r.stderr)
                self.assertEqual('', r.stderr)
                return r.returncode, json.loads(r.stdout)
            self.assertEqual(1, call('redact')[0])
            ws.confirm_all()
            for action in ['redact', 'check', 'export']:
                code, result = call(action)
                self.assertEqual(0, code)
                self.assertTrue(result['ok'])
            self.assertEqual(1, len(list((ws.root / 'exports').glob('*'))))

    def test_python_network_is_blocked_without_sending_data(self):
        source = "import runpy,sys,socket; m=runpy.run_path(sys.argv[1]); sys.addaudithook(m['deny_network']); socket.getaddrinfo('localhost',80)"
        result = subprocess.run([sys.executable, '-B', '-c', source, str(RUNNER)], capture_output=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn(b'PermissionError', result.stderr)
