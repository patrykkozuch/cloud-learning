# The learning science behind CloudLearn

This document records the research that shaped the app. Each section names a
technique, says what the evidence shows, and lists the feature that implements
it. Where a number is quoted, it is the effect size reported by the cited
review or meta-analysis. Where I could not verify a figure against the primary
paper, I left the number out.

## Summary

| Technique | Strength of evidence | Where it lives in the app |
|---|---|---|
| Retrieval practice (testing effect) | High | Review sessions, inline lesson questions, practice exams |
| Spaced practice | High | FSRS scheduler for every card and question |
| Successive relearning (retrieval + spacing to a criterion) | High | Failed items return within the same session, then on a spaced schedule |
| Pretesting (prequestions) | Moderate | Optional lesson warm-up, re-asked at the end to show your gain |
| Interleaving | Moderate, strongest for similar categories | Review queue mixes modules and courses |
| Self-explanation / elaborative interrogation | Moderate | `reflect` blocks with a model answer to compare against |
| Free recall ("brain dump") | High (a form of retrieval practice) | End-of-lesson recall, checked against key points |
| Confidence ratings + hypercorrection | Robust lab and classroom finding | "Sure / not sure" on questions; confident errors are flagged |
| Worked examples, then fading, then independent problems | High for novices; reverses for experts | Lab `mode`: guided, faded, challenge |
| Productive failure (attempt before instruction) | Moderate | Labs nudge you to run checks before opening hints; solution needs a confirm |
| Exam simulation | Transfer-appropriate practice | Timed, domain-weighted practice exams with delayed feedback |
| Gamification | Small positive effects | XP, levels, streak with freezes, daily goal, achievements. No leaderboards, no penalties |

Techniques the review literature rates as **low utility** (rereading,
highlighting, summarising, keyword mnemonics, imagery for text) are
deliberately **not** built in.

## 1. Retrieval practice and spacing: the two high-utility techniques

Dunlosky et al.'s review of ten learning techniques (2013, *Psychological
Science in the Public Interest* 14(1)) rated **practice testing** and
**distributed practice** as the only two of high utility. They work across
ages, abilities and materials, and practice testing helps even when its format
differs from the final test. Elaborative interrogation, self-explanation and
interleaving were rated moderate. Summarisation, highlighting, the keyword
mnemonic, imagery for text and rereading were rated low.

Adesope, Trevisan & Sundararajan's meta-analysis (2017, *Review of Educational
Research* 87(3), 272 effect sizes) found that practice tests outperform
restudying and other comparison conditions.

**In the app:** all knowledge content becomes *review items*: flashcards and
questions. Reading a lesson is never the end; every lesson feeds its items into
the review queue.

### Scheduling with FSRS

Spacing needs a scheduler that decides when you will next see each item. The
app uses **FSRS** (Free Spaced Repetition Scheduler), via the `fsrs` Python
package, instead of the older SM-2 algorithm. On the open-spaced-repetition
benchmark (millions of real Anki reviews), FSRS predicts recall more accurately
than SM-2 in the large majority of collections. You can tune the target
retention in Settings (default 90%).

## 2. Successive relearning

Successive relearning means retrieving each item, with feedback, until you get
it right once in a session, then relearning it in later spaced sessions
(Rawson & Dunlosky, e.g. *Current Directions in Psychological Science*, 2022).
It combines the "what" (retrieval) with the "when" (spacing), and classroom
studies show durable gains. One caveat from the literature: it is not yet clear
how much of the benefit comes from extra retrieval and how much from extra
exposure.

**In the app:** answering an item wrong sends it back to a short learning step
(minutes). The review session pulls those items back in before it ends, so
every item is recalled correctly at least once per session. FSRS then spaces
the next sessions.

## 3. Pretesting (prequestions)

Trying to answer questions *before* studying the material improves memory for
that material, even when your guesses are wrong. A meta-analysis by St.
Hilaire, Chan & Ahn (*Psychonomic Bulletin & Review*, 2024) found a moderate
effect on the prequestioned content (g = 0.54). The effect was stronger when
learners had to generate an answer than when they only read the question.
Pan & Carpenter (2023) give a review.

**In the app:** a lesson can list `pretest` questions. You answer them
before reading, with no feedback. At the end of the lesson the same questions
come back, and the app shows your before/after score. Seeing that gain is
informational feedback about your competence, which also supports motivation
(see section 10).

## 4. Interleaving

Mixing related categories during practice, instead of blocking them, improves
the ability to tell them apart. Brunmair & Richter's meta-analysis
(*Psychological Bulletin*, 2019) found g = 0.42 overall. The effect was larger
when categories are **similar to each other** and was weaker or negative for
expository text and word lists.

