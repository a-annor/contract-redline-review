"""Assess a supplied matter without depending on a saved application run."""
from dataclasses import dataclass

from pydantic import BaseModel, Field, ValidationError

from .. import model_client
from ..config import Settings
from ..models import Amendment, AssessmentOutput, Evidence, MatterInput, ProcessingIssue
from ..policy import policy_catalog, validate_assessment

from . import load_instructions


class AssessmentInput(BaseModel):
    current_date: str
    matter: MatterInput
    amendments: list[Amendment]
    evidence: list[Evidence]
    issues: list[ProcessingIssue] = Field(default_factory=list)


@dataclass
class AssessmentAttempt:
    output: AssessmentOutput | None
    errors: list[str]
    trace: dict | None


def assess_matter(settings: Settings, inputs: AssessmentInput, *,
                  feedback: list[str] | None = None,
                  previous_output: AssessmentOutput | None = None) -> AssessmentAttempt:
    """Make one checked attempt; the caller controls retries and persistence."""
    context = inputs.model_dump(mode='json')
    catalog = policy_catalog(context['evidence'])
    payload = {
        'current_date': context['current_date'], 'matter': context['matter'],
        'actual_amendments': context['amendments'], 'evidence': context['evidence'],
        'processing_issues': context['issues'], 'fallback_catalog': catalog['fallbacks'],
        'roles': catalog['roles'], 'validation_feedback': feedback or [],
    }
    if previous_output is not None:
        payload['previous_output'] = previous_output.model_dump(mode='json')
    trace = None
    output = None
    try:
        body, trace = model_client.generate(
            settings, instructions=load_instructions('matter-assessment'), payload=payload,
            schema=AssessmentOutput.model_json_schema(), task='assessment')
        output = AssessmentOutput.model_validate(body)
        errors = validate_assessment(output, context)
    except ValidationError as exc:
        errors = [f"Output schema: {error['loc']}: {error['type']}" for error in exc.errors()]
    except model_client.ModelError as exc:
        if exc.status != 'review_required':
            raise
        errors = [str(exc)]
    return AssessmentAttempt(output=output, errors=errors, trace=trace)
