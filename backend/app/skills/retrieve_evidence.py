"""Keep complete amendments and retrieve cited matter evidence before assessment."""
from collections import Counter, defaultdict
import re
from pathlib import Path

from ..embeddings import similarity_scores

REFERENCE = re.compile(r'\b(clauses?|sections?|schedules?) (\d+(?:\.\d+)*(?:(?:\s*[,–-]\s*|\s+and\s+)\d+(?:\.\d+)*)*)', re.I)
NUMBER = re.compile(r'\d+(?:\.\d+)*')
DEFINITION = re.compile(r'^[“"‘\']([^”"’\']+)[”"’\']\s+means\b', re.I)
POLICY_ID = re.compile(r'\bPB-\d+\b')
POLICY_DEFINITION = re.compile(r'definition of [“"]([^”"]+)[”"]', re.I)
INCORPORATION = re.compile(
    r'\b(?:incorporat\w*|order of precedence|prevails?|form(?:s|ing)? (?:an? )?(?:integral )?part of)\b', re.I,
)
WORDS = re.compile(r"[a-z][a-z\d'-]{2,}", re.I)
STOP_WORDS = set('the and shall this that from they with such which have their each any party agreement proposed original merchant'.split())
SHORT_SOURCE_CHARS = 6500


def _references(text):
    return {
        ('schedule ' if group.lower().startswith('schedule') else '') + number.split('.')[0]
        for group, value in REFERENCE.findall(text) for number in NUMBER.findall(value)
    }


def _section(locator):
    match = NUMBER.match(locator)
    return match[0].split('.')[0] if match else None


def _terms(text):
    return {word for word in WORDS.findall(text.lower()) if word not in STOP_WORDS}


def _query(amendment):
    return '\n'.join((amendment['clause_title'], amendment['proposed_text'], amendment['original_text']))


def _location(amendment):
    locator = amendment['clause_ref']
    section = _section(locator)
    return _references(locator) or ({section} if section else set())


def _definitions(amendment):
    return {match[1].lower() for field in ('original_text', 'proposed_text')
            if (match := DEFINITION.match(amendment[field].strip()))}


def _mentions(text, term):
    return re.search(r'\b' + re.escape(term) + r'\b', text, re.I)


def _linked_definition_sections(terms, standard):
    if not terms:
        return set()
    affected = [item for item in standard if any(_mentions(item['text'], term) for term in terms)]
    affected_sections = {_section(item['locator']) for item in affected} - {None, '1'}
    related = set(affected_sections)
    # Include the clauses that qualify the affected obligations, such as a cap on an indemnity.
    for item in standard:
        if _references(item['text']) & affected_sections and (section := _section(item['locator'])):
            related.add(section)
    for item in affected:
        if _section(item['locator']) in affected_sections:
            related.update(_references(item['text']))
    return related


def amendment_groups(context: dict) -> list[list[str]]:
    """Keep connected amendment locations and definitions in the same assessment batch."""
    standard = [item for item in context['evidence'] if item['kind'] == 'baseline']
    positions = [_references(item['locator']) for item in context['evidence']
                 if item['kind'] == 'policy' and POLICY_ID.match(item['locator'])]
    queries = {item['id']: _query(item) for item in context['amendments']}
    terms = {item['id']: _definitions(item) for item in context['amendments']}
    scopes = {}
    for amendment in context['amendments']:
        key = amendment['id']
        location = _location(amendment)
        # A single policy position can set joint conditions across different clauses.
        joint_positions = set().union(*(scope for scope in positions if scope & location))
        scopes[key] = (location | joint_positions | _references(queries[key])
                       | _linked_definition_sections(terms[key], standard))
    groups = []
    remaining = dict.fromkeys(queries)
    while remaining:
        seed = next(iter(remaining))
        del remaining[seed]
        members = [seed]
        for member in members:
            for candidate in list(remaining):
                if (scopes[member] & scopes[candidate]
                        or any(_mentions(queries[candidate], term) for term in terms[member])
                        or any(_mentions(queries[member], term) for term in terms[candidate])):
                    members.append(candidate)
                    del remaining[candidate]
        groups.append(members)
    return groups


def _policy_ids(evidence, related, changed_definitions, amendment_queries, *, broad):
    selected, positions = set(), {}
    wording = ' '.join(' '.join(amendment_queries).lower().split())
    for item in evidence:
        if item['kind'] != 'policy':
            continue
        locator = item['locator']
        rule = POLICY_ID.match(locator)
        if broad or not rule:
            selected.add(item['id'])
            continue
        positions[rule[0]] = item
        scope = _references(locator)
        definitions = {term.lower() for term in POLICY_DEFINITION.findall(locator)}
        topic = locator[rule.end():].split(' (', 1)[0].strip(' —–-').lower()
        if (not scope and not definitions or scope & related or definitions & changed_definitions
                or (topic and re.search(r'\b' + re.escape(topic) + r'\b', wording))):
            selected.add(item['id'])

    # Follow cross-references between selected playbook positions.
    pending = [item for item in positions.values() if item['id'] in selected]
    while pending:
        for ref in POLICY_ID.findall(pending.pop()['text']):
            item = positions.get(ref)
            if item and item['id'] not in selected:
                selected.add(item['id'])
                pending.append(item)
    return selected


