"""Fixed synthetic requests shared by pilot preparation and provider checks."""

SOURCE = '<html lang="en"><head><title>Page photo</title></head><body><main><p>Page photo</p><img src="https://fixture.example/photo.jpg"></main></body></html>'


def worker_request():
    return {'prompt': 'Return exactly one JSON object with an operations array. '
            'Each operation requires action, selector, name and value. No prose or extra top-level fields. '
            'Set the context-supported alt attribute on img and preserve all other content. '
            'Required envelope: {"operations":[{"action":"set_attribute","selector":"img","name":"alt","value":"Page photo"}]}\nSOURCE\n' + SOURCE,
            'fixture_source': SOURCE}


def decision_request():
    return {'state': 'Synthetic contract fixture: page purpose is article.',
            'questions': [{'name': 'purpose', 'type': 'choice', 'instructions': 'Classify the declared page purpose.',
                           'choices': [{'value': 'article', 'label': 'Article'}, {'value': 'form', 'label': 'Form'}]}]}
