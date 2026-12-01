"""Conservative section extraction, with page provenance and zero model calls."""
import re
import pymupdf
from .pdf_parser import PDF_LOCK
from .document_manager import registered_pdf, original_filename
from . import cache

LABELS = {
    'technical skills': 'skills', 'programming languages': 'skills', 'technologies': 'skills',
    'skills': 'skills', 'core skills': 'skills', 'technical competencies': 'skills',
    'certifications': 'certifications', 'certification': 'certifications', 'certificates': 'certifications',
    'education': 'education', 'educational qualifications': 'education', 'academic qualifications': 'education',
    'professional experience': 'experience', 'work experience': 'experience', 'employment history': 'experience',
    'experience': 'experience', 'course modules': 'modules', 'modules': 'modules', 'curriculum': 'modules',
    'syllabus': 'modules', 'course content': 'modules', 'course topics': 'modules', 'topics covered': 'modules',
    'spoken languages': 'languages', 'languages': 'languages',
    'contact information': 'contact', 'contact details': 'contact', 'contact': 'contact',
    'email': 'contact', 'e-mail': 'contact', 'phone': 'contact', 'telephone': 'contact', 'mobile': 'contact',
    'projects': 'other', 'summary': 'other', 'profile': 'other', 'objective': 'other',
    'interests': 'other', 'achievements': 'other', 'awards': 'other', 'references': 'other',
    'duration': 'other', 'training': 'other', 'personal details': 'other'
}
HEADER = re.compile(r'^(' + '|'.join(re.escape(label) for label in sorted(LABELS, key=len, reverse=True)) + r')(?:\s*:\s*(.*)|\s*)$', re.I)
TITLES = {'skills':'Skills', 'certifications':'Certifications', 'education':'Education',
          'experience':'Professional experience', 'modules':'Course modules/topics',
          'languages':'Spoken languages', 'contact':'Contact information', 'dates':'Dates'}


def extraction_intent(question):
    text = question.casefold()
    if re.search(r'\b(explain|why|how|advantage|disadvantage|compare|comparison|against|gap|relationship|recommend|evaluate|summari[sz]e)\b', text):
        return None
    if not re.search(r'\b(list|extract|identify|show|what|which|give|main)\b', text):
        return None
    categories = []
    for category, pattern in (
        ('skills', r'\bskills?\b'), ('certifications', r'\bcertificat(?:ions?|es?)\b'),
        ('education', r'\beducation(?:al)?\b|\bqualifications?\b'),
        ('experience', r'\b(?:professional|work|employment) experience\b|\bemployment history\b'),
        ('modules', r'\bmodules?\b|\bcurriculum\b|\bsyllabus\b|\bcourse (?:topics|content)\b'),
        ('languages', r'\bspoken languages?\b'), ('contact', r'\bcontact\b|\be-?mail\b|\bphone\b'),
        ('dates', r'\bdates\b')):
        if re.search(pattern, text):
            categories.append(category)
    # Only broad enumeration is safe for the section fast path. Residual words
    # can constrain a category by employer, document, date or classification.
    remainder = text
    for pattern in (r'\bprofessional experience\b|\bwork experience\b|\bemployment history\b',
                    r'\bcourse (?:topics|content)\b', r'\bspoken languages?\b'):
        remainder = re.sub(pattern, '', remainder)
    allowed = set(('list extract identify show what which give main technical applicable skills skill '
                   'certification certifications certificate certificates education educational qualifications qualification '
                   'course modules module curriculum syllabus contact information details email mail phone number address dates '
                   'so are is listed the in document documents please all and separately cite sources of from available '
                   'me us can you could would tell').split())
    if set(re.findall(r'\w+', remainder)) - allowed:
        return None
    return categories or None


def parse_sections(pages):
    sections = []
    active = None
    for page in pages:
        for raw in page['text'].splitlines():
            line = raw.strip(' \t•')
            heading = HEADER.match(line.strip('- '))
            if heading:
                label = heading.group(1)
                category = LABELS[label.casefold()]
                active = {'category':category, 'label':label, 'lines':[]}
                sections.append(active)
                inline = heading.group(2)
                if inline:
                    active['lines'].append({'page':page['page'], 'text':inline.strip()})
                    # Inline fields do not absorb unrelated prose below them.
                    active = None
            elif line and line.isupper() and len(line.split()) >= 2 and ':' not in line:
                active = None
            elif line and active is not None and len(active['lines']) < 60:
                active['lines'].append({'page':page['page'], 'text':line})
    return sections


