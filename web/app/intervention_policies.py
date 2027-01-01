"""P0–P5 intervention policies and model tier colours, shared by the
New remediation page and the browser extension. Texts are msgids; callers translate."""

POLICIES = (
    ('P0', 'Zero-shot', 'Full HTML, one instruction',
     'One call without audits or refinement; retention is measured after generation.', '#64748b'),
    ('P1', 'Minimal patches', 'Current HTML and findings',
     'Up to 40 operations on attributes, labels and bounded contrast and focus CSS; keeps components, content, destinations and control behavior.', '#2f9e66'),
    ('P2', 'Coordinated repair', 'HTML, findings and component plan',
     'Up to 60 coordinated operations, including equivalent subtrees and keyboard and focus repairs; keeps tasks, component ownership and content order.', '#2686c9'),
    ('P3', 'HTML regeneration', 'Full HTML, purpose, category, resources and capture',
     'Full HTML with free composition; every source link, control and content item is kept.', '#6558c8'),
    ('P4', 'Markdown regeneration', 'Verified Markdown and the P3 context',
     'Full HTML with free composition from the verified Markdown; every source link, control and content item is kept.', '#9b4fc2'),
    ('P5', 'Adaptive selection', 'Page evidence, run feedback and remaining resources',
     'Chooses an admissible P1–P4 policy and its repair model; the selected policy stays binding.', '#c3486b'),
)
POLICY_KEYS = tuple(policy[0] for policy in POLICIES)
DEFAULT_POLICY = 'P2'
TIER_COLORS = {'local': '#64748b', 'low': '#2f9e66', 'medium': '#2686c9',
               'high': '#6558c8', 'xhigh': '#9b4fc2', 'max': '#c3486b'}


def translated_policies(gettext):
    return [(key, gettext(name), gettext(source), gettext(detail), color)
            for key, name, source, detail, color in POLICIES]
