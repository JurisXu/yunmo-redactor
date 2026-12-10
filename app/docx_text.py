"""DOCX 包级文字读写；仅改匹配文字节点，保留结构、关系及非文字资源。"""
from bisect import bisect_right
from difflib import SequenceMatcher
from zipfile import ZipFile

from lxml import etree

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
XML_SPACE = '{http://www.w3.org/XML/1998/namespace}space'


def paragraphs(xml):
    tree = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    for paragraph in tree.iter(W + 'p'):
        nodes = []
        for node in paragraph.iter():
            if node.tag not in {W + 't', W + 'delText', W + 'instrText'}:
                continue
            # A textbox paragraph nested in another paragraph is processed once.
            if next((p for p in node.iterancestors() if p.tag == W + 'p'), None) is paragraph:
                nodes.append(node)
        yield tree, nodes


def read_docx_text(path):
    parts = []
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if name.startswith('word/') and name.endswith('.xml'):
                for _, nodes in paragraphs(archive.read(name)):
                    if nodes:
                        parts.append(''.join(n.text or '' for n in nodes))
    return '\n'.join(parts)


def redact_docx(source, output, matches):
    """matches(text) returns non-overlapping (start, end, replacement, entity_id)."""
    counts = {}
    with ZipFile(source) as original, ZipFile(output, 'w') as target:
        for entry in original.infolist():
            data = original.read(entry.filename)
            changed = False
            tree = None
            if entry.filename.startswith('word/') and entry.filename.endswith('.xml'):
                # Parse once per part. Each paragraph owns its text nodes.
                groups = list(paragraphs(data))
                if groups:
                    tree = groups[0][0]
                for _, nodes in groups:
                    text = ''.join(n.text or '' for n in nodes)
                    hits = list(matches(text))
                    if not hits:
                        continue
                    starts = []
                    offset = 0
                    for n in nodes:
                        starts.append(offset)
                        offset += len(n.text or '')
                    # Right-to-left keeps original offsets valid. Replacement
                    # adopts the first matching run; untouched runs keep styling.
                    for start, end, replacement, entity_id in reversed(hits):
                        first = bisect_right(starts, start) - 1
                        # Insertions (used by reversible legacy transforms) have
                        # no last source character and belong to the first run.
                        last = first if start == end else bisect_right(starts, end - 1) - 1
                        left = (nodes[first].text or '')[:start - starts[first]]
                        right = (nodes[last].text or '')[end - starts[last]:]
                        if first == last:
                            nodes[first].text = left + replacement + right
                        else:
                            nodes[first].text = left + replacement
                            for i in range(first + 1, last):
                                nodes[i].text = ''
                            nodes[last].text = right
                        for i in range(first, last + 1):
                            value = nodes[i].text or ''
                            if value[:1].isspace() or value[-1:].isspace():
                                nodes[i].set(XML_SPACE, 'preserve')
                        counts[entity_id] = counts.get(entity_id, 0) + 1
                    changed = True
                if changed:
                    data = etree.tostring(tree, encoding='UTF-8', xml_declaration=True, standalone=True)
            target.writestr(entry, data)
    return counts


def transform_docx(source, output, transform):
    """Apply a text transform with the same package/run coverage as redaction."""
    def edits(text):
        changed = transform(text)
        for operation, start, end, left, right in SequenceMatcher(
                None, text, changed, autojunk=False).get_opcodes():
            if operation != 'equal':
                yield start, end, changed[left:right], 'transform'
    return redact_docx(source, output, edits)


def privacy_warnings(path):
    """Return categories only; never reveal metadata, URLs or attachment names."""
    found = set()
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if name.startswith('word/media/'):
                found.add('图片或印章')
            if name.startswith('word/embeddings/'):
                found.add('嵌入附件')
            if name.startswith(('word/diagrams/', 'customXml/')):
                found.add('图形或自定义数据')
            if name.startswith('docProps/') and name.endswith('.xml'):
                tree = etree.fromstring(archive.read(name), parser=etree.XMLParser(resolve_entities=False, no_network=True))
                if any((n.text or '').strip() for n in tree.iter()
                       if isinstance(n.tag, str) and etree.QName(n).localname in {'creator', 'lastModifiedBy', 'title', 'subject', 'description', 'keywords', 'Company', 'Manager', 'lpwstr'}):
                    found.add('文档属性')
            if name.endswith('.rels'):
                tree = etree.fromstring(archive.read(name), parser=etree.XMLParser(resolve_entities=False, no_network=True))
                if any(n.get('TargetMode') == 'External' for n in tree):
                    found.add('外部链接')
            if name.startswith('word/') and name.endswith('.xml'):
                tree = etree.fromstring(archive.read(name), parser=etree.XMLParser(resolve_entities=False, no_network=True))
                if any(n.get(W + 'author') for n in tree.iter()):
                    found.add('批注或修订作者')
    return sorted(found)
