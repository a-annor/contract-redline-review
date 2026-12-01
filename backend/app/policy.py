"""Source-linked policy lookup and deterministic checks; never keyed to demo matters."""
from __future__ import annotations
import hashlib
import re
from pathlib import Path
from .models import AssessmentOutput, Evidence


def normalise(value: str) -> str:
    return re.sub(r'\s+', ' ', value).strip()


def reference_evidence(path: Path, kind: str) -> list[Evidence]:
    text = path.read_text()
    digest = hashlib.sha256(text.encode()).hexdigest()
    # Headings are kept with each passage; locators survive file renaming.
    parts = re.split(r'(?=^#{1,3} )', text, flags=re.M)
    result = []
    for index, part in enumerate(parts):
        if not part.strip():
            continue
        locator = part.splitlines()[0].lstrip('# ').strip()
        result.append(Evidence(id=f'{kind}-{digest[:10]}-{index}', source_id=kind,
            source_name=path.name, locator=locator, text=part.strip(), kind=kind,
            source_hash=digest))
    return result


def policy_catalog(evidence: list[dict]) -> dict:
    text = '\n'.join(e['text'] for e in evidence if e['kind'] == 'policy')
    matrix = re.search(r'^### Approval matrix\s*\n(.*?)(?=^#{1,3} |\Z)', text, re.M | re.S)
    roles = dict(re.findall(r'^\| ([^|]+?)\s*\| ([A-Za-z]{2,3})\s*\|', matrix[1] if matrix else '', re.M))
    role_codes = {code.strip(): name.strip() for name, code in roles.items()}
    blocks = re.split(r'(?=^### PB-\d+)', text, flags=re.M)
    fallbacks, rules, escalation_routes = {}, {}, {}
    def named_roles(passage):
        return {code for code, name in role_codes.items()
                if re.search(r'\b' + re.escape(code) + r'\b', passage)
                or name in passage}
    for block in blocks:
        match = re.match(r'### (PB-\d+)', block)
        if not match:
            continue
        ref = match[1]
        rules[ref] = block
        escalation = re.search(r'^- \*\*Escalation:\*\* (.*)$', block, re.M)
        if escalation:
            escalation_routes[ref] = sorted(named_roles(escalation[1]) - {'CC'})
        number = 0
        for fallback in re.finditer(r'^- \*\*Fallback(?: ([AB]))? \((.*?)\):\*\* (.*)$', block, re.M):
            number += 1
            key = f'{ref}-{fallback[1] or number}'
            fallbacks[key] = {'policy_ref': ref, 'conditions': fallback[2], 'text': fallback[3],
                              'roles': sorted(named_roles(fallback[2] + ' ' + fallback[3]))}
    for match in re.finditer(r'^\*\*(G[1-9])\s+.*?(?=^\*\*G[1-9]\s+|^## |\Z)', text, re.M | re.S):
        ref, rule = match[1], match[0]
        rules[ref] = rule
        escalation_routes[ref] = sorted(named_roles(rule) - {'CC'})
        # The playbook lists mutual confidentiality under General rules.
        if scope := re.search(r'Making clause (\d+(?:\.\d+)*) mutual is `within_fallback` \(CC\)', rule):
            fallbacks[ref] = {'policy_ref': ref, 'clause_scope': scope[1], 'conditions': scope[0],
                              'text': rule, 'roles': ['CC']}
    return {'roles': role_codes, 'fallbacks': fallbacks, 'rules': rules,
            'escalation_routes': escalation_routes, 'text': text}


def _number(value):
    try:
        return float(re.sub(r'[^0-9.\-]', '', str(value)))
    except ValueError:
        return None


