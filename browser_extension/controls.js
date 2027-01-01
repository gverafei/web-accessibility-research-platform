/* Read the harness catalogue: projects, repair models and the P0–P5 policies. */
const extensionControls = {
  catalog: null,
  modelIndex: 0,
  policyIndex: 0,
  previousModel: null,
  async fetchCatalog(api) {
    const response = await fetch(`${api}/configuration`);
    if (!response.ok) throw new Error(`Platform configuration: HTTP ${response.status}`);
    const catalog = await response.json();
    if (catalog.engine !== 'harness' || !catalog.models?.length || catalog.policies?.length !== 6)
      throw new Error('Invalid platform configuration.');
    return catalog;
  },
  async load(api) {
    const catalog = this.catalog = await this.fetchCatalog(api);
    this.modelIndex = Math.max(0, catalog.models.findIndex(model => model.id === catalog.default_model));
    this.policyIndex = Math.max(0, catalog.policies.findIndex(policy => policy.key === catalog.default_policy));
  },
  // Projects can be created, renamed or archived while the panel is open.
  async refreshProjects(api) {
    const fresh = await this.fetchCatalog(api);
    if (this.catalog) Object.assign(this.catalog, {projects: fresh.projects, default_project: fresh.default_project});
  },
  model() { return this.catalog?.models[this.modelIndex]; },
  adaptive() { return this.policy()?.key === 'P5'; },
  defaultModel() { return Math.max(0, this.catalog.models.findIndex(model => model.id === this.catalog.default_model)); },
  /** As on New remediation: P5 does not take a chosen model; the default one is its reference.
      Leaving P5 brings back the model that was chosen before. */
  choosePolicy(index) {
    const was = this.adaptive();
    this.policyIndex = index;
    if (this.adaptive() && !was) {
      this.previousModel = this.modelIndex;
      this.modelIndex = this.defaultModel();
    } else if (!this.adaptive() && was && this.previousModel != null) {
      this.modelIndex = this.previousModel;
      this.previousModel = null;
    }
  },
  policy() { return this.catalog?.policies[this.policyIndex]; },
  policyName(key, locale) {
    const name = this.catalog?.ui_copy?.[locale]?.policies?.find(policy => policy.key === key)?.name;
    return name ? `${key} · ${name}` : key || '';
  },
  modelName(id) { return this.catalog?.models.find(model => model.id === id)?.name || ''; },
  /** The chosen project while it accepts work; otherwise General or the only one; otherwise none. */
  project(chosen) {
    const projects = this.catalog?.projects || [];
    return projects.find(project => project.id === chosen)
      || projects.find(project => project.id === this.catalog?.default_project) || null;
  },
  // "Provider: Model · Reasoning"
  nameParts(model) {
    const named = /^([^:]+):\s*(.+)$/.exec(model.name || '');
    const [title, reasoning = ''] = (named ? named[2] : model.name || model.id).split(' · ');
    return {provider: named?.[1] || '', title, reasoning};
  },
  reasoning(text, locale) {
    if (locale !== 'es') return text;
    const names = {Light: 'ligero', Minimal: 'mínimo', Medium: 'medio', High: 'alto', 'Extra high': 'muy alto'};
    const match = /^(.+) reasoning$/.exec(text);
    return match && names[match[1]] ? `Razonamiento ${names[match[1]]}` : text;
  },
  stops(box, group, items, selected, choose) {
    box.replaceChildren(...items.map((item, index) => {
      const label = document.createElement('label');
      const input = Object.assign(document.createElement('input'), {type: 'radio', name: group, value: String(index), checked: index === selected});
      const dot = Object.assign(document.createElement('span'), {className: 'dot'});
      const text = Object.assign(document.createElement('span'), {className: 'stop-label', textContent: item.label});
      label.style.setProperty('--stop-color', item.color);
      if (item.detail) text.append(Object.assign(document.createElement('small'), {textContent: item.detail}));
      input.setAttribute('aria-label', item.name);
      input.addEventListener('change', () => choose(index));
      label.append(input, dot, text);
      return label;
    }));
  },
  /** Draw the stops again; only needed when the catalogue or the language change. */
  build(locale, choose) {
    if (!this.catalog) return;
    const models = this.catalog.models.map(model => {
      const {title, reasoning} = this.nameParts(model);
      return {color: model.color, label: title, detail: this.reasoning(reasoning, locale),
        name: [title, this.reasoning(reasoning, locale)].filter(Boolean).join(' · ')};
    });
    const policies = this.catalog.policies.map(policy => ({color: policy.color, label: policy.key, name: this.policyName(policy.key, locale)}));
    this.stops(document.getElementById('modelStops'), 'model', models, this.modelIndex, index => {this.modelIndex = index; choose();});
    this.stops(document.getElementById('policyStops'), 'policy', policies, this.policyIndex, index => {this.choosePolicy(index); choose();});
  },
  paintCard(id, color, index, total) {
    const style = document.getElementById(id).style;
    style.setProperty('--tier-color', color);
    style.setProperty('--tier-fraction', String(total > 1 ? index / (total - 1) : 0));
  },
  paint(locale) {
    const model = this.model();
    const policy = this.policy();
    if (!model || !policy) return;
    const set = (id, text) => {document.getElementById(id).textContent = text;};
    const {provider, title, reasoning} = this.nameParts(model);
    const {models, policies, limits} = this.catalog;
    this.paintCard('modelCard', model.color || '#2686c9', this.modelIndex, models.length);
    const adaptive = this.adaptive(), stops = document.getElementById('modelStops');
    document.getElementById('modelCard').classList?.toggle('adaptive', adaptive);
    stops.inert = adaptive;
    stops.querySelectorAll?.('input').forEach((input, index) => {input.checked = index === this.modelIndex;});
    document.getElementById('adaptiveNote').hidden = !adaptive;
    const words = this.catalog.ui_copy?.[locale] || {};
    set('adaptiveText', words.adaptive || '');
    set('adaptiveDecision', this.catalog.decision_model ? `${words.decision || ''} ${this.catalog.decision_model}` : '');
    set('modelName', title);
    set('modelProvider', provider);
    set('modelReasoning', this.reasoning(reasoning, locale));
    set('modelStep', `${this.modelIndex + 1} / ${models.length}`);
    const copy = this.catalog.ui_copy?.[locale]?.policies?.[this.policyIndex] || {};
    this.paintCard('policyCard', policy.color, this.policyIndex, policies.length);
    set('policyKey', policy.key);
    set('policyName', copy.name || '');
    set('policyInput', copy.input || '');
    set('policyDetail', copy.detail || '');
    set('policyStep', `${this.policyIndex + 1} / ${policies.length}`);
    const minutes = Math.round(limits.seconds / 60);
    set('recipe', locale === 'es'
      ? `Hasta ${limits.iterations} candidatas, ${limits.cost_usd} USD y ${minutes} min por página.`
      : `Up to ${limits.iterations} candidates, ${limits.cost_usd} USD and ${minutes} min per page.`);
  }
};
