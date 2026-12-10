# 全部名称、项目、联系方式和编号均为程序构造的虚构测试数据，不对应真实案件或个人。
"""Synthetic regressions for public release; no network or real workspaces."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from project_redaction import ProjectWorkspace, read_document
from docx_text import privacy_warnings
from redact import PseudonymMap, redact_docx, deredact, deredact_docx, read_output_text, check_residual


class ReleaseSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def workspace(self, text='联系人：虚构甲。'):
        source = self.root / 'input.txt'; source.write_text(text, encoding='utf-8')
        ws = ProjectWorkspace.create(self.root / 'project', '合成发布测试')
        ws.import_files([source]); ws.recognize()
        return ws

    def test_legacy_docx_all_locations_and_restore_preserve_unmatched_format(self):
        source, output, restored = [self.root / name for name in ('source.docx', 'output.docx', 'restored.docx')]
        doc = Document(); p = doc.add_paragraph()
        p.add_run('金额100万元；').bold = True
        p.add_run('虚构').italic = True; p.add_run('甲')
        p.add_run('；20%').underline = True
        doc.sections[0].header.paragraphs[0].text = '虚构甲；13800000000'
        doc.sections[0].footer.paragraphs[0].text = '虚构甲'
        doc.add_table(1, 1).cell(0, 0).add_table(1, 1).cell(0, 0).text = '虚构甲'
        paragraph = doc.add_paragraph()
        link = OxmlElement('w:hyperlink'); run = OxmlElement('w:r'); text = OxmlElement('w:t')
        text.text = '虚构甲'; run.append(text); link.append(run); paragraph._p.append(link)
        doc.save(source)
        mapping = PseudonymMap(self.root / 'mapping.json')
        redact_docx(source, {'mode': 'pseudonym', 'enable_ner': False, 'enable_llm': False}, mapping, ['虚构甲'], output)
        mapping.save()
        self.assertNotIn('虚构甲', read_output_text(output))
        self.assertNotIn('13800000000', read_output_text(output))
        self.assertEqual([], check_residual(read_output_text(output)))
        changed = Document(output)
        self.assertTrue(changed.paragraphs[0].runs[0].bold)
        self.assertEqual('金额100万元；', changed.paragraphs[0].runs[0].text)
        self.assertTrue(changed.paragraphs[0].runs[-1].underline)
        self.assertEqual('；20%', changed.paragraphs[0].runs[-1].text)
        self.assertGreaterEqual(deredact_docx(output, mapping.path, restored), 5)
        self.assertEqual(5, read_output_text(restored).count('虚构甲'))
        with ZipFile(source) as before, ZipFile(output) as after:
            self.assertEqual(before.namelist(), after.namelist())
            self.assertEqual(before.read('word/styles.xml'), after.read('word/styles.xml'))

    def test_pseudonym_pools_expand_and_saved_mappings_stay_stable(self):
        # A subprocess timeout makes an accidental infinite-loop regression fail
        # deterministically instead of hanging the test suite.
        script = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from project_redaction import ProjectWorkspace
from redact import PseudonymMap
p = PseudonymMap(Path(sys.argv[2]))
for kind in ('person', 'company'):
    for i in range(80): p.get('SYNTHETIC_' + kind + str(i), kind)
assert len(set(p.map.values())) == 160
old = dict(p.map); p.save(); q = PseudonymMap(p.path)
for name, value in old.items(): assert q.get(name, q.kind[name]) == value
q.get('SYNTHETIC_EXTRA', 'company')
assert len(set(q.map.values())) == 161
print('OK')
"""
        result = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'app'), str(self.root / 'map.json')],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('OK', result.stdout)

    def test_restore_does_not_replace_a_just_restored_real_name_again(self):
        mapping = PseudonymMap()
        mapping.map = {'李某': '王某', '合成甲': '李某', '合成乙': '王某2'}
        self.assertEqual(('李某、合成甲、合成乙', 3), deredact('王某、李某、王某2', mapping))

    def test_party_names_are_candidates_not_automatically_confirmed(self):
        ws = self.workspace('甲方：虚构甲。乙方：虚构乙。丙方：上海示例有限公司。')
        self.assertEqual('pending', ws._find_entity('虚构甲').status)
        self.assertEqual('pending', ws._find_entity('虚构乙').status)
        self.assertEqual('company', ws._find_entity('上海示例有限公司').type)
        with self.assertRaises(ValueError): ws.redact_files()
        ws.confirm_all(); output = Path(ws.redact_files()[0]['output'])
        self.assertNotIn('虚构甲', read_document(output)); self.assertNotIn('虚构乙', read_document(output))
        ws.export_manifest()

    def test_manual_entity_and_alias_require_confirmation_and_invalidate_outputs(self):
        ws = self.workspace('本协议由合成主体签署，简称合成别名。')
        self.assertEqual(0, len(ws.entities))
        ent = ws.add_entity('合成主体', 'person')
        self.assertEqual('pending', ent.status)
        with self.assertRaises(ValueError): ws.redact_files()
        ws.confirm_all(); ws.redact_files()
        ws.add_alias(ent.id, '合成别名')
        self.assertEqual('pending', ent.status)
        self.assertEqual(2, ent.count)
        with self.assertRaises(ValueError): ws.export_manifest()
        ws.confirm_all(); output = Path(ws.redact_files()[0]['output'])
        self.assertNotIn('合成主体', read_document(output)); self.assertNotIn('合成别名', read_document(output))
        with self.assertRaises(ValueError): ws.add_entity('合成主体')
        with self.assertRaises(ValueError): ws.add_entity('不在原文的内容')

    def test_zero_entity_export_requires_explicit_review(self):
        ws = self.workspace('普通技术说明，不含待脱敏实体。')
        ws.confirm_all(); ws.redact_files()
        self.assertEqual(1, ws.export_warnings()['no_entities'])
        with self.assertRaises(ValueError): ws.export_manifest()
        self.assertFalse(ws.export_dir.exists())
        self.assertTrue(ws.export_manifest(acknowledge_no_entities=True).exists())

    def test_stale_instance_cannot_change_dictionary_or_copy_new_sources(self):
        a = self.workspace(); a.confirm_all()
        stale = ProjectWorkspace.open(a.root)
        second = self.root / 'second.txt'; second.write_text('联系人：虚构乙。', encoding='utf-8')
        a.import_files([second]); a.recognize(); a.confirm_all()
        signature = a._disk_signature()
        with self.assertRaisesRegex(ValueError, '另一个窗口'):
            stale.update_entity(next(iter(stale.entities)), replacement='自然人P99')
        self.assertEqual(signature, a._disk_signature())
        third = self.root / 'third.txt'; third.write_text('新增第三份合成文件。', encoding='utf-8')
        with self.assertRaises(ValueError): stale.import_files([third])
        self.assertFalse((a.source_dir / third.name).exists())
        self.assertEqual(2, len(ProjectWorkspace.open(a.root).data['files']))

    def test_process_lock_rejects_parallel_access_and_releases_after_error(self):
        ws = self.workspace()
        script = """
import sys
sys.path.insert(0, sys.argv[1])
from project_redaction import ProjectWorkspace
try: ProjectWorkspace.open(sys.argv[2])
except ValueError: print('BLOCKED')
else: raise AssertionError('Parallel process was not blocked')
"""
        with ws._write_guard():
            result = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'app'), str(ws.root)],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn('BLOCKED', result.stdout)
        with self.assertRaises(ValueError):
            with ws._write_guard(): raise ValueError('synthetic failure')
        reopened = ProjectWorkspace.open(ws.root); reopened.confirm_all()

    def test_privacy_categories_block_export_without_removing_original_metadata(self):
        source = self.root / 'metadata.docx'; doc = Document()
        doc.add_paragraph('联系人：虚构甲。'); doc.core_properties.author = 'SYNTHETIC AUTHOR'
        p = doc.add_paragraph(); link = OxmlElement('w:hyperlink')
        link.set(qn('r:id'), p.part.relate_to('https://example.invalid/synthetic', RT.HYPERLINK, is_external=True))
        run = OxmlElement('w:r'); text = OxmlElement('w:t'); text.text = '合成链接'
        run.append(text); link.append(run); p._p.append(link); doc.save(source)
        original = source.read_bytes()
        ws = ProjectWorkspace.create(self.root / 'project', '合成属性测试')
        ws.import_files([source]); ws.recognize(); ws.confirm_all(); ws.redact_files()
        self.assertIn('文档属性', ws.export_warnings()['privacy'])
        self.assertIn('外部链接', ws.export_warnings()['privacy'])
        with self.assertRaises(ValueError): ws.export_manifest()
        self.assertFalse(ws.export_dir.exists())
        self.assertTrue(ws.export_manifest(acknowledge_privacy=True).exists())
        self.assertEqual(original, source.read_bytes())


if __name__ == '__main__': unittest.main()
