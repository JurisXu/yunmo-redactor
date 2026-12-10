# -*- coding: utf-8 -*-
"""项目级法律文档文字脱敏核心。

在旧版 ``redact.py`` 之上增加项目、实体确认、稳定编号、审计和一致性检查。
不联网，不处理 OCR、图片、印章或头像。
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from functools import wraps
from pathlib import Path
from typing import Iterable

ROOT_DIR = Path(__file__).resolve().parents[1]
LEGACY_DIR = ROOT_DIR / "app" / "classic"
if str(LEGACY_DIR) not in sys.path:
    sys.path.insert(0, str(LEGACY_DIR))

from redact import _check_docx_format, _run_flat_text, _set_para_text_preserve
from docx_text import read_docx_text, redact_docx, privacy_warnings

VERSION = "2.2.0"
SUPPORTED = {".docx", ".txt"}

COMPANY_SUFFIX = r"(?:有限责任公司|股份有限公司|集团有限公司|有限公司|有限合伙(?:企业)?|普通合伙(?:企业)?|合伙企业)"
COMPANY_RE = re.compile(rf"(?<![一-龥])([一-龥A-Za-z0-9（）()·]{{2,40}}?{COMPANY_SUFFIX}(?:（(?:有限|普通)合伙）)?)")
ALIAS_RE = re.compile(rf"([一-龥A-Za-z0-9（）()·]{{2,40}}?{COMPANY_SUFFIX})[（(]\s*(?:以下简称|下称|简称)\s*[“\"'《]?([^”\"'》）)]{{2,16}})[”\"'》]?\s*[）)]")
PERSON_RE = re.compile(r"(?:法定代表人|实际控制人|回购义务人|保证人|联系人|委托代理人|投资人|股东|董事长|总经理|执行事务合伙人委派代表|甲方代表|乙方代表)[：:\s]+([一-龥·]{2,4})")
PARTY_PERSON_RE = re.compile(r"(?:甲方|乙方|丙方|原告|被告|申请人|被申请人)[：:\s]+([一-龥·]{2,8})(?=[，,。；;、（(\s]|$)")
PROJECT_RE = re.compile(r"(?:项目名称|投资项目|目标项目|本项目)[：:\s]*[“\"《]?([一-龥A-Za-z0-9·_-]{2,30}(?:项目|计划|基金))[”\"》]?")

STRUCTURED_PATTERNS = {
    "身份证号": re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
    "手机号": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "银行账号": re.compile(r"(?<!\d)\d{16,19}(?!\d)"),
    "邮箱": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "统一社会信用代码": re.compile(r"(?<![0-9A-Za-z])[0-9A-HJ-NPQRTUWXY]{18}(?![0-9A-Za-z])"),
    "详细地址": re.compile(r"(?:住所地|联系地址|通讯地址|注册地址|住址)[：:]?\s*([^。；;，,\n]{6,80})"),
}

CRITICAL_PATTERNS = {
    "金额": re.compile(r"(?:[¥￥]\s*)?[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:亿元|万元|亿|万|元|圆)"),
    "比例": re.compile(r"\d+(?:\.\d+)?\s*%"),
    "日期": re.compile(r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|\d{4}[-/]\d{1,2}[-/]\d{1,2}"),
    "利率": re.compile(r"(?:年利率|利率)[^。；;\n]{0,12}?\d+(?:\.\d+)?\s*%"),
}

TYPE_LABELS = {
    "company": "公司名称", "person": "姓名", "project": "项目名称",
    "身份证号": "身份证号", "手机号": "手机号", "银行账号": "银行账号",
    "邮箱": "邮箱", "统一社会信用代码": "统一社会信用代码", "详细地址": "详细地址",
}


def _now():
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _hash_file(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def mask_value(value: str, kind: str) -> str:
    if kind == "身份证号":
        return value[:3] + "*" * max(0, len(value) - 7) + value[-4:]
    if kind in {"手机号", "固定电话"}:
        return value[:3] + "****" + value[-4:]
    if kind == "银行账号":
        return value[:4] + "*" * max(0, len(value) - 8) + value[-4:]
    if kind == "统一社会信用代码":
        return value[:4] + "*" * max(0, len(value) - 8) + value[-4:]
    if kind == "邮箱":
        local, _, domain = value.partition("@")
        return (local[:1] or "*") + "***@" + domain
    if kind == "详细地址":
        return "地址D" + hashlib.sha1(value.encode("utf-8")).hexdigest()[:4].upper()
    return "*" * len(value)


def read_document(path: Path) -> str:
    if path.suffix.lower() == ".txt":
        raw = path.read_bytes()
        for encoding in ('utf-8-sig', 'gb18030'):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                pass
        raise ValueError(f"文本编码无法可靠读取：{path.name}，请先另存为 UTF-8。")
    if path.suffix.lower() != ".docx":
        raise ValueError(f"本轮仅支持文字 DOCX/TXT：{path.name}")
    err = _check_docx_format(path)
    if err:
        raise ValueError(err)
    return read_docx_text(path)


def _atomic_json(path, payload):
    descriptor, name = tempfile.mkstemp(prefix='.' + path.stem, suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _exclusive(method):
    @wraps(method)
    def guarded(self, *args, **kwargs):
        with self._write_guard():
            return method(self, *args, **kwargs)
    return guarded


@dataclass
class Occurrence:
    file_id: str
    file_name: str
    context: str
    matched: str
    count: int = 1


@dataclass
class Entity:
    id: str
    canonical: str
    type: str
    replacement: str
    role: str = ""
    aliases: list[str] = field(default_factory=list)
    status: str = "pending"  # pending | confirmed | ignored
    locked: bool = False
    occurrences: list[Occurrence] = field(default_factory=list)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    @property
    def count(self):
        return sum(o.count for o in self.occurrences)

    @property
    def files(self):
        return sorted({o.file_name for o in self.occurrences})


class ProjectWorkspace:
    """一个项目一个实体事实源；私密数据与对外输出物理分离。"""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.state_dir = self.root / ".redaction-project"
        self.private_dir = self.state_dir / "private"
        self.source_dir = self.root / "sources"
        self.output_dir = self.root / "outputs"
        self.export_dir = self.root / 'exports'
        self.project_file = self.state_dir / "project.json"
        self.entity_file = self.private_dir / "entities.json"
        self.map_file = self.private_dir / "mapping.json"
        self.audit_file = self.private_dir / "audit.jsonl"
        self.data = {}
        self.entities: dict[str, Entity] = {}
        self._mutex = threading.RLock()
        self._write_depth = 0
        self._snapshot = None
        if self.state_dir.exists():
            with self._write_guard(check_version=False):
                self._load()
                self._snapshot = self._disk_signature()
        else:
            self._load()
            self._snapshot = self._disk_signature()

    def _disk_signature(self):
        return tuple(_hash_file(p) if p.is_file() else None
                     for p in (self.project_file, self.entity_file, self.map_file))

    @contextmanager
    def _write_guard(self, check_version=True):
        """OS lock protects the compare/write interval, including all file writes."""
        with self._mutex:
            if self._write_depth:
                self._write_depth += 1
                try:
                    yield
                finally:
                    self._write_depth -= 1
                return
            self.state_dir.mkdir(parents=True, exist_ok=True)
            handle = (self.state_dir / '.write.lock').open('a+b')
            acquired = False
            try:
                if handle.seek(0, 2) == 0:
                    handle.write(b'0'); handle.flush()
                handle.seek(0)
                try:
                    if os.name == 'nt':
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                except OSError as exc:
                    raise ValueError('另一个窗口正在处理此项目，请稍后重新打开项目。') from exc
                if check_version and self._disk_signature() != self._snapshot:
                    raise ValueError('项目已被另一个窗口修改，请重新打开项目后再操作；本次未覆盖已有内容。')
                self._write_depth = 1
                yield
            finally:
                self._write_depth = 0
                if acquired:
                    handle.seek(0)
                    if os.name == 'nt':
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                handle.close()

    @classmethod
    def create(cls, root: str | Path, name: str, reversible: bool = True):
        root = Path(root).resolve()
        root.mkdir(parents=True, exist_ok=True)
        ws = cls(root)
        if ws.project_file.exists():
            return ws
        for d in (ws.state_dir, ws.private_dir, ws.source_dir, ws.output_dir):
            d.mkdir(parents=True, exist_ok=True)
        ws.data = {
            "schema": 1, "version": VERSION, "name": name.strip() or root.name,
            "created_at": _now(), "updated_at": _now(), "reversible": bool(reversible),
            "stage": "导入", "files": [],
        }
        ws.save()
        ws.audit("project_created", {"name": ws.data["name"], "reversible": reversible})
        return ws

    @classmethod
    def open(cls, root: str | Path):
        ws = cls(root)
        if not ws.project_file.exists():
            raise ValueError("所选目录不是脱敏项目（缺少 .redaction-project/project.json）")
        return ws

    def _load(self):
        if self.project_file.exists():
            self.data = json.loads(self.project_file.read_text(encoding="utf-8"))
            if not self.entity_file.is_file():
                raise ValueError('项目实体字典丢失，请从备份恢复，不能重置编号。')
        if self.entity_file.exists():
            raw = json.loads(self.entity_file.read_text(encoding="utf-8"))
            for item in raw.get("entities", []):
                item["occurrences"] = [Occurrence(**o) for o in item.get("occurrences", [])]
                ent = Entity(**item)
                if ent.id in self.entities:
                    raise ValueError('项目实体字典含重复 ID，请从备份恢复。')
                self.entities[ent.id] = ent
        for rec in self.data.get('files', []):
            source = self.source_dir / Path(rec['name']).name
            if not Path(rec['path']).is_file() and source.is_file() and _hash_file(source) == rec['sha256']:
                rec['path'] = str(source)
            if rec.get('output') and not Path(rec['output']).is_file():
                output = self.output_dir / Path(rec['output']).name
                if output.is_file() and _hash_file(output) == rec.get('output_sha256'):
                    rec['output'] = str(output)

    @_exclusive
    def save(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.private_dir.mkdir(parents=True, exist_ok=True)
        self.data["updated_at"] = _now()
        payload = {"schema": 1, "entities": [asdict(e) for e in self.entities.values()]}
        _atomic_json(self.entity_file, payload)
        if self.data.get("reversible", True):
            mapping = {a: e.replacement for e in self.entities.values() if e.status != "ignored" for a in [e.canonical, *e.aliases]}
            _atomic_json(self.map_file, {"map": mapping, "updated_at": _now()})
        elif self.map_file.exists():
            self.map_file.unlink()
        _atomic_json(self.project_file, self.data)
        self._snapshot = self._disk_signature()

    def _fingerprint(self):
        payload = sorted((e.id, e.canonical, sorted(e.aliases), e.replacement, e.type, e.status)
                         for e in self.entities.values())
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()

    def _invalidate(self, stage='确认'):
        self.data['stage'] = stage
        self.data.pop('checked_fingerprint', None)

    def _validate_sources(self):
        records = self.data.get('files', [])
        if not records:
            raise ValueError('项目尚未导入文件。')
        for rec in records:
            src = Path(rec['path'])
            if not src.is_file() or _hash_file(src) != rec['sha256']:
                raise ValueError(f"导入副本已变化或丢失，请重新导入：{rec['name']}")
        return records

    @_exclusive
    def audit(self, action: str, details: dict):
        self.private_dir.mkdir(parents=True, exist_ok=True)
        row = {"time": _now(), "action": action, "details": details}
        with self.audit_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    @_exclusive
    def import_files(self, paths: Iterable[str | Path], copy_sources: bool = True):
        added = []
        self.source_dir.mkdir(parents=True, exist_ok=True)
        existing_hashes = {f["sha256"] for f in self.data.get("files", [])}
        for raw in paths:
            src = Path(raw).resolve()
            if not src.is_file() or src.suffix.lower() not in SUPPORTED:
                continue
            digest = _hash_file(src)
            if digest in existing_hashes:
                continue
            # Refuse unreadable documents before registering them as project files.
            read_document(src)
            target = self.source_dir / src.name
            if copy_sources:
                if target.exists() and _hash_file(target) != digest:
                    target = self.source_dir / f"{src.stem}-{digest[:8]}{src.suffix}"
                if src != target:
                    shutil.copy2(src, target)
            else:
                target = src
            record = {"id": uuid.uuid4().hex[:12], "name": target.name, "path": str(target), "sha256": digest, "imported_at": _now(), "status": "待识别"}
            self.data.setdefault("files", []).append(record)
            added.append(record)
            existing_hashes.add(digest)
        if added:
            self._invalidate('识别')
            self.save()
            self.audit("files_imported", {"files": [x["name"] for x in added], "count": len(added)})
        return added

    def _find_entity(self, value: str):
        for e in self.entities.values():
            if value == e.canonical or value in e.aliases:
                return e
        return None

    def _role_for_company(self, value: str, text: str):
        windows = [text[max(0, m.start()-28):m.end()+28] for m in re.finditer(re.escape(value), text)]
        ctx = " ".join(windows)
        if re.search(r"投资方|投资人|甲方|领投方", ctx):
            return "投资方"
        if re.search(r"项目公司|目标公司|融资方|被投公司|乙方", ctx):
            return "项目公司"
        return "交易主体"

    def _next_replacement(self, kind: str, role: str = ""):
        if kind == "company":
            prefix = "公司A" if role == "投资方" else "公司B" if role == "项目公司" else "公司C"
        elif kind == "person": prefix = "自然人P"
        elif kind == "project": prefix = "项目X"
        else: return None
        used = {e.replacement for e in self.entities.values()}
        counters = self.data.setdefault('number_counters', {})
        highest = max([int(r[len(prefix):]) for r in used if r.startswith(prefix) and r[len(prefix):].isdigit()] or [0])
        n = max(highest, counters.get(prefix, 0)) + 1
        while f"{prefix}{n:02d}" in used:
            n += 1
        counters[prefix] = n
        return f"{prefix}{n:02d}"

    @staticmethod
    def _context(text: str, value: str, radius: int = 42):
        i = text.find(value)
        if i < 0:
            return value
        return text[max(0, i-radius): i+len(value)+radius].replace("\n", " ").strip()

    def _add_occurrence(self, value: str, kind: str, file_rec: dict, text: str, role: str = "", aliases: list[str] | None = None):
        ent = self._find_entity(value)
        if ent is None:
            replacement = self._next_replacement(kind, role) or mask_value(value, kind)
            ent = Entity(uuid.uuid4().hex[:12], value, kind, replacement, role=role)
            self.entities[ent.id] = ent
        elif role and not ent.role:
            ent.role = role
        for alias in aliases or []:
            if alias != ent.canonical and alias not in ent.aliases:
                ent.aliases.append(alias)
        ent.occurrences = [o for o in ent.occurrences if not (o.file_id == file_rec['id'] and o.matched == value)]
        for match in re.finditer(re.escape(value), text):
            context = text[max(0, match.start()-42):match.end()+42].replace('\n', ' ')
            ent.occurrences.append(Occurrence(file_rec['id'], file_rec['name'], context, value))
        ent.updated_at = _now()
        return ent

    @_exclusive
    def recognize(self, file_ids: set[str] | None = None):
        self._validate_sources()
        selected = [f for f in self.data.get("files", []) if file_ids is None or f["id"] in file_ids]
        if not selected:
            raise ValueError('未选择可识别的文件。')
        detected = 0
        texts = {rec['id']: read_document(Path(rec['path'])) for rec in selected}
        for rec in selected:
            text = texts[rec['id']]
            alias_links = {m.group(1): m.group(2).strip() for m in ALIAS_RE.finditer(text)}
            consumed_aliases = set(alias_links.values())
            for m in COMPANY_RE.finditer(text):
                value = m.group(1)
                if value in consumed_aliases:
                    continue
                role = self._role_for_company(value, text)
                ent = self._add_occurrence(value, "company", rec, text, role, [alias_links[value]] if value in alias_links else [])
                for alias in ent.aliases:
                    self._add_occurrence(alias, "company", rec, text, role)
                detected += 1
            for m in PERSON_RE.finditer(text):
                value = m.group(1)
                role_ctx = m.group(0)[:-len(value)].strip(" ：:")
                self._add_occurrence(value, "person", rec, text, role_ctx)
                detected += 1
            for m in PARTY_PERSON_RE.finditer(text):
                value = m.group(1)
                # Company labels are handled by the company matcher; do not
                # create a natural person from a short organisation name.
                if any(word in value for word in ('公司', '企业', '中心', '银行', '事务所')):
                    continue
                self._add_occurrence(value, 'person', rec, text, '当事人')
                detected += 1
            for m in PROJECT_RE.finditer(text):
                self._add_occurrence(m.group(1), "project", rec, text, "交易项目")
                detected += 1
            for kind, pat in STRUCTURED_PATTERNS.items():
                for m in pat.finditer(text):
                    value = m.group(1).strip() if kind == "详细地址" else m.group(0)
                    self._add_occurrence(value, kind, rec, text)
                    detected += 1
            rec["status"] = "待确认"
            rec['recognized_sha256'] = rec['sha256']
        # 第二遍用项目已知字典回扫本批文件。这样无标签正文中的简称、姓名也能
        # 计入全部出现位置，同时新增文件会主动复用既有实体，而不是重新编号。
        for rec in selected:
            text = texts[rec["id"]]
            for ent in list(self.entities.values()):
                for value in [ent.canonical, *ent.aliases]:
                    if value in text:
                        self._add_occurrence(value, ent.type, rec, text, ent.role)
        self._invalidate()
        self.save()
        self.audit("recognition_completed", {"files": [x["name"] for x in selected], "matches": detected, "entities": len(self.entities)})
        return list(self.entities.values())

    @_exclusive
    def add_entity(self, canonical: str, kind: str = 'person', aliases=None):
        canonical = canonical.strip()
        aliases = list(dict.fromkeys(a.strip() for a in (aliases or [])))
        if not canonical or kind not in TYPE_LABELS or any(not a for a in aliases):
            raise ValueError('请填写原始名称、有效类型和非空别名。')
        if any(self._find_entity(name) for name in [canonical, *aliases]):
            raise ValueError('名称或别名已属于现有实体，请选择该实体补充别名或合并。')
        records = self._validate_sources()
        texts = [(rec, read_document(Path(rec['path']))) for rec in records]
        if not any(any(name in text for name in [canonical, *aliases]) for _, text in texts):
            raise ValueError('在已导入文件中未找到该名称或别名，请核对原文。')
        ent = Entity(uuid.uuid4().hex[:12], canonical, kind,
                     self._next_replacement(kind) or mask_value(canonical, kind), aliases=aliases)
        self.entities[ent.id] = ent
        for rec, text in texts:
            for name in [canonical, *aliases]:
                if name in text:
                    self._add_occurrence(name, kind, rec, text)
        self._invalidate()
        self.save()
        self.audit('entity_added', {'entity_id': ent.id})
        return ent

    @_exclusive
    def add_alias(self, entity_id: str, alias: str):
        ent = self.entities[entity_id]
        alias = alias.strip()
        if not alias or self._find_entity(alias):
            raise ValueError('别名为空或已属于现有实体。')
        texts = [(rec, read_document(Path(rec['path']))) for rec in self._validate_sources()]
        if not any(alias in text for _, text in texts):
            raise ValueError('在已导入文件中未找到该别名，请核对原文。')
        self.update_entity(entity_id, aliases=[*ent.aliases, alias], status='pending')
        for rec, text in texts:
            if alias in text:
                self._add_occurrence(alias, ent.type, rec, text, ent.role)
        self.save()
        return ent

    @_exclusive
    def update_entity(self, entity_id: str, **changes):
        ent = self.entities[entity_id]
        if ent.locked and any(k in changes for k in ("canonical", "replacement", "type", "aliases")):
            raise ValueError("该主体已锁定，请先解锁再修改。")
        before = asdict(ent)
        candidate = {**before, **changes}
        if not isinstance(candidate['canonical'], str) or not candidate['canonical'].strip():
            raise ValueError('原始实体不能为空。')
        if not isinstance(candidate['replacement'], str) or not candidate['replacement'].strip():
            raise ValueError('脱敏名称不能为空。')
        if candidate['status'] not in {'pending', 'confirmed', 'ignored'} or candidate['type'] not in TYPE_LABELS:
            raise ValueError('实体类型或确认状态无效。')
        if not isinstance(candidate['aliases'], list) or any(not isinstance(a, str) or not a.strip() for a in candidate['aliases']):
            raise ValueError('别名必须是非空文字列表。')
        names = {candidate['canonical'], *candidate['aliases']}
        for other in self.entities.values():
            if other.id != entity_id and names.intersection([other.canonical, *other.aliases]):
                raise ValueError('别名已属于另一主体，请使用合并操作。')
            if other.id != entity_id and candidate['type'] in {'company', 'person', 'project'} and candidate['replacement'] == other.replacement:
                raise ValueError('脱敏编号已由另一主体使用。')
        for key in ("canonical", "replacement", "type", "role", "status", "locked", "aliases"):
            if key in changes:
                setattr(ent, key, changes[key])
        ent.updated_at = _now()
        if any(k in changes for k in ('canonical', 'replacement', 'type', 'aliases', 'status')):
            self._invalidate()
        self.save()
        self.audit("entity_modified", {"entity_id": entity_id, "before": before, "after": asdict(ent)})

    @_exclusive
    def merge_entities(self, target_id: str, source_ids: Iterable[str]):
        target = self.entities[target_id]
        if target.locked:
            raise ValueError("目标主体已锁定。")
        source_ids = list(source_ids)
        if any(self.entities[sid].locked for sid in source_ids if sid in self.entities and sid != target_id):
            raise ValueError('待合并主体已锁定，请先解锁。')
        merged = []
        for sid in source_ids:
            if sid == target_id or sid not in self.entities:
                continue
            source = self.entities[sid]
            aliases = [source.canonical, *source.aliases]
            target.aliases.extend(a for a in aliases if a != target.canonical and a not in target.aliases)
            target.occurrences.extend(source.occurrences)
            merged.append(source.id)
            del self.entities[sid]
        target.updated_at = _now()
        self._invalidate()
        self.save()
        self.audit("entities_merged", {"target": target_id, "sources": merged})
        return target

    @_exclusive
    def split_alias(self, entity_id: str, alias: str):
        ent = self.entities[entity_id]
        if ent.locked:
            raise ValueError("该主体已锁定。")
        if alias not in ent.aliases:
            raise ValueError("该别名不属于当前实体。")
        ent.aliases.remove(alias)
        role = ent.role
        replacement = self._next_replacement(ent.type, role) or mask_value(alias, ent.type)
        new = Entity(uuid.uuid4().hex[:12], alias, ent.type, replacement, role=role)
        new.occurrences = [o for o in ent.occurrences if o.matched == alias]
        ent.occurrences = [o for o in ent.occurrences if o.matched != alias]
        self.entities[new.id] = new
        self._invalidate()
        self.save()
        self.audit("alias_split", {"entity": entity_id, "alias": alias, "new_entity": new.id})
        return new

    @_exclusive
    def confirm_all(self):
        if any(f.get('recognized_sha256') != f['sha256'] for f in self.data.get('files', [])):
            raise ValueError('请先识别所有新增文件。')
        ids = []
        for ent in self.entities.values():
            if ent.status == "pending":
                ent.status = "confirmed"
                ids.append(ent.id)
        self.data["stage"] = "脱敏"
        self.save()
        self.audit("entities_confirmed", {"count": len(ids), "entity_ids": ids})
        return len(ids)

    def replacement_pairs(self):
        pairs = []
        for ent in self.entities.values():
            if ent.status != "confirmed":
                continue
            for source in [ent.canonical, *ent.aliases]:
                pairs.append((source, ent.replacement, ent.id, ent.type))
        return sorted(pairs, key=lambda x: len(x[0]), reverse=True)

    def redact_text(self, text: str):
        counts = {}
        pieces = []
        position = 0
        for start, end, target, entity_id in self._matches(text):
            pieces.extend([text[position:start], target])
            position = end
            counts[entity_id] = counts.get(entity_id, 0) + 1
        pieces.append(text[position:])
        return ''.join(pieces), counts

    def _matches(self, text):
        pairs = self.replacement_pairs()
        if not pairs:
            return
        lookup = {source: (target, entity_id) for source, target, entity_id, _ in pairs if source}
        pattern = re.compile('|'.join(re.escape(source) for source in lookup))
        for match in pattern.finditer(text):
            target, entity_id = lookup[match.group(0)]
            yield match.start(), match.end(), target, entity_id

    @staticmethod
    def _all_paragraphs(doc):
        seen = set()
        def emit(paras):
            for p in paras:
                # lxml 节点本身可哈希；不能用临时 Python 包装对象的 id，迭代中
                # 地址可能复用，进而错误跳过后续表格单元格。
                marker = p._p
                if marker not in seen:
                    seen.add(marker)
                    yield p
        yield from emit(doc.paragraphs)
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    yield from emit(cell.paragraphs)
        for section in doc.sections:
            yield from emit(section.header.paragraphs)
            yield from emit(section.footer.paragraphs)

    def _redact_docx(self, src: Path, out: Path):
        return redact_docx(src, out, self._matches)

    @_exclusive
    def redact_files(self):
        records = self._validate_sources()
        if any(f.get('recognized_sha256') != f['sha256'] for f in records):
            raise ValueError('请先识别所有新增文件。')
        pending = [e for e in self.entities.values() if e.status == "pending"]
        if pending:
            raise ValueError(f"仍有 {len(pending)} 个实体待确认。")
        results = []
        fingerprint = self._fingerprint()
        for rec in records:
            src = Path(rec["path"])
            # A stable public file ID avoids disclosing identities in filenames.
            out = self.output_dir / f"文档-{rec['id']}-脱敏{src.suffix.lower()}"
            index = 2
            while out.exists():
                out = self.output_dir / f"文档-{rec['id']}-脱敏-{index}{src.suffix.lower()}"
                index += 1
            before = read_document(src)
            descriptor, temporary = tempfile.mkstemp(suffix=src.suffix.lower(), dir=self.output_dir)
            os.close(descriptor)
            try:
                tmp = Path(temporary)
                if src.suffix.lower() == '.docx':
                    counts = self._redact_docx(src, tmp)
                else:
                    after, counts = self.redact_text(before)
                    tmp.write_text(after, encoding='utf-8')
                after = read_document(tmp)
                issues = self.check_text(before, after)
                if _hash_file(src) != rec['sha256']:
                    raise ValueError('导出期间原件副本发生变化，已停止。')
                if os.name == 'nt':
                    os.rename(tmp, out)
                else:
                    os.link(tmp, out); tmp.unlink()
            finally:
                Path(temporary).unlink(missing_ok=True)
            rec["status"] = "已脱敏"
            rec["output"] = str(out)
            rec['output_fingerprint'] = fingerprint
            rec['output_sha256'] = _hash_file(out)
            self.save()
            results.append({"file": rec["name"], "output": str(out), "replacements": sum(counts.values()), "issues": issues})
            self.audit("file_redacted", {"file": rec["name"], "output": str(out), "replacement_count": sum(counts.values()), "entity_counts": counts, "ignored": [e.canonical for e in self.entities.values() if e.status == "ignored"]})
        self.data["stage"] = "检查"
        self.save()
        self.audit("redaction_batch_completed", {"files": len(results), "outputs": [r["output"] for r in results]})
        return results

    def check_text(self, before: str, after: str):
        issues = []
        confirmed_sources = {s for s, _, _, _ in self.replacement_pairs()}
        for ent in self.entities.values():
            if ent.status == "confirmed":
                for value in [ent.canonical, *ent.aliases]:
                    if value in after:
                        issues.append({"kind": "疑似漏脱敏", "value": value, "severity": "high"})
        for kind, pat in STRUCTURED_PATTERNS.items():
            generated_masks = {e.replacement for e in self.entities.values()
                               if e.type == kind and e.status == 'confirmed'
                               and e.replacement == mask_value(e.canonical, kind)}
            for m in pat.finditer(after):
                value = m.group(1).strip() if kind == "详细地址" else m.group(0)
                ignored = {a for e in self.entities.values() if e.status == 'ignored' for a in [e.canonical, *e.aliases]}
                if value not in confirmed_sources and value not in ignored and value not in generated_masks:
                    issues.append({"kind": "异常敏感信息残留", "value": value, "severity": "high"})
        for kind, pat in CRITICAL_PATTERNS.items():
            a, b = sorted(pat.findall(before)), sorted(pat.findall(after))
            if a != b:
                issues.append({"kind": "误脱敏关键交易事实", "value": kind, "severity": "high", "before": a, "after": b})
        repl_to_ids = {}
        for e in self.entities.values():
            if e.type in {'company', 'person', 'project'}:
                repl_to_ids.setdefault(e.replacement, []).append(e.id)
        for repl, ids in repl_to_ids.items():
            if len(ids) > 1:
                issues.append({"kind": "同一编号对应多个主体", "value": repl, "severity": "medium"})
        return issues

    @_exclusive
    def check_project(self):
        issues = []
        fingerprint = self._fingerprint()
        records = self._validate_sources()
        canonical = {}
        for e in self.entities.values():
            for n in [e.canonical, *e.aliases]:
                if n in canonical and canonical[n] != e.id:
                    issues.append({"kind": "别名未归一", "value": n, "severity": "medium"})
                canonical[n] = e.id
        for rec in records:
            output = Path(rec.get('output', ''))
            if not output.is_file() or rec.get('output_fingerprint') != fingerprint:
                issues.append({'kind': '未脱敏或映射已变更', 'file': rec['name'], 'value': '请重新脱敏', 'severity': 'high'})
                continue
            if rec.get('output_sha256') != _hash_file(output):
                issues.append({'kind': '输出文件已被修改', 'file': rec['name'], 'value': '请重新脱敏', 'severity': 'high'})
                continue
            issues.extend({**i, 'file': rec['name']} for i in self.check_text(read_document(Path(rec['path'])), read_document(output)))
        self.data["stage"] = "导出" if not issues else "检查"
        self.data['checked_fingerprint'] = fingerprint if not issues else None
        self.save()
        self.audit("consistency_check", {"issue_count": len(issues), "issues": issues})
        return issues

    @_exclusive
    def export_manifest(self, *, acknowledge_privacy=False, acknowledge_no_entities=False):
        if self.check_project():
            raise ValueError('存在未完成脱敏或待复核问题，请先查看检查结果。')
        warnings = self.export_warnings()
        if warnings['privacy'] and not acknowledge_privacy:
            raise ValueError('文件含未自动清理的内容，请在本地界面复核文档属性、链接或非文字内容后确认导出。')
        if warnings['no_entities'] and not acknowledge_no_entities:
            raise ValueError('部分文件未发现需要脱敏的实体；请人工检查全文，补充实体或明确确认无需脱敏。')
        manifest = {
            "project": '脱敏项目', "exported_at": _now(), "mode": "可逆" if self.data.get("reversible") else "不可逆",
            "files": [{"document_id": f['id'], "output": Path(f['output']).name, 'sha256': f['output_sha256']} for f in self.data.get('files', [])],
        }
        # Outputs may contain earlier revisions from old software. Build a clean
        # outward-facing batch from only the current checked files.
        self.export_dir.mkdir(parents=True, exist_ok=True)
        folder = self.export_dir / (_dt.datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:8])
        with tempfile.TemporaryDirectory(prefix='.export-', dir=self.export_dir) as temp:
            staging = Path(temp)
            for rec in self.data.get('files', []):
                copied = staging / Path(rec['output']).name
                shutil.copy2(rec['output'], copied)
                if _hash_file(copied) != rec['output_sha256']:
                    raise ValueError('导出期间输出文件发生变化，请重新检查。')
            _atomic_json(staging / '导出清单.json', manifest)
            os.rename(staging, folder)
        path = folder / '导出清单.json'
        self.data['export_dir'] = str(folder)
        self.data["stage"] = "导出"
        self.save()
        self.audit("project_exported", {"manifest": str(path), "file_count": len(manifest["files"])})
        return path

    def export_warnings(self):
        privacy = set()
        no_entities = 0
        pairs = self.replacement_pairs()
        for rec in self._validate_sources():
            source = Path(rec['path'])
            text = read_document(source)
            if not any(value in text for value, _, _, _ in pairs):
                no_entities += 1
            output = Path(rec.get('output', ''))
            if output.is_file() and output.suffix.lower() == '.docx':
                privacy.update(privacy_warnings(output))
        return {'privacy': sorted(privacy), 'no_entities': no_entities}

    def summary(self):
        ents = list(self.entities.values())
        return {
            "entities": len(ents), "pending": sum(e.status == "pending" for e in ents),
            "ignored": sum(e.status == "ignored" for e in ents),
            "files": len(self.data.get("files", [])), "stage": self.data.get("stage", "导入"),
        }
