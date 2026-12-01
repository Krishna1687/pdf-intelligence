"""Bounded, extractive learning artifacts from every selected document page.

No embedding/top-k retrieval and no invented explanations. Map source blocks to
salient sentences, then reduce groups for a quick overview. Detailed outputs
retain a section entry for every source block, with original page provenance.
"""
import re
from collections import Counter
from time import perf_counter

import pymupdf
from . import cache
from .document_manager import validate_documents, document_signature, registered_pdf, original_filename
from .pdf_parser import PDF_LOCK
from .performance import Cancellation

VERSION = 'extractive-v1'
MAX_PAGES = 256
MAX_CHARACTERS = 1_000_000
MAX_BLOCKS = 512
MAX_OUTPUT = 300_000
STOP = set('the and for that with this from are was were have has into its not only which will can but their they each when than then also using used'.split())
DEFINITION = re.compile(r'\b(?:is defined as|means|refers to|is a|is an|are defined as)\b', re.I)
EXAMPLE = re.compile(r'\b(?:for example|for instance|e\.g\.|example:|such as)\b', re.I)
TOOLS = re.compile(r'\b(?:uses?|using|built with|implemented in|powered by|tools?|technologies|technical skills|programming languages)\b', re.I)
artifact_cache = cache.learning


def heading(line):
    words = line.split()
    return bool(words and len(line) <= 100 and len(words) <= 12 and (
        (line.isupper() and any(c.isalpha() for c in line)
         and not re.search(r'[,;|]', line)
         and (not re.search(r'\d', line) or len(words)>3 or re.match(r'^(?:SECTION|CHAPTER|PART)\s+',line)))
        or re.match(r'^\d+(?:\.\d+)*[.)]?\s+[A-Z]', line)
        or line.endswith(':')))


def read_blocks(documents, cancel, progress):
    blocks, coverage = [], []
    total_chars = 0
    total_pages = 0
    for name in documents:
        cancel.check()
        path = registered_pdf(name)
        with PDF_LOCK, pymupdf.open(path) as pdf:
            if pdf.needs_pass:
                raise ValueError('Upload an unlocked PDF to generate learning content.')
            page_count = len(pdf)
            total_pages += page_count
            if total_pages > MAX_PAGES:
                raise ValueError(f'Learning supports at most {MAX_PAGES} selected pages. Split the PDF into smaller documents.')
            readable = []
            for number, page in enumerate(pdf, 1):
                cancel.check()
                text = page.get_text(sort=True).strip()
                total_chars += len(text)
                if total_chars > MAX_CHARACTERS:
                    raise ValueError('Selected text exceeds the learning limit of 1,000,000 characters. Split the PDF.')
                progress(f'Reading {original_filename(name)}', number, len(pdf))
                if not text:
                    continue
                readable.append(number)
                title = f'Page {number}'
                lines = []
                def flush():
                    if lines:
                        blocks.append({'document':name, 'page':number, 'title':title, 'text':'\n'.join(lines)})
                        lines.clear()
                for raw in text.splitlines():
                    line = raw.strip()
                    if not line:
                        continue
                    if heading(line):
                        flush()
                        title = line.rstrip(':')
                    else:
                        lines.append(line)
                flush()
                # A heading-only page is still source content.
                if not any(block['document'] == name and block['page'] == number for block in blocks):
                    blocks.append({'document':name, 'page':number, 'title':title, 'text':text})
                if len(blocks) > MAX_BLOCKS:
                    raise ValueError(f'More than {MAX_BLOCKS} source sections. Split the PDF to avoid incomplete learning content.')
        if not readable:
            raise ValueError('No readable text in a selected PDF. OCR is not supported.')
        coverage.append({'document':name, 'total_pages':page_count,
                         'readable_pages':readable, 'blank_or_image_pages':number-len(readable)})
    return blocks, coverage


def sentences(text):
    # Keep table rows/values together: do not collapse the entire page to prose.
    return [part.strip(' •\t') for line in text.splitlines()
            for part in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])', line) if part.strip(' •\t')]


def ranked(block, limit):
    values = sentences(block['text'])
    frequencies = Counter(word.casefold() for word in re.findall(r'\b[A-Za-z][\w+-]{2,}\b', block['text']) if word.casefold() not in STOP)
    def score(pair):
        index, sentence = pair
        words = re.findall(r'\b[\w+-]{3,}\b', sentence.casefold())
        return (4 * bool(DEFINITION.search(sentence)) + 2 * bool(re.search(r'\d', sentence))
                + sum(frequencies[word] for word in set(words)) / max(1, len(words)) + 1 / (index + 1))
    chosen = sorted(sorted(enumerate(values), key=score, reverse=True)[:limit])
    return [value for _, value in chosen]