def _committed_volumes(text: str) -> set[float]:
    """Read the amount attached to the commitment label, not another nearby amount."""
    pattern = r'committed\s+annual\s+volume\s*(\(EUR\))?[\s|:*=]*(EUR|€)?\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(billion|million|bn|m|b)?\b'
    amounts = set()
    for match in re.finditer(pattern, text, re.I):
        if not (match[1] or match[2]):
            continue  # An unspecified currency cannot establish EUR eligibility.
        scale = {'billion': 1e9, 'bn': 1e9, 'b': 1e9, 'million': 1e6, 'm': 1e6}
        amounts.add(float(match[3].replace(',', '')) * scale.get((match[4] or '').lower(), 1))
    return amounts


def effective_volume(matter: dict, output: AssessmentOutput, evidence: dict | None = None) -> float | None:
    status = matter['deal'].get('order_form_status', '').lower()
    no_form = any(x in status for x in ['not yet', 'not issued', 'no order', 'none'])
    form_fact = next((f for f in output.facts if f.name == 'order_form_exists'), None)
    if form_fact and form_fact.value.lower() == 'true':
        no_form = False
    if no_form:
        return _number(matter['deal'].get('estimated_annual_volume_eur'))
    # Use cited committed volume when an Order Form exists or may exist.
    fact = next((f for f in output.facts if f.name == 'committed_annual_volume_eur'), None)
    if fact and fact.citations and evidence is not None:
        amount = _number(fact.value)
        source_amounts, quoted_amounts = set(), set()
        for citation in fact.citations:
            source = evidence.get(citation.evidence_id)
            if not source or source['kind'] not in {'pdf', 'pdf_scanned', 'docx', 'image'}:
                continue
            if normalise(citation.quote) not in normalise(source['text']):
                continue
            source_amounts.update(_committed_volumes(source['text']))
            # PDF citations address a paragraph but conflicting amounts on that page still matter.
            if source['kind'] in {'pdf', 'pdf_scanned'} and source.get('page') is not None:
                for item in evidence.values():
                    if item['source_id'] == source['source_id'] and item.get('page') == source['page']:
                        source_amounts.update(_committed_volumes(item['text']))
            quoted_amounts.update(_committed_volumes(citation.quote))
        # Conflicting commitments need resolution, even if one supports eligibility.
        if amount is not None and source_amounts == quoted_amounts == {amount}:
            return amount
    return None


