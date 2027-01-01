import unittest
from remediation_selection import candidate_rank, rollback_feedback, admitted_improvement, improvement_evidence, ties_with_original
from remediation_jobs import candidate_gate_distance


class SelectionTests(unittest.TestCase):
    def test_improved_scores_never_override_failed_or_missing_admission(self):
        incumbent=(0,2,-97);perfect=(0,0,-100)
        for status in ['violated','unverified',None]:
            self.assertFalse(admitted_improvement(status,perfect,incumbent))
        self.assertTrue(admitted_improvement('passed',perfect,incumbent))
        self.assertFalse(admitted_improvement('passed',(1,6,-95),incumbent))
        self.assertFalse(admitted_improvement('passed',incumbent,incumbent))

    def test_zero_shot_records_even_worse_or_unverified_output_without_claiming_admission(self):
        for status in ['passed','violated','unverified']:
            self.assertTrue(admitted_improvement(status,(10,55,-40),(0,2,-97),zero_shot=True))

    def test_partial_improvement_qualifies_even_below_targets_or_with_other_regressions(self):
        gains=improvement_evidence(25,89,20,87)
        self.assertTrue(gains['improved'])
        # A partial gain with any regression (Lighthouse 89 -> 87) is never delivered.
        self.assertTrue(gains['regressions'])
        self.assertFalse(admitted_improvement('passed',(5,20,-87),(4,25,-89),improvement=gains,incumbent_original=True))
        clean=improvement_evidence(25,89,20,89)
        self.assertTrue(clean['improved']);self.assertFalse(clean['regressions'])
        self.assertTrue(admitted_improvement('passed',(5,20,-87),(4,25,-89),improvement=clean,incumbent_original=True))
        self.assertFalse(admitted_improvement('violated',(5,20,-87),(4,25,-89),improvement=clean,incumbent_original=True))

    def test_a_full_tie_with_the_original_is_not_a_remediation(self):
        tie=improvement_evidence(4,96,4,96,original_ibm=10,ibm=10)
        self.assertTrue(ties_with_original(tie))
        self.assertFalse(admitted_improvement('passed',(4,),(4,),improvement=tie,incumbent_original=True))
        self.assertFalse(ties_with_original(improvement_evidence(4,96,4,96,original_ibm=10,ibm=9)))
        self.assertFalse(ties_with_original(improvement_evidence(4,96,5,96,original_ibm=10,ibm=10)))  # worse, not a tie
        self.assertFalse(ties_with_original(None))

    def test_new_ibm_violation_is_a_regression(self):
        # Dropbox gained Axe 4 -> 3 while a skip link got 1.03:1 contrast (IBM 10 -> 11).
        worse=improvement_evidence(4,96,3,96,original_ibm=10,ibm=11)
        self.assertEqual(worse['regressions'],[{'metric':'IBM','before':10,'after':11}])
        self.assertFalse(admitted_improvement('passed',(0,3,-96),(1,4,-96),improvement=worse,incumbent_original=True))
        better=improvement_evidence(4,96,4,96,original_ibm=10,ibm=8)
        self.assertTrue(better['improved']);self.assertFalse(better['regressions'])
        self.assertFalse(improvement_evidence(4,96,3,96,original_ibm=None,ibm=11)['regressions'])
        from remediation_selection import introduced_failures
        node=lambda html:{'target':['a > span'],'html':html,'failure':'Text contrast of 1.03'}
        before={'ibm_failures':[{'rule':'ibm:text_contrast_sufficient','nodes':[node('<p>')]}]}
        after={'ibm_failures':[{'rule':'ibm:text_contrast_sufficient','nodes':[node('<p>'),node('<span class="skip">')]}]}
        self.assertEqual(introduced_failures(before,after)['ibm_nodes'],[{'rule':'ibm:text_contrast_sufficient','selector':'a > span','failure':'Text contrast of 1.03'}])
        self.assertNotIn('ibm_nodes',introduced_failures(before,before))

    def test_taxonomy_only_gain_qualifies_but_unknown_or_reduced_coverage_does_not(self):
        group=lambda failed,judged=10,unknown=0:{'failed':failed,'judged':judged,'unassessed':unknown}
        for category in ['Syntactic','Semantic','Layout']:
            pair={'status':'completed','original':{'categories':{category:group(3)}},'retained':{'categories':{category:group(1)}}}
            self.assertEqual(improvement_evidence(6,85,6,85,pair)['gains'][0]['metric'],category)
            pair['retained']['categories'][category]=group(0,0)
            self.assertFalse(improvement_evidence(6,85,6,85,pair)['improved'])
            pair['retained']['categories'][category]=group(1,10,2)
            self.assertFalse(improvement_evidence(6,85,6,85,pair)['improved'])
        self.assertFalse(improvement_evidence(None,None,0,100)['improved'])
    def test_targets_remain_first_and_do_not_become_a_hidden_content_gate(self):
        self.assertLess(candidate_rank(0,{'text_percent':80},0,5),candidate_rank(1,{'text_percent':100},100,5))

    def test_born_does_not_prefer_original_visual_similarity(self):
        self.assertEqual(candidate_rank(2,{},10,5),candidate_rank(2,{},99,5))
        self.assertEqual(candidate_rank(2,{},10,4),candidate_rank(2,{},99,4))
        self.assertLess(candidate_rank(2,{},99,2),candidate_rank(2,{},10,2))

    def test_content_regression_cannot_win_a_visual_tie(self):
        self.assertLess(candidate_rank(2,{'images_percent':100},10,2),candidate_rank(2,{'images_percent':70},99,2))

    def test_ties_are_stable_and_unknown_visual_values_are_safe(self):
        self.assertEqual(candidate_rank(2,{},None,5),candidate_rank(2,{},float('nan'),5))
        ranks=[candidate_rank(2,{},10,5),candidate_rank(2,{},99,5)]
        self.assertEqual(min(range(len(ranks)),key=lambda i:ranks[i]),0)

    def test_gate_distance_uses_only_axe_and_lighthouse(self):
        self.assertEqual(candidate_gate_distance(0,100,3,94),0)
        self.assertEqual(candidate_gate_distance(5,90,3,94),6)
        self.assertEqual(candidate_gate_distance(None,90,3,94),float('inf'))

    def test_rollback_retains_why_the_latest_plan_was_rejected(self):
        css='a { color: #0d6efd !important; }'
        feedback=rollback_feedback('Restore the missing search and original destinations.',
                                   [{'action':'append_css','css':css}],3,1)
        self.assertIn(css,feedback)
        self.assertIn('Do not repeat',feedback)
        self.assertIn('NOT the rejected page',feedback)
        self.assertIn('"rejected_gate_distance": 3',feedback)
        self.assertIn('"retained_gate_distance": 1',feedback)
        self.assertIn('Restore the missing search',feedback)
        from pathlib import Path
        import remediation_jobs
        source=Path(remediation_jobs.__file__).read_text()
        self.assertIn("feedback=rollback_feedback(best_feedback,patch_result['applied'],quality,best_quality)",source)

    def test_rollback_memory_is_bounded_and_explicitly_abbreviated(self):
        operations=[{'action':'replace_element','selector':'#'+str(i),'html':'x'*100000} for i in range(60)]
        feedback=rollback_feedback('Current measured feedback.',operations,3,1)
        self.assertLess(len(feedback),3400)
        self.assertIn('truncated_fields',feedback)
        self.assertIn('additional_changes_not_summarized',feedback)
        self.assertNotIn('x'*1000,feedback)
        next_feedback=rollback_feedback('Current measured feedback.',[{'action':'append_css','css':'#current {color:black}'}],2,1)
        self.assertNotIn('truncated_fields',next_feedback)
        self.assertNotIn('x'*100,next_feedback)


class ContentFeedbackTests(unittest.TestCase):
    def test_the_missing_images_and_links_are_named(self):
        from harness.html_tools import content_retention
        from remediation_selection import content_feedback
        original = '<p>One two</p><a href="/a">A</a><a href="/b">B</a><img src="/one.png" alt=""><img src="/two.png" alt="">'
        candidate = '<p>One two</p><a href="/a">A</a><img src="/one.png" alt="">'
        text = content_feedback(content_retention(original, candidate, 'https://example.org/', image_asset_equivalence=True))
        self.assertIn('https://example.org/two.png', text)
        self.assertIn('https://example.org/b', text)
        self.assertNotIn('one.png', text)

    def test_nothing_is_named_when_only_text_is_missing(self):
        from remediation_selection import content_feedback
        text = content_feedback({'text_percent': 50.0, 'links_percent': 100.0, 'images_percent': 100.0, 'missing_image_examples': []})
        self.assertIn('50.0 %', text)
        self.assertNotIn('still missing', text)
