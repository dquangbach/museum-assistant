"""Markdown heading-aware token chunker (~500 tokens, sentence/bullet overlap)."""
import hashlib
import json
import re
from pathlib import Path

from rag.src.ingestion.markdown_loader import load_raw_markdown_dir
from rag.src.schemas import Chunk, MarkdownSection, RawTopicDocument

_TIKTOKEN_ENC = None
_TIKTOKEN_CHECKED = False
_BULLET_LINE_RE = re.compile(r"^\s*[-*]\s+")


def estimate_tokens(text: str) -> int:
    """Estimate token count using tiktoken when available or a Vietnamese-calibrated heuristic."""
    global _TIKTOKEN_ENC, _TIKTOKEN_CHECKED
    stripped = (text or "").strip()
    if not stripped:
        return 0
    if not _TIKTOKEN_CHECKED:
        _TIKTOKEN_CHECKED = True
        try:
            import tiktoken  # type: ignore

            _TIKTOKEN_ENC = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _TIKTOKEN_ENC = None
    if _TIKTOKEN_ENC is not None:
        return len(_TIKTOKEN_ENC.encode(stripped))

    total = 0
    for tok in re.findall(r"\w+|[^\w\s]", stripped, flags=re.UNICODE):
        if not tok[0].isalnum():
            total += 1
        elif tok.isascii() and len(tok) <= 5:
            total += 1
        else:
            total += max(1, round(len(tok) / 3.5))
    return total


def _is_bullet_block(block: str) -> bool:
    lines = [ln for ln in block.splitlines() if ln.strip()]
    return len(lines) >= 2 and all(_BULLET_LINE_RE.match(ln) for ln in lines)


