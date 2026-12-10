# -*- coding: utf-8 -*-
# 全部名称、项目、联系方式和编号均为程序构造的虚构测试数据，不对应真实案件或个人。
import json
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from project_redaction import ProjectWorkspace, read_document


COMPANY_A = "虚构甲测试有限公司"
COMPANY_B = "虚构乙测试有限公司"
PERSON = "虚构甲"
PROJECT = "虚构星河项目"


def make_contract(path: Path, title: str, body: list[str], table_rows=None):
    doc = Document()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(title); run.bold = True; run.font.size = Pt(16)
    for line in body: doc.add_paragraph(line)
    if table_rows:
        table = doc.add_table(rows=1, cols=2); table.style = "Table Grid"
        table.rows[0].cells[0].text = "事项"; table.rows[0].cells[1].text = "内容"
        for a, b in table_rows:
            cells = table.add_row().cells; cells[0].text = a; cells[1].text = b
    doc.save(path)


class ProjectRedactionE2E(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.inputs = self.base / "inputs"; self.inputs.mkdir()
        make_contract(self.inputs / "01-投资协议.docx", "投资协议", [
            f"甲方（投资方）：{COMPANY_A}（以下简称“虚构甲简称”）",
            f"乙方（项目公司）：{COMPANY_B}",
            f"项目名称：{PROJECT}",
            f"回购义务人：{PERSON}，身份证号：11000020000101999X，手机号：13800000000。",
            "投资金额为人民币10,000,000元，投资方取得20%股权，交割日为2026年9月1日。",
        ], [("估值", "50,000,000元"), ("年利率", "8%")])
        make_contract(self.inputs / "02-补充协议.docx", "补充协议", [
            f"投资方：{COMPANY_A}；项目公司：{COMPANY_B}。",
            f"虚构甲简称与项目公司确认，{PERSON}继续承担回购义务。",
            "付款节点为2026年10月15日，股权比例仍为20%，金额仍为10,000,000元。",
        ])
        make_contract(self.inputs / "03-保证合同.docx", "保证合同", [
            f"债权人：{COMPANY_A}", f"保证人：{PERSON}", f"债务人：{COMPANY_B}",
            "保证范围以10,000,000元本金及年利率8%为限，保证期间自2026年9月1日起计算。",
            "联系邮箱：synthetic@example.invalid，收款账号：9999000000000000000。",
        ], [("保证方式", "连带责任保证"), ("项目", PROJECT)])
        self.project = self.base / "project"
        self.ws = ProjectWorkspace.create(self.project, "云樾投融资项目", reversible=True)

    def tearDown(self): self.tmp.cleanup()

    def test_project_consistency_incremental_and_format(self):
        self.ws.import_files(sorted(self.inputs.glob("*.docx")))
        self.ws.recognize()
        a = self.ws._find_entity(COMPANY_A); b = self.ws._find_entity(COMPANY_B); p = self.ws._find_entity(PERSON)
        self.assertIsNotNone(a); self.assertIsNotNone(b); self.assertIsNotNone(p)
        self.assertEqual("公司A01", a.replacement)
        self.assertEqual("公司B01", b.replacement)
        self.assertEqual("自然人P01", p.replacement)
        self.assertIn("虚构甲简称", a.aliases)
        self.assertGreaterEqual(len(a.files), 3)
        self.assertGreaterEqual(len(p.files), 3)
        original_map = {x: self.ws._find_entity(x).replacement for x in (COMPANY_A, COMPANY_B, PERSON)}
        self.ws.confirm_all(); results = self.ws.redact_files()
        self.assertEqual(3, len(results))
        self.assertEqual([], self.ws.check_project())
        for result in results:
            text = read_document(Path(result["output"]))
            self.assertNotIn(COMPANY_A, text); self.assertNotIn(COMPANY_B, text); self.assertNotIn(PERSON, text)
            if "投资协议" in result["file"]:
                for fact in ("10,000,000元", "20%", "2026年9月1日", "50,000,000元", "8%"):
                    self.assertIn(fact, text)
                out_doc = Document(result["output"])
                self.assertTrue(out_doc.paragraphs[0].runs[0].bold)
                self.assertEqual(WD_ALIGN_PARAGRAPH.CENTER, out_doc.paragraphs[0].alignment)
                self.assertEqual(1, len(out_doc.tables))
                self.assertEqual("Table Grid", out_doc.tables[0].style.name)

        fourth = self.inputs / "04-股东协议.docx"
        make_contract(fourth, "股东协议", [f"投资方：{COMPANY_A}", f"项目公司：{COMPANY_B}", f"回购义务人：{PERSON}", "投资金额10,000,000元，持股20%，签署日2026年11月1日。"])
        self.ws.import_files([fourth]); self.ws.recognize()
        for name, replacement in original_map.items(): self.assertEqual(replacement, self.ws._find_entity(name).replacement)
        self.assertEqual(4, len(self.ws.data["files"]))

        mapping = json.loads(self.ws.map_file.read_text(encoding="utf-8"))["map"]
        self.assertEqual("公司A01", mapping[COMPANY_A]); self.assertEqual("公司A01", mapping["虚构甲简称"])
        actions = [json.loads(line)["action"] for line in self.ws.audit_file.read_text(encoding="utf-8").splitlines()]
        self.assertIn("recognition_completed", actions); self.assertIn("file_redacted", actions); self.assertIn("redaction_batch_completed", actions)
        self.assertFalse(str(self.ws.map_file).startswith(str(self.ws.output_dir)))

    def test_irreversible_mode_has_no_mapping(self):
        ws = ProjectWorkspace.create(self.base / "irreversible", "不可逆测试", reversible=False)
        ws.import_files([self.inputs / "01-投资协议.docx"]); ws.recognize(); ws.confirm_all(); ws.redact_files(); ws.export_manifest(acknowledge_privacy=True)
        self.assertFalse(ws.map_file.exists())
        self.assertTrue(any(ws.output_dir.glob("*-脱敏.docx")))

    def test_manual_alias_controls_and_lock(self):
        self.ws.import_files([self.inputs / "01-投资协议.docx"]); self.ws.recognize()
        ent = self.ws._find_entity(COMPANY_A)
        split = self.ws.split_alias(ent.id, "虚构甲简称")
        self.assertEqual("虚构甲简称", split.canonical)
        self.assertNotEqual(ent.replacement, split.replacement)
        self.ws.merge_entities(ent.id, [split.id])
        self.assertEqual(ent.id, self.ws._find_entity("虚构甲简称").id)
        self.ws.update_entity(ent.id, locked=True)
        with self.assertRaises(ValueError): self.ws.update_entity(ent.id, replacement="公司Z99")
        self.ws.update_entity(ent.id, locked=False)
        self.ws.update_entity(ent.id, replacement="公司A88", status="confirmed")
        self.assertEqual("公司A88", self.ws.entities[ent.id].replacement)


if __name__ == "__main__": unittest.main()
