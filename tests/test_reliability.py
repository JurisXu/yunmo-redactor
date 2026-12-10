# 全部名称、项目、联系方式和编号均为程序构造的虚构测试数据，不对应真实案件或个人。
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from docx import Document
from project_redaction import Entity, ProjectWorkspace, read_document


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws = ProjectWorkspace.create(self.root / 'project', '虚构甲测试有限公司投资项目')

    def tearDown(self):
        self.tmp.cleanup()

    def prepare(self):
        src = self.root / '虚构甲测试有限公司-合同.txt'
        src.write_text('投资方：虚构甲测试有限公司。联系人：虚构甲。金额100万元，持股20%，2026-10-08交割。', encoding='utf-8')
        self.ws.import_files([src]); self.ws.recognize(); self.ws.confirm_all()
        return src

    def test_single_pass_does_not_replace_generated_pseudonym(self):
        self.ws.entities = {
            'a': Entity('a', '虚构甲测试有限公司', 'company', '虚构甲', status='confirmed'),
            'b': Entity('b', '虚构甲', 'person', '自然人P01', status='confirmed'),
        }
        text, counts = self.ws.redact_text('虚构甲测试有限公司与虚构甲签署')
        self.assertEqual('虚构甲与自然人P01签署', text)
        self.assertEqual({'a': 1, 'b': 1}, counts)

    def test_nested_table_hyperlink_and_format_are_preserved(self):
        source = self.root / '复杂合同.docx'
        doc = Document()
        p = doc.add_paragraph()
        p.add_run('投资方：').bold = True
        p.add_run('虚构甲测试').italic = True
        p.add_run('有限公司')
        p.add_run('，金额100万元').underline = True
        table = doc.add_table(1, 1)
        table.cell(0, 0).add_table(1, 1).cell(0, 0).text = '联系人：虚构甲'
        from docx.oxml import OxmlElement
        hyperlink = OxmlElement('w:hyperlink')
        r = OxmlElement('w:r'); t = OxmlElement('w:t'); t.text = '虚构甲'; r.append(t); hyperlink.append(r)
        doc.add_paragraph('代理人：')._p.append(hyperlink)
        doc.save(source)
        self.assertIn('虚构甲', read_document(source))
        self.ws.import_files([source]); self.ws.recognize(); self.ws.confirm_all()
        result = self.ws.redact_files()[0]
        with ZipFile(result['output']) as archive:
            xml = archive.read('word/document.xml').decode()
            self.assertNotIn('虚构甲', xml)
            self.assertIn('hyperlink', xml)
        output = Document(result['output'])
        self.assertTrue(output.paragraphs[0].runs[-1].underline)
        self.assertIn('100万元', output.paragraphs[0].runs[-1].text)

    def test_changed_source_stops_before_outputs(self):
        self.prepare()
        Path(self.ws.data['files'][0]['path']).write_text('原件后来被修改', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.ws.redact_files()
        self.assertEqual([], list(self.ws.output_dir.iterdir()))

    def test_edit_invalidates_export_until_redaction_and_check(self):
        self.prepare(); self.ws.redact_files(); self.ws.check_project()
        ent = self.ws._find_entity('虚构甲')
        self.ws.update_entity(ent.id, replacement='自然人P09')
        with self.assertRaises(ValueError):
            self.ws.export_manifest()
        self.ws.redact_files(); self.ws.check_project(); self.ws.export_manifest()

    def test_unrecognized_import_and_missing_output_block_export(self):
        self.prepare(); self.ws.redact_files(); self.ws.check_project()
        other = self.root / '补充.txt'; other.write_text('联系人：虚构乙', encoding='utf-8')
        self.ws.import_files([other])
        with self.assertRaises(ValueError): self.ws.export_manifest()

    def test_generated_email_mask_is_not_reported_as_residual(self):
        self.ws.entities['mail'] = Entity('mail', 'synthetic@example.invalid', '邮箱', 's***@example.invalid', status='confirmed')
        self.assertEqual([], self.ws.check_text('synthetic@example.invalid', 's***@example.invalid'))

    def test_invalid_entity_change_is_rejected_without_mutation(self):
        self.prepare(); ent = self.ws._find_entity('虚构甲')
        before = ent.replacement
        with self.assertRaises(ValueError): self.ws.update_entity(ent.id, replacement='')
        self.assertEqual(before, ent.replacement)

    def test_locked_source_cannot_be_merged(self):
        self.prepare(); ent = self.ws._find_entity('虚构甲')
        self.ws.update_entity(ent.id, locked=True)
        target = self.ws._find_entity('虚构甲测试有限公司')
        with self.assertRaises(ValueError): self.ws.merge_entities(target.id, [ent.id])
        self.assertIn(ent.id, self.ws.entities)

    def test_public_filenames_and_manifest_hide_identity_and_private_paths(self):
        self.prepare(); self.ws.redact_files(); self.ws.check_project()
        manifest = self.ws.export_manifest()
        public = manifest.read_text(encoding='utf-8')
        self.assertNotIn('虚构甲测试有限公司', public)
        self.assertNotIn('private', public)
        self.assertTrue(all('虚构甲测试有限公司' not in p.name for p in self.ws.output_dir.iterdir()))

    def test_export_batch_never_includes_old_unchecked_files(self):
        self.prepare(); self.ws.redact_files(); self.ws.check_project()
        (self.ws.output_dir / '虚构甲-旧合同.txt').write_text('历史敏感原文', encoding='utf-8')
        manifest = self.ws.export_manifest()
        names = [p.name for p in manifest.parent.iterdir()]
        self.assertNotIn('虚构甲-旧合同.txt', names)
        self.assertEqual(2, len(names))
        self.assertTrue((self.ws.output_dir / '虚构甲-旧合同.txt').exists())

    def test_output_tampering_is_detected(self):
        self.prepare(); result = self.ws.redact_files()[0]; self.ws.check_project()
        Path(result['output']).write_text('被外部修改的脱敏件', encoding='utf-8')
        with self.assertRaises(ValueError): self.ws.export_manifest()

    def test_address_detection_does_not_swallow_adjacent_transaction_facts(self):
        src = self.root / '地址.txt'
        src.write_text('联系地址：北京市海淀区示例路88号，投资金额100万元，持股20%，交割2026-10-08。', encoding='utf-8')
        self.ws.import_files([src]); self.ws.recognize(); self.ws.confirm_all()
        result = self.ws.redact_files()[0]; text = read_document(Path(result['output']))
        for value in ('100万元', '20%', '2026-10-08'): self.assertIn(value, text)
        self.assertNotIn('示例路', text)
        self.assertEqual([], self.ws.check_project())

    def test_missing_entity_dictionary_never_resets_numbers(self):
        self.prepare(); self.ws.entity_file.unlink()
        with self.assertRaises(ValueError): ProjectWorkspace.open(self.ws.root)

    def test_project_folder_can_be_moved_without_new_mapping(self):
        self.prepare(); self.ws.redact_files(); self.ws.check_project()
        mapping = {e.canonical: e.replacement for e in self.ws.entities.values()}
        moved = self.root / 'moved'; shutil.move(self.ws.root, moved)
        reopened = ProjectWorkspace.open(moved)
        self.assertEqual(mapping, {e.canonical: e.replacement for e in reopened.entities.values()})
        reopened.export_manifest()

    def test_number_is_not_reused_after_merge(self):
        self.prepare()
        a = self.ws._find_entity('虚构甲')
        self.ws.entities['b'] = Entity('b', '虚构乙', 'person', self.ws._next_replacement('person'))
        self.ws.merge_entities(a.id, ['b'])
        self.assertEqual('自然人P03', self.ws._next_replacement('person'))

    def test_all_occurrences_have_separate_contexts(self):
        src = self.root / 'context.txt'; src.write_text('联系人：虚构甲。' + '正文' * 50 + '末尾虚构甲签字。', encoding='utf-8')
        self.ws.import_files([src]); self.ws.recognize()
        occurrences = self.ws._find_entity('虚构甲').occurrences
        self.assertEqual(2, len(occurrences))
        self.assertNotEqual(occurrences[0].context, occurrences[1].context)

    def test_footnotes_comments_textboxes_and_deleted_text_are_redacted(self):
        source = self.root / 'package.docx'; doc = Document()
        doc.add_paragraph('联系人：虚构甲'); doc.save(source)
        with ZipFile(source) as archive:
            entries = [(e, archive.read(e.filename)) for e in archive.infolist()]
        w = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        extras = {
            'word/footnotes.xml': f'<w:footnotes xmlns:w="{w}"><w:footnote w:id="1"><w:p><w:r><w:t>虚构甲</w:t></w:r></w:p></w:footnote></w:footnotes>',
            'word/endnotes.xml': f'<w:endnotes xmlns:w="{w}"><w:endnote w:id="1"><w:p><w:r><w:t>虚构甲</w:t></w:r></w:p></w:endnote></w:endnotes>',
            'word/comments.xml': f'<w:comments xmlns:w="{w}"><w:comment w:id="0"><w:p><w:r><w:t>虚构甲</w:t></w:r></w:p></w:comment></w:comments>',
        }
        from lxml import etree
        from docx.oxml import OxmlElement
        with ZipFile(source, 'w') as archive:
            for e, data in entries:
                if e.filename == 'word/document.xml':
                    tree = etree.fromstring(data); body = tree.find(f'{{{w}}}body')
                    box = OxmlElement('w:p'); run = OxmlElement('w:r'); drawing = OxmlElement('w:drawing')
                    content = OxmlElement('w:txbxContent'); inner = OxmlElement('w:p')
                    r = OxmlElement('w:r'); t = OxmlElement('w:t'); t.text = '虚构甲'; r.append(t); inner.append(r)
                    content.append(inner); drawing.append(content); run.append(drawing); box.append(run); body.insert(1, box)
                    deleted = etree.fromstring(f'<w:p xmlns:w="{w}"><w:del><w:r><w:delText>虚构甲</w:delText></w:r></w:del></w:p>'.encode())
                    body.insert(2, deleted); data = etree.tostring(tree)
                archive.writestr(e, data)
            for name, xml in extras.items(): archive.writestr(name, xml.encode())
        self.ws.import_files([source]); self.ws.recognize(); self.ws.confirm_all()
        result = self.ws.redact_files()[0]
        with ZipFile(source) as old, ZipFile(result['output']) as new:
            self.assertEqual(old.namelist(), new.namelist())
            for name in new.namelist():
                if name in extras or name == 'word/document.xml':
                    self.assertNotIn('虚构甲', new.read(name).decode())
                else:
                    self.assertEqual(old.read(name), new.read(name), name)


