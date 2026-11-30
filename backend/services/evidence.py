"""Conservative, exact section matching for resume/course skill comparisons."""
import re

HEADINGS = re.compile(r"^(technical skills|skills|programming languages|technologies|course topics|topics covered|curriculum|syllabus|course content|spoken languages|languages|certifications|certificates|education|work experience|experience|projects|profile)\s*:?(.*)$", re.I)
RESUME_SECTIONS = {"technical skills", "skills", "programming languages", "technologies"}
COURSE_SECTIONS = {"course topics", "topics covered", "curriculum", "syllabus", "course content"}


def section_items(text, accepted):
    active = False
    items = []
    for line in text.splitlines():
        line = line.strip(" \t-*•")
        heading = HEADINGS.match(line)
        if heading:
            # Require a delimiter or a heading-only line to avoid matching prose.
            label, rest = heading.group(1).casefold(), heading.group(2).strip()
            if rest and not line[len(heading.group(1)):].lstrip().startswith(':'):
                active = False
                continue
            active = label in accepted
            line = rest
        elif re.match(r"^(professional experience|employment|summary|achievements|contact|interests|training|awards|references|objective)\b", line, re.I):
            active = False
        if active and line:
            for item in re.split(r"[,;|•]", line):
                item = item.strip(" \t-*•").rstrip('.')
                if 1 < len(item) <= 80:
                    items.append(item)
            if heading and heading.group(2).strip():
                # An inline field ends on its own line; following prose is not
                # another skill or topic entry.
                active = False
    return items


def compare_skill_sections(question, sources):
    if not re.search(r"compare|comparison|against|gap|missing|not stated", question, re.I):
        return None
    if not re.search(r"skill|topic|course|resume|\bcv\b", question, re.I):
        return None
    resume, course = {}, {}
    resume_docs, course_docs = set(), set()
    for number, source in enumerate(sources, 1):
        identity = source.get('original_filename', source['document']) + '\n' + source['text'].splitlines()[0]
        if re.search(r"resume|\bcv\b", identity, re.I):
            destination, accepted, documents = resume, RESUME_SECTIONS, resume_docs
        elif re.search(r"course|brochure|syllabus|curriculum", identity, re.I):
            destination, accepted, documents = course, COURSE_SECTIONS, course_docs
        else:
            continue
        for item in section_items(source['text'], accepted):
            destination.setdefault(item.casefold(), (item, number))
            documents.add(source['document'])
    if not resume or not course or len(resume_docs) != 1 or len(course_docs) != 1 or resume_docs == course_docs:
        return None
    overlap = sorted(resume.keys() & course.keys())
    course_only = sorted(course.keys() - resume.keys())
    resume_only = sorted(resume.keys() - course.keys())

    def lines(keys, collection, both=False):
        return '\n'.join(
            f"- {collection[key][0]} [Source {collection[key][1]}]" +
            (f" [Source {course[key][1]}]" if both else '')
            for key in keys
        ) or '- None found in these retrieved sections.'

    return (
        '### Exact matches in resume skills and course topics\n' + lines(overlap, resume, True) +
        '\n\n### Course topics not listed in the retrieved resume skill sections\n' + lines(course_only, course) +
        '\n\n### Resume skills not listed in the retrieved course topic sections\n' + lines(resume_only, resume) +
        '\n\nThis comparison uses exact section entries. Missing entries do not prove a person lacks a skill. '
        'Course topics and certifications do not establish practical experience. Other PDF sections may contain additional information.'
    )