Cloud certifications are full of similar categories: SQS vs SNS vs
EventBridge, EBS vs EFS vs S3, security groups vs NACLs. Those are exactly
where interleaving helps.

**In the app:** the daily review interleaves items across modules and courses,
and avoids showing two items from the same lesson back to back when it can.
Authors are encouraged to write compare-and-contrast items.

## 5. Self-explanation and elaborative interrogation

Prompting learners to explain *why* something is true improves learning.
Bisra et al.'s meta-analysis (*Educational Psychology Review*, 2018; 64
studies, about 6,000 participants) found g = 0.55.

**In the app:** `reflect` blocks in lessons ask a "why" or "explain in your own
words" question. You write an answer, then reveal the author's model answer to
compare. Your explanations are saved under **Notes** for revision.

## 6. Free recall at the end of a lesson

Writing down everything you remember without looking ("brain dump") is a form
of retrieval practice, so it inherits that evidence base. It also shows you
what you have *not* yet learned.

**In the app:** after the lesson body, a recall step asks you to write what you
remember. Then it shows the lesson's key points. You tick the ones you
recalled, which gives a self-assessed recall score.

## 7. Confidence, metacognition and the hypercorrection effect

Errors made with **high confidence** are more likely to be corrected after
feedback than low-confidence errors (Butterfield & Metcalfe, 2001). A likely
reason is that surprise captures attention. The effect also appears in real
courses, but confident errors can creep back after a delay, which is another
reason to re-test them.

Rating confidence also trains **calibration**: knowing what you know. That is
essential for exam strategy (which questions to flag and revisit).

**In the app:**

- Questions are submitted as **"I'm sure"** or **"Not sure"**. The choice
  feeds the FSRS grade: wrong → Again, right but unsure → Hard, right and sure
  → Good.
- A confident error is highlighted ("You were sure, read this one
  carefully"), and FSRS brings it back soon.
- The Stats page shows your calibration: accuracy when sure vs. when unsure.

## 8. Worked examples, fading, and the expertise reversal effect

Novices learn more from studying worked examples than from solving equivalent
problems (Sweller & Cooper). As expertise grows the benefit reverses, and
independent problem solving becomes better (Kalyuga et al., 2003, the
*expertise reversal effect*). *Faded* worked examples bridge the two: the
example gradually leaves more steps for the learner.

**In the app:** each lab declares a `mode`:

- `guided`: most of the code is given, with TODOs to fill in.
- `faded`: a skeleton with key parts missing.
- `challenge`: only the requirements.

Courses should progress from guided to challenge labs for each topic.

## 9. Productive failure

Attempting a problem *before* receiving instruction can deepen conceptual
understanding. Sinha & Kapur's meta-analysis (*Review of Educational
Research*, 2021) found g = 0.36 in favour of problem-solving-first, and more
when the design followed productive-failure principles closely. The effect
reversed for young children and for domain-general skills, so this is a nudge,
not a rule.

**In the app:** labs encourage you to run the checks before opening hints.
Hints reveal one at a time. Viewing the full solution asks for confirmation.
Finishing a lab unassisted earns a bonus, framed as a reward rather than a
penalty.

## 10. Feedback timing and exam simulation

During practice, immediate explanatory feedback helps. On the exam you get
none, and you must manage time and uncertainty. Practising under exam-like
conditions (time limit, no feedback until the end, flag-and-review) is the
practice that best matches the final test.

**In the app:** **Practice exams** sample questions by each course's domain
weights, run on a timer, let you flag questions, and only show results at the
end. Results are broken down by domain, and every answer also updates the
item's FSRS schedule. Missed questions come back in your reviews.

## 11. Gamification: helpful in small doses, if it is informational

Sailer & Homner's meta-analysis (*Educational Psychology Review*, 2020) found
small positive effects of gamification on cognitive (g = 0.49), motivational
(g = 0.36) and behavioural (g = 0.25) outcomes, with the cognitive effect the
most robust. A 2023 meta-analysis found a smaller overall effect on learning
(g ≈ 0.26).

The risk: Deci, Koestner & Ryan's meta-analysis of 128 experiments (1999)
found that **expected, tangible, controlling rewards undermine intrinsic
motivation**, while **positive, informational feedback enhances it**. Streaks
lean on loss aversion. Habit research (Lally et al., 2010) found that missing a
single day "did not materially affect the habit formation process", so a
streak should forgive the odd day off.

**Design rules used in the app:**

- XP rewards **effortful learning actions** (retrievals, reflections, labs),
  not correctness alone. Flashcard XP does not depend on your rating, so
  there is no incentive to grade yourself dishonestly.
