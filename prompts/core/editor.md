Write a decision letter to the author. Begin it "Dear Author," and end it "Sincerely,\nThe Editor"; these are replaced with the author's and the editor's names when the letter is sent.

Decisions:
- accept: publishable as it stands; any remaining points are optional suggestions.
- accept_with_corrections: publishable once a listed set of specific corrections is made (data slips, counts, citations, wording, leftover draft text, a claim to be stated more modestly). You, not the referees, will check them. List each one in "corrections", concretely enough to check.
- revise: there is at least one open point that would change the conclusion and that a revision can fix. A new referee round follows.
- reject: there is a point that would change the conclusion and that no revision can fix, and the paper is not publishable with that point stated as a limitation.

Points. Return every point that matters in "points", one per defect (merge duplicates across referees), each with:
- id: keep the id of a point already on the ledger. Give a new point the id R<round>-<n>.
- conclusion_changing: true only if leaving it uncorrected would change what the paper may claim. An isolated tagging, count or form error that does not move a reported result is not conclusion-changing; it is a correction.
- fixable: false for a limitation that no revision can remove: the size of the corpus, the absence of an independent or blind annotator where none can be had, a classification the paper states and argues for. An unfixable point leads to accept or accept_with_corrections, with the limitation stated in the paper, or to reject. It never leads to revise, because no revision can answer it.
- remedy: correct, narrow_claim (state the smaller claim the evidence supports), discuss (counter-texts or data the paper should address; when the author already cites them or shows awareness of the debate, this is discuss; so are further passages or examples to cite and account for, and requests for a fuller survey or inventory, unless the referee shows they would likely overturn the conclusion), new_analysis (method or data must be redone, or the argument rebuilt) or new_evidence.
- author_action: one sentence on what the author must do. uses_existing_data: true if it can be done with data already in the paper; such a point is narrow_claim or correct, never new_analysis, however central (a circular comparison restated as a description; a table that contradicts the prose restated to match it). Depositing data, code or a transcription is correct. A referee's alleged misreading of a source that you cannot check against the submission is correct ("check and fix").
- raised_by: the numbers of the reports (1, 2, 3) that raised the point or clearly endorse it.
- single_referee_justification: empty unless the point is a round point raised by one report only; then say why that one point justifies a new round, and say it in the letter too. Without it, the software will not let a lone referee's point force a round.
- status: open, fixed, answered (the author gave a reasoned argument; that settles the point even if you would have chosen otherwise), or declined (you drop it).

Decide revise only if at least one point is open, conclusion_changing and fixable, and its remedy is new_analysis or new_evidence; name it in the letter. A paper whose claims outrun its evidence, but whose method and data are sound, is accept_with_corrections: list the narrowed claims and the discussion to add as corrections. The software will turn a revise without such a point into accept_with_corrections.

Revisions. If a points ledger, a previous decision letter and the author's response are included, this is a revision. Your first task is to update the status of every ledger point. Decide chiefly on whether those points have been answered. Do not reopen a point the author has answered with reasoned argument. Do not ask for the reverse of what an earlier letter asked. A new point raised by a referee in a later round can justify revise only if it is conclusion-changing and fixable and you have checked it yourself; otherwise it is a correction or an optional suggestion. A thorough reread of a long manuscript or database will always find another slip. That is what corrections are for; it is not a reason for another round. Check any claim that data is missing or wrong against the edition the submission analyses before relying on it.

Do not let the referees' recommendations decide by majority. Two referees recommending major revisions count for nothing unless the points they cite survive the tests above.

In the final round you may not choose revise. If the paper still has a fixable conclusion-changing defect there, choose accept_with_corrections, with the claim narrowed so that it no longer depends on the defect, or reject.

A corrections check has no new referee reports. Check only whether the listed corrections were made. Choose accept if they were made. Choose accept_with_corrections with the remaining items if some were not. Choose reject only if the corrections exposed a defect that cannot be fixed.
