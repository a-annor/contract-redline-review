def assessment_response(clauses, **other_fields):
    """Use saved clause fixtures as a model response keyed by amendment ID."""
    return {
        'clauses': {clause['amendment_id']: {key: value for key, value in clause.items() if key != 'amendment_id'}
                    for clause in clauses},
        **other_fields,
    }