def structured_document(name):
    path = registered_pdf(name)  # Revalidate even on cache hits.
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, cache.revision())
    cached = cache.metadata.get(key)
    if cached is not None:
        return cached
    pages = []
    characters = 0
    with PDF_LOCK, pymupdf.open(path) as document:
        if len(document) > 128:
            return None
        for number, page in enumerate(document, 1):
            text = page.get_text().strip()
            characters += len(text)
            if characters > 250000:
                return None
            if text:
                pages.append({'page':number, 'text':text})
    result = {'pages':pages, 'sections':parse_sections(pages)}
    cache.metadata.put(key, result)
    return result


def extract_answer(question, documents, namespace, signature):
    intent_question = question
    target = re.search(r'\b(?:in|from)\s+(?:the\s+)?(resume|cv|course|brochure)\s+only\b', question, re.I)
    if target and documents:
        # Resolve only an unambiguous named role inside the authorized selection.
        role = r'resume|\bcv\b' if target[1].casefold() in {'resume', 'cv'} else r'course|brochure'
        matches = [name for name in documents if re.search(role, original_filename(name), re.I)]
        if len(matches) != 1:
            return None
        documents = matches
        intent_question = question[:target.start()] + question[target.end():]
    categories = extraction_intent(intent_question)
    if not categories or not documents or len(documents) > 2:
        return None
    key = (namespace, signature, question.casefold(), tuple(categories))
    cached = cache.extractions.get(key)
    if cached is not None:
        return {**cached, 'cached':True}
    sources, paragraphs = [], []
    for name in documents:
        structured = structured_document(name)
        if structured is None:
            return None
        relevant = [section for section in structured['sections'] if section['category'] in categories and section['lines']]
        # A specific contact field must never return a different field.
        fields = {}
        if re.search(r'\be-?mail\b', question, re.I):
            fields['email'] = r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}'
        if re.search(r'\bphone\b', question, re.I):
            fields['phone'] = r'\+?\d[\d ()-]{6,}\d'
        if fields and categories == ['contact']:
            filtered, found_fields = [], set()
            for section in relevant:
                lines = []
                for line in section['lines']:
                    for kind, pattern in fields.items():
                        if kind == 'phone' and not re.search(r'\b(phone|telephone|tel|mobile)\b', section['label'] + ' ' + line['text'], re.I):
                            continue
                        for match in re.finditer(pattern, line['text']):
                            lines.append({'page':line['page'], 'text':match.group()})
                            found_fields.add(kind)
                if lines:
                    filtered.append({**section, 'lines':lines})
            if found_fields != set(fields):
                return None
            relevant = filtered
        if not relevant and categories != ['dates']:
            return None  # Absence/ambiguous layout needs RAG, not a guessed answer.
        paragraphs.append('### ' + original_filename(name))
        found = set()
        for section in relevant:
            found.add(section['category'])
            paragraphs.append('**' + section['label'].title() + '**')
            by_page = {}
            for item in section['lines']:
                by_page.setdefault(item['page'], []).append(item['text'])
            for page, lines in by_page.items():
                if len(sources) >= 12:
                    return None
                text = '\n'.join(lines)
                if len(text) > 4000:
                    return None
                sources.append({'document':name, 'original_filename':original_filename(name), 'page':page, 'text':text})
                paragraphs.append(text + f' [Source {len(sources)}]')
        if 'dates' in categories:
            for page in structured['pages']:
                dates = list(dict.fromkeys(re.findall(r'\b(?:\d{1,2}[/-]\d{1,2}[/-](?:19|20)\d{2}|(?:19|20)\d{2}(?:\s*[-–]\s*(?:(?:19|20)\d{2}|present))?)\b', page['text'], re.I)))
                if dates:
                    sources.append({'document':name, 'original_filename':original_filename(name), 'page':page['page'], 'text':', '.join(dates)})
                    paragraphs.append('**Dates:** ' + ', '.join(dates) + f' [Source {len(sources)}]')
                    found.add('dates')
        if any(category not in found for category in categories):
            return None
    result = {'answer':'\n\n'.join(paragraphs), 'sources':sources}
    if len(result['answer']) > 10000 or len(sources) > 12:
        return None
    cache.extractions.put(key, result)
    return {**result, 'cached':False}
