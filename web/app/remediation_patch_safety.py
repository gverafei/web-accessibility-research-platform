"""Additional deterministic scope checks for the current preservation-first patches."""
import json
import re
from bs4 import BeautifulSoup
from remediation_structure_contract import assess
from remediation_nested_link import nested_pair, one_link_reason

PROTECTED_ATTRIBUTES={'href','src','srcset','action','method','name','value','type','form','formaction','formmethod','formenctype','formtarget','enctype','target'}
CSS_PROPERTIES={'color','background-color','outline','outline-color','outline-style','outline-width','outline-offset','border-color','text-decoration','text-decoration-color','text-decoration-style','text-decoration-thickness','text-underline-offset','caret-color','box-shadow','list-style-type'}



# States that ARIA allows only with a role that supports them. Elements without
# a native role lose that permission with the role attribute: removing role="button" from menu wrappers
# that kept aria-expanded replaced three Axe failures with three others (parmamarine.com #267).
ROLE_STATES = ('aria-activedescendant', 'aria-checked', 'aria-expanded', 'aria-modal', 'aria-multiselectable',
               'aria-orientation', 'aria-placeholder', 'aria-pressed', 'aria-readonly', 'aria-required',
               'aria-selected', 'aria-sort', 'aria-valuemax', 'aria-valuemin', 'aria-valuenow', 'aria-valuetext')
ROLELESS_TAGS = {'div', 'span', 'p', 'b', 'i', 'em', 'strong', 'small', 'label', 'section', 'article', 'header',
                 'footer', 'ul', 'ol', 'li', 'figure', 'svg', 'img'}


def stranded_states(soup, nodes, operations):
    """Role-dependent states that stay on an element after its role is removed."""
    cleared = {}
    for item in operations:
        if item.get('action') == 'remove_attribute':
            cleared.setdefault(str(item.get('name')).lower(), []).extend(_matches(soup, item.get('selector', '')))
    return sorted({name for node in nodes if node.name in ROLELESS_TAGS and node.get('role') for name in ROLE_STATES
                   if node.get(name) is not None and not any(node is other for other in cleared.get(name, []))})


def permits_pointer_target_sizing(approach):
    """Keep minimal scope strict; allow bounded control sizing after regeneration."""
    from remediation_interventions import VERSION
    return approach.step == 3 or (
        approach.version == VERSION and
        approach.engine in {'regenerate_html', 'regenerate_markdown'})


def fully_observed_nodes(soup, evidence, *, include_descendants=False):
    """Resolve complete excerpts to source nodes, independent of CSS spelling.

    The recorded match index disambiguates a shared selector. Matching markup
    alone cannot authorize an identical but unobserved node elsewhere.
    Versioned descendant coverage uses only an exact, unabridged ancestor from
    the same current DOM; an overview or a partial excerpt never supplies it.
    """
    observed = set()
    for row in evidence.get('affected_nodes', []):
        if (row.get('html_truncated') or row.get('attributes_truncated')
                or row.get('attributes_abbreviated')):
            continue
        try:
            matches = soup.select(row['selector'])
            # Older complete contexts omitted indices for unique selectors.
            position = row.get('match_index', 1 if len(matches) == 1 else None)
            match_count = row.get('match_count', 1 if len(matches) == 1 else None)
            if (type(position) is not int or not 1 <= position <= len(matches)
                    or match_count != len(matches)):
                continue
            node = matches[position - 1]
            if row.get('html') == str(node):
                observed.add(id(node))
                if include_descendants:
                    observed.update(id(child) for child in node.find_all(True))
        except (KeyError, TypeError, ValueError, SyntaxError):
            continue
    return observed


def named_control_icon(soup, selector, operations=()):
    """An SVG icon inside a link or button that keeps an
    accessible name is decorative; aria-hidden on it conceals nothing. The name
    may come from the control's own text or label, or from an aria-label the same
    patch sets on the control (php.net footer logo)."""
    try: nodes = soup.select(selector)
    except Exception: return False
    if not nodes: return False
    def labelled_by_patch(control):
        for item in operations or ():
            if (isinstance(item, dict) and item.get('action') == 'set_attribute'
                    and str(item.get('name', '')).lower() == 'aria-label' and str(item.get('value') or '').strip()):
                try:
                    if any(found is control for found in soup.select(item.get('selector', ''))): return True
                except Exception: continue
        return False
    for node in nodes:
        if (node.name != 'svg' or node.find(['a', 'button', 'input', 'select', 'textarea']) or node.find(attrs={'tabindex': True})
                or node.get('tabindex') is not None or str(node.get('focusable')).lower() == 'true'):
            return False
        control = node.find_parent(['a', 'button'])
        if control is None: return False
        own = (control.get('aria-label') or '').strip() or (control.get('aria-labelledby') or '').strip() or (control.get('title') or '').strip()
        text = ' '.join(t.strip() for t in control.find_all(string=True)
                        if t.strip() and not any(parent is node or parent.name == 'svg' for parent in t.parents))
        alt = any((img.get('alt') or '').strip() for img in control.find_all('img'))
        if not (own or text or alt or labelled_by_patch(control)): return False
    return True


