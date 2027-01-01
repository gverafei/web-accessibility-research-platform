const test = require('node:test');
const assert = require('node:assert/strict');
const {rulesetFor, summarize} = require('../ibm_equal_access');

test('IBM rule set follows the acquisition WCAG version', () => {
  assert.equal(rulesetFor('wcag22aa'), 'WCAG_2_2');
  assert.equal(rulesetFor('wcag21a'), 'WCAG_2_1');
  assert.equal(rulesetFor('wcag20aa'), 'WCAG_2_0');
  assert.equal(rulesetFor(undefined), 'WCAG_2_2');
});

test('only VIOLATION/FAIL results are counted as violations', () => {
  const summary = summarize([
    {ruleId: 'img_alt_valid', value: ['VIOLATION', 'FAIL']},
    {ruleId: 'img_alt_valid', value: ['VIOLATION', 'FAIL']},
    {ruleId: 'a_text_purpose', value: ['VIOLATION', 'FAIL']},
    {ruleId: 'text_contrast_sufficient', value: ['VIOLATION', 'POTENTIAL']},
    {ruleId: 'skip_main_exists', value: ['RECOMMENDATION', 'FAIL']},
    {ruleId: 'html_lang_exists', value: ['VIOLATION', 'PASS']}
  ], 'WCAG_2_2');
  assert.equal(summary.violations, 3);
  assert.equal(summary.failed_rules, 2);
  assert.equal(summary.needs_review, 1);
  assert.equal(summary.recommendations, 1);
  assert.equal(summary.ruleset, 'WCAG_2_2');
});

test('a level-A standard counts only level-A success criteria, like Axe', () => {
  const {levelsFor} = require('../ibm_equal_access');
  assert.deepEqual(levelsFor('wcag22aa'), ['A', 'AA']);
  assert.deepEqual(levelsFor('wcag21a'), ['A']);
  const results = [
    {ruleId: 'label_name_visible', value: ['VIOLATION', 'FAIL'], wcag: ['2.5.3 A']},
    {ruleId: 'text_contrast_sufficient', value: ['VIOLATION', 'FAIL'], wcag: ['1.4.3 AA']}
  ];
  assert.equal(summarize(results, 'WCAG_2_2', ['A', 'AA']).violations, 2);
  assert.equal(summarize(results, 'WCAG_2_2', ['A']).violations, 1);
});

test('score is the share of checked elements without violations or items to review', () => {
  const s = summarize([
    {ruleId: 'x', value: ['VIOLATION', 'MANUAL']},
    {ruleId: 'y', value: ['RECOMMENDATION', 'POTENTIAL']}
  ], 'WCAG_2_2', ['A', 'AA'], {checked: 50, withIssues: 4});
  assert.equal(s.score, 92);
  assert.equal(s.needs_review, 1);
  assert.equal(s.recommendations, 1);
  assert.equal(summarize([], 'WCAG_2_2').score, null);
});