def _split_bullet_block(block: str) -> list[str]:
    """Split a Markdown bullet list into top-level bullet items (keeping indented sub-bullets attached)."""
    items: list[str] = []
    current: list[str] = []
    for line in block.splitlines():
        if not line.strip():
            continue
        is_top_level = bool(re.match(r"^[-*]\s+", line))
        if is_top_level and current:
            items.append("\n".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        items.append("\n".join(current))
    return items


def _split_oversized_unit(unit: str, chunk_size_tokens: int) -> list[str]:
    """Split a single paragraph/bullet that exceeds chunk_size_tokens by sentences, then words."""
    if estimate_tokens(unit) <= chunk_size_tokens:
        return [unit]
    # If it contains nested bullet lines, try splitting per line first.
    if "\n" in unit and _is_bullet_block(unit):
        lines = [ln.rstrip() for ln in unit.splitlines() if ln.strip()]
        if len(lines) > 1:
            out: list[str] = []
            for ln in lines:
                out.extend(_split_oversized_unit(ln, chunk_size_tokens))
            return out

    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", unit) if s.strip()]
    pieces: list[str] = []
    for sent in sentences:
        if estimate_tokens(sent) <= chunk_size_tokens:
            pieces.append(sent)
            continue
        words = sent.split()
        buf: list[str] = []
        for word in words:
            candidate = " ".join(buf + [word])
            if buf and estimate_tokens(candidate) > chunk_size_tokens:
                pieces.append(" ".join(buf))
                buf = [word]
            else:
                buf.append(word)
        if buf:
            pieces.append(" ".join(buf))
    return pieces


def _tail_overlap_units(prev_text: str, overlap_tokens: int, chunk_size_tokens: int) -> list[tuple[str, str]]:
    """Take trailing sentences or bullet lines from previous chunk within overlap budget."""
    if overlap_tokens <= 0:
        return []
    budget = min(overlap_tokens, max(1, chunk_size_tokens // 2))
    lines = [ln.rstrip() for ln in prev_text.splitlines() if ln.strip()]
    if len(lines) >= 2 and all(_BULLET_LINE_RE.match(ln) for ln in lines):
        selected: list[str] = []
        for ln in reversed(lines[1:]):
            candidate = "\n".join([ln] + selected)
            if estimate_tokens(candidate) <= budget:
                selected.insert(0, ln)
            else:
                break
        return [(s, "\n") for s in selected]

    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", prev_text.strip()) if s.strip()]
    if len(sentences) <= 1:
        return []
    selected_s: list[str] = []
    for sent in reversed(sentences[1:]):
        candidate = " ".join([sent] + selected_s)
        if estimate_tokens(candidate) <= budget:
            selected_s.insert(0, sent)
        else:
            break
    return [(s, " ") for s in selected_s]


def split_section_by_tokens(
    text: str,
    chunk_size_tokens: int = 500,
    chunk_overlap_tokens: int = 80,
) -> list[str]:
    """Split one Markdown section into token-bounded chunks with sentence/bullet overlap."""
    if chunk_size_tokens < 1:
        raise ValueError("chunk_size_tokens phải >= 1.")
    if chunk_overlap_tokens < 0 or chunk_overlap_tokens >= chunk_size_tokens:
        raise ValueError("chunk_overlap_tokens phải trong khoảng [0, chunk_size_tokens).")

    raw_blocks = [b.strip() for b in re.split(r"\n\s*\n", (text or "").strip()) if b.strip()]
    if not raw_blocks:
        return []

    # Build atomic units as (unit_text, separator_before_unit)
    units: list[tuple[str, str]] = []
    for block in raw_blocks:
        if _is_bullet_block(block):
            items = _split_bullet_block(block)
            for idx, item in enumerate(items):
                sep = "\n\n" if idx == 0 else "\n"
                sub_units = _split_oversized_unit(item, chunk_size_tokens)
                for s_idx, sub in enumerate(sub_units):
                    units.append((sub, sep if s_idx == 0 else "\n"))
        else:
            sub_units = _split_oversized_unit(block, chunk_size_tokens)
            for s_idx, sub in enumerate(sub_units):
                units.append((sub, "\n\n" if s_idx == 0 else " "))

    def join_parts(parts: list[tuple[str, str]]) -> str:
        out = []
        for idx, (part_text, sep) in enumerate(parts):
            out.append(part_text if idx == 0 else sep + part_text)
        return "".join(out).strip()

    chunks: list[str] = []
    current: list[tuple[str, str]] = []
    for unit_text, sep in units:
        if not current:
            current.append((unit_text, ""))
            continue
        candidate = join_parts(current + [(unit_text, sep)])
        if estimate_tokens(candidate) <= chunk_size_tokens:
            current.append((unit_text, sep))
        else:
            prev_text = join_parts(current)
            chunks.append(prev_text)
            overlap = _tail_overlap_units(prev_text, chunk_overlap_tokens, chunk_size_tokens)
            if overlap and estimate_tokens(join_parts(overlap + [(unit_text, "\n\n" if sep == "\n\n" else sep)])) <= chunk_size_tokens:
                current = overlap + [(unit_text, "\n\n" if sep == "\n\n" else sep)]
            else:
                current = [(unit_text, "")]

    if current:
        chunks.append(join_parts(current))
    return chunks


def chunk_section(
    section: MarkdownSection,
    chunk_size_tokens: int = 500,
    chunk_overlap_tokens: int = 80,
) -> list[Chunk]:
    pieces = split_section_by_tokens(
        section.text,
        chunk_size_tokens=chunk_size_tokens,
        chunk_overlap_tokens=chunk_overlap_tokens,
    )
    out: list[Chunk] = []
    for idx, piece in enumerate(pieces, 1):
        out.append(
            Chunk(
                chunk_id=f"{section.topic_id}_S{section.section_index:02d}_C{idx:02d}",
                topic_id=section.topic_id,
                group_id=section.group_id,
                group_title=section.group_title,
                topic_title=section.topic_title,
                catalog_number=section.catalog_number,
                source_file=section.source_file,
                section_index=section.section_index,
                chunk_index=idx,
                h2_title=section.h2_title,
                h3_title=section.h3_title,
                section_title=section.section_title,
                breadcrumb=section.breadcrumb,
                language=section.language,
                token_count=estimate_tokens(piece),
                content_sha256=hashlib.sha256(piece.encode("utf-8")).hexdigest(),
                text=piece,
            )
        )
    return out


def chunk_documents(
    documents: list[RawTopicDocument],
    chunk_size_tokens: int = 500,
    chunk_overlap_tokens: int = 80,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for doc in documents:
        for section in doc.sections:
            chunks.extend(
                chunk_section(
                    section,
                    chunk_size_tokens=chunk_size_tokens,
                    chunk_overlap_tokens=chunk_overlap_tokens,
                )
            )
    return chunks


def ingest_markdown_directory(
    raw_dir: Path,
    output_path: Path,
    chunk_size_tokens: int = 500,
    chunk_overlap_tokens: int = 80,
) -> list[Chunk]:
    """Parse all raw .md files, chunk them, and write chunks.json atomically."""
    docs = load_raw_markdown_dir(raw_dir)
    chunks = chunk_documents(
        docs,
        chunk_size_tokens=chunk_size_tokens,
        chunk_overlap_tokens=chunk_overlap_tokens,
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = [c.to_dict() for c in chunks]
    tmp = output_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(output_path)
    return chunks