# Roles that require an owning parent role. Removing the parent role
# alone moves the defect instead of repairing it (ahrefs.com: role="menubar" removed from a
# nav whose links keep role="menuitem", turning aria-required-children into
# aria-required-parent, a newly failed Lighthouse audit).
REQUIRED_PARENTS = {'menubar': {'menuitem', 'menuitemcheckbox', 'menuitemradio'},
                    'menu': {'menuitem', 'menuitemcheckbox', 'menuitemradio'},
                    'tablist': {'tab'}, 'listbox': {'option'}, 'tree': {'treeitem'}}
# (list/listitem is left out: a ul or ol keeps its implicit list role when role="list" goes.)


def _owned_children(node):
    """Descendants whose required parent role is this node's role, with no nearer owner."""
    roles = REQUIRED_PARENTS.get(str(node.get('role') or '').strip().lower(), set())
    owned = []
    for child in node.find_all(attrs={'role': True}):
        if str(child.get('role')).strip().lower() not in roles:
            continue
        owner = next((a for a in child.parents if a.get('role') and
                      str(a.get('role')).strip().lower() in REQUIRED_PARENTS), None)
        if owner is node:
            owned.append(child)
    return owned


def _role_changed(soup, child, operations):
    """True when another operation of the same patch removes or changes the child's role."""
    for item in operations or ():
        if item.get('name', '').lower() != 'role' or item.get('action') not in ('remove_attribute', 'set_attribute'):
            continue
        try:
            if any(node is child for node in soup.select(item.get('selector', ''))):
                return True
        except Exception:
            continue
    return False


def _child_role_cleared(soup, child, operations):
    """True when another operation of the same patch removes the child's role or sets it to listitem."""
    for item in operations or ():
        if item.get('name','').lower()!='role':
            continue
        if not (item.get('action')=='remove_attribute'
                or item.get('action')=='set_attribute' and str(item.get('value')).lower()=='listitem'):
            continue
        try:
            if any(node is child for node in soup.select(item.get('selector',''))):
                return True
        except Exception:
            continue
    return False


def decorative_svg(soup, selector):
    """An SVG beside visible text that already conveys its
    meaning (a play icon next to "Play", an audio icon in a labelled card) is
    decorative, whether or not it sits in a link. Hiding it conceals nothing.
    It must have no focusable content, no own text alternative (title, desc,
    text, aria-label), and its nearest block or control ancestor within three
    levels must carry visible text outside SVGs. Beyond three levels only wrappers
    that hold nothing else are crossed (wishpond.com: five nested containers around
    the icon of "SMS Marketing"), so a group of logos without text stays protected."""
    try: nodes = soup.select(selector)
    except Exception: return False
    if not nodes: return False
    for node in nodes:
        if (node.name != 'svg' or node.find(['a', 'button', 'input', 'select', 'textarea']) or node.find(attrs={'tabindex': True})
                or node.get('tabindex') is not None or str(node.get('focusable')).lower() == 'true'):
            return False
        if node.get('aria-label') or node.get('aria-labelledby') or any(
                child.get_text(strip=True) for child in node.find_all(['title', 'desc', 'text'])):
            return False
        conveyed = grouped = False
        for depth, parent in enumerate(node.parents):
            if depth >= 3 and grouped or depth >= 12 or parent.name in (None, 'body', 'html', '[document]'):
                break
            text = ' '.join(t.strip() for t in parent.find_all(string=True)
                            if t.strip() and not any(p.name in ('svg', 'script', 'style') for p in t.parents))
            if len(text) >= 2:
                conveyed = True
                break
            if parent.name in ('a', 'button') or parent.get('role') in ('button', 'link'):
                break  # text outside an unnamed control does not name it: name the control first
            grouped = grouped or len(parent.find_all(True, recursive=False)) > 1
        if not conveyed: return False
    return True


