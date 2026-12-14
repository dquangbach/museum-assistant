"""Parse structured museum Markdown files (YAML frontmatter + heading hierarchy)."""
import re
from pathlib import Path

from rag.src.schemas import MarkdownSection, RawTopicDocument

_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_BOILERPLATE_META_RE = re.compile(r"^\s*-\s+\*\*Mã chủ đề:\*\*")
_ENGLISH_STOPWORDS = {"the", "and", "of", "in", "to", "for", "was", "were", "with", "from"}


def parse_frontmatter(raw_text: str) -> tuple[dict[str, str | int], str]:
    """Extract simple key: value YAML frontmatter without external YAML dependencies."""
    match = _FRONTMATTER_RE.match(raw_text)
    if not match:
        raise ValueError("Markdown file is missing YAML frontmatter (--- ... ---).")
    metadata: dict[str, str | int] = {}
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, val = stripped.split(":", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {'"', "'"}:
            val = val[1:-1]
            metadata[key] = val
        elif val.isdigit():
            metadata[key] = int(val)
        else:
            metadata[key] = val
    body = raw_text[match.end() :]
    return metadata, body


def detect_language(title: str, text: str) -> str:
    """Detect whether a section is primarily English or Vietnamese."""
    lowered_title = title.lower()
    if "tiếng anh" in lowered_title or "english" in lowered_title:
        return "en"
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return "vi"
    ascii_ratio = sum(1 for ch in letters if ch.isascii()) / len(letters)
    if ascii_ratio > 0.95:
        words = set(re.findall(r"[a-z]+", text.lower()))
        if len(words & _ENGLISH_STOPWORDS) >= 3:
            return "en"
    return "vi"


def parse_markdown_file(path: Path) -> RawTopicDocument:
    """Load one topic Markdown file into structured heading-aware sections."""
    raw_text = path.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(raw_text)
    for required in ("topic_id", "group_id", "group_title", "title"):
        if not str(meta.get(required, "")).strip():
            raise ValueError(f"{path.name}: missing required frontmatter key '{required}'")

    topic_id = str(meta["topic_id"]).strip()
    group_id = str(meta["group_id"]).strip()
    group_title = str(meta["group_title"]).strip()
    topic_title = str(meta["title"]).strip()
    catalog_number = int(meta["catalog_number"]) if str(meta.get("catalog_number", "")).isdigit() else None

    current_h2 = ""
    current_h3: str | None = None
    buffer: list[str] = []
    raw_sections: list[tuple[str, str | None, str]] = []

    def flush() -> None:
        text = "\n".join(buffer).strip()
        buffer.clear()
        if not text:
            return
        # Ignore standalone metadata bullet directly under H1 before any H2.
        if not current_h2 and all(_BOILERPLATE_META_RE.match(ln) or not ln.strip() for ln in text.splitlines()):
            return
        raw_sections.append((current_h2, current_h3, text))

    for line in body.splitlines():
        heading_match = _HEADING_RE.match(line)
        if heading_match:
            level = len(heading_match.group(1))
            heading_text = heading_match.group(2).strip()
            if level == 1:
                flush()
                continue
            flush()
            if level == 2:
                current_h2 = heading_text
                current_h3 = None
            elif level == 3:
                current_h3 = heading_text
        else:
            buffer.append(line)
    flush()

    summary = ""
    filtered_sections: list[tuple[str, str | None, str]] = []
    for h2, h3, text in raw_sections:
        if h2.lower() == "tóm tắt chủ đề" and h3 is None:
            summary = text.strip()
            continue
        filtered_sections.append((h2, h3, text))

    # Prepend topic summary to the first inventory/overview section so no information is lost
    # and we avoid emitting a tiny ~10-token standalone summary chunk.
    if summary and filtered_sections:
        first_h2, first_h3, first_text = filtered_sections[0]
        filtered_sections[0] = (first_h2, first_h3, f"Tóm tắt chủ đề: {summary}\n\n{first_text}")
    elif summary:
        filtered_sections.append(("Tóm tắt chủ đề", None, summary))

    sections: list[MarkdownSection] = []
    for idx, (h2, h3, text) in enumerate(filtered_sections, 1):
        section_title = h3 or h2 or topic_title
        crumb_parts = [group_title, topic_title]
        if h3:
            crumb_parts.append(h3)
        elif h2:
            crumb_parts.append(h2)
        breadcrumb = " > ".join(crumb_parts)
        lang = detect_language(section_title, text)
        sections.append(
            MarkdownSection(
                topic_id=topic_id,
                group_id=group_id,
                group_title=group_title,
                topic_title=topic_title,
                catalog_number=catalog_number,
                source_file=path.name,
                section_index=idx,
                h2_title=h2,
                h3_title=h3,
                section_title=section_title,
                breadcrumb=breadcrumb,
                language=lang,
                text=text,
            )
        )

    if not sections:
        raise ValueError(f"{path.name}: no content sections extracted.")

    return RawTopicDocument(
        topic_id=topic_id,
        group_id=group_id,
        group_title=group_title,
        topic_title=topic_title,
        catalog_number=catalog_number,
        source_file=path.name,
        summary=summary,
        sections=sections,
    )


def load_raw_markdown_dir(raw_dir: Path) -> list[RawTopicDocument]:
    """Load and validate all .md files from raw_dir sorted by filename."""
    files = sorted(p for p in Path(raw_dir).glob("*.md") if p.is_file())
    if not files:
        raise ValueError(f"Không tìm thấy file .md nào trong {raw_dir}.")
    docs = [parse_markdown_file(path) for path in files]
    seen_topics: set[str] = set()
    for doc in docs:
        if doc.topic_id in seen_topics:
            raise ValueError(f"Trùng topic_id '{doc.topic_id}' trong thư mục {raw_dir}.")
        seen_topics.add(doc.topic_id)
    return docs