def generate_artifact(documents, kind='summary', mode='quick', cancel=None, progress=None):
    if kind not in {'summary', 'concepts', 'notes'} or mode not in {'quick', 'detailed', 'sections'}:
        raise ValueError('Unknown learning action or summary mode.')
    if not documents:
        raise ValueError('Select one or two PDFs for learning.')
    documents = validate_documents(documents)
    cancel = cancel or Cancellation(180)
    progress = progress or (lambda *args: None)
    started = perf_counter()
    signature = document_signature(documents)
    key = (VERSION, tuple(documents), signature, kind, mode)
    cached = artifact_cache.get(key)
    if cached is not None:
        cancel.check()
        if signature != document_signature(documents):
            raise ValueError('Document library changed. Generate again.')
        return {**cached, 'cached':True, 'elapsed_ms':round((perf_counter()-started)*1000,3)}
    blocks, coverage = read_blocks(documents, cancel, progress)
    if not blocks:
        raise ValueError('No readable source sections were found.')
    progress('Mapping source sections', 0, len(blocks))
    sources = []
    mapped = []
    for index, block in enumerate(blocks, 1):
        cancel.check()
        salient = ranked(block, 5)
        if not salient:
            continue
        sources.append({'document':block['document'], 'original_filename':original_filename(block['document']),
                        'page':block['page'], 'text':block['title']+'\n'+block['text'], 'section':block['title']})
        mapped.append({**block, 'id':len(sources), 'salient':salient, 'lead':ranked(block, 1)[0]})
        progress('Mapping source sections', index, len(blocks))
    if not mapped:
        raise ValueError('No meaningful source statements were found in the selected text.')
    output = ['# ' + {'summary':'Document summary', 'concepts':'Key topics and concepts', 'notes':'Study notes'}[kind],
              'Extractive learning content from the selected PDFs. Wording and examples come from the source; no external knowledge is added.']
    def cite(block, text):
        return text + f" [Source {block['id']}]"
    def bullets(block, values):
        return '\n'.join('- ' + cite(block, value) for value in values)
    if kind == 'concepts':
        output.append('## Main topics and subtopics')
        output.append('\n'.join(cite(block, f"- {original_filename(block['document'])}: {block['title']}") for block in mapped))
    if kind == 'summary' and mode == 'quick':
        # Hierarchical reduction: each map block contributes to one contiguous
        # group; document boundaries are never merged. No top-k page selection.
        for name in documents:
            own = [block for block in mapped if block['document'] == name]
            output.append('## ' + original_filename(name))
            group_size = max(1, (len(own)+11)//12)
            for offset in range(0, len(own), group_size):
                cancel.check()
                group = own[offset:offset+group_size]
                pages = sorted({block['page'] for block in group})
                output.append(f"### Pages {pages[0]}–{pages[-1]}" if len(pages)>1 else f'### Page {pages[0]}')
                # Every section contributes one mapped sentence to its group.
                output.append('\n'.join(cite(block, f"- **{block['title']}**: {block['lead']}") for block in group))
    else:
        for index, block in enumerate(mapped, 1):
            cancel.check()
            progress('Assembling grounded content', index, len(mapped))
            output.append(f"## {original_filename(block['document'])} · {block['title']} · page {block['page']}")
            if kind == 'summary':
                output.append(bullets(block, block['salient'][:2 if mode == 'sections' else 5]))
            elif kind == 'concepts':
                values = sentences(block['text'])
                definitions = [value for value in values if DEFINITION.search(value)]
                technologies = values if TOOLS.search(block['title']) else [value for value in values if TOOLS.search(value)]
                terms = list(dict.fromkeys(re.findall(r'\b(?:[A-Z]{2,}[A-Za-z0-9+.-]*|[A-Z][a-z]+(?:[A-Z][a-z]+)+)\b', block['text'])))
                output.append('**Topic / subtopic:** ' + cite(block, block['title']))
                if definitions:
                    output.append('**Definitions in the document**\n' + bullets(block, definitions[:5]))
                if technologies:
                    output.append('**Technologies and tools mentioned**\n' + bullets(block, technologies[:5]))
                if terms:
                    output.append('**Technical terms and abbreviations:** ' + cite(block, ', '.join(terms[:20])))
                output.append('**Important facts and concepts**\n' + bullets(block, block['salient'][:3]))
            else:
                values = sentences(block['text'])
                output.append('**Explanation from the source**\n' + cite(block, ' '.join(block['salient'][:2])))
                output.append('**Important points**\n' + bullets(block, block['salient'][2:5] or block['salient'][:1]))
                definitions = [value for value in values if DEFINITION.search(value)]
                examples = [value for value in values if EXAMPLE.search(value)]
                if definitions:
                    output.append('**Definitions**\n' + bullets(block, definitions[:3]))
                if examples:
                    output.append('**Source examples**\n' + bullets(block, examples[:3]))
                output.append('**Key takeaway**\n' + cite(block, block['lead']))
    output.append('## Coverage\nAll readable selected pages were scanned in order. This is a condensed extractive artifact; it does not retain every fact or infer unstated definitions/examples.')
    for item in coverage:
        output.append(f"- {original_filename(item['document'])}: {len(item['readable_pages'])}/{item['total_pages']} pages contain readable text; {item['blank_or_image_pages']} blank/image-only pages.")
    answer = '\n\n'.join(output)
    if len(answer) > MAX_OUTPUT:
        raise ValueError('Learning output exceeds the safe display limit. Split the selected document; no partial artifact was saved.')
    cancel.check()
    if signature != document_signature(documents):
        raise ValueError('The document library changed during processing. Generate again.')
    result = {'answer':answer, 'sources':sources, 'coverage':coverage, 'kind':kind, 'mode':mode,
              'strategy':'hierarchical_extractive' if kind == 'summary' and mode == 'quick' else 'section_extractive',
              'sections':len(blocks), 'generation_requests':0, 'cached':False, 'elapsed_ms':round((perf_counter()-started)*1000,3)}
    # Cancellation and publication share the same final boundary.
    with cancel.lock:
        cancel.check()
        artifact_cache.put(key, result)
    return result