def mixed_icon_reason(soup, selector, operations=()):
    """Why one selector cannot hide all its icons, naming the ones that fail.

    capitaloneshopping.com: 'svg.h-6.w-6' matched 105 icons, 50 of them in buttons
    without a name. The generic refusal made the model give up all of them."""
    try: nodes = soup.select(selector)
    except Exception: return None
    if not nodes or any(node.name != 'svg' for node in nodes): return None
    failing = []
    for node in nodes:
        node['data-icon-probe'] = '1'
        try:
            if not (named_control_icon(soup, 'svg[data-icon-probe]', operations) or decorative_svg(soup, 'svg[data-icon-probe]')):
                failing.append(node)
        finally:
            del node['data-icon-probe']
    if not failing: return None
    unnamed = [control for control in (node.find_parent(['a', 'button']) for node in failing) if control is not None]
    text = f'{len(failing)} of the {len(nodes)} icons this selector matches are the only content that conveys their meaning. '
    if len(failing) < len(nodes):
        text += f'Hide the other {len(nodes) - len(failing)} with a selector that excludes these. '
    if unnamed:
        tag = str(unnamed[0])
        text += (f'{len(unnamed)} of them are inside a link or button without an accessible name, such as {tag[:tag.find(">") + 1][:200]}: '
                 'give each of those controls an aria-label for its observed purpose in the same patch, and its icon may then be hidden.')
    else:
        text += 'Name those with aria-label only when their meaning is observed.'
    return text


RESTORATION_MAX_CHARS = 30000
RESTORATION_FORBIDDEN = 'script,style,iframe,form,input,select,textarea,button,img,picture,video,audio,object,embed,main,header,footer'


def restoration_insert(operation, restorable_destinations, base_url):
    """On a regenerated page, an insertion that only restores lost
    source links. Every link must lead to a destination measured as lost from the original's
    keyboard stops; no scripts, forms, media or new landmarks other than nav may be added."""
    from page_urls import urljoin
    if operation.get('action') not in {'insert_before', 'insert_after', 'append_body_html'} or not restorable_destinations:
        return False
    html = operation.get('html') or ''
    fragment = BeautifulSoup(html, 'html.parser')
    links = fragment.select('a[href]')
    if len(html) > RESTORATION_MAX_CHARS or not links or fragment.select(RESTORATION_FORBIDDEN):
        return False
    if any(any(attr.lower().startswith('on') for attr in node.attrs) for node in fragment.find_all(True)):
        return False
    allowed = {urljoin(base_url or '', url) for url in restorable_destinations}
    return all(urljoin(base_url or '', link['href'].strip()) in allowed for link in links)


def rendered_css_scope(source, rendered, operation):
    """The document in which a CSS operation's scope is checked.

    A style rule applies to elements page scripts create, which the
    editable source lacks (loobygamesonline.com: cells of a table a script fills; 3ds.com: an
    injected paragraph). When a selector matches nothing in the source, the same scope and
    property limits are checked against the acquired rendered DOM instead.
    """
    if rendered is None:
        return source
    css = re.sub(r'/\*.*?\*/', '', operation.get('css', ''), flags=re.S)
    parts = [operation.get('selector', '')]
    parts += [part for block in re.finditer(r'([^{}]+)\{', css) for part in block.group(1).split(',')]
    for part in parts:
        query = re.sub(r':(?:focus-visible|focus-within|focus|hover|active)\b|::(?:before|after)\b', '', part.strip())
        try:
            if not source.select(query):
                return rendered
        except Exception:  # the scope check reports unreadable selectors
            return source
    return source


def _matches(soup,selector):
    try:return soup.select(selector)
    except Exception:return []