def select_evidence(context: dict, state_dir: Path) -> tuple[list[dict], str]:
    evidence, amendments = context['evidence'], context['amendments']
    current_ids = {eid for amendment in amendments for eid in amendment['evidence_ids']}
    source_ids = {item['source_id'] for item in evidence if item['id'] in current_ids and item['kind'] == 'docx'}
    locations = [_location(a) for a in amendments]
    related = set().union(*locations)
    changed_definitions = set().union(*(_definitions(a) for a in amendments))
    queries = [_query(a) for a in amendments]
    for query in queries:
        related.update(_references(query))
    related.update(_linked_definition_sections(changed_definitions, [
        item for item in evidence if item['kind'] == 'baseline'
    ]))
    cover_note = context['matter'].get('cover_note', '').strip()
    imported_terms = any(INCORPORATION.search(a['proposed_text']) for a in amendments)
    if cover_note:
        related.update(_references(cover_note))
    selected = current_ids | _policy_ids(evidence, related, changed_definitions, queries,
                                         broad=imported_terms or any(not location for location in locations))
    if cover_note:
        queries.append(cover_note)
    baseline = [item for item in evidence if item['kind'] == 'baseline'
                and (_section(item['locator']) in related | {'1'} or _references(item['locator']) & related)]
    baseline_ids = {item['id'] for item in baseline}
    standard_wording = '\n'.join(' '.join(item['text'].replace('**', '').split()) for item in baseline)
    documents, optional = defaultdict(list), []
    for item in evidence:
        kind, locator, eid = item['kind'], item['locator'], item['id']
        if kind in {'metadata', 'context'}:
            selected.add(eid)
        elif kind == 'policy':
            continue
        elif kind == 'baseline':
            if eid in baseline_ids:
                selected.add(eid)
            else:
                optional.append(item)
        elif item['source_id'] in source_ids:
            if eid in current_ids or item['extraction_method'] == 'word_comment_xml':
                selected.add(eid)
            elif ' '.join(item['text'].split()) in standard_wording:
                continue
            elif _references(locator) & related:
                selected.add(eid)
            else:
                optional.append(item)
        elif kind != 'tracker':
            documents[item['source_id']].append(item)

    long_sources = []
    nearby = {}
    for items in documents.values():
        # Imported terms need a whole-document conflict check, including annexes.
        if imported_terms or sum(len(item['text']) for item in items) <= SHORT_SOURCE_CHARS:
            selected.update(item['id'] for item in items)
        else:
            # Keep opening and closing pages for parties, dates and signatures.
            items.sort(key=lambda item: (item['page'] or 0, item['locator']))
            first_page, last_page = items[0]['page'], items[-1]['page']
            anchors = {items[0]['id'], items[-1]['id']}
            if first_page and last_page and first_page != last_page:
                anchors.update(item['id'] for item in items if item['page'] in {first_page, last_page})
            selected.update(anchors)
            long_sources.append([item for item in items if item['id'] not in anchors])
            # Adjacent blocks can contain the heading or a qualification to the matched paragraph.
            for index, item in enumerate(items):
                if item['kind'] in {'pdf', 'pdf_scanned'} and item['page']:
                    nearby[item['id']] = [
                        sibling['id'] for sibling in items[max(0, index - 1):index + 2]
                        if sibling['page'] == item['page']
                    ]

    passages = {item['id']: f"{item['locator']}\n{item['text']}" for item in optional}
    passages.update({item['id']: f"{item['locator']}\n{item['text']}" for group in long_sources for item in group})
    vectors = similarity_scores(queries, passages, state_dir)
    keywords = {eid: _terms(text) for eid, text in passages.items()}
    frequency = Counter(term for words in keywords.values() for term in words)
    for index, query in enumerate(queries):
        terms = _terms(query)
        score = lambda eid: sum(1 / frequency[t] for t in terms & keywords[eid])
        # Use both kinds of match for optional evidence. Direct references are
        # already included and cannot be displaced by similarity ranking.
        for group in [optional, *long_sources]:
            ids = [item['id'] for item in group]
            if not ids:
                continue
            lexical = max(ids, key=lambda eid: (score(eid), eid))
            if score(lexical) > 0:
                selected.update(nearby.get(lexical, [lexical]))
            if vectors:
                semantic = max(ids, key=lambda eid: (vectors[index].get(eid, -1), eid))
                selected.update(nearby.get(semantic, [semantic]))
    return [item for item in evidence if item['id'] in selected], MODEL_MODE if vectors else 'references and keywords'


MODEL_MODE = 'references, keywords and local embeddings'