- Levels, a daily goal and achievements act as *feedback on progress*. They
  are not gates: nothing is locked behind XP.
- Streaks earn **freezes** (one per 7-day run, up to 2), which cover missed
  days automatically.
- Achievements reward learning behaviours that matter: calibration, correcting
  confident errors, unassisted labs, coming back after a break.
- There are no leaderboards, no lost lives and no penalties.

## 12. Things the app deliberately does not do

- **Rereading and highlighting tools.** Low utility (Dunlosky et al., 2013).
  Lessons are always followed by retrieval.
- **Timed "speed" bonuses.** They reward guessing and fight calibration.
- **Hiding material behind XP.** That makes the reward controlling rather than
  informational.

## Sources

- Dunlosky, J., Rawson, K. A., Marsh, E. J., Nathan, M. J., & Willingham, D. T. (2013). Improving students' learning with effective learning techniques. *Psychological Science in the Public Interest*, 14(1), 4–58. Summaries: [APS press release](https://www.psychologicalscience.org/news/releases/which-study-strategies-make-the-grade.html), [Kent State](https://www.kent.edu/kent/news/success/all-study-strategies-not-created-equal-according-kent-state-researchers)
- Adesope, O. O., Trevisan, D. A., & Sundararajan, N. (2017). Rethinking the use of tests: A meta-analysis of practice testing. *Review of Educational Research*, 87(3), 659–701. [PDF](https://education.wsu.edu/documents/2018/01/rethinking-use-tests.pdf/)
- Rawson, K. A., & Dunlosky, J. (2022). Successive relearning. [*Current Directions in Psychological Science*](https://journals.sagepub.com/doi/full/10.1177/09637214221100484); practitioner guide: [UNH](https://www.unh.edu/teaching-learning-resource-hub/sites/default/files/media/2023-06/itow-successive-relearning-dunlosky-greve-badali-wissman-rawson.pdf)
- St. Hilaire, K. J., Chan, J. C. K., & Ahn, D. (2024). A meta-analysis of the pretesting effect. [*Psychonomic Bulletin & Review*](https://doi.org/10.3758/s13423-023-02353-8); Pan, S. C., & Carpenter, S. K. (2023). Prequestioning and pretesting effects: a review. [*Educational Psychology Review*](https://link.springer.com/10.1007/s10648-023-09814-5)
- Brunmair, M., & Richter, T. (2019). Similarity matters: A meta-analysis of interleaved learning and its moderators. [*Psychological Bulletin*](https://pubmed.ncbi.nlm.nih.gov/31556629/)
- Bisra, K., Liu, Q., Nesbit, J. C., Salimi, F., & Winne, P. H. (2018). Inducing self-explanation: A meta-analysis. [*Educational Psychology Review*](https://doi.org/10.1007/s10648-018-9434-x)
- Butterfield, B., & Metcalfe, J. (2001). Errors committed with high confidence are hypercorrected. *JEP: LMC*. See also [classroom replication](https://pubmed.ncbi.nlm.nih.gov/29781391/) and [persistence over a week](https://pubmed.ncbi.nlm.nih.gov/21989771/)
- Kalyuga, S., Ayres, P., Chandler, P., & Sweller, J. (2003). The expertise reversal effect. *Educational Psychologist*, 38. [Kalyuga (2007) review](https://link.springer.com/article/10.1007%2Fs10648-007-9054-3); [Worked-example effect](https://en.wikipedia.org/wiki/Worked-example_effect)
- Sinha, T., & Kapur, M. (2021). When problem solving followed by instruction works: Evidence for productive failure. *Review of Educational Research*. [Record](https://ouci.dntb.gov.ua/works/4KnMgZq7)
- Sailer, M., & Homner, L. (2020). The gamification of learning: a meta-analysis. [*Educational Psychology Review*, 32, 77–112](https://link.springer.com/article/10.1007/s10648-019-09498-w)
- Deci, E. L., Koestner, R., & Ryan, R. M. (1999). A meta-analytic review of experiments examining the effects of extrinsic rewards on intrinsic motivation. [*Psychological Bulletin*](https://pubmed.ncbi.nlm.nih.gov/10589297/)
- Streak design and habit research: [Duolingo on streaks](https://blog.duolingo.com/how-duolingo-streak-builds-habit), [Mobbin study of streak designs](https://mobbin.com/blog/streaks-are-about-losing-a-study-of-859-streak-designs) (quotes Lally et al., 2010)
- FSRS: [open-spaced-repetition benchmark](https://expertium.github.io/Benchmark.html), [py-fsrs docs](https://open-spaced-repetition.github.io/py-fsrs/fsrs.html)