def rejection_reason(document,operation,approach,base_url,context, *, complete_subtrees=False, operations=(), rendered=None):
    action=operation.get('action');selector=operation.get('selector','');soup=BeautifulSoup(document,'html.parser')
    name=operation.get('name','').lower()
    if (action=='set_attribute' and name=='aria-hidden' and str(operation.get('value')).lower()=='true'
            and (named_control_icon(soup, selector, operations) or decorative_svg(soup, selector))):
        return None
    if action=='remove_decorative_image':
        from remediation_decorative_resource import removable
        try:nodes=soup.select(selector)
        except Exception:return 'invalid decorative image selector'
        if not nodes or not all(removable(n) for n in nodes):
            return 'only empty one-pixel decorative images without content or control ownership may be removed'
        return None
    if action in {'set_attribute','remove_attribute'} and (name in PROTECTED_ATTRIBUTES or name.startswith('on')):
        return 'source task destinations, native contracts and handlers are protected'
    if action in {'set_attribute','remove_attribute'} and name=='style':
        # The reason must name the permitted operation; tokeon.ru's model
        # repeated style rewrites four times when told only to "use a targeted CSS rule".
        return ('authored inline styles are protected; send an append_css operation instead, with this selector '
                'and a scoped rule such as "<selector> { color: #1a1a1a; }" (add !important only to override the inline value)')
    if action=='set_attribute' and (name in {'hidden','inert'} or name=='aria-hidden' and str(operation.get('value')).lower()=='true' or name=='role' and operation.get('value')in {'none','presentation'}):
        mixed = mixed_icon_reason(soup, selector, operations) if name=='aria-hidden' else None
        return mixed or 'patches cannot conceal content or remove meaningful semantics to improve scores'
    if action in {'remove_attribute','set_attribute'} and name=='role':
        try:parents=soup.select(selector)
        except Exception:return 'invalid selector'
        stranded=[child for n in parents for child in _owned_children(n)
                  if str(operation.get('value') or '').strip().lower()!=str(n.get('role')).strip().lower()]
        if stranded and not all(_role_changed(soup,child,operations) for child in stranded):
            roles=sorted({str(c.get('role')).strip().lower() for c in stranded})
            return ('changing this container role leaves %d descendants with role %s and no required parent; in the same '
                    'patch remove or correct those child roles too, or repair the container\'s children instead'
                    %(len(stranded),'/'.join(roles)))
    if name=='role' and (action=='remove_attribute' or str(operation.get('value')).strip().lower() in {'searchbox','textbox'}):
        # loberon.es: without its combobox role, the search field kept aria-expanded and gained an Axe failure.
        fields=[n for n in soup.select(selector) if n.name=='input' and n.get('role')=='combobox' and n.get('aria-expanded') is not None]
        cleared=[n for item in operations if item.get('action')=='remove_attribute' and str(item.get('name')).lower()=='aria-expanded'
                 for n in _matches(soup,item.get('selector',''))]
        if any(not any(n is other for other in cleared) for n in fields):
            return ('without role="combobox" this field may not carry aria-expanded, which becomes a new failure; '
                    'keep the role, or remove aria-expanded from the same field in the same patch')
    if action=='remove_attribute' and name=='role':
        try:nodes=soup.select(selector)
        except Exception:return 'invalid selector'
        stateful=stranded_states(soup,nodes,operations)
        if stateful:
            return ('without its role this element may not carry %s, which becomes a new failure; in the same patch remove '
                    'from the same elements every one of these attributes too, or keep the role'%', '.join(stateful))
        if any(n.name in {'ul','ol'} and any(child.name!='li' or child.get('role')not in (None,'listitem','none','presentation') for child in n.find_all(recursive=False) if child.name not in {'script','template'}) for n in nodes):
            return 'removing an explicit list role does not repair invalid native list children; coordinate the child semantics within the permitted scope'
        # Once the container is a native list again, children that keep
        # role none/presentation (valid under menubar, invalid under ul) become new violations
        # (go.com: 5 IBM aria_role_valid). The same patch must clear those child roles.
        orphaned=[child for n in nodes if n.name in {'ul','ol'} for child in n.find_all('li',recursive=False)
                  if child.get('role') in ('none','presentation')]
        if orphaned and not all(_child_role_cleared(soup,child,operations) for child in orphaned):
            return ('removing the list container role leaves its li children with role="none", which is invalid in a native list; '
                    'in the same patch remove the role attribute from those li children too, or keep the container role')
    if action in {'insert_before','insert_after','append_body_html'}:
        fragment=BeautifulSoup(operation.get('html',''),'html.parser')
        if len(operation.get('html',''))>1600 or len(fragment.find_all(True))>8 or fragment.select('script,style,iframe,form,input,select,textarea,button,main,nav,section,article,header,footer'):
            return 'insertions are bounded adjunct labels/descriptions/skip links, not new behavior, tasks or content regions'
        for link in fragment.select('a[href]'):
            target=link['href']
            if not target.startswith('#') or not soup.find(id=target[1:]):
                return 'an adjunct skip link must target an existing source ID'
    if action=='replace_element':
        try:nodes=soup.select(selector)
        except Exception:return 'invalid replacement selector'
        if not nodes or any(n.name in {'html','head','body','main','nav','header','footer','form'}for n in nodes):
            return 'replacement must address an existing bounded semantic component, not a page or major region'
        if len({str(n)for n in nodes})!=1:return 'one replacement cannot overwrite heterogeneous selector matches'
        try:evidence=json.loads(context)if isinstance(context,str)else(context or {})
        except(ValueError,TypeError):return 'replacement evidence is unavailable'
        observed = fully_observed_nodes(soup, evidence, include_descendants=complete_subtrees)
        if any(id(node) not in observed for node in nodes):
            return 'replacement requires complete supplied evidence for every matched element'
        replacement=operation.get('html','')
        for node in nodes:
            if nested_pair(node):
                reason=one_link_reason(node,replacement,base_url)
                if reason:return reason
                continue
            if assess(str(node),replacement,base_url or '')['status']!='passed':
                return 'replacement changes source order or native control ownership/contracts'
    if action=='append_css':
        soup=rendered_css_scope(soup,rendered,operation)
        try:anchors=soup.select(selector)
        except Exception:return 'CSS requires an observed component selector'
        if not anchors or any(n.name in {'html','body'}for n in anchors):return 'global CSS redesign is outside patch scope'
        css=re.sub(r'/\*.*?\*/','',operation.get('css',''),flags=re.S)
        blocks=list(re.finditer(r'([^{}]+)\{([^{}]*)\}',css))
        if not blocks or re.sub(r'([^{}]+)\{([^{}]*)\}','',css).strip():return 'CSS must contain simple scoped rules'
        for block in blocks:
            selectors,body=block.groups()
            rule_targets=[]
            # An @ inside a quoted attribute value is not an at-rule
            # (tokeon.ru: a[href$="mailto:info@tokeon.ru"]).
            if '@'in re.sub(r'"[^"]*"|\'[^\']*\'','',selectors):return 'CSS imports and global at-rules are outside patch scope'
            for part in selectors.split(','):
                query=re.sub(r':(?:focus-visible|focus-within|focus|hover|active)\b|::(?:before|after)\b','',part.strip())
                try:targets=soup.select(query)
                except Exception:return 'CSS selector cannot be verified against the source'
                if not targets:return 'CSS rule has an unmatched selector: '+part.strip()[:200]
                if any(not any(target is anchor or anchor in target.parents for anchor in anchors)for target in targets):
                    return 'CSS affects elements outside the declared component'
                rule_targets.extend(targets)
            for declaration in body.split(';'):
                if not declaration.strip():continue
                if ':'not in declaration:return 'invalid CSS declaration'
                prop,value=declaration.split(':',1)
                if prop.strip().lower() == 'opacity':
                    # Contrast can remain low despite correct colors when a
                    # source animation fades an ancestor. Restoring opacity
                    # is allowed; hiding or dimming content is never a repair.
                    if not re.fullmatch(r'\s*1(?:\.0+)?\s*(?:!important\s*)?', value, re.I):
                        return 'opacity repairs may restore full visibility only'
                    continue
                if permits_pointer_target_sizing(approach) and prop.strip().lower()=='display':
                    if value.strip().lower().removesuffix('!important').strip() not in {'inline-block','inline-flex'}or any(n.name not in {'a','button','input','label','span','summary'}for n in rule_targets):
                        return 'structural target sizing may change inline control display, not page-region layout'
                    continue
                if permits_pointer_target_sizing(approach) and prop.strip().lower()in {'min-width','min-height'}:
                    if approach.step in {4,5} and any(n.name not in {'a','button','input','label','summary'} for n in rule_targets):
                        return 'regeneration target sizing is limited to observed native controls'
                    if not re.fullmatch(r'\s*(?:\d+(?:\.\d+)?)px\s*(?:!important\s*)?',value,re.I)or not 0<float(re.search(r'\d+(?:\.\d+)?',value).group())<=44:
                        return 'structural pointer-target size repairs require explicit positive pixel minima at most 44px'
                    continue
                if prop.strip().lower()not in CSS_PROPERTIES or re.search(r'url\s*\(|expression\s*\(',value,re.I):
                    return 'patch CSS may correct contrast, focus and semantic list appearance, not redesign layout or fetch assets'
    if action=='append_javascript':
        script=operation.get('javascript','')
        if re.search(r'\b(fetch|XMLHttpRequest|WebSocket|EventSource|eval|Function|localStorage|sessionStorage|indexedDB|sendBeacon|serviceWorker)\b|\blocation\b|(?:window\.)?open\s*\(',script):
            return 'keyboard/focus repair cannot use navigation, network, storage or dynamic execution'
    return None