def validate_assessment(output: AssessmentOutput, run: dict, *, source_evidence: list[dict] | None = None,
                        counsel_override_id: str | None = None) -> list[str]:
    errors = []
    evidence = {e['id']: e for e in run['evidence']}
    amendments = {a['id']: a for a in run['amendments']}
    current_sources = {evidence[eid]['source_id'] for amendment in amendments.values()
                       for eid in amendment.get('evidence_ids', []) if eid in evidence}
    ids = [c.amendment_id for c in output.clauses]
    if len(ids) != len(set(ids)) or set(ids) != set(amendments):
        errors.append('Return exactly one assessment per actual amendment, including tracker discrepancies.')
    catalog = policy_catalog(run['evidence'])
    roles = catalog['roles']
    volume_evidence = evidence if source_evidence is None else {e['id']: e for e in source_evidence}
    volume = effective_volume(run['matter'], output, volume_evidence)
    tier_value = run['matter']['merchant'].get('risk_tier')
    tier = int(tier_value) if str(tier_value) in {'1', '2', '3'} else None
    all_citations = list(output.cover_note_citations)
    if run['matter'].get('cover_note', '').strip():
        if not output.cover_note_assessment.strip():
            errors.append('Provide an assessment of the supplied merchant cover note.')
        if not any(evidence.get(c.evidence_id, {}).get('source_id') == 'cover_note'
                   and evidence[c.evidence_id].get('kind') == 'context'
                   for c in output.cover_note_citations):
            errors.append('Cite the supplied merchant cover note in its assessment.')
    for finding in output.cover_note_findings:
        all_citations.extend(finding.citations)
        if not finding.citations:
            errors.append('Cite at least one supplied passage for each cover-note finding.')
    for fact in output.facts:
        all_citations.extend(fact.citations)
        if not fact.citations:
            errors.append(f'Fact {fact.name} requires source citations.')
    for clause in output.clauses:
        all_citations.extend(clause.citations)
        all_citations.extend(clause.rationale_citations or [])
        prefix = clause.amendment_id
        for finding in clause.cross_document_flags + clause.uncertainty:
            if not isinstance(finding, str):
                all_citations.extend(finding.citations)
        for finding in clause.cross_document_flags:
            if not isinstance(finding, str) and not finding.citations:
                errors.append(f'{prefix}: cite at least one source for each cross-document finding.')
        if not clause.actual_change.strip():
            errors.append(f'{prefix}: explain the actual change.')
        if not clause.rationale.strip():
            errors.append(f'{prefix}: provide a recommendation rationale.')
        if clause.amendment_id not in amendments:
            continue
        if not clause.citations:
            errors.append(f'{prefix}: cite original evidence and applicable policy.')
        kinds = {evidence[c.evidence_id]['kind'] for c in clause.citations if c.evidence_id in evidence}
        if 'policy' not in kinds:
            errors.append(f'{prefix}: cite the policy, not only the merchant text.')
        if not ({'docx', 'tracker'} & kinds):
            errors.append(f'{prefix}: cite the actual amendment.')
        if not set(amendments[prefix].get('evidence_ids', [])).intersection(c.evidence_id for c in clause.citations):
            errors.append(f'{prefix}: cite evidence belonging to this amendment, not another clause.')
        for ref in clause.policy_refs:
            if ref not in catalog['rules']:
                errors.append(f'{prefix}: unknown policy reference {ref}.')
            elif not any(ref in evidence[c.evidence_id]['text'] for c in clause.citations
                         if c.evidence_id in evidence and evidence[c.evidence_id]['kind'] == 'policy'):
                errors.append(f'{prefix}: cite the policy passage for {ref}.')
        if not clause.policy_refs:
            errors.append(f'{prefix}: identify the applicable policy rule.')
        if clause.recommendation == 'counter' and not clause.counter_language and prefix != counsel_override_id:
            errors.append(f'{prefix}: a counter needs proposed wording grounded in policy or baseline.')
        if clause.recommendation == 'escalate' and not clause.approval_roles:
            errors.append(f'{prefix}: identify named escalation roles.')
        if any(role not in roles or role == 'CC' for role in clause.approval_roles):
            errors.append(f'{prefix}: invalid escalation role; use the named playbook role codes.')
        if clause.fallback_id and clause.fallback_id != 'G4':
            fallback = catalog['fallbacks'].get(clause.fallback_id)
            if not fallback:
                errors.append(f'{prefix}: unknown fallback ID {clause.fallback_id}.')
            elif fallback['policy_ref'] not in clause.policy_refs:
                errors.append(f'{prefix}: fallback must match the cited policy entry.')
            elif scope := fallback.get('clause_scope'):
                clause_ref = amendments[prefix].get('clause_ref', '')
                if clause_ref != scope and not clause_ref.startswith(scope + '.'):
                    errors.append(f'{prefix}: {clause.fallback_id} only applies to clause {scope}.')
        if clause.recommendation == 'escalate':
            fallback = catalog['fallbacks'].get(clause.fallback_id, {})
            required = set(fallback.get('roles', [])) - {'CC'}
            routes = {role for ref in clause.policy_refs
                      for role in catalog['escalation_routes'].get(ref, [])}
            allowed = required or routes
            if not allowed or set(clause.approval_roles) - allowed:
                errors.append(f'{prefix}: escalation roles do not match the cited policy route.')
            if required and not required.issubset(clause.approval_roles):
                errors.append(f'{prefix}: include every sign-off role required by this fallback.')
            for ref in clause.policy_refs:
                route = catalog['escalation_routes'].get(ref, [])
                if ref in catalog['rules'] and re.search(r'\b(both|jointly)\b', catalog['rules'][ref]) and not required:
                    if not set(route).issubset(clause.approval_roles):
                        errors.append(f'{prefix}: include the joint sign-off roles required by {ref}.')
        if (clause.hard_line or clause.classification == 'non_negotiable') and clause.recommendation in {'accept', 'escalate'}:
            errors.append(f'{prefix}: hard lines cannot be accepted or escalated for waiver; counter/reject.')
        if clause.recommendation == 'accept' and (clause.uncertainty or any(c.met is not True for c in clause.conditions)):
            errors.append(f'{prefix}: unresolved facts or failed conditions cannot support acceptance.')
        if (clause.classification is None or clause.recommendation is None) and not clause.uncertainty:
            errors.append(f'{prefix}: explain why the assessment is undetermined and what would resolve it.')
        if clause.recommendation == 'accept' and clause.classification not in {'within_standard', 'within_fallback'}:
            errors.append(f'{prefix}: acceptance requires an established standard or fallback position.')
        if clause.classification == 'outside_playbook' and clause.recommendation == 'accept':
            errors.append(f'{prefix}: an outside-playbook proposal cannot be accepted without formal authority.')
        if clause.classification == 'within_fallback' and clause.recommendation == 'accept':
            if not clause.fallback_id:
                errors.append(f'{prefix}: name the exact fallback ID or G4 relied on.')
            elif clause.fallback_id == 'G4':
                supporting = [c for c in clause.citations if c.evidence_id in evidence
                              and evidence[c.evidence_id]['source_id'] not in current_sources
                              and evidence[c.evidence_id]['kind'] in {'pdf', 'pdf_scanned', 'docx', 'image'}]
                if not clause.conditions or not supporting:
                    errors.append(f'{prefix}: prior concession needs cited agreement evidence and applicability conditions.')
            elif clause.fallback_id not in catalog['fallbacks']:
                errors.append(f'{prefix}: unknown fallback ID {clause.fallback_id}.')
            else:
                fallback = catalog['fallbacks'][clause.fallback_id]
                if fallback['policy_ref'] not in clause.policy_refs:
                    errors.append(f'{prefix}: fallback must match the cited policy entry.')
                conditions = fallback['conditions']
                tiers = [int(t) for t in re.findall(r'Tier (\d)', conditions)]
                if tiers and tier is None:
                    errors.append(f'{prefix}: fallback requires a known risk tier.')
                elif 'except Tier' in conditions and tier in tiers:
                    errors.append(f'{prefix}: fallback excludes this risk tier.')
                elif tiers and 'except Tier' not in conditions and tier not in tiers:
                    errors.append(f'{prefix}: fallback is unavailable for this risk tier.')
                minimum = re.search(r'volume ≥ €([\d.]+)([mb])', conditions)
                if minimum:
                    threshold = float(minimum[1]) * (1e9 if minimum[2] == 'b' else 1e6)
                    if volume is None or volume < threshold:
                        errors.append(f'{prefix}: authoritative volume does not meet {clause.fallback_id}.')
                required = set(fallback['roles'])
                if required - {'CC'}:
                    errors.append(f'{prefix}: fallback requires specialist sign-off, not counsel acceptance.')
        for condition in clause.conditions:
            if condition.met is not None and not condition.evidence_ids:
                errors.append(f'{prefix}: cite the factual basis for the condition result.')
            if any(i not in evidence for i in condition.evidence_ids):
                errors.append(f'{prefix}: condition references unknown evidence.')
    for citation in all_citations:
        item = evidence.get(citation.evidence_id)
        if not item:
            errors.append(f'Unknown evidence ID {citation.evidence_id}.')
        elif not normalise(citation.quote) or normalise(citation.quote) not in normalise(item['text']):
            errors.append(f'Quote does not match source {citation.evidence_id}; copy an exact short passage.')
    return list(dict.fromkeys(errors))
